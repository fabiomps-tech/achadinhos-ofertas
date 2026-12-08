# TikTok: envio automático como rascunho (API oficial)

O agente envia o vídeo para as **notificações do app do TikTok**. Você abre o rascunho, cola a legenda (do `.txt` ao lado do vídeo), escolhe um som se quiser, marca "conteúdo gerado por IA" quando for o caso, e publica.

## Cadastro (uma vez, ~10 minutos)

1. Entre em https://developers.tiktok.com com a conta do TikTok e clique em **Manage apps > Connect an app**.
2. Preencha nome, ícone, categoria e descrição. Em **Platforms**, marque **Desktop**.
3. Em **Add products**, adicione:
   - **Login Kit**: em *Redirect URI*, cadastre exatamente `http://localhost:3455/callback/`
   - **Content Posting API**: ative o envio por upload (**Upload**). Não precisa ligar o *Direct Post* agora.
4. Em **Scopes**, confirme `user.info.basic` e `video.upload`.
5. Envie o app para revisão (**Submit for review**). Enquanto não for aprovado, adicione sua conta em **Sandbox > Target users** para testar.
6. Copie **Client key** e **Client secret** para o `.env`:
   ```
   TIKTOK_CLIENT_KEY=...
   TIKTOK_CLIENT_SECRET=...
   ```

## Uso

Autorizar a conta (abre o navegador; aceite as permissões):
```
python main.py --auth-tiktok
```

Enviar um vídeo como rascunho:
```
python main.py --upload-tiktok output\tiktok_prontos\bf_check_echo-dot.mp4
```
A legenda (`.txt` com o mesmo nome) é mostrada no terminal para você colar no app.

Ver se o rascunho foi entregue ou publicado:
```
python main.py --tiktok-status <publish_id>
```

Depois de autorizado, o `--publish-shorts` também envia o TikTok como rascunho automaticamente. Se a API falhar, o vídeo continua indo para `output/tiktok_prontos/`.

## Limites do TikTok

- No máximo **5 rascunhos pendentes a cada 24h**. Publique ou descarte os rascunhos no app para liberar espaço.
- 6 envios por minuto.
- O token renova sozinho por até 180 dias. Depois disso, rode `--auth-tiktok` de novo.

## Publicação 100% automática (opcional, depois)

Exige o scope `video.publish` e a **auditoria** do app pelo TikTok. Sem auditoria, posts diretos saem só como **privados**. Quando o app for auditado, dá para acrescentar o modo *Direct Post* ao `tiktok_client.py`.
