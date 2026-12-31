"""Add history tables only; existing records and refund constraints stay intact."""
from app.db import get_engine
from app.models import ActivityLog, ChatMessage

if __name__ == "__main__":
    with get_engine().begin() as connection:
        ChatMessage.__table__.create(connection, checkfirst=True)
        ActivityLog.__table__.create(connection, checkfirst=True)
    print("History tables ready.")
