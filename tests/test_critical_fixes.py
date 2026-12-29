"""Os 3 furos críticos da revisão de 28/12 (C2, C3, C4)."""
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.api.routes import subscriptions
from app.api.routes.searches import get_current_user
from app.models.analysis import AnalysisJob
from app.services import analysis_jobs
from app.services.consumption import reserve_analysis_credit
from tests.conftest import make_company_in_search, make_user, used
from tests.test_stage4_errors import GOOD


@pytest.fixture
def client():
    import main
    with TestClient(main.app) as c:
        yield c, main.app
    main.app.dependency_overrides.clear()


def as_user(app, user):
    app.dependency_overrides[get_current_user] = lambda: user


def _ok_analysis(monkeypatch):
    async def fake(company, analysis_type="quick", user_profile="agencia_full"):
        return dict(GOOD, ai_provider="anthropic", search_suggestions_html=None)
    monkeypatch.setattr(analysis_jobs, "analyze_company", fake)


# ── C2: limite reservado no pedido, de forma atômica ─────────────────────

def test_c2_credito_reservado_no_pedido_nao_passa_do_limite(db):
    user = make_user(db, deep_limit=3)
    results = [reserve_analysis_credit(db, user, "deep") for _ in range(30)]
    db.commit()
    assert results.count(True) == 3
    assert used(db, user.id, "deep") == 3


def test_c2_trinta_pedidos_seguidos_param_no_limite(client, db, monkeypatch):
    c, app = client
    user = make_user(db, deep_limit=3)
    as_user(app, user)
    # Jobs ficam em "processing" (o background não termina), como em pedidos paralelos.
    monkeypatch.setattr(analysis_jobs, "process_analysis_job", lambda *a, **k: None)
    from app.api.routes import analyses
    monkeypatch.setattr(analyses, "process_analysis_job", lambda *a, **k: None)
    codes = []
    for i in range(30):
        company = make_company_in_search(db, user, place_id=f"p{i}")
        codes.append(c.post(f"/analyses/{company.id}", json={"analysis_type": "deep"}).status_code)
    assert codes.count(200) == 3 and codes.count(429) == 27
    assert used(db, user.id, "deep") == 3


def test_c2_mesma_empresa_em_andamento_nao_dispara_de_novo(client, db, monkeypatch):
    c, app = client
    user = make_user(db)
    company = make_company_in_search(db, user)
    as_user(app, user)
    from app.api.routes import analyses
    monkeypatch.setattr(analyses, "process_analysis_job", lambda *a, **k: None)
    assert c.post(f"/analyses/{company.id}", json={"analysis_type": "quick"}).status_code == 200
    again = c.post(f"/analyses/{company.id}", json={"analysis_type": "quick", "force": True})
    assert again.status_code == 409
    assert again.headers["X-Error-Code"] == "analysis_in_progress"
    assert used(db, user.id) == 1


# ── C3: análise de um usuário não aparece pra outro ──────────────────────

def test_c3_analise_paga_por_a_nao_aparece_pra_b(client, db, monkeypatch):
    c, app = client
    _ok_analysis(monkeypatch)
    a = make_user(db, email="a@example.com")
    b = make_user(db, email="b@example.com")
    company = make_company_in_search(db, a)
    as_user(app, a)
    job = c.post(f"/analyses/{company.id}", json={"analysis_type": "deep"}).json()
    assert c.get(f"/analyses/jobs/{job['job_id']}").json()["status"] == "completed"
    assert len(c.get("/analyses/ranking").json()) == 1

    # B encontra a mesma empresa numa busca própria.
    search_b_company = make_company_in_search(db, b, place_id="p1")
    as_user(app, b)
    search_id = db.query(__import__("app.models.search", fromlist=["Search"]).Search).filter_by(user_id=b.id).one().id
    companies = c.get(f"/searches/{search_id}/companies").json()
    assert companies[0]["id"] == search_b_company.id
    assert companies[0]["analyzed"] is False and companies[0]["scores"] is None
    assert c.get("/analyses/ranking").json() == []
    assert c.get(f"/analyses/jobs/{job['job_id']}").status_code == 404

    # E B pode pedir a própria análise (não toma 409 pela de A).
    assert c.post(f"/analyses/{company.id}", json={"analysis_type": "deep"}).status_code == 200


