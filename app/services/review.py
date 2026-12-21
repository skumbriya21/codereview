"""Оркестрация проверки: скачивание -> статический анализ -> LLM -> сохранение в MongoDB."""
import asyncio
import shutil
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from bson import ObjectId

from ..db import reviews
from .github import download_repo
from .llm import LLMError, generate
from .static_analysis import analyze

PROMPT_CODE_BUDGET = 18000   # символов исходного кода в промпте
PROMPT_MAX_ISSUES = 40
FILE_MAX_CHARS = 5000


def build_prompt(workdir: Path, analysis: dict, repo: str) -> str:
    issues = analysis["issues"]
    per_file = Counter(i["file"] for i in issues)
    # Берём файлы с наибольшим числом замечаний; если замечаний нет — первые по алфавиту
    files = [f for f, _ in per_file.most_common(6)]
    if not files:
        files = sorted(str(p.relative_to(workdir)).replace("\\", "/") for p in workdir.rglob("*.py"))[:4]

    code_blocks, budget = [], PROMPT_CODE_BUDGET
    for name in files:
        path = workdir / name
        if not path.is_file() or budget <= 0:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")[: min(FILE_MAX_CHARS, budget)]
        budget -= len(text)
        numbered = "\n".join(f"{n:4d}| {line}" for n, line in enumerate(text.splitlines(), 1))
        code_blocks.append(f'<code_file path="{name}">\n{numbered}\n</code_file>')

    issue_lines = [
        f'{i["file"]}:{i["line"]} [{i["tool"]} {i["code"]}] {i["message"]}'
        for i in issues[:PROMPT_MAX_ISSUES]
    ]
    m = analysis["metrics"]
    return (
        f"Проведи ревью учебного Python-проекта «{repo}».\n"
        f"Метрики: файлов {m['files']}, строк {m['lines']}, ошибок {m['errors']}, "
        f"предупреждений {m['warnings']}, эвристическая оценка {m['score']}/100.\n\n"
        f"<static_analysis>\n" + "\n".join(issue_lines) + "\n</static_analysis>\n\n"
        + "\n\n".join(code_blocks) + "\n\n"
        "Ответ оформи в Markdown со следующими разделами:\n"
        "## Общая оценка\n"
        "## Сильные стороны\n"
        "## Критические проблемы\n"
        "## Качество кода и стиль\n"
        "## Архитектура и читаемость\n"
        "## Что улучшить в первую очередь\n\n"
        "Правила оформления:\n"
        "1. Для каждой проблемы в разделах «Критические проблемы» и «Качество кода и стиль» "
        "используй формат: **`файл:строка`** — суть проблемы и почему это плохо (1–2 предложения); "
        "затем блок «Было» и блок «Стало» с исправленным фрагментом кода в ```python.\n"
        "2. Номера строк слева (например, «  12| ») — это нумерация для ссылок, "
        "а не часть кода: в блоках «Было» и «Стало» их не пиши.\n"
        "3. Исправляй только то, что видно в переданных файлах; не придумывай код, "
        "которого нет, и не ссылайся на файлы, которых нет в списке.\n"
        "4. Не повторяй дословно список замечаний статического анализа — объясни главное "
        "и сгруппируй однотипные проблемы (например, «во многих местах нет докстрингов»).\n"
        "5. В конце раздела «Что улучшить в первую очередь» дай 3–5 приоритетных шагов "
        "для студента в виде нумерованного списка.\n"
        "6. Пиши по-русски, доброжелательно, как преподаватель; не более 900 слов."
    )


async def _update(oid: ObjectId, **fields) -> None:
    fields["updated_at"] = datetime.now(timezone.utc)
    await reviews.update_one({"_id": oid}, {"$set": fields})


async def run_review(review_id: str, full_name: str, token: str | None, provider: str, model: str | None = None) -> None:
    """Фоновая задача: обновляет документ отчёта по мере выполнения этапов."""
    oid = ObjectId(review_id)
    workdir = Path(tempfile.mkdtemp(prefix="review_"))
    try:
        await _update(oid, status="downloading")
        count = await download_repo(full_name, token, workdir)
        if count == 0:
            raise ValueError("В репозитории не найдено Python-файлов")

        await _update(oid, status="analyzing")
        analysis = await asyncio.to_thread(analyze, workdir)
        await _update(oid, analysis=analysis, status="ai")

        ai_review, ai_error = None, None
        try:
            ai_review = await generate(provider, build_prompt(workdir, analysis, full_name), model)
        except LLMError as e:
            ai_error = str(e)

        await _update(oid, ai_review=ai_review, ai_error=ai_error, status="done")
    except Exception as e:  # noqa: BLE001 — любая ошибка должна попасть в отчёт
        await _update(oid, status="failed", error=f"{type(e).__name__}: {e}")
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
