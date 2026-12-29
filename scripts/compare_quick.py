"""Compara a análise RÁPIDA no Claude e no Gemini nas mesmas empresas.

Roda a mesma análise rápida nos dois provedores, lado a lado, SEM gravar nada
no banco e SEM descontar crédito de ninguém. Serve pra decidir se dá pra virar
AI_PROVIDER_QUICK=gemini sem perder qualidade.

Uso (na raiz do projeto, com o .env preenchido):
    python -m scripts.compare_quick --dry-run      # só mostra a estimativa de custo
    python -m scripts.compare_quick                # 10 empresas mais recentes
    python -m scripts.compare_quick --limit 5
    python -m scripts.compare_quick --ids 12 40 77
    python -m scripts.compare_quick --gemini-search off   # rápida no Gemini sem busca

Precisa de ANTHROPIC_API_KEY e GEMINI_API_KEY no .env. Nenhuma chave é
impressa. As chamadas são reais e cobradas: o script mostra a estimativa e
pede confirmação antes de chamar.
"""
import argparse
import asyncio
import statistics
import sys
import time
from datetime import date, datetime

from sqlalchemy import select

from app.core.config import settings
from app.db.database import SessionLocal
from app.models.company import Company
from app.services.ai import AIError
from app.services.analysis import analyze_company

# Preços de tabela em US$ por milhão de tokens. Conferidos em 29/12/2026:
# Claude na tabela de modelos da Anthropic; Gemini na página de preços da
# Gemini API (cópia de out/2026). Confira antes de usar pra precificar o
# produto: preço muda.
PRICES = {
    "claude-sonnet-4-6": {"in": 3.00, "out": 15.00},
    "gemini-3.8-flash": {"in": 0.75, "out": 3.75, "in_2027": 1.50, "out_2027": 7.50},
    "gemini-3.6-flash": {"in": 0.75, "out": 3.75, "in_2027": 1.50, "out_2027": 7.50},
    "gemini-3.5-flash-lite": {"in": 0.30, "out": 2.50},
}
CLAUDE_SEARCH_PER_1000 = 10.00   # web search da Anthropic
GEMINI_SEARCH_PER_1000 = 14.00   # depois das 5.000 grátis/mês (plano pago)
GEMINI_FREE_SEARCHES_PER_MONTH = 5000

# Estimativa antes de rodar (tokens por análise rápida), conservadora.
EST = {
    "anthropic": {"in": 1200, "out": 900, "searches": 0},
    "gemini_search": {"in": 5000, "out": 3000, "searches": 2},  # busca + "pensamento"
    "gemini_plain": {"in": 1200, "out": 2500, "searches": 0},
}

SCORES = ["digital_score", "technology_score", "branding_score",
          "opportunity_score", "buyer_score", "priority_score"]


def price(model: str, kind: str) -> float:
    p = PRICES.get(model)
    if not p:
        return float("nan")
    if date.today() >= date(2027, 1, 1) and f"{kind}_2027" in p:
        return p[f"{kind}_2027"]
    return p[kind]


def token_cost(model: str, tin: int, tout: int) -> float:
    return tin / 1e6 * price(model, "in") + tout / 1e6 * price(model, "out")


def estimate(n: int, gemini_search: bool) -> str:
    a = EST["anthropic"]
    g = EST["gemini_search" if gemini_search else "gemini_plain"]
    claude = n * token_cost(settings.ANTHROPIC_MODEL_ANALYSIS, a["in"], a["out"])
    gem = n * token_cost(settings.GEMINI_MODEL_ANALYSIS, g["in"], g["out"])
    searches = n * g["searches"]
    gem_search_paid = searches / 1000 * GEMINI_SEARCH_PER_1000
    return (
        f"Estimativa pra {n} empresa(s):\n"
        f"  Claude ({settings.ANTHROPIC_MODEL_ANALYSIS}): ~US$ {claude:.2f}\n"
        f"  Gemini ({settings.GEMINI_MODEL_ANALYSIS}): ~US$ {gem:.2f} em tokens"
        + (f" + ~{searches} buscas (grátis dentro das {GEMINI_FREE_SEARCHES_PER_MONTH}/mês do plano pago; "
           f"fora delas ~US$ {gem_search_paid:.2f})" if searches else "")
        + f"\n  Total: ~US$ {claude + gem + (gem_search_paid if searches else 0):.2f} no pior caso"
    )


