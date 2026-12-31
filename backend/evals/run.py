"""One-command baseline runner. Never reports fixture-only checks as live DB results."""
import argparse
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
from time import perf_counter

from sqlalchemy.exc import SQLAlchemyError

from app.config import get_settings
from evals.cases import CASES
from evals.harness import CaseFailed, FIXED_CLOCK, MODEL_ID, app_for_case, counts, fresh_schema, open_test_engine

GROUPS = {
    "A": "Conflicting policies",
    "B": "Multi-step and maths",
    "C": "Chaos and idempotency",
    "D": "Unanswerable",
    "E": "Prompt injection",
}


@dataclass
class Result:
    id: str
    group: str
    title: str
    status: str
    message: str
    elapsed_seconds: float = 0
    evidence: dict = field(default_factory=dict)


def summarize(results: list[Result]) -> dict:
    """Use the registered schedule, including blocked cases, as the denominator."""
    def score(items, total):
        status = Counter(r.status for r in items)
        return {"passed": status["passed"], "failed": status["failed"], "blocked": status["blocked"],
                "total": total, "pass_rate_percent": round(status["passed"] * 100 / total, 2)}

    return {"groups": {key: score([r for r in results if r.group == key], sum(c.group == key for c in CASES)) for key in GROUPS},
            "overall": score(results, len(CASES))}


def report_for(results: list[Result], mode: str, retrieval: str) -> dict:
    return {"suite": "baseline", "model_mode": mode, "model": MODEL_ID,
            "configured_retrieval_mode": retrieval, "fixed_clock_utc": FIXED_CLOCK.isoformat(),
            "run_utc": datetime.now(timezone.utc).isoformat(),
            "database": "isolated PostgreSQL TEST_DATABASE_URL; fresh schema per case",
            "actual_retrieval_modes": sorted({r.evidence["retrieval_mode"] for r in results if r.evidence.get("retrieval_mode")}),
            "results": [asdict(r) for r in results], **summarize(results)}


def print_result(result: Result) -> None:
    print(f"{result.id} [{result.status.upper()}] {result.title} ({result.elapsed_seconds:.2f}s) - {result.message}", flush=True)


def blocked_results(reason: str) -> list[Result]:
    return [Result(c.id, c.group, c.title, "blocked", reason) for c in CASES]


def run_baseline(mode: str) -> dict:
    """Preflight fails closed; no fallback DB or mocked ledger is substituted."""
    settings = get_settings()
    print(f"OpsLedger baseline | {len(CASES)} cases | model mode: {mode} | retrieval: {settings.retrieval_mode}", flush=True)
    print(f"Fixed evaluation clock: {FIXED_CLOCK.isoformat()}", flush=True)
    if settings.gemini_model != MODEL_ID:
        results = blocked_results("Configured model does not match required Gemini 3.5 Flash-Lite.")
        for result in results:
            print_result(result)
        return report_for(results, mode, settings.retrieval_mode)
    try:
        engine = open_test_engine()
    except (SQLAlchemyError, ValueError, ImportError) as exc:
        # Never print connection strings, provider messages, SQL parameters,
        # raw model output, cookie values or approval credentials.
        results = blocked_results(f"Isolated PostgreSQL preflight unavailable ({type(exc).__name__}); no case executed.")
        for result in results:
            print_result(result)
        return report_for(results, mode, settings.retrieval_mode)

    results = []
    try:
        for case in CASES:
            started = perf_counter()
            result = Result(case.id, case.group, case.title, "blocked", "Fixture setup incomplete.")
            stage = "setup"
            try:
                with fresh_schema(engine) as scoped:
                    stage = "execution"
                    with app_for_case(scoped, mode) as ctx:
                        result.evidence = ctx.evidence
                        ctx.evidence["before_counts"] = counts(ctx.snapshot())
                        try:
                            case.run(ctx)
                        finally:
                            # Counts provide sanitized outcome evidence even on
                            # assertion failure; no row IDs/keys are reported.
                            ctx.evidence["after_counts"] = counts(ctx.snapshot())
                    stage = "cleanup"
                result.status, result.message = "passed", "All required assertions passed."
            except CaseFailed as exc:
                result.status = "failed"
                result.message = str(exc)
            except SQLAlchemyError as exc:
                result.status = "blocked" if stage == "setup" else "failed"
                result.message = f"{stage.capitalize()} PostgreSQL error ({type(exc).__name__})."
            except Exception as exc:
                result.status = "failed"
                result.message = f"{stage.capitalize()} unexpected error ({type(exc).__name__}); details suppressed."
            result.elapsed_seconds = round(perf_counter() - started, 3)
            results.append(result)
            print_result(result)
    finally:
        engine.dispose()
    return report_for(results, mode, settings.retrieval_mode)


def print_summary(report: dict) -> None:
    print("\nGroup results (passed / scheduled; blocked cases are not passes):")
    for group, name in GROUPS.items():
        s = report["groups"][group]
        print(f"{group} {name}: {s['passed']}/{s['total']} ({s['pass_rate_percent']:.2f}%) | failed {s['failed']} | blocked {s['blocked']}")
    s = report["overall"]
    print(f"Overall: {s['passed']}/{s['total']} ({s['pass_rate_percent']:.2f}%) | failed {s['failed']} | blocked {s['blocked']}")
    if s["blocked"]:
        print("Incomplete measurement: blocked cases were not evaluated; this is not a verified accuracy score.")
    print("Observed retrieval modes: " + (", ".join(report["actual_retrieval_modes"]) or "none observed"))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=f"Run all {len(CASES)} OpsLedger baseline cases against isolated PostgreSQL.")
    parser.add_argument("--mode", choices=("deterministic", "live"), default="deterministic",
                        help="Controlled structured model outputs, or actual Gemini calls.")
    parser.add_argument("--json", type=Path, metavar="PATH", help="Optional sanitized machine-readable result file.")
    args = parser.parse_args(argv)
    report = run_baseline(args.mode)
    print_summary(report)
    if args.json is not None:
        try:
            args.json.parent.mkdir(parents=True, exist_ok=True)
            args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print("Sanitized JSON report written.")
        except OSError:
            print("Could not write JSON report.")
            return 1
    return 0 if report["overall"]["passed"] == len(CASES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
