from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect

from app.api.routes import auth, searches, analyses, users, subscriptions, webhooks
from app.core.config import settings
from app.db.database import engine


def gemini_search_enabled() -> bool:
    """Alguma análise vai usar a busca do Google pelo Gemini?"""
    return settings.AI_PROVIDER_DEEP == "gemini" or (
        settings.AI_PROVIDER_QUICK == "gemini" and settings.quick_uses_web_search
    )


def check_search_suggestions_table() -> None:
    """Com a busca do Google ligada, os termos da Gemini API exigem guardar e
    mostrar as sugestões de busca. Sem a tabela, cada análise seria paga e
    depois falharia ao gravar: melhor não subir e dizer o que falta."""
    if gemini_search_enabled() and not inspect(engine).has_table("analysis_search_suggestions"):
        raise RuntimeError(
            "A busca do Google (Gemini) está ligada, mas a tabela analysis_search_suggestions "
            "não existe. Rode migrations/2026-12-29_analysis_search_suggestions.sql antes."
        )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    check_search_suggestions_table()
    yield


app = FastAPI(title="Prospect IA", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "https://prospect-frontend-seven.vercel.app",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Error-Code"],
)

app.include_router(auth.router, prefix="/auth", tags=["auth"])
app.include_router(searches.router, prefix="/searches", tags=["searches"])
app.include_router(analyses.router, prefix="/analyses", tags=["analyses"])
app.include_router(users.router, prefix="/users", tags=["users"])
app.include_router(subscriptions.router, prefix="/subscriptions", tags=["subscriptions"])
app.include_router(webhooks.router, prefix="/webhooks", tags=["webhooks"])


@app.get("/")
def root():
    return {"message": "Prospect IA API"}