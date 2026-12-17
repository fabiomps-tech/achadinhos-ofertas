# Regra fixa: a chamada (CTA) de todos os vídeos e legendas é a VITRINE

Desde 30/11/2026, todo vídeo e toda legenda do projeto Achadinhos e Ofertas Relâmpago mandam o público para a **vitrine** (`SITE_URL` no `.env`, hoje `https://vitrineachadinhos.pages.dev`; o endereço antigo `achadinhos-ofertas-7316.pages.dev` redireciona para lá), e não para o Telegram.

Motivo: nos Shorts do YouTube o link da descrição não é clicável, e o Telegram tinha cerca de 1 visualização por post. Em 28 e 29/11 houve 0 cliques nos afiliados. O único link clicável que o espectador tem é o link do perfil, que deve apontar para a vitrine.

## O que manter
- Narração: termina com "O link está na vitrine, no link do perfil!" (ou variação curta com "vitrine" e "perfil").
- Texto na tela: "LINK NA VITRINE!", "TOQUE NO LINK DO PERFIL", "LINK NA VITRINE DO PERFIL" e o endereço da vitrine (`settings.site_url`), nunca o `t.me/...`.
- Descrição do YouTube: abre com "O link com desconto está na VITRINE: toque no link do perfil do canal" + `settings.site_url`.
- Legendas do TikTok e do Instagram: "O link com desconto está na vitrine: link na bio!".
- `build_post_texts(...)` (bf_video.py) recebe `settings.site_url`, não `settings.channel_invite_link`.

## O que não fazer
- Não voltar a usar "Comenta QUERO", "eu te mando o link no Direct" ou "canal grátis no Telegram" como chamada nos vídeos e legendas. Ninguém responde esses comentários, e a promessa frustra quem pede.
- Os posts dentro do próprio canal do Telegram continuam normais (o robô segue publicando lá); só a chamada dos vídeos e das legendas mudou.

## Onde está no código
`media_generator.py` (narração, faixa final, card, barra do overlay), `bf_video.py` (narração, carimbo final e descrição), `agent.py` (descrições do YouTube e legendas do TikTok e do Instagram), `main.py` (`--bf-check-json`). Os testes (`tests/test_agent.py`) conferem a palavra "vitrine" na legenda do TikTok.

## Atualização 01/12/2026 (decisão do Fabio): vitrine principal + Telegram como reserva
- Descrição do YouTube e legendas do TikTok/Instagram: a vitrine continua como chamada PRINCIPAL; logo abaixo vai "📲 Reserva: ofertas no Telegram <settings.channel_invite_link>" (redundância: se um link quebrar, o outro funciona).
- Narração e texto na tela continuam só com a vitrine (sem t.me).
- Toda legenda/descrição leva "⏳ Promoção por tempo limitado — o preço pode mudar a qualquer momento. Confira o valor atual no link." (sem data/hora, decisão do dono).
- Regras gerais do projeto e da migração para a nuvem: `REGRAS_MIGRACAO_NUVEM.md`.
