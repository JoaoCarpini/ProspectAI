"""Testes sem rede: SDKs de IA e Mercado Pago são simulados, e o banco é um
SQLite temporário (nunca o banco real). Rode com: pytest -q"""
import os
import tempfile

_db = os.path.join(tempfile.mkdtemp(), "test.db")
# Valores falsos só pra configuração carregar. Nenhuma chamada sai pra fora.
os.environ.update({
    "DATABASE_URL": f"sqlite:///{_db}",
    "SECRET_KEY": "test-secret",
    "FOURSQUARE_API_KEY": "test",
    "MERCADOPAGO_ACCESS_TOKEN": "test",
    "MERCADOPAGO_WEBHOOK_SECRET": "test",
    "ANTHROPIC_API_KEY": "test-anthropic-key",
    "GEMINI_API_KEY": "test-gemini-key",
})

import asyncio  # noqa: E402
from datetime import date  # noqa: E402

import pytest  # noqa: E402

import app.models  # noqa: E402,F401  registra os models
from app.models.webhook_event import WebhookEvent  # noqa: E402,F401
from app.core.config import settings  # noqa: E402
from app.db.database import Base, SessionLocal, engine  # noqa: E402
from app.models.company import Company  # noqa: E402
from app.models.consumption import Consumption  # noqa: E402
from app.models.search import Search, SearchCompany  # noqa: E402
from app.models.user import Plan, User  # noqa: E402


def run(coro):
    return asyncio.run(coro)


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture(autouse=True)
def default_settings(monkeypatch):
    # Cada teste começa no padrão (tudo Claude); quem quiser muda.
    for name, value in {
        "AI_PROVIDER_FILTER": "anthropic",
        "AI_PROVIDER_QUICK": "anthropic",
        "AI_PROVIDER_DEEP": "anthropic",
        "AI_QUICK_WEB_SEARCH": None,
    }.items():
        monkeypatch.setattr(settings, name, value)


@pytest.fixture
def db():
    session = SessionLocal()
    yield session
    session.close()


def make_user(db, *, quick_limit=10, deep_limit=3, email="a@example.com", price=0, name="Free"):
    plan = db.query(Plan).filter(Plan.name == name).first()
    if not plan:
        plan = Plan(name=name, monthly_analysis_limit=quick_limit + deep_limit, price=price,
                    quick_analyses_limit=quick_limit, deep_analyses_limit=deep_limit)
        db.add(plan)
        db.flush()
    user = User(name="Teste", email=email, password_hash="x", plan_id=plan.id)
    db.add(user)
    db.commit()
    return user


def make_company_in_search(db, user, place_id="p1"):
    company = db.query(Company).filter(Company.google_place_id == place_id).first()
    if not company:
        company = Company(google_place_id=place_id, name="Clínica Exemplo", city="Porto Ferreira",
                          state="SP", segment="clínica")
        db.add(company)
        db.flush()
    search = Search(user_id=user.id, segment="clínica", city="Porto Ferreira", state="SP", amount=10)
    db.add(search)
    db.flush()
    db.add(SearchCompany(search_id=search.id, company_id=company.id))
    db.commit()
    return company


def used(db, user_id, kind="quick"):
    db.expire_all()
    c = db.query(Consumption).filter(
        Consumption.user_id == user_id,
        Consumption.month_reference == date.today().replace(day=1),
    ).first()
    if not c:
        return 0
    return c.deep_analyses_used if kind == "deep" else c.quick_analyses_used
