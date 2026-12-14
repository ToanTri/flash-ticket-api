from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "Flash-Ticket High-Concurrency Booking API"
    DATABASE_URL: str = "sqlite+aiosqlite:///./flash_ticket.db"
    REDIS_URL: str = "redis://localhost:6379/0"
    SECRET_KEY: str = "flash-ticket-super-secret-jwt-key-change-in-prod-2026"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
