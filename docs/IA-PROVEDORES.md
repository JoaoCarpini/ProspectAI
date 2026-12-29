# IA: Claude e Gemini

Cada chamada de IA escolhe o provedor pela sua variável. Sem configurar nada,
tudo continua no Claude, como antes.

| Variável | Chamada | Padrão |
|---|---|---|
| `AI_PROVIDER_FILTER` | filtro dos resultados da busca | `anthropic` |
| `AI_PROVIDER_QUICK` | análise rápida | `anthropic` |
| `AI_PROVIDER_DEEP` | análise profunda | `anthropic` |

Valores aceitos: `anthropic` ou `gemini`. Todas as variáveis estão em `.env.example`.

## Antes de ligar o Gemini

1. **Plano pago no Google.** No plano grátis o Google usa o que você manda (dados das
   empresas e dos seus clientes) pra melhorar os produtos dele, e pessoas podem ler.
   Além disso, a busca do Google não está disponível no grátis nos modelos atuais.
   Ative o faturamento do projeto no Google AI Studio antes de usar em produção.
2. **Crie a chave** em Google AI Studio > Get API key, no projeto com faturamento.
3. **Rode a comparação** (custa menos de US$ 1, o script mostra a estimativa e pede
   confirmação): `python -m scripts.compare_quick`
4. **Se for usar a busca do Google** (rápida no Gemini com busca, que é o automático,
   ou profunda no Gemini), aplique antes a migração
   `migrations/2026-12-29_analysis_search_suggestions.sql`. Ela só cria uma tabela
   nova. O app se recusa a subir nessa configuração sem ela.
5. **Frontend:** aplique a mudança que mostra as sugestões de busca do Google
   (exigência dos termos da Gemini API) e o aviso de limite.

## Deploy no Railway

1. No serviço do backend, aba **Variables**, crie `GEMINI_API_KEY` colando a chave
   (o Railway guarda como segredo; o app nunca imprime o valor).
2. Mude só a variável que quer trocar, por exemplo `AI_PROVIDER_QUICK=gemini`.
3. Se for usar a busca do Google: rode a migração no banco do Railway
   (aba do Postgres > Data > Query, cole o arquivo da migração) **antes** do passo 2.
4. O Railway refaz o deploy sozinho quando uma variável muda. Confira nos logs a
   linha `Análise quick via gemini/...` na primeira análise.
5. Se faltar a chave do provedor escolhido, o deploy falha na subida com a mensagem
   `Configuração de IA incompleta: falta GEMINI_API_KEY ...` (só o nome, nunca valor).

## Voltar pro Claude

Mude a variável de volta pra `anthropic` (ou apague-a) e deixe o Railway reiniciar.
Não precisa de deploy de código nem de mexer no banco. As análises feitas no Gemini
continuam salvas; a tabela de sugestões pode ficar (não atrapalha) ou ser apagada
com o `DROP TABLE` comentado no fim da migração.

## Erros e crédito

O crédito é reservado quando o cliente pede a análise e devolvido se ela falhar por
qualquer motivo (limite 429, tempo esgotado, resposta fora do formato, serviço
instável ou erro interno). Jobs parados há mais de `ANALYSIS_JOB_STALE_MINUTES`
(15 min) são dados como falhos na próxima análise do mesmo usuário, e o crédito volta.

## Testes

```
pip install -r requirements.txt pytest
pytest -q
```

Os testes não chamam nenhuma API real (Anthropic, Google, Mercado Pago) e usam um
SQLite temporário, nunca o banco de produção.
