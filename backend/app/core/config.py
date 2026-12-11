from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "Flash-Ticket High-Concurrency Booking API"
    DATABASE_URL: str = "sqlite+aiosqlite:///./flash_ticket.db"

    model_config = SettingsConfigDict(env_file=".env")


settings = Settings()
