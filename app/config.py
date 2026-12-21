import os

from dotenv import load_dotenv

load_dotenv()


class Settings:
    base_url: str = os.getenv("BASE_URL", "http://localhost:8000").rstrip("/")
    
    ollama_url: str = os.getenv("OLLAMA_URL", "http://localhost:11434")
    # запасной список, если Ollama не запущена и скачанные модели узнать нельзя
    ollama_fallback_models: list = [
        m.strip()
        for m in os.getenv("OLLAMA_MODELS", "qwen2.5-coder:7b,llama3.2:3b").split(",")
        if m.strip()
    ]
    
    secret_key: str = os.getenv("SECRET_KEY", "dev-secret-change-me")

    mongodb_uri: str = os.getenv("MONGODB_URI", "mongodb://localhost:27017")
    mongodb_db: str = os.getenv("MONGODB_DB", "codereview")

    github_client_id: str = os.getenv("GITHUB_CLIENT_ID", "")
    github_client_secret: str = os.getenv("GITHUB_CLIENT_SECRET", "")

    # Ограничения на анализируемый репозиторий
    max_zip_bytes: int = 30 * 1024 * 1024
    max_files: int = 300
    max_source_bytes: int = 5 * 1024 * 1024

    # Провайдеры LLM: name -> параметры
    llm_providers: dict = {
        "gemini": {
            "label": "Google Gemini",
            "kind": "gemini",
            "key": os.getenv("GEMINI_API_KEY", ""),
            "model": os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
        },
        "groq": {
            "label": "Groq",
            "kind": "openai",
            "base_url": "https://api.groq.com/openai/v1",
            "key": os.getenv("GROQ_API_KEY", ""),
            "model": os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
        },
        "openrouter": {
            "label": "OpenRouter",
            "kind": "openai",
            "base_url": "https://openrouter.ai/api/v1",
            "key": os.getenv("OPENROUTER_API_KEY", ""),
            "model": os.getenv("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free"),
        },
        "github": {
            "label": "GitHub Models",
            "kind": "openai",
            "base_url": "https://models.github.ai/inference",
            "key": os.getenv("GITHUB_MODELS_TOKEN", ""),
            "model": os.getenv("GITHUB_MODELS_MODEL", "openai/gpt-4o-mini"),
        },
                "ollama": {
            "label": "Ollama (локально)",
            "kind": "openai",
            "base_url": "http://localhost:11434/v1",
            "key": "ollama",  # ключ не нужен, значение-заглушка
            "model": os.getenv("OLLAMA_MODEL", "qwen2.5-coder:7b"),
        },
        "mistral": {
            "label": "Mistral",
            "kind": "openai",
            "base_url": "https://api.mistral.ai/v1",
            "key": os.getenv("MISTRAL_API_KEY", ""),
            "model": os.getenv("MISTRAL_MODEL", "mistral-small-latest"),
        },
        "deepseek": {
            "label": "DeepSeek",
            "kind": "openai",
            "base_url": "https://api.deepseek.com",
            "key": os.getenv("DEEPSEEK_API_KEY", ""),
            "model": os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
        },
    }


settings = Settings()
