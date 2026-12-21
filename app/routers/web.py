"""Веб-страницы и JSON API платформы."""
import re
from datetime import datetime, timezone
from pathlib import Path

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, BackgroundTasks, Form, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from ..db import get_db
from ..services import github, llm
from ..services.review import run_review

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / "templates"))
REPO_RE = re.compile(r"^[\w.-]+/[\w.-]+$")
REF_RE = re.compile(r"^[\w./-]{0,100}$")


async def get_user(request: Request) -> dict | None:
    uid = request.session.get("user_id")
    if uid is None:
        return None
    return await get_db().users.find_one({"_id": uid})


def _oid(value: str) -> ObjectId:
    try:
        return ObjectId(value)
    except (InvalidId, TypeError):
        raise HTTPException(404, "Отчёт не найден")


@router.get("/", response_class=HTMLResponse)
async def index(request: Request):
    if await get_user(request):
        return RedirectResponse("/dashboard")
    return templates.TemplateResponse(request, "index.html", {"user": None})


@router.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request):
    user = await get_user(request)
    if not user:
        return RedirectResponse("/")
    error = ""
    repos: list[dict] = []
    try:
        repos = await github.list_repos(user["token"])
    except github.GitHubError as exc:
        error = str(exc)
    reviews = await (
        get_db().reviews.find({"user_id": user["_id"]}, {"issues": 0, "llm_review": 0})
        .sort("created_at", -1).limit(10).to_list(length=10)
    )
    return templates.TemplateResponse(request, "dashboard.html", {
        "user": user, "repos": repos, "reviews": reviews, "error": error,
        "providers": llm.available_providers(),
    })


@router.post("/reviews")
async def create_review(request: Request, background: BackgroundTasks,
                        repo: str = Form(...), provider: str = Form(...), ref: str = Form("")):
    user = await get_user(request)
    if not user:
        raise HTTPException(401, "Требуется вход")
    if not REPO_RE.match(repo) or not REF_RE.match(ref):
        raise HTTPException(422, "Некорректное имя репозитория или ветки")
    if provider not in {p["name"] for p in llm.available_providers()}:
        raise HTTPException(422, "Провайдер языковой модели не настроен")

    doc = {
        "user_id": user["_id"], "repo": repo, "ref": ref, "provider": provider,
        "status": "queued", "created_at": datetime.now(timezone.utc),
        "issues": [], "llm_review": "",
    }
    result = await get_db().reviews.insert_one(doc)
    background.add_task(run_review, result.inserted_id, user["token"], repo, ref, provider)
    return RedirectResponse(f"/reviews/{result.inserted_id}", status_code=303)


async def _load_review(request: Request, review_id: str) -> tuple[dict, dict]:
    user = await get_user(request)
    if not user:
        raise HTTPException(401, "Требуется вход")
    review = await get_db().reviews.find_one({"_id": _oid(review_id), "user_id": user["_id"]})
    if not review:
        raise HTTPException(404, "Отчёт не найден")
    return user, review


@router.get("/reviews/{review_id}", response_class=HTMLResponse)
async def review_page(request: Request, review_id: str):
    try:
        user, review = await _load_review(request, review_id)
    except HTTPException as exc:
        if exc.status_code == 401:
            return RedirectResponse("/")
        raise
    return templates.TemplateResponse(request, "review.html", {
        "user": user, "review": review, "issues": review.get("issues", [])[:300],
    })


@router.get("/api/reviews/{review_id}")
async def review_json(request: Request, review_id: str):
    _, review = await _load_review(request, review_id)
    return JSONResponse(jsonable_encoder(review, custom_encoder={ObjectId: str}))
