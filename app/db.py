"""Подключение к MongoDB (Atlas) через асинхронный драйвер Motor."""
from motor.motor_asyncio import AsyncIOMotorClient

from .config import settings

client = AsyncIOMotorClient(settings.mongodb_uri)
db = client[settings.mongodb_db]

users = db["users"]      # _id = GitHub user id
reviews = db["reviews"]  # отчёты о проверке


async def init_indexes() -> None:
    await reviews.create_index([("user_id", 1), ("created_at", -1)])
