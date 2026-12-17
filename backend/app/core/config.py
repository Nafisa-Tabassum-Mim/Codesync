from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str
    SECRET_KEY: str
    COOKIE_SECURE: bool = False
    CORS_ORIGINS: list[str] = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]

    # ---- code execution queue (Feature 12) ----
    REDIS_URL: str = "redis://localhost:6379/0"
    EXECUTION_QUEUE: str = "code-execution"  # BullMQ queue name
    WORKER_CONCURRENCY: int = 2  # programs one worker runs at the same time
    MAX_ACTIVE_JOBS_PER_USER: int = 2  # queued + running jobs one user may have

    # ---- Explain this error (Feature 26) ----
    GROQ_API_KEY: str = ""  # free key from console.groq.com; empty = AI help switched off
    GROQ_MODEL: str = "llama-3.3-70b-versatile"
    AI_EXPLAIN_PER_USER: int = 5  # requests per user...
    AI_EXPLAIN_WINDOW_MIN: int = 10  # ...in this many minutes
    AI_EXPLAIN_DAILY_LIMIT: int = 200  # requests for the whole server in 24 hours

    model_config = SettingsConfigDict(env_file=".env")


settings = Settings()