def test_c3_favoritos_tambem_so_mostram_a_propria_analise(client, db, monkeypatch):
    c, app = client
    _ok_analysis(monkeypatch)
    a = make_user(db, email="a@example.com")
    b = make_user(db, email="b@example.com")
    company = make_company_in_search(db, a)
    as_user(app, a)
    c.post(f"/analyses/{company.id}", json={"analysis_type": "quick"})
    as_user(app, b)
    c.post(f"/users/companies/{company.id}/favorite")
    fav = c.get("/users/companies/favorites").json()
    assert fav[0]["analyzed"] is False


# ── C4: assinar de novo não deixa assinatura antiga viva ─────────────────

class FakeMP:
    def __init__(self, existing_status=None):
        self.existing_status = existing_status
        self.created = []
        self.updated = []
        pre = MagicMock()
        pre.get.side_effect = lambda pid: self._resp({"id": pid, "status": self.existing_status})
        pre.update.side_effect = lambda pid, data: (self.updated.append((pid, data)), self._resp({"id": pid}))[1]
        pre.create.side_effect = self._create
        self.pre = pre

    def _create(self, data):
        self.created.append(data)
        return self._resp({"id": f"new-{len(self.created)}", "init_point": "https://mp.example/checkout"})

    @staticmethod
    def _resp(body):
        r = MagicMock()
        r.raise_for_status.return_value = None
        r.__getitem__.side_effect = lambda k: {"response": body}[k]
        return r

    def install(self, monkeypatch):
        sdk = MagicMock()
        sdk.preapproval.return_value = self.pre
        monkeypatch.setattr(subscriptions.mercadopago, "SDK", lambda token: sdk)


def _paid_plan(db):
    from app.models.user import Plan
    plan = Plan(name="Starter", monthly_analysis_limit=100, price=11990,
                quick_analyses_limit=100, deep_analyses_limit=10)
    db.add(plan)
    db.commit()
    return plan


def test_c4_checkout_pendente_cancela_o_anterior_antes_de_criar_outro(client, db, monkeypatch):
    c, app = client
    user = make_user(db)
    plan = _paid_plan(db)
    user.mercadopago_subscription_id, user.subscription_status = "old-1", "pending"
    db.commit()
    as_user(app, user)
    mp = FakeMP(existing_status="pending")
    mp.install(monkeypatch)
    r = c.post("/subscriptions/checkout", json={"plan_id": plan.id})
    assert r.status_code == 200
    assert mp.updated == [("old-1", {"status": "cancelled"})]
    assert len(mp.created) == 1
    db.expire_all()
    assert user.mercadopago_subscription_id == "new-1"


def test_c4_assinante_ativo_nao_gera_segunda_cobranca(client, db, monkeypatch):
    c, app = client
    user = make_user(db)
    plan = _paid_plan(db)
    user.mercadopago_subscription_id, user.subscription_status = "old-1", "authorized"
    db.commit()
    as_user(app, user)
    mp = FakeMP(existing_status="authorized")
    mp.install(monkeypatch)
    r = c.post("/subscriptions/checkout", json={"plan_id": plan.id})
    assert r.status_code == 409 and "cancele a atual" in r.json()["detail"]
    assert mp.created == [] and mp.updated == []


def test_c4_link_antigo_ja_pago_nao_cria_outro(client, db, monkeypatch):
    c, app = client
    user = make_user(db)
    plan = _paid_plan(db)
    user.mercadopago_subscription_id, user.subscription_status = "old-1", "pending"
    db.commit()
    as_user(app, user)
    mp = FakeMP(existing_status="authorized")
    mp.install(monkeypatch)
    assert c.post("/subscriptions/checkout", json={"plan_id": plan.id}).status_code == 409
    assert mp.created == []


def test_c4_plano_gratis_nao_vai_pro_checkout(client, db, monkeypatch):
    c, app = client
    user = make_user(db)
    as_user(app, user)
    FakeMP().install(monkeypatch)
    assert c.post("/subscriptions/checkout", json={"plan_id": user.plan_id}).status_code == 400


def test_c4_cancelar_assinatura(client, db, monkeypatch):
    c, app = client
    user = make_user(db)
    user.mercadopago_subscription_id, user.subscription_status = "sub-1", "authorized"
    db.commit()
    as_user(app, user)
    mp = FakeMP()
    mp.install(monkeypatch)
    r = c.post("/subscriptions/cancel")
    assert r.json() == {"status": "cancel_requested"}
    assert mp.updated == [("sub-1", {"status": "cancelled"})]
    assert c.post("/subscriptions/cancel").status_code == 409
