from pydantic_settings import BaseSettings
from dotenv import load_dotenv

load_dotenv()


class Settings(BaseSettings):
    DATABASE_URL: str
    SECRET_KEY: str
    FOURSQUARE_API_KEY: str
    ANTHROPIC_API_KEY: str
    MERCADOPAGO_ACCESS_TOKEN: str
    MERCADOPAGO_WEBHOOK_SECRET: str
    FRONTEND_URL: str = "http://localhost:5173"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()