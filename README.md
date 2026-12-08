# Agente Autônomo de Ofertas (Links de Afiliado + Telegram)

Sistema em Python (zero dependências externas) que encontra promoções automaticamente, converte os links para seus links de parceiro (Amazon, Mercado Livre e Shopee), publica no seu canal do Telegram, atende pessoas sob demanda no bot e gera roteiros prontos para atrair novos seguidores organicamente.

## Estrutura do Projeto

- `main.py` — Comandos para rodar em modo demo, ciclo único, busca ou contínuo (`--daemon`).
- `agent.py` — Orquestrador do ciclo autônomo e do bot de busca sob demanda.
- `scraper.py` — Garimpo de ofertas (API pública do Mercado Livre, feeds RSS e modo demo).
- `affiliate.py` — Conversor automático de links para **Amazon**, **Mercado Livre** e **Shopee**.
- `copywriter.py` — Monta os posts de oferta para Telegram e roteiros de atração para Reels/TikTok/Shorts (com suporte opcional à API Gemini).
- `telegram_client.py` — Integração direta com a API oficial do Telegram.
- `database.py` — Banco SQLite local (`deals.db`) para não repetir ofertas e aprender o que os usuários mais buscam.

---

## Como testar agora (sem nenhuma chave)

```powershell
python main.py --demo
```

Isso gera os arquivos em `output/`:
- `output/preview_ofertas.md` — prévia dos posts prontos para o Telegram.
- `output/posts_atracao.md` — roteiros e legendas prontos para atrair público no TikTok/Reels/Shorts.

---

## Passo a passo para colocar no ar de verdade

### 1. Crie seu Bot e Canal no Telegram
1. No Telegram, abra o `@BotFather` e envie `/newbot`.
2. Escolha o nome e o `@usuario` do bot. Copie o **Token** gerado.
3. Crie um **Canal** no Telegram (ex: `Ofertas Relâmpago BR`), adicione seu bot como **Administrador** com permissão de postar mensagens.

### 2. Cadastre-se nos Programas de Afiliados
- **Amazon Associados:** https://associados.amazon.com.br (copie sua `tag`, ex: `seucanal-20`).
- **Mercado Livre Afiliados:** https://www.mercadolivre.com.br/l/afiliados-home (copie seus parâmetros `matt_tool` e `matt_word`).
- **Shopee Afiliados:** https://affiliate.shopee.com.br (copie seu ID de afiliado).

### 3. Configure o arquivo `.env`
Copie `.env.example` para `.env`:
```powershell
Copy-Item .env.example .env
```
Preencha `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHANNEL_ID`, suas tags de afiliado e mude `DRY_RUN=false` quando estiver pronto para publicar de verdade.

### 4. Execute o Agente
- **1 ciclo manual (garimpar e postar agora):**
  ```powershell
  python main.py --once
  ```
- **Testar busca de um produto específico:**
  ```powershell
  python main.py --search "airfryer"
  ```
- **Modo autônomo contínuo (posta no canal no intervalo configurado + responde usuários no bot):**
  ```powershell
  python main.py --daemon
  ```


## Formato "Black Friday REAL ou FALSA?"

Vídeo 9:16 de ~10s: gancho com o "De/Por" -> gráfico do histórico de preço -> carimbo do veredito
(**DESCONTO REAL**, **MEIA-VERDADE** ou **BLACK FRAUDE**) + CTA para o Telegram.

- `python main.py --bf-check 3`: checa as ofertas da fila contra o histórico que o robô grava a cada ciclo
  (tabela `price_history` em `deals.db`) e gera até 3 vídeos. Ofertas sem histórico suficiente são puladas.
- `python main.py --bf-check-json exemplos/bf_check_exemplo.json`: gera 1 vídeo com um histórico externo
  (Zoom, Buscapé, Keepa etc.). O campo `fonte_historico` é obrigatório e aparece no vídeo.

O veredito exige pelo menos 3 preços anteriores cobrindo 7+ dias (regras em `price_check.py`).
Os vídeos saem em `output/shorts/bf_check_*.mp4`, com título e descrição prontos em um `.txt` ao lado.
