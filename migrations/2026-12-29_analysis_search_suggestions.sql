-- ProspectAI — 2026-12-29
-- Guarda o HTML das "Search Suggestions" do Google para análises feitas no
-- Gemini com busca do Google (exigência dos termos da Gemini API: mostrar as
-- sugestões junto do resultado). Não altera nenhuma tabela existente.
--
-- NÃO FOI APLICADA EM NENHUM BANCO. Rode só depois de revisar, e antes de
-- ligar AI_PROVIDER_QUICK=gemini (com busca) ou AI_PROVIDER_DEEP=gemini.
-- O app se recusa a subir nessa configuração enquanto a tabela não existir.

BEGIN;

CREATE TABLE IF NOT EXISTS public.analysis_search_suggestions (
    id            SERIAL PRIMARY KEY,
    analysis_id   INTEGER NOT NULL UNIQUE REFERENCES public.analyses(id) ON DELETE CASCADE,
    rendered_html TEXT NOT NULL,
    created_at    TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMIT;

-- Para desfazer:
-- DROP TABLE IF EXISTS public.analysis_search_suggestions;
