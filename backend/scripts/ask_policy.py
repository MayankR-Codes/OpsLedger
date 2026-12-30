"""CLI smoke test: python -m scripts.ask_policy "What is the Remote shipping SLA?"""

import argparse

from app.policies.answers import answer_policy


def main() -> int:
    parser = argparse.ArgumentParser(description="Ask a read-only policy question.")
    parser.add_argument("question")
    args = parser.parse_args()
    result = answer_policy(args.question)
    print(result.answer)
    print(f"\nMode: {result.mode}")
    print(f"Retrieval: {result.retrieval_mode}")
    if result.escalation_reason:
        print(f"Escalation: {result.escalation_reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
