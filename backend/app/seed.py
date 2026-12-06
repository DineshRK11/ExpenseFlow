from sqlalchemy.orm import Session
from app.models import Company, User, RoleEnum
from app.auth import hash_password

SEED_DATA = [
    {
        "company": "Acme Corp",
        "users": [
            {"email": "emp@acme.com", "name": "Aarav Sharma (Employee)", "role": RoleEnum.EMPLOYEE},
            {"email": "mgr@acme.com", "name": "Priya Nair (Manager)", "role": RoleEnum.MANAGER},
            {"email": "smgr@acme.com", "name": "Karan Mehta (Senior Manager)", "role": RoleEnum.SENIOR_MANAGER},
            {"email": "fin@acme.com", "name": "Rohan Verma (Finance)", "role": RoleEnum.FINANCE},
        ],
    },
    {
        "company": "Globex Ltd",
        "users": [
            {"email": "emp@globex.com", "name": "Ananya Iyer (Employee)", "role": RoleEnum.EMPLOYEE},
            {"email": "mgr@globex.com", "name": "Vikram Rao (Manager)", "role": RoleEnum.MANAGER},
            {"email": "smgr@globex.com", "name": "Neha Kulkarni (Senior Manager)", "role": RoleEnum.SENIOR_MANAGER},
            {"email": "fin@globex.com", "name": "Meera Kapoor (Finance)", "role": RoleEnum.FINANCE},
        ],
    },
]

DEFAULT_PASSWORD = "password123"

def seed_database(db: Session) -> None:
    hashed = hash_password(DEFAULT_PASSWORD)
    for entry in SEED_DATA:
        company = db.query(Company).filter(Company.name == entry["company"]).first()
        if not company:
            company = Company(name=entry["company"])
            db.add(company)
            db.flush()

        for u in entry["users"]:
            existing = db.query(User).filter(User.email == u["email"]).first()
            if not existing:
                user = User(
                    company_id=company.id,
                    email=u["email"],
                    full_name=u["name"],
                    password_hash=hashed,
                    role=u["role"],
                )
                db.add(user)
    db.commit()
