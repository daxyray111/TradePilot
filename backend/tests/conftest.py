import os
from cryptography.fernet import Fernet
# Tests run on SQLite by default. Set TEST_DATABASE_URL to a *scratch* PostgreSQL database to run them there
# (the tests drop and recreate every table).
os.environ.update(DATABASE_URL=os.environ.get("TEST_DATABASE_URL", "sqlite:///./test.db"), SECRET_KEY="t" * 48,
                  ENCRYPTION_KEY=Fernet.generate_key().decode(), COOKIE_SECURE="false")


def make_user(db, id=1):
    """PostgreSQL enforces foreign keys (SQLite does not), so tests that use user 1 must create it."""
    from app.models import User
    db.add(User(id=id, email=f"u{id}@example.com", password_hash="x", full_name="U"))
    db.commit()
