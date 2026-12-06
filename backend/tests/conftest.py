import io
import itertools
import os
import pytest
from PIL import Image, ImageDraw
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

os.environ["DATABASE_URL"] = "sqlite:///./test_expense.db"
os.environ["GEMINI_API_KEY"] = ""
os.environ["OPENAI_API_KEY"] = ""

from app.database import Base, get_db
from app.main import app
from app.seed import seed_database

SQLALCHEMY_DATABASE_URL = "sqlite:///./test_expense.db"
engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False, "timeout": 30},
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
_IMG_COUNTER = itertools.count(1)


@pytest.fixture(autouse=True)
def setup_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    seed_database(db)
    db.close()
    yield
    Base.metadata.drop_all(bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db


@pytest.fixture
def client():
    return TestClient(app)


def make_test_image_bytes(tag: int | None = None) -> bytes:
    """Generates a visually distinct 120x120 JPEG so duplicate-aHash guard does not collide across test uploads."""
    idx = tag if tag is not None else next(_IMG_COUNTER)
    img = Image.new("RGB", (120, 120), color="white")
    draw = ImageDraw.Draw(img)
    # Draw distinct black blocks in a 4x4 grid based on idx bits so perceptual aHash differs per image
    for bit in range(16):
        if (idx >> bit) & 1:
            r, c = divmod(bit, 4)
            draw.rectangle([c * 30, r * 30, c * 30 + 26, r * 30 + 26], fill="black")
    draw.rectangle([(idx * 17) % 80, (idx * 29) % 80, 115, 115], outline="black", width=2)
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def auth_header(client: TestClient, email: str) -> dict:
    res = client.post("/api/auth/login", json={"email": email, "password": "password123"})
    assert res.status_code == 200
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
