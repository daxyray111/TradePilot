import sys
from sqlalchemy import select
from .db import SessionLocal
from .models import Role, User

with SessionLocal() as db:
    user = db.scalar(select(User).where(User.email == sys.argv[1].lower()))
    if not user:
        sys.exit("Register this email first")
    role = db.scalar(select(Role).where(Role.name == "super_admin")) or Role(name="super_admin")
    if role not in user.roles:
        user.roles.append(role)
    db.commit()
    print("Done")
