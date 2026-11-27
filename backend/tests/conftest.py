from __future__ import annotations
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.models import User
from app.security import hash_password

TEST_DB_URL = "sqlite+aiosqlite:///:memory:"


@pytest_asyncio.fixture
async def db_session():
    engine = create_async_engine(TEST_DB_URL, connect_args={"check_same_thread": False})
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as session:
        users = [
            User(username="creator1", password_hash=hash_password("Password@123"), is_creator=True, is_approver=False),
            User(username="creator2", password_hash=hash_password("Password@123"), is_creator=True, is_approver=False),
            User(username="approver1", password_hash=hash_password("Password@123"), is_creator=False, is_approver=True),
            User(username="lead1", password_hash=hash_password("Password@123"), is_creator=True, is_approver=True),
        ]
        session.add_all(users)
        await session.commit()
        yield session

    await engine.dispose()


@pytest_asyncio.fixture
async def client(db_session: AsyncSession):
    settings.COOKIE_SECURE = False
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac
    app.dependency_overrides.clear()
