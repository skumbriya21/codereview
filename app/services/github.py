"""Работа с GitHub API: список репозиториев и загрузка исходников."""
import asyncio
import io
import re
import zipfile
from pathlib import Path

import httpx

from ..config import settings

API = "https://api.github.com"
IGNORED_DIRS = {"venv", ".venv", "env", "node_modules", "__pycache__", "site-packages", "build", "dist"}

_REPO_RE = re.compile(
    r"^(?:https?://github\.com/)?(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+?)(?:\.git)?/?$"
)


def parse_repo_ref(value: str) -> str | None:
    """'owner/repo' или URL репозитория -> 'owner/repo'."""
    m = _REPO_RE.match(value.strip())
    return f"{m['owner']}/{m['repo']}" if m else None


def _headers(token: str | None) -> dict:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


async def list_repos(token: str) -> list[dict]:
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(
            f"{API}/user/repos",
            headers=_headers(token),
            params={"per_page": 100, "sort": "updated", "affiliation": "owner,collaborator"},
        )
        resp.raise_for_status()
    return [
        {
            "full_name": r["full_name"],
            "description": r.get("description") or "",
            "language": r.get("language") or "—",
            "private": r["private"],
            "updated_at": r["updated_at"][:10],
        }
        for r in resp.json()
    ]


def extract_python_files(data: bytes, dest: Path) -> int:
    """Распаковывает только .py-файлы (с защитой от zip-slip и лимитами)."""
    dest = dest.resolve()
    count = total = 0
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            parts = Path(info.filename).parts[1:]  # отбрасываем корневую папку архива
            if not parts or not parts[-1].endswith(".py"):
                continue
            if any(p in IGNORED_DIRS or p.startswith(".") for p in parts[:-1]):
                continue
            total += info.file_size
            if count >= settings.max_files or total > settings.max_source_bytes:
                break
            target = dest.joinpath(*parts).resolve()
            if dest not in target.parents:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(info))
            count += 1
    return count


async def download_repo(full_name: str, token: str | None, dest: Path) -> int:
    """Скачивает репозиторий (ветка по умолчанию) и возвращает число .py-файлов."""
    async with httpx.AsyncClient(timeout=90, follow_redirects=True) as client:
        resp = await client.get(f"{API}/repos/{full_name}/zipball", headers=_headers(token))
        if resp.status_code == 404:
            raise ValueError("Репозиторий не найден или нет доступа")
        resp.raise_for_status()
        if len(resp.content) > settings.max_zip_bytes:
            raise ValueError("Репозиторий слишком большой для анализа")
        content = resp.content
    return await asyncio.to_thread(extract_python_files, content, dest)
