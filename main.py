"""Ponto de entrada CLI do Agente Autônomo de Ofertas."""

from __future__ import annotations

import argparse
import os
import sys

from agent import AffiliateAgent
from config import Settings


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Agente Autônomo de Ofertas com Links de Afiliado para Telegram."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--demo",
        action="store_true",
        help="Executa uma simulação completa com ofertas de exemplo (não precisa de chaves).",
    )
    mode.add_argument(
        "--once",
        action="store_true",
        help="Executa 1 ciclo real de garimpo e publicação (respeita DRY_RUN no .env).",
    )
    mode.add_argument(
        "--daemon",
        action="store_true",
        help="Roda continuamente: posta ofertas no canal e atende pedidos no bot.",
    )
    mode.add_argument(
        "--search",
        type=str,
        metavar="PRODUTO",
        help="Testa a busca sob demanda de um produto e exibe os links de afiliado gerados.",
    )
    mode.add_argument(
        "--post-welcome",
        action="store_true",
        help="Publica uma mensagem real de boas-vindas no canal do Telegram para validar a conexão.",
    )
    mode.add_argument(
        "--test-bluesky",
        action="store_true",
        help="Publica 1 post de apresentação com link do canal e vitrine no Bluesky.",
    )
    mode.add_argument(
        "--generate-media",
        type=int,
        nargs="?",
        const=5,
        metavar="QTD",
        help="Gera cards verticais (PNG) e vídeos curtos (MP4) para YouTube Shorts/TikTok a partir da fila.",
    )
    mode.add_argument(
        "--post-top5",
        action="store_true",
        help="Publica o resumo 'Top 5 Maiores Descontos de Hoje' no Telegram e no Bluesky.",
    )
    mode.add_argument(
        "--new-viral-episode",
        type=str,
        nargs="?",
        const="",
        metavar="TEMA",
        help="Gera um novo pacote de episódio da Série do Gatinho das Ofertas (roteiro + prompts Flow/Publicação).",
    )
    mode.add_argument(
        "--render-viral-episode",
        type=str,
        metavar="PASTA",
        help="Renderiza o vídeo viral final (MP4 com legendas dinâmicas, voz e trilha) a partir da pasta do episódio.",
    )
    mode.add_argument(
        "--export-whatsapp",
        type=int,
        nargs="?",
        const=5,
        metavar="QTD",
        help="Exporta as melhores ofertas formatadas para WhatsApp em output/posts_whatsapp.txt.",
    )
    mode.add_argument(
        "--send-whatsapp-admin",
        type=int,
        nargs="?",
        const=3,
        metavar="QTD",
        help="Gera ofertas prontas para WhatsApp e envia no Telegram privado do admin (TELEGRAM_ADMIN_ID).",
    )
    mode.add_argument(
        "--export-whatsapp-new",
        type=int,
        nargs="?",
        const=8,
        metavar="MAX",
        help="Exporta apenas ofertas novas da vitrine ainda não enviadas ao WhatsApp (sem repetir).",
    )
    mode.add_argument(
        "--send-video",
        nargs="+",
        metavar="ARG",
        help="Publica MP4 no Telegram: MP4_PATH TITULO URL [PRECO] [DESCONTO_%%].",
    )
    mode.add_argument(
        "--make-hybrid-short",
        nargs=4,
        metavar=("CLIPE_PRODUTO_MP4", "TITULO", "PRECO", "LOJA"),
        help="Monta vídeo híbrido 9:16 (Gatinho 2,8s + vídeo do produto funcionando + voz + legendas).",
    )
    mode.add_argument(
        "--auth-youtube",
        action="store_true",
        help="Autoriza a conta do YouTube via OAuth 2.0 (usa youtube_client_secrets.json) e salva o token local.",
    )
    mode.add_argument(
        "--upload-youtube",
        nargs=3,
        metavar=("MP4_PATH", "TITULO", "DESCRICAO"),
        help="Sobe automaticamente um YouTube Short via YouTube Data API v3 (sem navegador).",
    )
    mode.add_argument(
        "--publish-shorts",
        type=int,
        nargs="?",
        const=3,
        metavar="QTD",
        help="Gera Shorts 9:16 inéditos, agenda no YouTube nos horários de pico, envia no Telegram, Instagram e TikTok.",
    )
    mode.add_argument(
        "--publish-instagram",
        nargs=2,
        metavar=("MP4_PATH", "LEGENDA"),
        help="Publica um Reel diretamente no Instagram via Meta Graph API oficial.",
    )
    mode.add_argument(
        "--publish-instagram-pending",
        type=int,
        nargs="?",
        const=2,
        metavar="QTD",
        help="Publica no Instagram Reels até QTD vídeos recentes já gerados que ainda não foram postados no Instagram.",
    )
    mode.add_argument(
        "--build-top5-video",
        action="store_true",
        help="Gera vídeo longo horizontal 16:9 'Top 5 Achadinhos da Semana' + thumbnail + descrição com capítulos.",
    )
    parser.add_argument(
        "--upload-top5",
        action="store_true",
        help="Com --build-top5-video, sobe o vídeo longo automaticamente para o YouTube.",
    )
    parser.add_argument(
        "--max-instagram",
        type=int,
        default=None,
        metavar="QTD",
        help="Com --publish-shorts, limita quantos Reels sobem no Instagram nesta execução (o restante fica na fila).",
    )
    parser.add_argument(
        "--publish-now",
        action="store_true",
        help="Com --publish-shorts, publica no YouTube Shorts imediatamente (sem agendar).",
    )
    parser.add_argument(
        "--require-chart",
        action="store_true",
        help="Com --publish-shorts, publica apenas ofertas que tenham gráfico real de histórico de preço (Zoom/Buscapé).",
    )
    mode.add_argument(
        "--auth-tiktok",
        action="store_true",
        help="Autoriza a conta do TikTok (API oficial, OAuth no navegador) e salva tiktok_token.json.",
    )
    mode.add_argument(
        "--upload-tiktok",
        nargs="+",
        metavar="ARG",
        help="Envia um MP4 como RASCUNHO para o app do TikTok: MP4_PATH [ARQUIVO_LEGENDA_TXT] [DEAL_ID].",
    )
    mode.add_argument(
        "--tiktok-status",
        type=str,
        metavar="PUBLISH_ID",
        help="Consulta o status de um envio ao TikTok (rascunho entregue, publicado ou falhou).",
    )
    mode.add_argument(
        "--bf-check",
        type=int,
        nargs="?",
        const=3,
        metavar="QTD",
        help="Formato 'Black Friday REAL ou FALSA?': checa as ofertas da fila contra o histórico de preços "
        "do robô e gera até QTD vídeos (só para ofertas com histórico suficiente).",
    )
    mode.add_argument(
        "--bf-check-json",
        type=str,
        metavar="ARQUIVO_JSON",
        help="Gera 1 vídeo 'REAL ou FALSA?' com histórico externo informado em JSON "
        "(ver exemplos/bf_check_exemplo.json).",
    )
    parser.add_argument(
        "--no-bf-check",
        action="store_true",
        help="Com --publish-shorts, desliga o formato 'Black Friday REAL ou FALSA?' e usa o video normal de achadinhos.",
    )
    parser.add_argument(
        "--static-card",
        action="store_true",
        help="Com --generate-media ou --publish-shorts, usa o modo legado de zoom em card estático.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    # Trava do PC: com NUVEM_ATIVA.flag, quem publica Shorts é só o GitHub Actions
    flag = os.path.join(os.path.dirname(os.path.abspath(__file__)), "NUVEM_ATIVA.flag")
    if os.name == "nt" and args.publish_shorts is not None and os.path.exists(flag):
        print("[TRAVA] Shorts publicados pela nuvem. Para voltar ao PC, apague NUVEM_ATIVA.flag.")
        return 0

    settings = Settings.from_env()
    agent = AffiliateAgent(settings)

    if args.demo:
        deals = agent.run_cycle(demo=True)
        print(f"[DEMO] {len(deals)} oferta(s) processada(s) com sucesso!")
        for d in deals:
            print(f" - {d.title} | -{d.discount_percent}% | {d.affiliate_url}")
        print(f"\nArquivos gerados em: {settings.output_dir}")
        print(" - preview_ofertas.md (como os posts ficam no Telegram)")
        print(" - posts_atracao.md (roteiros prontos para atrair público no TikTok/Reels/Shorts)")
        return 0

    if args.once:
        deals = agent.run_cycle(demo=False)
        mode_label = "SIMULAÇÃO (DRY_RUN=true)" if settings.dry_run else "PUBLICAÇÃO REAL"
        print(f"[{mode_label}] {len(deals)} oferta(s) processada(s).")
        for d in deals:
            print(f" - {d.title} | -{d.discount_percent}% | {d.affiliate_url}")
        return 0

    if args.search:
        deals = agent.search_for_user(args.search, limit=3)
        if not deals:
            print(f"Nenhuma oferta encontrada para '{args.search}'.")
            return 0
        print(f"Top {len(deals)} oferta(s) para '{args.search}':")
        for d in deals:
            print(f" - {d.title} | R$ {d.price:.2f} (-{d.discount_percent}%) | {d.affiliate_url}")
        return 0

    if args.post_welcome:
        if not settings.telegram_bot_token or not settings.telegram_channel_id:
            print("Erro: configure TELEGRAM_BOT_TOKEN e TELEGRAM_CHANNEL_ID no .env.")
            return 1
        welcome_post = (
            "🔥 <b>Bem-vindo ao Achadinhos e Ofertas Relâmpago!</b>\n\n"
            "Aqui você recebe diariamente as melhores promoções da <b>Amazon</b> e do "
            "<b>Mercado Livre</b> selecionadas automaticamente.\n\n"
            "💡 <i>Ative as notificações do canal para não perder descontos relâmpago!</i>"
        )
        agent.telegram.send_message(
            settings.telegram_channel_id,
            welcome_post,
            button_text="🔎 Pedir Oferta ao Bot",
            button_url="https://t.me/agente_ofertas_br_bot",
        )
        print(f"[OK] Mensagem de boas-vindas publicada em {settings.telegram_channel_id}!")
        return 0

    if args.test_bluesky:
        if not agent.bluesky.enabled:
            print("Erro: configure BLUESKY_HANDLE e BLUESKY_APP_PASSWORD no .env.")
            return 1
        intro = (
            "🔥 Chegamos no Bluesky!\n\n"
            "Todos os dias publicamos achadinhos e descontos reais de até 60% OFF na Amazon e Mercado Livre.\n\n"
            f"📢 Canal grátis no Telegram: {settings.channel_invite_link}\n"
            f"🌐 Vitrine: {settings.site_url}\n"
            "#ofertas #promocao #achadinhos #blackfriday"
        )
        res = agent.bluesky.post_text(
            intro,
            embed_url=settings.site_url,
            embed_title="Achadinhos e Ofertas Relâmpago — Promoções Amazon e Mercado Livre",
            embed_description="20+ ofertas verificadas com desconto real. Entre grátis no canal do Telegram!",
        )
        print(f"[OK] Post publicado no Bluesky (@{settings.bluesky_handle})! URI: {res.get('uri')}")
        return 0

    if args.generate_media is not None:
        from media_generator import MediaGenerator

        deals = agent.hunter.load_queue_deals()
        if not deals:
            deals = agent.hunter.demo_deals()
        deals.sort(key=lambda d: d.discount_percent, reverse=True)
        gen = MediaGenerator(settings)
        generated = gen.generate_batch(
            deals,
            limit=max(1, args.generate_media),
            make_video=True,
            dynamic=not args.static_card,
        )
        mode_str = "card estático" if args.static_card else "dinâmico 3 atos (30fps + SFX)"
        print(f"[OK] {len(generated)} kit(s) de mídia gerado(s) [{mode_str}]!")
        for card_p, vid_p in generated:
            print(f" - Card: {card_p.name} | Vídeo: {vid_p.name if vid_p else 'N/A'}")
        print(f"Legendas prontas em: {gen.shorts_dir / 'legendas.md'}")
        return 0

    if args.post_top5:
        top = agent.publish_top5_digest(limit=5)
        mode_label = "SIMULAÇÃO (DRY_RUN=true)" if settings.dry_run else "PUBLICADO NO TELEGRAM + BLUESKY"
        print(f"[{mode_label}] Top {len(top)} descontos do dia:")
        for i, d in enumerate(top, start=1):
            print(f" {i}. {d.title} (-{d.discount_percent}%) | {d.affiliate_url}")
        return 0

    if args.new_viral_episode is not None:
        from viral_studio import ViralStudio

        studio = ViralStudio(settings)
        ep, ep_dir = studio.create_episode_pack(theme=args.new_viral_episode or None)
        print(f"[OK] Episódio {ep.episode_number} criado: {ep.theme}")
        print(f" - Pasta: {ep_dir}")
        print(f" - Prompt Google Flow: {ep_dir / 'prompt_claude_flow.txt'}")
        print(f" - Prompt Publicação:  {ep_dir / 'prompt_claude_publicar.txt'}")
        return 0

    if args.render_viral_episode:
        from pathlib import Path
        from media_generator import MediaGenerator

        gen = MediaGenerator(settings)
        out_mp4 = gen.render_episode_folder(Path(args.render_viral_episode))
        print(f"[OK] Vídeo viral renderizado: {out_mp4} ({out_mp4.stat().st_size // 1024} KB)")
        return 0

    if args.export_whatsapp is not None:
        out_txt, blocks, _ = agent.export_whatsapp_pack(limit=max(1, args.export_whatsapp), send_to_admin=False)
        print(f"[OK] {len(blocks)} oferta(s) formatada(s) para WhatsApp em: {out_txt}")
        return 0

    if args.send_whatsapp_admin is not None:
        out_txt, blocks, sent = agent.export_whatsapp_pack(
            limit=max(1, args.send_whatsapp_admin), send_to_admin=True
        )
        if sent:
            print(f"[OK] {len(blocks)} oferta(s) de WhatsApp enviadas ao TELEGRAM_ADMIN_ID e salvas em: {out_txt}")
        else:
            print(
                f"[AVISO] {len(blocks)} oferta(s) salvas em {out_txt}, mas TELEGRAM_ADMIN_ID não está configurado no .env."
            )
        return 0

    if args.export_whatsapp_new is not None:
        out_txt, blocks = agent.export_new_whatsapp_posts(max_items=max(1, args.export_whatsapp_new))
        if not blocks:
            print("[OK] Nenhuma oferta nova na vitrine desde a última rodada do WhatsApp.")
            return 0
        print(f"[OK] {len(blocks)} nova(s) oferta(s) pronta(s) para WhatsApp em: {out_txt}\n")
        for idx, blk in enumerate(blocks, start=1):
            print(f"--- OFERTA {idx} ---")
            print(blk)
            print()
        return 0

    if args.send_video:
        import re
        import urllib.parse
        from pathlib import Path
        from agent import BOT_SEARCH_BUTTON
        from copywriter import format_brl

        if len(args.send_video) < 3:
            parser.error("--send-video exige ao menos: MP4_PATH TITULO URL [PRECO] [DESCONTO]")

        mp4_path = Path(args.send_video[0])
        title = args.send_video[1]
        raw_url = args.send_video[2]
        price = 0.0
        discount = 0

        if len(args.send_video) >= 4:
            try:
                price = float(args.send_video[3].replace("R$", "").replace(",", ".").strip())
            except ValueError:
                price = 0.0
        else:
            m_price = re.search(r"R\$\s*([\d.]+(?:,\d{2})?)", title)
            if m_price:
                try:
                    price = float(m_price.group(1).replace(".", "").replace(",", "."))
                except ValueError:
                    price = 0.0

        if len(args.send_video) >= 5:
            try:
                discount = int(re.sub(r"[^0-9]", "", args.send_video[4]) or 0)
            except ValueError:
                discount = 0
        else:
            m_disc = re.search(r"-?(\d{1,2})\s*%", title)
            if m_disc:
                discount = int(m_disc.group(1))

        conv = agent.converter.convert(raw_url, channel="telegram")
        price_line = ""
        if price > 0 and discount > 0:
            est_orig = price / max(0.05, 1.0 - discount / 100.0)
            savings = est_orig - price
            price_line = (
                f"✅ <b>Por: {format_brl(price)}</b> (<b>-{discount}% OFF</b>"
                + (f" • Economia aprox. de {format_brl(savings)}" if savings > 1 else "")
                + ")\n"
            )
            cta_text = f"🛒 Comprar por {format_brl(price)} (-{discount}% OFF)"
        elif price > 0:
            price_line = f"✅ <b>Por: {format_brl(price)}</b>\n"
            cta_text = f"🛒 Comprar por {format_brl(price)}"
        else:
            cta_text = "🛒 Ver Oferta"

        caption = (
            f"🔥 <b>{title}</b>\n\n"
            f"{price_line}"
            f"🏬 Loja: {conv.store}\n"
            f'🛒 <a href="{conv.affiliate_url}"><b>PEGAR OFERTA AGORA</b></a>\n\n'
            "⚡ <i>Preço sujeito a alteração a qualquer momento.</i>"
        )
        share_url = "https://t.me/share/url?" + urllib.parse.urlencode(
            {"url": settings.channel_invite_link, "text": f"🔥 Olha esse achadinho: {title}!"}
        )
        agent.telegram.send_video(
            settings.telegram_channel_id,
            mp4_path,
            caption,
            button_text=cta_text,
            button_url=conv.affiliate_url,
            extra_buttons=[("📤 Enviar p/ Amigo", share_url)],
            second_row_buttons=[BOT_SEARCH_BUTTON],
        )
        print(f"[OK] Vídeo publicado no Telegram ({settings.telegram_channel_id}) com link {conv.affiliate_url}")
        return 0

    if args.make_hybrid_short:
        from pathlib import Path
        from media_generator import MediaGenerator

        clip_path = Path(args.make_hybrid_short[0])
        title = args.make_hybrid_short[1]
        price = float(args.make_hybrid_short[2].replace("R$", "").replace(",", ".").strip())
        store = args.make_hybrid_short[3]
        gen = MediaGenerator(settings)
        out_mp4 = gen.build_hybrid_product_short(clip_path, title=title, price=price, store=store)
        print(f"[OK] Vídeo híbrido gerado: {out_mp4} ({out_mp4.stat().st_size // 1024} KB)")
        return 0

    if args.auth_youtube:
        from youtube_client import YouTubeUploader

        uploader = YouTubeUploader(settings.db_path.parent)
        tok = uploader.authenticate()
        print(f"[OK] YouTube autorizado com sucesso! Token salvo em: {tok}")
        return 0

    if args.upload_youtube:
        from pathlib import Path
        from youtube_client import YouTubeUploader

        uploader = YouTubeUploader(settings.db_path.parent)
        url = uploader.upload_short(
            video_path=Path(args.upload_youtube[0]),
            title=args.upload_youtube[1],
            description=args.upload_youtube[2],
        )
        print(f"[OK] YouTube Short publicado automaticamente: {url}")
        return 0

    if args.publish_shorts is not None:
        results = agent.publish_shorts_pipeline(
            limit=max(1, args.publish_shorts),
            static_card=args.static_card,
            max_instagram_per_run=args.max_instagram,
            publish_now=args.publish_now,
            require_chart=args.require_chart,
            bf_check=not args.no_bf_check,
        )
        mode_label = "SIMULAÇÃO (DRY_RUN=true)" if settings.dry_run else "PUBLICAÇÃO AUTOMÁTICA"
        print(f"[{mode_label}] {len(results)} Short(s) processado(s):")
        for item in results:
            print(
                f" - {item['title']} | YT: {item['youtube_status']} ({item['scheduled_for']})"
                f" | TG: {item['telegram_status']} | IG: {item.get('instagram_status', 'n/a')}"
                f" | TikTok: {item['tiktok_status']}"
            )
            if item["youtube_url"]:
                print(f"   YouTube:   {item['youtube_url']}")
            if item.get("instagram_target"):
                print(f"   Instagram: {item['instagram_target']}")
            if item["tiktok_target"]:
                print(f"   TikTok:    {item['tiktok_target']}")
        return 0

    if args.publish_instagram:
        from pathlib import Path

        if not agent.instagram.enabled:
            print("Erro: configure INSTAGRAM_ACCESS_TOKEN e INSTAGRAM_ACCOUNT_ID no .env.")
            return 1
        reel_url = agent.instagram.publish_reel(
            video_path=Path(args.publish_instagram[0]),
            caption=args.publish_instagram[1],
        )
        print(f"[OK] Reel publicado automaticamente no Instagram: {reel_url}")
        return 0

    if args.publish_instagram_pending is not None:
        res = agent.publish_pending_instagram_reels(limit=max(1, args.publish_instagram_pending))
        print(f"[Instagram] {len(res)} Reel(s) pendente(s) processado(s):")
        for item in res:
            print(f" - {item['deal_id']} | {item['status']} | {item['url'] or item['video_path']}")
        return 0

    if args.build_top5_video:
        from top5_video import build_top5_youtube_video
        from youtube_client import YouTubeUploader

        pack = build_top5_youtube_video(settings)
        print(f"[OK] Vídeo longo 16:9 gerado: {pack['video_path']}")
        print(f" - Thumbnail: {pack['thumbnail_path']}")
        print(f" - Descrição + capítulos: {pack['description_path']}")
        if args.upload_top5 and not settings.dry_run:
            uploader = YouTubeUploader(settings.db_path.parent)
            url = uploader.upload_short(
                video_path=pack["video_path"],
                title=str(pack["title"]),
                description=str(pack["description"]),
                tags=["achadinhos", "ofertas", "promocao", "amazon", "mercadolivre", "shopee", "top5"],
                privacy_status="public",
            )
            print(f"[OK] Vídeo longo publicado no YouTube: {url.replace('/shorts/', '/watch?v=')}")
        return 0

    if args.auth_tiktok or args.upload_tiktok or args.tiktok_status:
        from pathlib import Path

        from tiktok_client import TikTokUploader

        tt = TikTokUploader(
            settings.db_path.parent,
            settings.tiktok_client_key,
            settings.tiktok_client_secret,
            redirect_port=settings.tiktok_redirect_port,
        )
        if not tt.is_configured():
            print("Erro: preencha TIKTOK_CLIENT_KEY e TIKTOK_CLIENT_SECRET no .env (veja TIKTOK_API.md).")
            return 1

        if args.auth_tiktok:
            print(f"[OK] TikTok autorizado! Token salvo em: {tt.authenticate()}")
            return 0

        if args.tiktok_status:
            data = tt.fetch_status(args.tiktok_status)
            print(f"[TikTok] status={data.get('status')} fail_reason={data.get('fail_reason', '')}")
            return 0

        mp4 = Path(args.upload_tiktok[0])
        caption_file = Path(args.upload_tiktok[1]) if len(args.upload_tiktok) >= 2 else mp4.with_suffix(".txt")
        deal_id = args.upload_tiktok[2] if len(args.upload_tiktok) >= 3 else f"manual_{mp4.stem}"
        if agent.db.is_video_published(deal_id, "tiktok"):
            print(f"Já enviado ao TikTok antes (deal_id={deal_id}). Nada feito.")
            return 1
        if settings.dry_run:
            print(f"[SIMULAÇÃO (DRY_RUN=true)] Enviaria {mp4} como rascunho ao TikTok.")
            return 0
        publish_id = tt.upload_draft(mp4)
        agent.db.mark_video_published(deal_id, "tiktok", str(mp4), remote_url=f"tiktok_inbox:{publish_id}")
        print(f"[OK] Rascunho enviado ao TikTok (publish_id={publish_id}).")
        print("   Abra o app do TikTok > notificações, toque no rascunho e publique.")
        if caption_file.exists():
            print("   Legenda para colar no app:\n")
            print(caption_file.read_text(encoding="utf-8").strip())
        return 0

    if args.bf_check is not None or args.bf_check_json:
        from pathlib import Path

        from bf_video import BlackFridayCheckVideo, build_post_texts
        from media_generator import MediaGenerator
        from price_check import evaluate_discount, fetch_zoom_buscape_history, load_manual_check, product_key

        bf = BlackFridayCheckVideo(MediaGenerator(settings))

        def _render(deal, verdict, history, source, note: str = "") -> None:
            out = bf.render(deal, verdict, history, source)
            texts = build_post_texts(deal, verdict, settings.site_url, source)
            if note:
                texts["descricao"] = texts["descricao"].replace("\n\n", f"\nObs.: {note}\n\n", 1)
            txt = out.with_suffix(".txt")
            txt.write_text(f"TÍTULO:\n{texts['titulo']}\n\nDESCRIÇÃO:\n{texts['descricao']}\n", encoding="utf-8")
            print(f"[OK] {verdict.label}: {deal.title[:60]}")
            print(f"   Vídeo: {out}")
            print(f"   Título e descrição: {txt}")

        if args.bf_check_json:
            check = load_manual_check(Path(args.bf_check_json))
            verdict = evaluate_discount(check.deal.price, check.deal.original_price, check.history)
            if verdict.kind == "inconclusivo":
                print("Sem veredito: " + " ".join(verdict.reasons))
                return 1
            _render(check.deal, verdict, check.history, check.history_source, check.note)
            return 0

        deals = agent.hunter.load_queue_deals()
        agent.record_observed_prices(deals)
        deals.sort(key=lambda d: d.discount_percent, reverse=True)
        made = 0
        skipped = 0
        for deal in deals:
            if made >= max(1, args.bf_check):
                break
            pkey = product_key(deal.url)
            history, hist_source = agent.db.get_price_history_with_source(pkey)
            verdict = evaluate_discount(deal.price, deal.original_price, history)
            all_flat_local = (
                not hist_source.lower().startswith(("zoom", "buscap"))
                and len({round(p.price, 2) for p in history}) <= 1
            )
            if verdict.kind == "inconclusivo" or all_flat_local:
                ext = fetch_zoom_buscape_history(deal.title, deal.price)
                if ext is not None:
                    for pt in ext.points:
                        agent.db.record_price(
                            pkey, pt.price, None, source=ext.source, observed_at=pt.observed_at
                        )
                    ext_verdict = evaluate_discount(deal.price, deal.original_price, ext.points)
                    if ext_verdict.kind != "inconclusivo":
                        history = ext.points
                        hist_source = ext.source
                        verdict = ext_verdict
            if verdict.kind == "inconclusivo":
                skipped += 1
                continue
            _render(deal, verdict, history, hist_source)
            made += 1
        print(f"[RESUMO] {made} vídeo(s) gerado(s); {skipped} oferta(s) ainda sem histórico suficiente "
              "(o robô grava os preços a cada ciclo; o veredito exige 3 preços em 7+ dias).")
        return 0

    if args.daemon:
        agent.run_daemon()
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())