async def run_one(company: dict, provider: str, gemini_search: bool) -> dict:
    settings.AI_PROVIDER_QUICK = provider
    settings.AI_QUICK_WEB_SEARCH = gemini_search if provider == "gemini" else False
    start = time.time()
    try:
        r = await analyze_company(company, analysis_type="quick")
        r["seconds"] = time.time() - start
        r["cost"] = token_cost(r["ai_model"], r["input_tokens"], r["output_tokens"])
        if provider == "anthropic":
            r["cost"] += r.get("search_queries", 0) / 1000 * CLAUDE_SEARCH_PER_1000
        return r
    except AIError as e:
        return {"error": f"{e.code}: {e.detail}", "seconds": time.time() - start, "cost": 0.0}


def load_companies(limit: int, ids: list[int] | None) -> list[dict]:
    db = SessionLocal()
    try:
        q = select(Company)
        q = q.where(Company.id.in_(ids)) if ids else q.order_by(Company.id.desc()).limit(limit)
        rows = db.execute(q).scalars().all()
        return [{"id": c.id, "name": c.name, "segment": c.segment, "city": c.city, "state": c.state,
                 "website": c.website, "phone": c.phone, "instagram": c.instagram} for c in rows]
    finally:
        db.rollback()  # só leitura
        db.close()


def report(pairs: list[tuple[dict, dict, dict]]) -> str:
    lines = [f"# Comparação da análise rápida — {datetime.now():%d/%m/%Y %H:%M}", "",
             f"Claude: {settings.ANTHROPIC_MODEL_ANALYSIS} · Gemini: {settings.GEMINI_MODEL_ANALYSIS}", "",
             "| Empresa | Prioridade C / G | Oportunidade C / G | Digital C / G | Custo C / G (US$) | Tempo C / G (s) | Buscas G |",
             "|---|---|---|---|---|---|---|"]
    diffs = {s: [] for s in SCORES}
    totals = {"c": 0.0, "g": 0.0}
    for comp, c, g in pairs:
        totals["c"] += c["cost"]
        totals["g"] += g["cost"]
        if "error" in c or "error" in g:
            lines.append(f"| {comp['name']} | erro: {c.get('error') or g.get('error')} | | | | | |")
            continue
        for s in SCORES:
            diffs[s].append(abs(c[s] - g[s]))
        lines.append(
            f"| {comp['name']} | {c['priority_score']} / {g['priority_score']} | "
            f"{c['opportunity_score']} / {g['opportunity_score']} | {c['digital_score']} / {g['digital_score']} | "
            f"{c['cost']:.4f} / {g['cost']:.4f} | {c['seconds']:.0f} / {g['seconds']:.0f} | {g['search_queries']} |")
    lines += ["", "## Diferença média entre os dois (pontos, 0 a 100)", ""]
    for s in SCORES:
        if diffs[s]:
            lines.append(f"- {s}: {statistics.mean(diffs[s]):.1f} (maior: {max(diffs[s])})")
    lines += ["", f"Custo total: Claude US$ {totals['c']:.4f} · Gemini US$ {totals['g']:.4f} "
              "(buscas do Gemini não somadas: entram nas 5.000 grátis/mês do plano pago)", "",
              "## Resumos lado a lado", ""]
    for comp, c, g in pairs:
        lines += [f"### {comp['name']}", "", f"**Claude:** {c.get('resume', c.get('error'))}", "",
                  f"**Gemini:** {g.get('resume', g.get('error'))}", ""]
    return "\n".join(lines)


async def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--ids", type=int, nargs="*")
    ap.add_argument("--gemini-search", choices=["on", "off"], default="on")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--yes", action="store_true", help="não pedir confirmação")
    args = ap.parse_args(argv)
    gemini_search = args.gemini_search == "on"

    missing = [n for n, v in (("ANTHROPIC_API_KEY", settings.ANTHROPIC_API_KEY),
                              ("GEMINI_API_KEY", settings.GEMINI_API_KEY)) if not v]
    if missing and not args.dry_run:
        print("Falta no .env: " + ", ".join(missing))
        return 2

    n = len(args.ids) if args.ids else args.limit
    print(estimate(n, gemini_search))
    if args.dry_run:
        return 0

    companies = load_companies(args.limit, args.ids)
    if not companies:
        print("Nenhuma empresa no banco.")
        return 1
    if not args.yes and input(f"\nRodar em {len(companies)} empresa(s)? [s/N] ").strip().lower() != "s":
        return 0

    pairs = []
    for comp in companies:
        print(f"- {comp['name']} …", flush=True)
        c = await run_one(comp, "anthropic", gemini_search)
        g = await run_one(comp, "gemini", gemini_search)
        pairs.append((comp, c, g))

    text = report(pairs)
    out = f"comparacao-rapida-{datetime.now():%Y%m%d-%H%M}.md"
    with open(out, "w", encoding="utf-8") as f:
        f.write(text)
    print("\n" + text.split("## Resumos")[0])
    print(f"Relatório completo (com os resumos): {out}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
