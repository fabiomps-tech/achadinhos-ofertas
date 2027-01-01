<!-- Cópia de .agent/rules/cta-vitrine.md para agentes que leem AGENTS.md -->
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

## Outras regras
Ver também `REGRAS_MIGRACAO_NUVEM.md` (regras fixas de preço, transparência #publi, APIs oficiais, limite diário, trava de canal e plano de migração para a nuvem).

## Atualização 01/12/2026 (decisão do Fabio): vitrine principal + Telegram como reserva
- Legendas (TikTok/Instagram) e descrição do YouTube: a vitrine continua sendo a chamada PRINCIPAL ("link na bio" / `settings.site_url`), e logo abaixo vai uma linha de RESERVA "📲 Reserva: ofertas no Telegram <settings.channel_invite_link>", para que, se um link quebrar, o outro continue funcionando.
- Narração e texto na tela continuam só com a vitrine (sem t.me).
- Toda legenda/descrição leva: "⏳ Promoção por tempo limitado — o preço pode mudar a qualquer momento. Confira o valor atual no link." Sem data/hora da verificação (decisão do dono).
- Onde está: `agent.py` (descrições do YouTube, legendas do TikTok e do Instagram).

## Atualização 12/12/2026: número do achadinho
- Cada oferta da fila tem um número fixo (`achadinho_num`, em scraper.py = posição na fila + 1).
- Vídeo: a faixa final mostra "Nº {n} NA VITRINE!" + "TOQUE NO LINK DO PERFIL"; a narração termina com "Procure o número {n} na vitrine, no link do perfil!" (continua com "vitrine" e "perfil").
- Legendas do TikTok/Instagram e descrição do YouTube: "Procure o nº {n}." logo após a chamada da vitrine.
- Vitrine: selo amarelo "nº {n}" em cada card; a busca aceita "27", "nº 27" ou "#27" e acha só aquele número.
- A capa (primeiro quadro) dos Shorts mostra a foto do produto e o preço dentro do anel.

## Atualização 12/12/2026: roteiro de voz e teste A/B
- Narração em `voice_script.py`: gancho com o nome curto do produto → benefício em 1 frase (por tipo de produto) → "De X por Y reais no/na loja!" (a economia aparece na tela) → "O preço pode mudar a qualquer momento." → "Procure o N na vitrine, no link do perfil!". Alvo: Short de até ~15 s.
- Loja sempre com a preposição certa (`store_phrase`): "no Mercado Livre", "na Amazon".
- Teste A/B de voz desde 13/12/2026: metade das ofertas com pt-BR-AntonioNeural (A), metade com pt-BR-FranciscaNeural (B), fixo por oferta. O relatório diário compara as views. `VOICE_AB=off` volta a usar só a voz A.

## Atualização 14/12/2026: Magalu e redundância da fila

### Fila de ofertas (`data/ofertas_fila.json`)
- Quem abastece são duas tarefas agendadas no Claude, que rodam no PC do Fabio (Chrome dele) e fazem push direto na `main`:
  - **Principal** "Achadinhos — abastecer fila de ofertas (sem Antigravity)": 6h07, 10h07, 14h07 e 18h07 (BRT), +2 ofertas por rodada (8 por dia, desde 14/12 à noite; antes eram 4).
  - **Reserva** "Achadinhos — fila reserva": 8h37, 12h37, 16h37 e 20h37. Clona o repositório e olha o `added_at` mais recente da fila: com menos de 8 h, encerra em silêncio; com 8 h ou mais, faz o mesmo garimpo da principal e avisa o Fabio por push. Antes de gravar, confere de novo para não duplicar caso a principal tenha se recuperado.
- Regras da fila: só acrescentar no FINAL (o `deal_id` e o nº do achadinho dependem da posição), preço lido na página na hora, desconto ≥ 35%, sem repetir produto, `added_at` com fuso (`-03:00`).

### Magalu (Parceiro Magalu)
- O Fabio é Parceiro Magalu. O `affiliate.py` converte sozinho links do `magazineluiza.com.br` em links da loja dele (segredo `MAGALU_STORE_SLUG`). Na fila, `source` = `"Magazine Luiza"` e a URL limpa termina em `/p/<código>/...`.
- **Teste Magalu de 14/12 a 21/12/2026 (inclusive):** cada rodada recebe 1 oferta do Mercado Livre + 1 do Magalu (a Amazon BR quase não gerava cliques e está bloqueada no Chrome). Depois de 21/12: volta a 1 ML + 1 Amazon (ou 2 ML se a Amazon seguir bloqueada) e comparar vendas no painel do Magalu (`magazinevoce.com.br/admin/minhas-vendas/ultimas-vendas`) com o do ML (`mercadolivre.com.br/afiliados/dashboard`).
- Magalu: só produtos **vendidos e entregues pelo próprio Magazine Luiza** (produtos de lojistas parceiros, com `seller_id` diferente de `magazineluiza`, pagam comissão bem menor).
- Cota nos Shorts (`agent.py`, `_priority_store_key` + `MAGALU_TEST_UNTIL`): até 21/12/2026 metade dos Shorts de cada disparo vai para o **Magalu**; a partir de 22/12 a cota volta para a **Amazon** (com a prioridade de Mais Vendidos / R$ 20–180).

### Redundância no código
- **Shorts com reserva de 72 h** (`agent.py`, `_load_unpublished_short_deals`): usa ofertas de até 24 h sem vídeo no YouTube; se não houver nenhuma, usa as de até 72 h sem vídeo, mais novas primeiro. Testes em `tests/test_agent.py`.
- **Alarme de fila parada** (`daily_report.py`): o relatório diário mostra quando entrou a última oferta e cria o ponto de atenção "Fila parada" se o `added_at` mais recente tiver mais de 12 h (ou se a fila estiver vazia). Testes em `tests/test_daily_report.py`.
- **Vitrine antes dos Shorts** (`render_media.yml`): se a fila tiver ofertas de até 72 h que ainda não estão no banco/vitrine, o workflow roda o mesmo ciclo do `update_deals` (`main.py --once` + `cf_pages_upload.py`) antes de gerar os vídeos, para o "nº N" do Short já existir na vitrine.
- **6 horários de publicação no YouTube** (`render_media.yml`, `YOUTUBE_PUBLISH_HOURS` = 11:30, 13:30, 16:30, 18:30, 20:00, 21:30 BRT desde 15/12/2026, fixo no workflow; antes 09:30–21:30): igual ao limite de 6 Shorts por dia. Com só 4 horários, sobravam ~2 vídeos por dia e a publicação atrasava cada vez mais (o preço do vídeo podia já ter mudado).

## Atualização 15/12/2026: sem Shorts repetidos e horários de pico
- **Trava de repetição** (`agent.py`, `_product_keys` + `_recent_video_product_keys`): um produto que já virou Short no YouTube nos últimos 7 dias não vira outro, mesmo que tenha entrado de novo na fila com outro nº. Compara o código da loja (MLB…, `/p/<código>/`, `/dp/ASIN`) e as 5 primeiras palavras do título sem acento. Também evita o mesmo produto duas vezes no mesmo disparo. Testes em `tests/test_agent.py`.
- Motivo: em 13/12 o canal teve 4 Shorts duplicados (Galaxy A17, Lavadora Kärcher, Purificador Electrolux, Travesseiro), enviados fora do registro da nuvem (envio antigo do PC no dia da migração), e a fila já teve o mesmo produto com dois números (ex.: Lavadora nº 46 e nº 297).
- **Horários**: 11:30, 13:30, 16:30, 18:30, 20:00 e 21:30 (BRT). Os Shorts das 9h30 e da madrugada rendiam poucas views.
- **Produtos priorizados nas tarefas da fila**: verão/casa (ventilador, purificador, chuveiro, lavadora) e presentes de Natal de R$ 50 a R$ 300 (relógio, smartwatch, patinete, copo térmico), que foram os que mais venderam e rodaram de 8 a 14/12. Evitar celulares caros e jogos de videogame.

## Atualização 15/12/2026: conferência de preço antes de o Short ir ao ar
- Medo do Fabio: um Short agendado ir ao ar com um preço que já mudou (o preço está na imagem do vídeo).
- `conferir_precos.py`:
  - `listar --horas 4`: Shorts do YouTube que vão ao ar nas próximas horas, com URL do produto e preço do vídeo.
  - `conferir <deal_id> --preco-atual X` (ou `--esgotado`): subiu mais de 5% ou esgotou → `cancelar`; igual ou mais barato → `ok`. Tudo fica registrado em `data/cancelar_shorts.json`.
  - `confirmar <deal_id>` (ou `--erro "..."`): marca que o vídeo foi mesmo deixado como Privado no YouTube Studio.
- Quem confere é a tarefa principal da fila (Chrome do Fabio), no início de cada rodada (6h07, 10h07, 14h07, 18h07), olhando as próximas 4 h — cobre todos os horários de publicação. O cancelamento é feito pelo YouTube Studio no Chrome (visibilidade "Privado"), porque o token do robô (`YT_REFRESH_TOKEN`) só tem o escopo `youtube.upload` e não pode alterar vídeo agendado.
- Short cancelado não conta no limite de 6 por dia e o horário dele volta a ficar livre (`agent.py`, `_cancelled_short_ids`; `render_media.yml`, passo da cota). Testes em `tests/test_conferir_precos.py`.

## Atualização 15/12/2026: TikTok agendado pelo TikTok Studio (Chrome do Fabio)
- Problema: os rascunhos pela API (`tiktok_client.py`, "inbox draft") ficavam parados no app até o Fabio postar à mão (postava sem legenda), e o TikTok recusa mais de 5 rascunhos pendentes (`spam_risk_too_many_pending_share`). Publicação direta pela API exige auditoria do app.
- Agora: `render_media.yml` tem `TIKTOK_API_DRAFTS: "off"` (o robô só gera o .mp4 + .txt em `output/tiktok_prontos/`, que vão para o branch `media`). A tarefa agendada **"Achadinhos — agendar no TikTok Studio"** (Chrome do Fabio, 9h47 e 15h47) traz os vídeos do branch `media`, roda `python tiktok_studio.py listar --max 4`, envia cada um em https://www.tiktok.com/tiktokstudio/upload, cola a legenda, marca "Divulgue o conteúdo da publicação → Conteúdo de marca" e "Conteúdo gerado por IA", agenda em 11:30, 15:30, 18:30 ou 21:00 (BRT) e registra em `data/tiktok_studio_log.json` (`tiktok_studio.py registrar`).
- O Fabio autorizou em 15/12/2026 publicar/agendar no TikTok dele pelo Studio e aceitar a Política de conteúdo de marca do TikTok (marcação de publicidade dos vídeos de afiliado).
- Vídeos com mais de 24 h não são agendados (preço pode ter mudado), e produtos cancelados na conferência de preço do YouTube (`data/cancelar_shorts.json`) também não vão para o TikTok.
- Limite: o envio pelo Chrome controlado aceita até ~3,8 MB por arquivo (os vídeos têm 1,7–3,4 MB); `tiktok_studio.py` pula arquivos maiores que 3,7 MB.
- Para voltar aos rascunhos pela API: `TIKTOK_API_DRAFTS: "on"` no workflow.

## Atualização 15/12/2026 (noite): sem gastar uso do Claude
- A pedido do Fabio, as tarefas agendadas do Claude ficaram desligadas para não gastar o limite de uso. TikTok voltou aos **rascunhos pela API** (`render_media.yml`, `TIKTOK_API_DRAFTS: "on"`), no mesmo ritmo dos Shorts (até 6 por dia). O TikTok recusa mais de 5 rascunhos pendentes: quando isso acontece, o vídeo fica só em `output/tiktok_prontos/` (branch `media`) e o envio segue no próximo.
- `fila_ml.py` + `fila_ml.yml` (só manual por enquanto): o site do Mercado Livre barra acesso vindo do GitHub (página sem os cartões). Não tentar contornar o bloqueio; a fila automática sem IA depende da API oficial (app "Achadinhos Fabio 7316" em revisão no DevCenter desde 13/12).

## Atualização 22/12/2026 (decisão do Fabio): "link na bio" nos vídeos
- Nos próximos vídeos (narração em `voice_script.py`, `media_generator.py`, `bf_video.py`, e textos na tela em `media_generator.py`, `bf_video.py`, `top3_short.py`), trocar "link na vitrine" / "link do perfil" por **"link na bio"** (ex.: "Procure o {n} no link na bio!", "O link está na bio!", "Nº {n} NO LINK NA BIO!", "TOQUE NO LINK NA BIO"). O link da bio continua apontando para a vitrine (`settings.site_url`).

## Atualização 22/12/2026 (noite): recuperação de alcance no TikTok
- Legenda do TikTok (`agent.py` e limpeza defensiva `limpar_legenda_tiktok` em `tiktok_studio.py`): **não incluir URL externa** (`https://t.me/...`) na legenda do TikTok, pois o algoritmo penaliza redirecionamento externo na legenda (a linha de reserva do Telegram continua normalmente no YouTube e no Instagram).
- `auto_tiktok_studio.py`: não marcar "Conteúdo de marca / Parceria paga" nem "Conteúdo gerado por IA" por padrão (`TIKTOK_MARK_AI=0`); a transparência segue via `#publi` na legenda.
- `tiktok_studio.py`: ritmo reduzido para **1 vídeo a cada 24 h** em horário nobre (`20:00` / `21:30` BRT).

## Atualização 23/12/2026: links por rede (/tk, /tg e /wa)
- `site_builder.py` (`ORIGIN_PATHS`) gera `/tk/`, `/tg/` e `/wa/` como cópias da home, para o Cloudflare Web Analytics mostrar de qual rede veio a visita (aba Visits → Paths).
- `https://vitrineachadinhos.pages.dev/tk` vai no link do perfil do TikTok; `https://vitrineachadinhos.pages.dev/tg` vai no canal do Telegram; `https://vitrineachadinhos.pages.dev/wa` vai no grupo do WhatsApp.
- O canonical das cópias é a home e elas ficam fora do sitemap. Não mudar o `SITE_URL`: vídeos e legendas continuam com o endereço principal.

## Atualização 23/12/2026: painel de cliques por produto
- `workers/painel/` (Cloudflare Pages + banco D1 `painel-achadinhos`, plano gratuito): recebe cada clique da vitrine e mostra tudo em https://painel-achadinhos.pages.dev (com senha do Fabio). Publica sozinho por `.github/workflows/painel.yml` quando a pasta muda.
- A vitrine envia os cliques para o painel por padrão (`DEFAULT_CLICK_TRACKER_URL` em `config.py`), com a rede de origem (`/tk`, `/tg`, `/wa` ou o site anterior).
- O relatório diário lê os totais em `/stats`, com uma chave calculada do `CLOUDFLARE_API_TOKEN`. Se esse token for trocado, rodar "Publicar painel de cliques" de novo.
- O painel também conta as **visitas à vitrine** (tabela `visitas`, `tipo: "visita"` no `/track`): 1 por aba, com a rede de origem, e mostra os cliques a cada 100 visitas. Pedido do Fabio em 23/12/2026.
- Visitas do próprio Fabio: `/?eu=nao-contar` (botão no painel) grava `nao_contar` no navegador e a vitrine para de enviar visitas e cliques dali; `/?eu=contar` desfaz.
- Não gravar IP, navegador ou outro dado pessoal nos cliques nem nas visitas. `workers/click-tracker/` é a versão antiga e não é usada.
- Esqueceu a senha: gravar um novo `codigo_hash` (SHA-256 de um código aleatório) na tabela `config` e abrir `/#criar=<código>`.

## Atualização 23/12/2026: novo visual da vitrine (aprovado pelo Fabio)
- Fundo claro, ofertas em lista, abas de ordenação, 30 ofertas por vez + "Mostrar mais ofertas", busca pelo nº do vídeo no topo de todas as páginas. Cores do logo: azul-marinho, verde (botões) e laranja (etiqueta do nº e busca). O selo do número agora é laranja, não amarelo.
- Tudo em `site_builder.py` (`BASE_CSS`, `_topo_html`, `_lado_html`, `_render_card`); fontes em `assets/fontes/` e logo do topo em `assets/logo_topo.webp`, hospedados no próprio site.
- Para ver uma mudança antes de publicar: subir num branch e rodar "Publicar só a vitrine" nele. Sai em https://previa.vitrineachadinhos.pages.dev, sem tocar no site principal.

## Atualização 23/12/2026: escolher pela procura (decisão do Fabio)
- "Quero vender o que as pessoas querem comprar, não importa tanto o valor." Substitui as faixas de preço (R$ 50–150, R$ 50–300, teto de R$ 450) e a prioridade por comissão das notas anteriores.
- `fila_ml.py`: `ler_procura` lê do cartão do Mercado Livre a posição ("3º MAIS VENDIDO") e a quantidade ("+250mil vendidos"); `pontuar` dá a nota (procura, depois desconto; comissão só desempata; preço não conta). As buscas são os rankings `/mais-vendidos/<categoria>` e as páginas de ofertas.
- Mais vendido entra com desconto a partir de 15%; os outros continuam com 30% (25% nas categorias de alta comissão).
- Sem repetição: um tipo de produto que apareceu nas últimas 10 ofertas perde 80 pontos, e cada rodada não traz dois do mesmo tipo.
- Nunca entram: bebida alcoólica, remédio, suplemento, armas, cartão presente/produto digital e compra de supermercado.
- Vitrine: a prioridade visual é levar gente para o **grupo do WhatsApp** (pedido do Fabio): bloco verde grande no alto de todas as páginas, convite depois da 5ª oferta e barra fixa no celular (home e categorias). O Telegram fica como link menor. Os toques no grupo aparecem no painel, separados dos produtos.
- Capa do link: `assets/capa_vitrine.jpg` (1200x630, sem produtos) é a imagem do cartão ao colar o link da home, `/tk`, `/tg` ou `/wa` no WhatsApp. Produtos continuam com a própria foto.
- `/wa` e `/zap` são páginas mínimas (`_entrada_whatsapp_html`) com a capa e envio imediato para a home, marcando a origem WhatsApp. Não voltar a copiar a home nelas: com mais de 800 KB o WhatsApp não mostrou o cartão do link.
- `/yt` = canal do YouTube (link do perfil e descrição do canal), cópia da home como `/tk` e `/tg`. Pedido do Fabio em 23/12/2026.
- `/ig` = perfil do Instagram, cópia da home como `/yt`.

## Atualização 23/12/2026: cliques dos posts no painel (aprovado pelo Fabio)
- Posts do Telegram e do WhatsApp usam `vitrineachadinhos.pages.dev/o/<nº>/<tg|wa>` (`link_curto.py`): `workers/vitrine/_worker.js` anota o clique no painel (origem `post-telegram` / `post-whatsapp`) e redireciona (302) direto para a loja. Os destinos vêm de `o.json`, gerado por `site_builder.py`.
- Amazon continua com link direto. No WhatsApp, se a oferta ainda não estiver na vitrine publicada, vai o link de afiliado normal.
- Cliques de post não entram na conta de "cliques a cada 100 visitas".
- Shopee usa o link oficial `s.shopee.com.br/an_redir` (`affiliate.py`). Enviar `data/ofertas_fila.json` para a `main` publica a vitrine; o post do WhatsApp espera até 5 min por ela.

## Vendas no painel
- `vendas_lojas.py` roda no PC (junto da conferência de preços), lê as vendas do Mercado Livre e do Magalu e envia para `POST /vendas` do painel (tabela D1 `vendas`). Números de venda e ganho nunca vão para o repositório, que é público.
- Login: `entrar_nas_lojas.bat` no PC, uma vez (o robô usa um navegador próprio).

## Atualização 25/12/2026: TikTok com 4 vídeos por dia, sempre do mesmo dia
- Pedido do Fabio: **4 vídeos por dia** no TikTok, às 11:30, 15:30, 18:30 e 21:00 BRT (substitui o "1 a cada 24 h" de 22/12). Mínimo de 90 min entre vídeos.
- `tiktok_studio.py` só devolve horários do **próprio dia**, para o vídeo não ir ao ar com preço antigo. `rodar_tiktok_studio.bat` usa `--max 4`: a rodada da manhã preenche o dia e a da tarde completa o que faltar.


## Atualização 25/12/2026: preço antigo falso (preço por kg/litro)
- O protetor Neutrogena nº 409 saiu com "-96% (de R$ 969,75)": era o preço por quilo da Amazon, lido como preço antigo. Agora a leitura da Amazon usa só `.basisPrice`, e `scraper.preco_antigo_confiavel` recusa desconto acima de 85% ou preço antigo igual ao preço por kg/litro. Testes em `tests/test_preco_antigo.py`.

## Atualização 26/12/2026: painel com nº, data, foto e vídeo de cada produto (pedido do Fabio)
- `site_builder.py` (`_painel_json`) publica `/painel.json` na vitrine, lido de `data/ofertas_fila.json` e `data/social_log.json`: data de entrada, foto e vídeo do YouTube de cada nº. O painel lê esse arquivo e, se ele falhar, segue mostrando os cliques.
- Produtos no painel: nº, data na vitrine, vídeo, de onde veio cada clique, aberturas da página e vendas daquele nº. Dá para ordenar.
- `/fb` = links do Facebook para a vitrine; `/o/<nº>/fb` = link direto do produto nos posts do Facebook (origem `post-facebook`). `/o/<nº>/cond` = grupo de WhatsApp do condomínio (origem `post-condominio`, mesma etiqueta de afiliado do `wa`). Cliques suspeitos de robô (rede de servidor, fora do Brasil, sem idioma, repetidos em 2 s ou pré-carregados pelo aplicativo) ficam na coluna `cliques.suspeito` e fora dos totais do painel e do `/stats`; nunca gravar IP.

## Atualização 29/12/2026: Shopee pela API oficial de afiliados (pedido do Fabio)
- A Shopee devolve página em branco para o navegador automático. Não tentar contornar: `auto_abastecer_fila.py` usa só a **Shopee Affiliate Open API** (`shopee_api.py`, query `productOfferV2`), também para conferir ofertas da Shopee vindas do Pelando e do HardMOB.
- Chaves `SHOPEE_APP_ID` e `SHOPEE_APP_SECRET` só no `.env` (nunca no repositório). Sem elas, a rodada avisa e segue com as outras lojas.
- Regras: mais vendidos primeiro; mínimo de 100 vendas; desconto a partir de 30%, ou 15% com 1.000 vendas ou mais; nenhum tipo de produto das últimas 10 ofertas nem dois iguais na rodada.
- Anúncio em que o preço varia mais de 5% entre as opções (cor, tamanho) fica de fora, porque o preço do vídeo não valeria para todas.
- A API não informa o preço antigo: `original_price` é calculado com o preço atual e o percentual de desconto da própria Shopee.
- Testes em `tests/test_shopee_api.py`.

## Atualização 31/12/2026: "Mais clicados da semana" na vitrine (pedido do Fabio)
- Primeira faixa da home: até 6 produtos mais clicados nos últimos 7 dias, na ordem do painel (sem cliques suspeitos nem do botão do grupo; mínimo de 2 cliques por produto e 3 produtos na faixa).
- `GET /mais-clicados` do painel é público e devolve só os nº em ordem, nunca as quantidades. A vitrine lê isso a cada publicação (`click_analytics.fetch_top_clicked`); se o painel falhar, a faixa some e o resto sai normal.

## Atualização 01/01/2027: nunca publicar de madrugada (pedido do Fabio)
- Regra fixa: **nunca publicar no WhatsApp nem no Telegram durante a madrugada (23:00 às 06:30 BRT)**.
- `whatsapp_channel.py` e `repostar_mais_clicados.py` bloqueiam envios reais nessa janela (`is_madrugada_brt`) e encerram sem erro, deixando as ofertas pendentes para o primeiro horário da manhã (06:30+). Agentes também não devem disparar publicações manuais de madrugada.
