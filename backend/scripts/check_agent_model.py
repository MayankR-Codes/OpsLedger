"""Check the actual configured Gemini classifier without exposing key or response text."""

from app.agent.contracts import ConversationState
from app.agent.model import extract_intent
from app.model_runtime import metrics


def main() -> int:
    try:
        proposal = extract_intent("I want to return ORD-1001", ConversationState(), use_cache=False)
    except Exception as exc:
        print(f"Gemini intent smoke unavailable ({type(exc).__name__}); no credentials or raw error printed.")
        print("Sanitized runtime outcomes:", metrics.snapshot()["intent"]["outcomes"])
        return 1
    if (proposal.intent, proposal.order_id, proposal.reason) != ("refund", "ORD-1001", "return"):
        print("Gemini responded but returned an unexpected intent classification.")
        return 1
    print("Gemini intent smoke passed: refund / ORD-1001 / return.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
