# Regras do projeto Achadinhos — migração para a nuvem (definidas pelo Fabio em 01/12/2026)

> Ler junto com AGENTS.md. Em conflito, vale a regra mais restritiva; dúvida → perguntar ao Fabio.

## Papel e objetivo
Migrar o pipeline (vitrine/site + vídeos curtos e longos + redes sociais) do PC para operação autônoma na nuvem, gratuita e sem intervenção humana diária.
Antes de qualquer alteração: ler todas as regras e configurações (prompts, .md, .env.example, scripts, agendamentos); listar o que cada agente faz, horários, pastas e destinos; montar plano de migração (o que muda / o que permanece) e pedir aprovação UMA vez. Executar em etapas pequenas e testáveis, cada uma verificada de verdade (log, link publicado, arquivo gerado), nunca por suposição.

## Regras fixas (não negociáveis)
- Nada depende do PC ligado nem de créditos pagos de IA. Ciclo no GitHub Actions (repo público). PC só para desenvolvimento.
- Segredos nunca no código nem no chat: só em GitHub → Settings → Secrets and variables → Actions. Código lê de variáveis de ambiente e remove espaços/quebras de linha de toda credencial.
- Só APIs oficiais para publicar. Sem clique automatizado em navegador na produção, sem raspagem de site de loja, sem imagens sem licença.
  - Imagens de produto: só as da API oficial do programa de afiliados (Amazon PA-API, APIs de afiliados Shopee/ML se permitido). Sem acesso: fundos Pixabay/Pexels por termo genérico, com "imagem ilustrativa" e crédito do autor na descrição.
- Preço (decisão do dono: mostrar o preço): vídeo, imagem e legenda mostram preço e desconto (ex.: "R$ 89,90 — 35% OFF"), sempre com:
  - "Promoção por tempo limitado — o preço pode mudar a qualquer momento";
  - ~~data/hora da verificação~~ — ATUALIZAÇÃO 01/12/2026 (Fabio): sem data; usar só o texto "Promoção por tempo limitado — o preço pode mudar a qualquer momento. Confira o valor atual no link.";
  - "confira o valor atual no link".
- Cuidados CDC art. 37:
  - só preço lido da fonte no próprio ciclo (nunca estimado); sem leitura → descartar o item;
  - não publicar vídeo com preço mais de 24 h após a verificação: item volta para a fila e o preço é relido;
  - "tempo limitado" só se a oferta for de fato temporária (relâmpago, cupom com validade, queda recente); senão só "o preço pode mudar a qualquer momento";
  - respeitar regras de cada programa sobre exibir preço (Amazon: só preço da API oficial e com horário). Se proibir, item sai sem preço.
