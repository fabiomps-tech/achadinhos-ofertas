# Prompt para o Antigravity: Achadinhos e Ofertas Relâmpago

Cole o texto abaixo (da linha "Você vai trabalhar…" até o fim) como primeira mensagem para o agente do Antigravity, com a pasta `C:\Users\Acer\Documents\gemini` aberta como workspace.

---

Você vai trabalhar no projeto **Achadinhos e Ofertas Relâmpago**, um agente em Python que garimpa ofertas (Amazon, Mercado Livre, Shopee), gera links de afiliado e publica em Telegram, YouTube Shorts, TikTok, Instagram, Pinterest e Bluesky. Responda e escreva tudo em português do Brasil.

## Contexto do projeto (leia antes de agir)
- Entrada da linha de comando: `main.py` (veja `python main.py --help`). Orquestrador: `agent.py`. Configuração: `config.py` + `.env`.
- **Nunca mostre, copie nem commite o conteúdo do `.env`**: ele tem tokens e senhas. Para saber se uma chave existe, verifique só se ela está preenchida.
- Links de afiliado: `affiliate.py`. Cada canal tem seu rastreamento: Amazon via `AMAZON_TRACKING_IDS` (telegram=`achadinhos-tg-20`, site=`achadinhos-site-20`, whatsapp=`achadinhos-wa-20`, principal=`achadinhos731-20`); Mercado Livre via `matt_word`; Shopee via `sub_id`. Sempre gere links com `AffiliateConverter.convert(url, channel=...)`.
- Fila de ofertas: `ofertas_fila.json`. Banco: `deals.db` (tabelas `posted_deals`, `published_videos`, `price_history`).
- Vídeos: `media_generator.py` (cards e Shorts) e `bf_video.py` (formato novo, abaixo). Saída em `output/shorts/`. Os prontos para o TikTok ficam em `output/tiktok_prontos/` (MP4 + TXT com a legenda).
- Testes: `python -m unittest tests.test_agent tests.test_price_check` (40 testes). Rode antes e depois de qualquer mudança de código; todos precisam passar.
- Métricas: `output/relatorio_metricas.md` (relatório diário, nunca apague seções antigas), `output/metricas_historico.csv` (separador `;`), modelo em `output/modelo_relatorio.md`.

## Formato "Black Friday REAL ou FALSA?" (prioridade nesta semana; a Black Friday é 27/11)
- `price_check.py` dá o veredito (`real`, `meia`, `falsa` ou `inconclusivo`) comparando o preço de hoje com o histórico. Exige 3+ preços anteriores cobrindo 7+ dias.
- `python main.py --bf-check-json exemplos/<arquivo>.json` gera o vídeo (~10–12s) e um `.txt` com título e descrição. O modelo é `exemplos/bf_check_echo_dot.json`.
- O histórico externo vem do **Keepa** (`https://keepa.com/#!product/12-<ASIN>`, só Amazon). Zoom e Buscapé bloqueiam acesso automatizado: não tente contornar.
- Regras de honestidade (obrigatórias):
  1. Use apenas preços realmente lidos na fonte, com a data de cada um. Nunca invente nem "complete" pontos.
  2. Preencha `fonte_historico` com a fonte real.
  3. Se o histórico cobre só um período (ex.: 3 meses), não diga "menor preço da história". Se o recorde geral for menor, cite-o em `observacao`.
  4. Antes de publicar, confira na página da loja se o preço atual continua o mesmo do JSON.
  5. Veredito `inconclusivo` não vira vídeo.

## Chamada (CTA) dos vídeos: sempre a VITRINE (desde 30/11/2026)
- Leia e siga `.agent/rules/cta-vitrine.md`.
- Todo vídeo, narração e legenda manda o público para a vitrine (`SITE_URL`), pelo link do perfil. Não use o Telegram, o "Comenta QUERO" nem o "te mando no Direct" como chamada.
- Se for mexer em `media_generator.py`, `bf_video.py`, `agent.py` ou `main.py`, mantenha esses textos e rode os testes.

## Regras de segurança e publicação
- Publicar, comentar ou alterar configurações de qualquer conta exige confirmação explícita minha no chat, para cada publicação.
- Não digite senhas, códigos 2FA, CPF ou dados bancários. Se aparecer login, 2FA ou CAPTCHA, pare e me chame.
- Não repita o mesmo vídeo na mesma rede (o YouTube e o TikTok punem conteúdo reutilizado). Consulte `published_videos` no `deals.db` antes de publicar.
- Vídeos com o gatinho feito por IA precisam do rótulo de "conteúdo gerado por IA" no TikTok.

## Primeiras tarefas
1. **TikTok:** publique `output/tiktok_prontos/bf_check_echo-dot.mp4` com a legenda de `bf_check_echo-dot.txt`, pelo TikTok Studio (`https://www.tiktok.com/tiktokstudio/upload`). Antes, me mostre a legenda e espere meu "pode publicar". Depois, registre em `published_videos` (deal_id `bfcheck_amazon_B09B8VGCR8`, plataforma `tiktok`).
2. **Mais 3 checagens:** escolha 3 produtos da Amazon em `ofertas_fila.json` com desconto anunciado alto (sugestões: Garrafa Térmica Contigo `B07K8XJF9D`, Sparta Maleta 165 peças `B0BBJPCMQM`, soundcore P20i `B0BTYCRJSS`). Para cada um, leia o histórico no Keepa, monte o JSON em `exemplos/`, gere o vídeo e me mostre o veredito e o motivo antes de publicar. Um "BLACK FRAUDE" bem documentado vale tanto quanto um "DESCONTO REAL".
3. Ao terminar, me entregue um resumo: o que foi gerado, o que foi publicado (com links) e o que ficou pendente.
