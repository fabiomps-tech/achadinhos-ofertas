# Plano de migração Achadinhos → nuvem (rascunho para aprovação, 01/12/2026)

Base: REGRAS_MIGRACAO_NUVEM.md + AGENTS.md + .agent/rules/cta-vitrine.md. Modelo: projeto irmão fabiomps-tech/us-deals-engine (GitHub Actions + cron-job.org).

## 1. Inventário (como está hoje)
| Peça | O que faz | Quando | Onde roda |
|---|---|---|---|
| Tarefa "Plantao Achadinhos" → plantao_bf.bat | `main.py --once` (posta ofertas no Telegram) + `--publish-shorts 2 --publish-now` (YouTube, Telegram, Instagram; TikTok vai para pasta) + `cf_pages_upload.py` (vitrine no Cloudflare, novo hoje) | 08:30–22:30, de 2 em 2 h | PC |
| Tarefa "Agendar Shorts YouTube" | `--publish-shorts 4` agendados nos picos (YOUTUBE_PUBLISH_HOURS) | 06:20 diário | PC |
| Tarefa "Plantao BF gemini" | antiga | desativada | PC |
| Tarefa agendada (Claude) "abastecer fila" | lê ofertas no Chrome (ML/Amazon) e acrescenta 4 em ofertas_fila.json | 06:07, 10:07, 14:07, 18:07 | IA + Chrome do PC |
| Vitrine | site/ (site_builder.py) → Cloudflare Pages achadinhos-ofertas-7316.pages.dev (link de todas as bios e vídeos). Netlify = cópia antiga | a cada plantão | PC → Cloudflare |
| Dados | deals.db (posted_deals, published_videos, price_history), ofertas_fila.json | — | PC |
| Redes | Telegram (bot), YouTube (OAuth, youtube_token.json), Instagram (Graph API), TikTok (Content Posting API, rascunho — hoje recusando: spam_risk_too_many_pending_share), Bluesky (opcional) | — | — |
| IA | Gemini opcional (copywriter.py/viral_studio.py, flash-lite) | — | — |

## 2. O que muda × o que permanece
Permanece: código de vídeo (media_generator.py), afiliados (affiliate.py), CTA vitrine + Telegram de reserva, aviso "Promoção por tempo limitado…" (sem data), pages.dev como endereço da vitrine (proposta — ver decisão B).
Muda:
1. Repositório público no GitHub com segredos em Actions (nenhum .env, token json ou client_secrets no repo).
2. Workflows: tick.yml (despertador cron-job.org) → update_deals.yml (3/3 h), render_media.yml (2–3×/dia), daily_report.yml (23h47).
3. Fonte das ofertas: sai o garimpo no Chrome (raspagem, proibido na produção) e entram só APIs oficiais (ver decisão A).
4. Publicação: YouTube por API com publishAt + trava de canal (YT_CHANNEL_ID) + limite diário real; Instagram Graph API; TikTok só pasta/branch "aguardando publicação manual" até API aprovada; Telegram continua.
5. Regras que faltam no código: #publi / "link de afiliado" em todo post; preço com no máximo 24 h (hoje 48 h); Amazon só com preço da PA-API.
6. Registro: data/published.json + data/social_log.json commitados arquivo a arquivo; mídia em branch órfã `media`.
7. Relatório diário como issue.
8. Desligar tarefas do PC e a tarefa "abastecer fila" só no fim, depois de tudo verificado.

## 3. Decisões que precisam do Fabio (uma vez)
A. Fonte de ofertas sem raspagem: Amazon PA-API exige vendas recentes (hoje 0 vendas → provavelmente bloqueada); Shopee tem API oficial de afiliados (preço + imagem); Mercado Livre precisa de app/OAuth na API oficial. Proposta: começar com Shopee API + ML API oficial; Amazon entra quando a PA-API liberar.
B. Vitrine: as regras pedem GitHub Pages, mas todas as bios e vídeos já apontam para achadinhos-ofertas-7316.pages.dev. Proposta: manter Cloudflare Pages, publicado pelo Actions (token CF nos Secrets), para não quebrar links.
C. Limite diário de vídeos por rede (proposta: 6 Shorts/dia no YouTube = 2 imediatos ×3 + agendados, Instagram até 3/dia).

## 4. Etapas (cada uma só fecha verificada)
1. Repo + .gitignore revisado + segredos (Fabio cola as chaves no GitHub, uma por vez).
2. update_deals.yml com a fonte oficial escolhida + vitrine publicada (verificar no navegador).
3. render_media.yml publicando 1 Short de teste no canal certo (trava de canal) e confirmado público (oEmbed 200).
4. Segundo disparo sem duplicar (published.json).
5. tick.yml + cron-job.org (resposta 204) + lembrete de renovação do token.
6. daily_report.yml abre a primeira issue.
7. Desligar agendamentos do PC e a tarefa "abastecer fila".

## Decisão do Fabio (01/12/2026)
Migração ADIADA: aguardar as primeiras vendas para liberar as APIs oficiais (ex.: Amazon PA-API). Até lá, mantém-se a operação atual (plantão no PC + abastecimento da fila pela tarefa agendada). Retomar este plano a partir da etapa 1 quando houver vendas.