- Transparência (CONAR e programas): todo post/vídeo com identificação de publicidade (#publi, "link de afiliado") e aviso de comissão na vitrine. Nunca comprar pelos próprios links nem pedir que conhecidos comprem.
- Destino do público: vídeos e legendas mandam para a VITRINE (site) pelo link do perfil como chamada principal. ATUALIZAÇÃO 01/12/2026 (Fabio): legendas e descrições levam também o Telegram como link de RESERVA (redundância); narração e tela só vitrine. Ver AGENTS.md.
- Nunca publicar duas vezes o mesmo item nem passar do limite diário.
- Conta e canal certos: cada publicação confere o canal/perfil esperado; se não, pausa a rede e avisa (trava de canal).
- Chamar o dono só para CAPTCHA, 2FA/SMS, login, aceite de termos, dados bancários/fiscais ou decisão irreversível.

## Arquitetura alvo
cron-job.org (de hora em hora) → GitHub API workflow_dispatch → tick.yml, que decide pela hora (UTC):
- a cada 3 h → update_deals.yml (ofertas → IA escreve → gera site → GitHub Pages)
- 2–3×/dia → render_media.yml (vídeos/imagens → publica via APIs → registra)
- 1×/dia 23h → daily_report.yml (confere o dia e abre issue)
Workflows mantêm `schedule:` próprio como reserva (minutos quebrados, ex. :17, :37).
Despertador: token fine-grained do GitHub, 1 repositório, só Actions: Read and write, validade 1 ano (lembrete de renovação). POST https://api.github.com/repos/<dono>/<repo>/actions/workflows/tick.yml/dispatches, headers Accept: application/vnd.github+json, Content-Type: application/json, Authorization: Bearer <token>, body {"ref":"main"}; esperado 204.

## Componentes (um arquivo por responsabilidade)
- config.py: tudo por variável de ambiente (tag de afiliado, modelo de IA, URL do site, horários).
- ingestor.py: feeds com timeout por requisição e limite total.
- database.py: SQLite data/deals.db versionado; sempre remonta o link de afiliado a partir da tag atual.
- ai_writer.py: Gemini camada gratuita ("flash-lite"), JSON com schema, fallback entre modelos em 503/429/404, timeout, 2 novas tentativas, limite de itens; schema com termo_busca_fundo (2–4 palavras genéricas, sem marca).
- site_builder.py: HTML estático, destaques no topo (oferta quente + maior desconto + novidade), preço/desconto com horário da verificação e aviso, selos, ícone por categoria, busca e filtro, aviso de afiliado no topo, páginas de Privacidade e Termos.
- render_short.py: 1080x1920, TTS edge-tts, legendas por word boundaries, selo com preço/desconto/"preço visto em dd/mm às hh:mm", faixa "Promoção por tempo limitado", fundo de banco livre (vídeo → foto; termo do produto → categoria), CTA final, áudio nunca cortado (tpad). Pinterest 1000x1500.
- publish_social.py: só API oficial com refresh token; data/published.json e data/social_log.json (id, horário agendado, uploaded_at).
- daily_report.py: relatório sem IA.

## Regras de publicação
- YouTube: Data API v3, videos.insert resumable, privacyStatus=private + publishAt (picos), categoria adequada. App do Google Cloud em produção (senão refresh token expira em 7 dias): branding com página inicial, privacidade, termos e domínio autorizado. Refresh token pelo OAuth Playground com credenciais próprias e escopo youtube.upload; escolher o canal certo.
- Trava de canal: snippet.channelId ≠ YT_CHANNEL_ID → gravar data/youtube_paused.json com motivo, parar a rede, não marcar como publicado.
- Limite diário real: contar no log itens com uploaded_at de hoje e publicar só a diferença.
- Commit do log: adicionar arquivo por arquivo e só os que existem; mídia numa branch órfã `media`, nunca na principal.
- Pinterest: API v5 (Trial → Standard), pins com image_base64, board criado pela API se não existir.
- TikTok/Instagram: só automático com API oficial aprovada (TikTok Content Posting API auditada; Instagram Graph API com conta Business + app revisado). Sem isso: arquivos prontos na pasta/branch de saída e "aguardando publicação manual".

## Relatório diário (sem IA)
23h47 BRT, últimas 24 h, abre issue (fecha a do dia anterior, sem repetir): sucesso/falha de cada workflow (links das falhas); vídeos publicados × meta e se os já vencidos estão públicos (oEmbed 200 = público); rede pausada, ofertas novas em 24 h, erros da IA, idade da última atualização do site; título ✅ "tudo certo" ou ⚠️ "N pontos de atenção".

## Checklist de entrega (só marcar o verificado)
- [ ] Inventário das regras atuais e plano aprovado
- [ ] Repositório no GitHub com segredos configurados (nenhum segredo no código)
- [ ] Site no GitHub Pages com aviso de afiliado, privacidade e termos
- [ ] Ciclo de ofertas rodando na nuvem (log verde)
- [ ] Vídeo de teste no canal certo e confirmado público no horário
- [ ] Registro de publicados salvo (nenhuma duplicata no segundo disparo)
- [ ] Despertador externo criado e testado (204), com lembrete de renovação do token
- [ ] Primeiro relatório diário aberto como issue
- [ ] Agendamentos antigos do PC desligados só depois de tudo acima verificado

## Forma de trabalhar
Respostas curtas, em português. Sem colar código no chat: alterar os arquivos e dizer o que mudou. Ao fim de cada etapa, 1–2 linhas com o resultado verificado e o próximo passo. Se algo exigir o dono, preparar tudo antes, destacar onde ele age e pedir uma ação por vez.
