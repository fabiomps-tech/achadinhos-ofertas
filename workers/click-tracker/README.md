# Contador de Cliques da Vitrine (Cloudflare Worker gratuito)

Este Worker registra os cliques nos botões **"Pegar Oferta Agora"** da vitrine em Cloudflare KV (camada gratuita: 100 mil requisições/dia).

## Como ativar em 3 minutos
1. Crie o KV e faça o deploy:
   ```bash
   cd workers/click-tracker
   npx wrangler login
   npx wrangler kv namespace create CLICKS_KV
   ```
2. Cole o `id` do KV no `wrangler.toml` (descomentando `[[kv_namespaces]]`).
3. Opcional (recomendado): defina um token para leitura de `/stats`:
   ```bash
   npx wrangler secret put CLICK_TRACKER_TOKEN
   ```
4. Publique o Worker:
   ```bash
   npx wrangler deploy
   ```
5. Salve a URL retornada (ex.: `https://achadinhos-click-tracker.<seu-subdominio>.workers.dev`) nos Secrets do GitHub e no `.env`:
   - `CLICK_TRACKER_URL`
   - `CLICK_TRACKER_TOKEN` (se definiu no passo 3)

## Alternativa sem Worker (Google Analytics 4)
Se preferir usar o Google Analytics 4 gratuito, basta definir `GA4_MEASUREMENT_ID=G-XXXXXXXXXX` nos Secrets do GitHub e no `.env`. A vitrine já envia automaticamente o evento `deal_click` com `deal_id`, `deal_title`, `store`, `category` e `value`.
