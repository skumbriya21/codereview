"""Авторизация через GitHub (OAuth 2.0, Authorization Code Flow)."""
import secrets
from datetime import datetime, timezone
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

from ..config import settings
from ..db import users

router = APIRouter(prefix="/auth", tags=["auth"])

AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
TOKEN_URL = "https://github.com/login/oauth/access_token"
USER_URL = "https://api.github.com/user"


@router.get("/login")
async def login(request: Request):
    state = secrets.token_urlsafe(24)
    request.session["oauth_state"] = state
    params = {
        "client_id": settings.github_client_id,
        "redirect_uri": f"{settings.base_url}/auth/callback",
        # repo нужен для чтения приватных репозиториев; для публичных хватит public_repo
        "scope": "read:user repo",
        "state": state,
    }
    return RedirectResponse(f"{AUTHORIZE_URL}?{urlencode(params)}")


@router.get("/callback")
async def callback(request: Request, code: str = "", state: str = ""):
    expected = request.session.pop("oauth_state", None)
    if not code or not expected or not secrets.compare_digest(state, expected):
        raise HTTPException(status_code=400, detail="Некорректный параметр state")

    async with httpx.AsyncClient(timeout=20) as client:
        token_resp = await client.post(
            TOKEN_URL,
            headers={"Accept": "application/json"},
            data={
                "client_id": settings.github_client_id,
                "client_secret": settings.github_client_secret,
                "code": code,
                "redirect_uri": f"{settings.base_url}/auth/callback",
            },
        )
        token = token_resp.json().get("access_token")
        if not token:
            raise HTTPException(status_code=400, detail="GitHub не выдал токен доступа")

        user_resp = await client.get(
            USER_URL,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        )
        user_resp.raise_for_status()
        gh = user_resp.json()

    now = datetime.now(timezone.utc)
    await users.update_one(
        {"_id": gh["id"]},
        {
            "$set": {
                "login": gh["login"],
                "name": gh.get("name") or gh["login"],
                "avatar_url": gh.get("avatar_url"),
                # В production токен нужно шифровать (например, Fernet) перед записью в БД
                "access_token": token,
                "last_login": now,
            },
            "$setOnInsert": {"created_at": now, "role": "student"},
        },
        upsert=True,
    )
    request.session["user_id"] = gh["id"]
    return RedirectResponse("/repos", status_code=303)


@router.get("/logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/", status_code=303)
