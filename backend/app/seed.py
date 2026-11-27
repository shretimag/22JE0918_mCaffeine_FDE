from __future__ import annotations
import asyncio
import logging
from sqlalchemy import select
from app.database import AsyncSessionLocal
from app.models import User
from app.security import hash_password

logger = logging.getLogger("mcaffeine_po.seed")

SEED_USERS = [
    {"username": "creator1", "password": "Password@123", "is_creator": True, "is_approver": False},
    {"username": "creator2", "password": "Password@123", "is_creator": True, "is_approver": False},
    {"username": "approver1", "password": "Password@123", "is_creator": False, "is_approver": True},
    {"username": "lead1", "password": "Password@123", "is_creator": True, "is_approver": True},
]


async def seed_users() -> None:
    async with AsyncSessionLocal() as session:
        for spec in SEED_USERS:
            result = await session.execute(select(User).where(User.username == spec["username"]))
            existing = result.scalar_one_or_none()
            if existing:
                existing.is_creator = spec["is_creator"]
                existing.is_approver = spec["is_approver"]
                continue

            user = User(
                username=spec["username"],
                password_hash=hash_password(spec["password"]),
                is_creator=spec["is_creator"],
                is_approver=spec["is_approver"],
            )
            session.add(user)
        await session.commit()
    logger.info("Seeded %d test users idempotently.", len(SEED_USERS))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(seed_users())
