"""Зависимости FastAPI: текущий пользователь."""
from fastapi import HTTPException, Request

from .db import users


async def current_user(request: Request) -> dict | None:
    user_id = request.session.get("user_id")
    if user_id is None:
        return None
    return await users.find_one({"_id": user_id})


async def require_user(request: Request) -> dict:
    user = await current_user(request)
    if user is None:
        # 307 + Location: браузер перенаправит на главную страницу
        raise HTTPException(status_code=307, headers={"Location": "/"})
    return user
