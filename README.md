# AI Code Review — веб-платформа ревью учебных проектов

FastAPI + MongoDB Atlas + GitHub OAuth 2.0 + ruff/pylint/flake8 + LLM (Gemini, Groq, OpenRouter, GitHub Models).

## Запуск на Windows (PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env      # затем заполните .env
uvicorn app.main:app --reload
```
Откройте http://localhost:8000

## Что нужно настроить в .env

1. **MongoDB Atlas**: создайте бесплатный кластер M0, пользователя БД, добавьте свой IP
   в Network Access, скопируйте строку подключения в `MONGODB_URI`.
2. **GitHub OAuth App** (GitHub → Settings → Developer settings → OAuth Apps → New):
   Homepage URL `http://localhost:8000`, Callback URL `http://localhost:8000/auth/callback`.
   Client ID и Client Secret — в `GITHUB_CLIENT_ID` / `GITHUB_CLIENT_SECRET`.
3. **Ключ хотя бы одного LLM-провайдера** (Gemini и Groq имеют бесплатные тарифы).
   Названия моделей в `.env` при необходимости обновите по документации провайдера.

## Тесты

```powershell
pytest -q
```

## Docker (опционально)

```powershell
docker build -t codereview .
docker run --env-file .env -p 8000:8000 codereview
```

## Структура

```
app/
  main.py            приложение, сессии, подключение роутеров
  config.py, db.py   настройки, MongoDB (users, reviews)
  routers/           auth (OAuth), reviews (страницы и API)
  services/          github, static_analysis, llm, review (оркестрация)
  templates/, static/
tests/
```

## Как это работает

1. Вход через GitHub → пользователь сохраняется в `users`.
2. `POST /reviews` создаёт документ в `reviews` (status=queued) и запускает фоновую задачу.
3. Задача скачивает zip репозитория, извлекает `.py`, запускает три анализатора, объединяет
   замечания, формирует промпт и вызывает выбранную LLM; статус обновляется на каждом этапе.
4. Страница отчёта сама обновляется, пока проверка не завершится.
