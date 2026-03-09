# config.py
import os
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    app_name: str = "SwissLingua Leads"
    secret_key: str = os.getenv("SECRET_KEY", "swisslingua-secret-2025")
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./swisslingua.db")
    debug: bool = os.getenv("DEBUG", "false").lower() == "true"

settings = Settings()
