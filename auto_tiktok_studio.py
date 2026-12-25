"""Automação local (Playwright) para agendar vídeos prontos no TikTok Studio.

Usa os vídeos já renderizados pelo GitHub Actions (branch `media`, pasta `output/tiktok_prontos`)
e o módulo tiktok_studio.py para escolher horários livres e registrar o log.

Exemplos:
    python auto_tiktok_studio.py --login
    python auto_tiktok_studio.py --fetch-media --dry-run
    python auto_tiktok_studio.py --fetch-media --max 4
    python auto_tiktok_studio.py --fetch-media --max 4 --push
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from playwright.sync_api import Locator, Page

import tiktok_studio as ts
from browser_local import interactive_login, is_captcha_or_challenge, open_browser_context

ROOT = Path(__file__).resolve().parent
DEBUG_DIR = ROOT / "output" / "debug_tiktok"
UPLOAD_URL = "https://www.tiktok.com/tiktokstudio/upload"


def fetch_media_branch() -> bool:
    """Baixa output/tiktok_prontos e output/_index.json do branch origin/media sem tocar na main."""
    print("Buscando vídeos prontos no branch origin/media...")
    r1 = subprocess.run(
        ["git", "fetch", "--depth=1", "origin", "media"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if r1.returncode != 0:
        print(f"[ERRO] git fetch origin media falhou: {r1.stderr.strip()}")
        return False
    r2 = subprocess.run(
        ["git", "checkout", "FETCH_HEAD", "--", "output/tiktok_prontos", "output/_index.json"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if r2.returncode != 0:
        print(f"[ERRO] git checkout FETCH_HEAD falhou: {r2.stderr.strip()}")
        return False
    # Mantém os arquivos no disco mas fora da staging area do git
    subprocess.run(["git", "reset", "-q", "HEAD", "--", "output"], cwd=ROOT, check=False)
    return True


def _save_debug(page: Page, slug: str, step: str) -> Path:
    DEBUG_DIR.mkdir(parents=True, exist_ok=True)
    shot = DEBUG_DIR / f"{slug}_{step}.png"
    try:
        page.screenshot(path=str(shot), full_page=True)
    except Exception:
        pass
    return shot


def _check_logged_in(page: Page) -> tuple[bool, str]:
    # Aguarda redirecionamento JS do TikTok Studio caso a sessão esteja deslogada
    for _ in range(5):
        url = (page.url or "").lower()
        if "/login" in url or "login?" in url:
            return False, "sessão do TikTok expirada — rode: python browser_local.py --login"
        if page.locator('input[type="file"]').count() > 0:
            break
        page.wait_for_timeout(1000)
    url = (page.url or "").lower()
    if "/login" in url or "login?" in url:
        return False, "sessão do TikTok expirada — rode: python browser_local.py --login"
    if is_captcha_or_challenge(page):
        return False, "TikTok exibiu CAPTCHA/verificação humana — interrompido"
    return True, ""


def _toggle_switch_near_text(page: Page, labels: tuple[str, ...], *, checkbox_ok: bool = False) -> bool:
    """Procura uma seção com um dos textos informados e ativa o switch (ou checkbox) se estiver desligado."""
    sel_xpath = ".//*[@role='switch'] or .//input[@type='checkbox']" if checkbox_ok else ".//*[@role='switch']"
    sel_css = '[role="switch"], input[type="checkbox"]' if checkbox_ok else '[role="switch"]'
    for label in labels:
        try:
            text_loc = page.get_by_text(label, exact=False).first
            if not text_loc.count():
                continue
            text_loc.scroll_into_view_if_needed(timeout=4000)
            container = text_loc.locator(f"xpath=ancestor::*[{sel_xpath}][1]")
            if not container.count():
                continue
            switch = container.locator(sel_css).first
            if not switch.count():
                continue
            checked = (
                switch.get_attribute("aria-checked") == "true"
                or (switch.evaluate("el => Boolean(el.checked)") if switch.count() else False)
            )
            if not checked:
                switch.click(force=True)
                page.wait_for_timeout(800)
            return True
        except Exception:
            continue
    return False


def _click_first_visible(locator_candidates: list[Locator], timeout: int = 4000) -> bool:
    for loc in locator_candidates:
        try:
            if loc.count() and loc.first.is_visible():
                loc.first.click(timeout=timeout)
                return True
        except Exception:
            continue
    return False


def _dismiss_popups(page: Page) -> None:
    """Fecha popups/tours de novidade (ex: react-joyride 'Entendi') que bloqueiam cliques."""
    for _ in range(3):
        closed = _click_first_visible([
            page.locator('#react-joyride-portal button:has-text("Entendi")'),
            page.locator('#react-joyride-portal button:has-text("Got it")'),
            page.locator('#react-joyride-portal button:has-text("Pular")'),
            page.locator('#react-joyride-portal button:has-text("Skip")'),
            page.locator('#react-joyride-portal button'),
            page.locator('button:has-text("Entendi")'),
            page.locator('button:has-text("Agora não")'),
        ], timeout=2000)
        if not closed:
            break
        page.wait_for_timeout(600)


def _configure_disclosures(page: Page) -> None:
    """Nao ativa 'Conteudo de marca / Parceria paga' (evita 0 views em links de afiliado).

    A transparencia de afiliado segue na legenda via #publi.
    O selo 'Conteudo gerado por IA' so e ativado se TIKTOK_MARK_AI=1.
    """
    import os
    if os.getenv("TIKTOK_MARK_AI", "0").strip() != "1":
        return
    _click_first_visible([
        page.get_by_text("Exibir mais", exact=False),
        page.get_by_text("Mostrar mais", exact=False),
        page.get_by_text("Show more", exact=False),
    ])
    page.wait_for_timeout(1000)
    _toggle_switch_near_text(
        page,
        ("Conteudo gerado por IA", "Conteúdo gerado por IA", "AI-generated content"),
    )


def _configure_schedule(page: Page, iso_brt: str) -> tuple[bool, str]:
    """Seleciona a opção Agendar e define data e hora (formato ISO com -03:00)."""
    dt = datetime.fromisoformat(iso_brt)
    target_date_str = dt.strftime("%Y-%m-%d")
    target_hour = dt.strftime("%H")
    target_min = dt.strftime("%M")

    # Seleciona rádio/botão "Programar" / "Agendar" / "Schedule"
    clicked = _click_first_visible([
        page.locator('label:has-text("Programar")'),
        page.get_by_text("Programar", exact=True),
        page.locator('label:has-text("Agendar")'),
        page.locator('input[type="radio"][value="schedule"]'),
        page.get_by_text("Agendar", exact=True),
        page.locator('label:has-text("Schedule")'),
        page.get_by_text("Schedule", exact=True),
    ])
    if not clicked:
        return False, "não encontrou opção 'Programar / Agendar / Schedule'"
    page.wait_for_timeout(1200)

    # Aceita aviso "Permitir agendamento" / "Allow" se aparecer na primeira vez
    _click_first_visible([
        page.locator('button:has-text("Permitir")'),
        page.locator('button:has-text("Allow")'),
    ])
    page.wait_for_timeout(600)

    # Tenta preencher data e hora nos dropdowns/inputs do TikTok Studio
    try:
        date_set = False
        time_set = False

        # 1. Data: texto tipo "18 de dez de 2026" ou "YYYY-MM-DD"
        date_trigger = page.get_by_text(
            re.compile(r"^\s*(\d{1,2}\s+de\s+[a-z]{3}|\d{4}-\d{2}-\d{2}|[A-Z][a-z]{2}\s+\d{1,2})", re.I)
        ).first
        if date_trigger.count() and date_trigger.is_visible():
            cur_date_txt = (date_trigger.inner_text(timeout=1500) or "").strip()
            day_prefix = re.match(r"^0?(\d{1,2})\b", cur_date_txt)
            if day_prefix and int(day_prefix.group(1)) == dt.day:
                date_set = True
            else:
                date_trigger.click()
                page.wait_for_timeout(600)
                day_num = str(dt.day)
                page.locator(
                    f'[class*="calendar"] span:text-is("{day_num}"), '
                    f'[role="gridcell"]:text-is("{day_num}"), '
                    f'span.day:text-is("{day_num}")'
                ).first.click(timeout=4000)
                page.wait_for_timeout(500)
                date_set = True

        # 2. Hora: botão/div/input com texto exato "HH:MM" (ex: "08:45")
        time_trigger = page.locator("button, div[role='button'], div[class*='time'], span, input").filter(
            has_text=re.compile(r"^\s*\d{2}:\d{2}\s*$")
        ).first
        if time_trigger.count() and time_trigger.is_visible():
            cur_time_txt = (time_trigger.inner_text(timeout=1500) or "").strip()
            if cur_time_txt == f"{target_hour}:{target_min}":
                time_set = True
            else:
                time_trigger.click()
                page.wait_for_timeout(700)
                # Seleciona hora na primeira coluna e minuto na segunda coluna do popover
                hour_opt = page.locator(
                    f'[class*="timepicker"] span:text-is("{target_hour}"), '
                    f'[class*="time-picker"] span:text-is("{target_hour}"), '
                    f'[role="option"]:text-is("{target_hour}"), '
                    f'div[class*="scroll"] span:text-is("{target_hour}")'
                ).first
                if hour_opt.count():
                    hour_opt.scroll_into_view_if_needed(timeout=3000)
                    hour_opt.click(timeout=4000)
                    page.wait_for_timeout(400)
                min_opt = page.locator(
                    f'[class*="timepicker"] span:text-is("{target_min}"), '
                    f'[class*="time-picker"] span:text-is("{target_min}"), '
                    f'[role="option"]:text-is("{target_min}"), '
                    f'div[class*="scroll"] span:text-is("{target_min}")'
                ).last
                if min_opt.count():
                    min_opt.scroll_into_view_if_needed(timeout=3000)
                    min_opt.click(timeout=4000)
                    page.wait_for_timeout(400)
                    time_set = True
                # Fecha o popover clicando fora (no texto "Quando publicar")
                page.get_by_text("Quando publicar", exact=False).first.click(timeout=2000)
                page.wait_for_timeout(400)

        if not (date_set and time_set):
            return False, f"não conseguiu preencher data/hora automaticamente (date_set={date_set}, time_set={time_set})"
        return True, ""
    except Exception as exc:
        return False, f"erro ao ajustar data/hora ({target_date_str} {target_hour}:{target_min}): {exc}"


def upload_and_schedule_one(page: Page, item: dict) -> tuple[bool, str]:
    """Faz upload, preenche legenda/marcações e agenda um vídeo no TikTok Studio."""
    slug = item["slug"]
    video_path = Path(item["video"])
    if not video_path.exists():
        return False, f"arquivo não encontrado: {video_path}"

    page.goto(UPLOAD_URL, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(3000)

    ok, err = _check_logged_in(page)
    if not ok:
        return False, err

    # 1. Envia arquivo MP4
    try:
        file_input = page.locator('input[type="file"][accept*="video"], input[type="file"]').first
        file_input.wait_for(state="attached", timeout=20000)
        file_input.set_input_files(str(video_path))
    except Exception as exc:
        shot = _save_debug(page, slug, "upload")
        return False, f"falha ao enviar arquivo ({exc}); screenshot: {shot.name}"

    # 2. Aguarda o editor de legenda aparecer (sinal de que o upload foi aceito)
    try:
        caption_box = page.locator('.public-DraftEditor-content, [contenteditable="true"]').first
        caption_box.wait_for(state="visible", timeout=90000)
        page.wait_for_timeout(2000)
        _dismiss_popups(page)
    except Exception as exc:
        shot = _save_debug(page, slug, "editor")
        return False, f"editor de legenda não carregou ({exc}); screenshot: {shot.name}"

    # 3. Preenche legenda
    try:
        caption_box.click()
        page.keyboard.press("Control+A")
        page.keyboard.press("Backspace")
        page.wait_for_timeout(300)
        page.keyboard.insert_text(item["legenda"])
        page.wait_for_timeout(500)
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)
    except Exception as exc:
        shot = _save_debug(page, slug, "caption")
        return False, f"falha ao preencher legenda ({exc}); screenshot: {shot.name}"

    # 4. Marcações de IA e Conteúdo de marca
    _configure_disclosures(page)

    # 5. Configura data e hora do agendamento
    ok_sched, err_sched = _configure_schedule(page, item["agendar_para"])
    if not ok_sched:
        shot = _save_debug(page, slug, "schedule")
        return False, f"{err_sched}; screenshot: {shot.name}"

    # 6. Clica no botão final "Programar" / "Agendar" / "Schedule"
    try:
        submit_btn = page.locator(
            'button[data-e2e="post_video_button"]:not([disabled]), '
            'button:has-text("Programar"):not([disabled]), '
            'button:has-text("Agendar"):not([disabled]), '
            'button:has-text("Schedule"):not([disabled])'
        ).last
        submit_btn.scroll_into_view_if_needed(timeout=5000)
        submit_btn.wait_for(state="visible", timeout=30000)
        submit_btn.click()
        page.wait_for_timeout(4000)

        # Se abrir modal de confirmação ("Continuar publicando? -> Publicar agora" ou "Agendar mesmo assim")
        _click_first_visible([
            page.locator('button:has-text("Publicar agora")'),
            page.locator('button:has-text("Post now")'),
            page.locator('button:has-text("Programar mesmo assim")'),
            page.locator('button:has-text("Agendar mesmo assim")'),
            page.locator('button:has-text("Continuar")'),
            page.locator('button:has-text("Schedule anyway")'),
        ])
        page.wait_for_timeout(5000)

        # Verifica se saiu da tela de upload ou exibiu confirmação
        for _ in range(5):
            if "/content" in (page.url or "").lower() or "/post" in (page.url or "").lower():
                return True, ""
            body = page.locator("body").inner_text(timeout=3000).lower()
            if any(k in body for k in ("programad", "agendad", "scheduled", "gerenciar publicações", "manage your posts")):
                return True, ""
            page.wait_for_timeout(1500)
        shot = _save_debug(page, slug, "confirm")
        return False, f"não confirmou o agendamento na tela; verifique screenshot: {shot.name}"
    except Exception as exc:
        shot = _save_debug(page, slug, "submit")
        return False, f"erro ao clicar em Agendar ({exc}); screenshot: {shot.name}"


def _git_push_tiktok_log() -> None:
    git_dir = ROOT / ".git"
    if (git_dir / "rebase-merge" / "head-name").exists() or (git_dir / "rebase-apply" / "head-name").exists():
        print("[AVISO] Repositório local em rebase — pulando git push automático.")
        return
    subprocess.run(["git", "add", "-f", "--", "data/tiktok_studio_log.json"], cwd=ROOT, check=False)
    diff = subprocess.run(["git", "diff", "--cached", "--quiet", "--", "data/tiktok_studio_log.json"], cwd=ROOT)
    if diff.returncode == 0:
        return
    subprocess.run(
        ["git", "commit", "-m", "chore: tiktok studio schedule log [skip ci]", "--", "data/tiktok_studio_log.json"],
        cwd=ROOT,
        check=False,
    )
    subprocess.run(["git", "push", "origin", "HEAD:main"], cwd=ROOT, check=False)


def run(max_itens: int, fetch_media: bool, dry_run: bool, headless: bool, push: bool) -> int:
    if fetch_media and not fetch_media_branch():
        return 1

    itens = ts.listar(max_itens)
    if not itens:
        print("Nada a agendar: ou o dia já está completo, ou não há vídeo elegível (até 24h, <= 3,7 MB e não agendado).")
        return 0

    print(f"Encontrados {len(itens)} vídeo(s) pronto(s) para o TikTok Studio:")
    for item in itens:
        print(f"  - {item['slug']} ({item['tamanho_mb']} MB) -> {item['agendar_para_brt']}")

    if dry_run:
        print("\n[DRY-RUN] Verificando apenas se a sessão do TikTok Studio está logada...")
        with open_browser_context(headless=headless) as ctx:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(UPLOAD_URL, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(3000)
            ok, err = _check_logged_in(page)
            if ok:
                print(f"[DRY-RUN] Sessão OK! URL atual: {page.url}")
            else:
                print(f"[DRY-RUN] Atenção: {err}")
        return 0

    agendados = 0
    with open_browser_context(headless=headless) as ctx:
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        for item in itens:
            print(f"\nAgendando {item['slug']} para {item['agendar_para_brt']}...")
            ok, err = upload_and_schedule_one(page, item)
            if ok:
                ts.registrar(item["slug"], item["agendar_para"])
                agendados += 1
                print("  -> Agendado e registrado em data/tiktok_studio_log.json!")
            else:
                print(f"  -> ERRO: {err}")
                if "expirada" in err or "CAPTCHA" in err:
                    break

    if push and agendados > 0:
        _git_push_tiktok_log()
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--max", type=int, default=4, help="Máximo de vídeos por rodada (padrão: 4)")
    p.add_argument("--fetch-media", action="store_true", help="Baixa output/tiktok_prontos do branch origin/media antes")
    p.add_argument("--dry-run", action="store_true", help="Lista vídeos e verifica sessão sem enviar nada")
    p.add_argument("--headless", action="store_true", help="Roda navegador em segundo plano (padrão: janela visível)")
    p.add_argument("--push", action="store_true", help="Faz commit e push de data/tiktok_studio_log.json ao final")
    p.add_argument("--login", action="store_true", help="Abre o TikTok Studio para login manual")
    args = p.parse_args(argv)
    if args.login:
        return interactive_login([UPLOAD_URL])
    return run(args.max, args.fetch_media, args.dry_run, args.headless, args.push)


if __name__ == "__main__":
    sys.exit(main())
