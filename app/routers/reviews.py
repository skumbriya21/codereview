"""Страницы: главная, список репозиториев, создание/просмотр отчётов, история."""
from datetime import datetime, timezone

import httpx
from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from ..db import reviews
from ..deps import current_user, require_user
from ..services.github import list_repos, parse_repo_ref
from ..services.review import run_review
from ..templating import templates
from ..config import settings
from ..services.llm import available_providers, list_ollama_models

router = APIRouter()

STATUS_LABELS = {
    "queued": "В очереди",
    "downloading": "Загрузка репозитория",
    "analyzing": "Статический анализ",
    "ai": "AI-ревью",
    "done": "Готово",
    "failed": "Ошибка",
}


@router.get("/")
async def index(request: Request):
    user = await current_user(request)
    if user:
        return RedirectResponse("/repos", status_code=303)
    return templates.TemplateResponse(request, "index.html", {"user": None})


@router.get("/repos")
async def repos_page(request: Request, user: dict = Depends(require_user)):
    repos, error = [], None
    try:
        repos = await list_repos(user["access_token"])
    except httpx.HTTPError as e:
        error = f"Не удалось получить список репозиториев: {e}"
    return templates.TemplateResponse(request, "repos.html", {
        "user": user, "repos": repos, "error": error, "providers": available_providers(),
        "ollama_models": await list_ollama_models(),
    })


@router.post("/reviews")
async def create_review(
    background: BackgroundTasks,
    repo: str = Form(...),
    provider: str = Form(...),
    model: str = Form(""),
    user: dict = Depends(require_user),
):
    full_name = parse_repo_ref(repo)
    if not full_name:
        raise HTTPException(400, "Укажите репозиторий в формате owner/repo или ссылкой GitHub")
    if provider not in available_providers():
        raise HTTPException(400, "Выбранный LLM-провайдер не настроен")

    used_model = settings.llm_providers[provider]["model"]
    if provider == "ollama" and model:
        if model not in await list_ollama_models():
            raise HTTPException(400, "Выбранная модель Ollama недоступна")
        used_model = model

    now = datetime.now(timezone.utc)
    result = await reviews.insert_one({
        "user_id": user["_id"], "repo": full_name, "provider": provider, "model": used_model,
        "status": "queued", "created_at": now, "updated_at": now,
    })
    background.add_task(run_review, str(result.inserted_id), full_name,
                        user["access_token"], provider, used_model)
    return RedirectResponse(f"/reviews/{result.inserted_id}", status_code=303)


@router.get("/reviews/{review_id}")
async def review_page(request: Request, review_id: str, user: dict = Depends(require_user)):
    try:
        oid = ObjectId(review_id)
    except InvalidId:
        raise HTTPException(404, "Отчёт не найден")
    review = await reviews.find_one({"_id": oid, "user_id": user["_id"]})
    if not review:
        raise HTTPException(404, "Отчёт не найден")
    return templates.TemplateResponse(request, "review.html", {
        "user": user, "review": review, "status_labels": STATUS_LABELS,
        "in_progress": review["status"] not in ("done", "failed"),
    })


@router.get("/history")
async def history_page(request: Request, user: dict = Depends(require_user)):
    cursor = reviews.find(
        {"user_id": user["_id"]},
        {"repo": 1, "provider": 1, "status": 1, "created_at": 1, "analysis.metrics": 1},
    ).sort("created_at", -1).limit(50)
    return templates.TemplateResponse(request, "history.html", {
        "user": user, "items": await cursor.to_list(50), "status_labels": STATUS_LABELS,
    })
