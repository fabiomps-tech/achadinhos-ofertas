"""Fábrica de Episódios Virais da Série 'Gatinho das Ofertas' (roteiros + prompts Google Flow + publicação)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path

from config import Settings
from copywriter import format_brl
from scraper import Deal, DealHunter
from site_builder import slugify


@dataclass
class ViralSceneSpec:
    index: int
    image_prompt: str
    motion_prompt: str
    micro_captions: list[str]
    subline: str
    duration_sec: float = 3.8


@dataclass
class ViralEpisode:
    episode_number: int
    slug: str
    theme: str
    narration: str
    scenes: list[ViralSceneSpec]
    tiktok_caption: str
    youtube_title: str
    youtube_description: str


PRESET_EPISODES: list[dict] = [
    {
        "theme": "Gatinho viciado em achadinhos da Shopee de 29 reais",
        "narration": (
            "O entregador já conhece meu gatinho pelo nome! "
            "Tudo porque ele descobriu achadinhos da Shopee de 29 reais com 60 por cento de desconto! "
            "Quer o canal secreto de ofertas? Comenta QUERO e entra grátis no Telegram na bio!"
        ),
        "scenes": [
            {
                "index": 1,
                "image_prompt": (
                    "Vertical 9:16 hyper-realistic 3D Pixar-photorealistic image of an adorable orange tabby cat "
                    "wearing a casual grey hoodie peeking excitedly out a front door as a friendly delivery courier "
                    "hands over a mountain of small Shopee-style orange and brown packages, comedic wide-eyed expression, "
                    "warm daylight, ultra-detailed fur, NO text."
                ),
                "motion_prompt": (
                    "The orange cat in a grey hoodie opens the door excitedly, waves happily with one paw and "
                    "eagerly reaches for the stack of delivery boxes while blinking with joy, smooth cinematic 3D animation"
                ),
                "micro_captions": ["O ENTREGADOR JÁ", "SABE MEU NOME", "TODO DIA CAIXA!"],
                "subline": "Achadinhos a partir de R$ 26!",
                "duration_sec": 3.8,
            },
            {
                "index": 2,
                "image_prompt": (
                    "Vertical 9:16 hyper-realistic 3D Pixar-photorealistic image of the same adorable orange tabby cat "
                    "in a grey hoodie and cool sunglasses sitting on a cozy couch surrounded by unboxed cool gadgets "
                    "(mini vacuum, wireless earbuds, LED lamp, thermal bottle) holding a smartphone smiling proudly, "
                    "vibrant glowing emerald green and orange ambiance, NO text."
                ),
                "motion_prompt": (
                    "The cool orange cat wearing sunglasses proudly shows off the unboxed gadgets around it, "
                    "nods confidently to the camera and taps its phone screen smiling, vibrant 3D cinematic animation"
                ),
                "micro_captions": ["ACHADINHOS DE", "R$ 29 REAIS", "ATÉ 63% OFF!"],
                "subline": "Shopee • Amazon • Mercado Livre",
                "duration_sec": 4.0,
            },
            {
                "index": 3,
                "image_prompt": (
                    "Vertical 9:16 hyper-realistic 3D Pixar-photorealistic image of the same adorable orange tabby cat "
                    "in a grey hoodie and sunglasses pointing excitedly toward the viewer with a huge friendly grin "
                    "while holding a glowing emerald-green shopping bag in a sunlit modern room, NO text."
                ),
                "motion_prompt": (
                    "The orange cat leans forward enthusiastically pointing at the camera with a big playful grin "
                    "and raising the glowing green shopping bag, dynamic camera push-in, cinematic 3D animation"
                ),
                "micro_captions": ["COMENTA 'QUERO'", "E ENTRA NO CANAL", "LINK NA BIO!"],
                "subline": "💬 Comenta QUERO + Link na BIO!",
                "duration_sec": 3.8,
            },
        ],
    },
    {
        "theme": "Expectativa vs Realidade pagando 250 no fone vs achadinho de 45 reais",
        "narration": (
            "Pagar 250 reais num fone bluetooth? Jamais! "
            "Olha a cara do gatinho quando o robô achou um fone nota 4 ponto 9 por apenas 45 reais! "
            "Comenta QUERO que o canal gratuito do Telegram está na bio!"
        ),
        "scenes": [
            {
                "index": 1,
                "image_prompt": (
                    "Vertical 9:16 hyper-realistic 3D Pixar-photorealistic image of an adorable orange tabby cat "
                    "in a grey hoodie standing in a bright electronics store staring in dramatic horror at a glass display "
                    "case with expensive headphones, paws on cheeks like Home Alone, comedic lighting, NO text."
                ),
                "motion_prompt": (
                    "The shocked orange cat puts both paws on its cheeks, eyes widening dramatically while shaking "
                    "its head in disbelief at the expensive store display, cinematic 3D comedy animation"
                ),
                "micro_captions": ["PAGAR R$ 250", "NUM FONE?!", "JAMAIS!"],
                "subline": "Chega de pagar caro!",
                "duration_sec": 3.8,
            },
            {
                "index": 2,
                "image_prompt": (
                    "Vertical 9:16 hyper-realistic 3D Pixar-photorealistic image of the same adorable orange tabby cat "
                    "in a grey hoodie wearing sleek wireless earbuds and dancing happily at a desk with a glowing laptop "
                    "and floating emerald-green discount sparks, vibrant cinematic lighting, NO text."
                ),
                "motion_prompt": (
                    "The orange cat wearing wireless earbuds bobs its head joyfully to music, dances with both paws "
                    "in the air and smiles wide as glowing green sparks float around, vibrant 3D animation"
                ),
                "micro_captions": ["O ROBÔ ACHOU", "POR R$ 45 REAIS!", "NOTA 4,9 ESTRELAS"],
                "subline": "-63% OFF verificado!",
                "duration_sec": 4.0,
            },
            {
                "index": 3,
                "image_prompt": (
                    "Vertical 9:16 hyper-realistic 3D Pixar-photorealistic image of the same adorable orange tabby cat "
                    "in a grey hoodie and sunglasses sitting like a boss in a gaming chair giving two enthusiastic thumbs up "
                    "with a glowing phone in front of it, warm studio lighting, NO text."
                ),
                "motion_prompt": (
                    "The boss orange cat leans back in the gaming chair, flashes a huge confident smile and gives "
                    "double thumbs up toward the camera, smooth cinematic 3D animation"
                ),
                "micro_captions": ["COMENTA 'QUERO'", "CANAL GRÁTIS", "NO TELEGRAM!"],
                "subline": "💬 Comenta QUERO + Link na BIO!",
                "duration_sec": 3.8,
            },
        ],
    },
    {
        "theme": "O boleto chegou e o gatinho descobriu o robô de cupons",
        "narration": (
            "Fim do mês, boleto chegando e o saldo quase zerado? "
            "Calma! Nosso robô monitora Amazon, Mercado Livre e Shopee e avisa na hora que o preço despenca! "
            "Comenta QUERO e garante seu lugar no canal gratuito do Telegram na bio!"
        ),
        "scenes": [
            {
                "index": 1,
                "image_prompt": (
                    "Vertical 9:16 hyper-realistic 3D Pixar-photorealistic image of an adorable orange tabby cat "
                    "in a grey hoodie sitting at a kitchen table dramatically resting its chin on its paws next to "
                    "a stack of paper bills and a tiny piggy bank upside down with one coin, moody comedic lighting, NO text."
                ),
                "motion_prompt": (
                    "The dramatic orange cat sighs deeply, gently taps the upside-down piggy bank as a single coin "
                    "rolls out and looks sadly at the camera, expressive cinematic 3D animation"
                ),
                "micro_captions": ["FIM DO MÊS", "BOLETO CHEGANDO", "E SALDO ZERO?"],
                "subline": "Todo mundo passa por isso...",
                "duration_sec": 3.8,
            },
            {
                "index": 2,
                "image_prompt": (
                    "Vertical 9:16 hyper-realistic 3D Pixar-photorealistic image of the same adorable orange tabby cat "
                    "in a grey hoodie with glowing eyes of amazement watching a cute glowing emerald-green and orange "
                    "mini robot hovering above a smartphone projecting holographic discount arrows downward, NO text."
                ),
                "motion_prompt": (
                    "The tiny glowing robot hovers excitedly around the cat projecting green sparkles while the cat "
                    "gasps in amazement and smiles brightly, magical vibrant 3D animation"
                ),
                "micro_captions": ["O ROBÔ AVISA", "QUANDO O PREÇO", "DESPENCA 60%!"],
                "subline": "Amazon • ML • Shopee ao vivo!",
                "duration_sec": 4.0,
            },
            {
                "index": 3,
                "image_prompt": (
                    "Vertical 9:16 hyper-realistic 3D Pixar-photorealistic image of the same adorable orange tabby cat "
                    "in a grey hoodie and sunglasses celebrating with confetti falling around a happy full piggy bank "
                    "and delivery boxes in a bright living room, NO text."
                ),
                "motion_prompt": (
                    "The happy orange cat cheers with both paws raised as colorful confetti gently falls around "
                    "the full piggy bank and delivery boxes, joyful cinematic 3D animation"
                ),
                "micro_captions": ["COMENTA 'QUERO'", "CANAL GRÁTIS", "LINK NA BIO!"],
                "subline": "💬 Comenta QUERO + Link na BIO!",
                "duration_sec": 3.8,
            },
        ],
    },
]


class ViralStudio:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.packs_dir = settings.output_dir / "viral_packs"
        self.packs_dir.mkdir(parents=True, exist_ok=True)

    def _next_episode_number(self) -> int:
        existing = [
            int(p.name.split("_")[1])
            for p in self.packs_dir.glob("ep_*")
            if p.is_dir() and len(p.name.split("_")) >= 2 and p.name.split("_")[1].isdigit()
        ]
        return max(existing, default=1) + 1

    def _generate_with_gemini(self, theme: str) -> dict | None:
        api_key = self.settings.gemini_api_key
        if not api_key:
            return None

        prompt = (
            "Crie um roteiro viral de 11 segundos para TikTok/YouTube Shorts em JSON puro (sem markdown) "
            "estrelado por um gatinho laranja fofo de moletom cinza agindo como humano, sobre o tema: "
            f"'{theme}'. O vídeo deve levar o espectador para o canal gratuito de ofertas no Telegram "
            "com CTA final 'Comenta QUERO e link na bio'. "
            "Retorne exatamente este JSON: "
            '{"narration":"texto falado em português (28-36 palavras)",'
            '"scenes":[{"index":1,"image_prompt":"prompt detalhado em inglês 9:16 3D Pixar orange tabby cat in grey hoodie, NO text",'
            '"motion_prompt":"prompt curto de movimento em inglês para image-to-video",'
            '"micro_captions":["BLOCO 1","BLOCO 2","BLOCO 3"],'
            '"subline":"frase curta em português"}]} '
            "com exatamente 3 cenas."
        )
        endpoint = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"gemini-flash-lite-latest:generateContent?key={api_key}"
        )
        payload = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
        req = urllib.request.Request(
            endpoint,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                raw_text = (
                    data.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "")
                    .strip()
                )
                cleaned = raw_text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
                parsed = json.loads(cleaned)
                if isinstance(parsed.get("scenes"), list) and len(parsed["scenes"]) == 3:
                    return parsed
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError, IndexError, OSError):
            return None
        return None

    def _top_queue_deal(self) -> Deal | None:
        deals = DealHunter(self.settings).load_queue_deals()
        if not deals:
            return None
        deals.sort(key=lambda d: (d.discount_percent, -d.price), reverse=True)
        return deals[0]

    @staticmethod
    def _build_deal_episode_data(deal: Deal) -> dict:
        short_name = deal.title.split(" - ")[0].split(",")[0][:45].strip()
        price_str = format_brl(deal.price) if deal.price > 0 else "preço promocional"
        savings = (
            deal.original_price - deal.price
            if deal.original_price and deal.original_price > deal.price > 0
            else 0.0
        )
        savings_str = format_brl(savings) if savings > 0 else ""
        disc_part = f" (-{deal.discount_percent}% OFF)" if deal.discount_percent > 0 else ""

        narration = (
            f"Olha o achadinho real que o robô encontrou hoje! {short_name} "
            + (f"com {deal.discount_percent} por cento de desconto, economia de {int(round(savings))} reais, " if savings > 0 else "")
            + f"por apenas {int(round(deal.price))} reais na {deal.source}! "
            "Comenta QUERO e toca no perfil do canal para pegar o link!"
        )
        return {
            "theme": f"{short_name} por {price_str}{disc_part}",
            "narration": narration,
            "scenes": [
                {
                    "index": 1,
                    "image_prompt": (
                        "Vertical 9:16 hyper-realistic 3D Pixar-photorealistic image of an adorable orange tabby cat "
                        "wearing a casual grey hoodie staring in shocked excitement at a glowing smartphone screen "
                        "showing a huge price drop, warm cinematic lighting, ultra-detailed fur, NO text."
                    ),
                    "motion_prompt": (
                        "The orange cat widens its eyes in amazement, leans closer to the glowing phone and grins "
                        "excitedly, smooth cinematic 3D camera push-in"
                    ),
                    "micro_captions": ["ACHADINHO REAL", "CAIU O PREÇO!", f"-{deal.discount_percent}% OFF HOJE!"],
                    "subline": f"Economia de {savings_str}!" if savings_str else f"Oferta na {deal.source}!",
                    "duration_sec": 3.8,
                },
                {
                    "index": 2,
                    "image_prompt": (
                        "Vertical 9:16 hyper-realistic 3D Pixar-photorealistic image of the same adorable orange tabby cat "
                        "in a grey hoodie and cool sunglasses celebrating next to delivery packages and glowing green "
                        "discount sparkles in a modern Brazilian living room, NO text."
                    ),
                    "motion_prompt": (
                        "The cool orange cat nods proudly wearing sunglasses and gives an enthusiastic thumbs-up "
                        "while green sparkles float around, vibrant 3D animation"
                    ),
                    "micro_captions": [short_name.upper()[:20], f"POR {price_str.upper()}", f"NA {deal.source.upper()}!"],
                    "subline": f"{price_str}{disc_part}",
                    "duration_sec": 4.0,
                },
                {
                    "index": 3,
                    "image_prompt": (
                        "Vertical 9:16 hyper-realistic 3D Pixar-photorealistic image of the same adorable orange tabby cat "
                        "in a grey hoodie pointing cheerfully toward the viewer with a huge friendly grin holding a "
                        "glowing emerald shopping bag, sunlit room, NO text."
                    ),
                    "motion_prompt": (
                        "The orange cat leans forward pointing warmly at the camera with a big triumphant smile "
                        "and raises the shopping bag, smooth 3D animation"
                    ),
                    "micro_captions": ["COMENTA 'QUERO'", "TOCA NO PERFIL", "DO CANAL!"],
                    "subline": "💬 Comenta QUERO + Perfil do Canal!",
                    "duration_sec": 3.8,
                },
            ],
        }

    def create_episode_pack(
        self,
        theme: str | None = None,
        episode_number: int | None = None,
        use_ai: bool = True,
        use_top_queue_deal: bool = True,
    ) -> tuple[ViralEpisode, Path]:
        ep_num = episode_number or self._next_episode_number()
        preset = PRESET_EPISODES[(ep_num - 2) % len(PRESET_EPISODES)]

        top_deal = self._top_queue_deal() if (not (theme or "").strip() and use_top_queue_deal) else None
        if top_deal:
            source_data = self._build_deal_episode_data(top_deal)
            chosen_theme = source_data["theme"]
        else:
            chosen_theme = (theme or "").strip() or preset["theme"]
            ai_data = self._generate_with_gemini(chosen_theme) if (use_ai and theme) else None
            source_data = ai_data or preset

        scenes = [
            ViralSceneSpec(
                index=int(sc.get("index", i + 1)),
                image_prompt=str(sc["image_prompt"]),
                motion_prompt=str(sc["motion_prompt"]),
                micro_captions=[str(x) for x in sc.get("micro_captions", ["OFERTA REAL"])[:4]],
                subline=str(sc.get("subline", "Amazon • ML • Shopee")),
                duration_sec=float(sc.get("duration_sec", 3.8)),
            )
            for i, sc in enumerate(source_data["scenes"][:3])
        ]

        ep_slug = f"ep_{ep_num:02d}_{slugify(chosen_theme, max_len=36)}"
        invite = self.settings.channel_invite_link
        site_url = self.settings.site_url

        episode = ViralEpisode(
            episode_number=ep_num,
            slug=ep_slug,
            theme=chosen_theme,
            narration=str(source_data["narration"]),
            scenes=scenes,
            tiktok_caption=(
                f"Ep. {ep_num} — {chosen_theme} 🐱🔥 Comenta 'QUERO' para receber o canal grátis "
                f"ou acesse no perfil 👉 {invite.replace('https://', '')} "
                "#gatinho #gatos #humor #ia #achadinhos #ofertas #blackfriday #achadinhosdashopee"
            ),
            youtube_title=f"Ep. {ep_num}: {chosen_theme[:58]} (Veja no perfil) 🐱🔥 #shorts",
            youtube_description=(
                f"{chosen_theme}! Toque no nome do canal (@achadinhoseofertasrelampago) para abrir "
                f"o link clicável da Vitrine e do Telegram/WhatsApp, ou confira o vídeo relacionado! "
                f"Comenta 'QUERO' aqui embaixo! Telegram: {invite} | Vitrine: {site_url} "
                "#gatinho #gatos #humor #ofertas #achadinhos #shorts"
            ),
        )

        ep_dir = self.packs_dir / ep_slug
        ep_dir.mkdir(parents=True, exist_ok=True)
        (ep_dir / "episode.json").write_text(
            json.dumps(
                {**asdict(episode), "scenes": [asdict(s) for s in episode.scenes]},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        flow_prompt = self._build_claude_flow_prompt(episode, ep_dir)
        (ep_dir / "prompt_claude_flow.txt").write_text(flow_prompt, encoding="utf-8")

        pub_prompt = self._build_claude_publish_prompt(episode, ep_dir)
        (ep_dir / "prompt_claude_publicar.txt").write_text(pub_prompt, encoding="utf-8")

        return episode, ep_dir

    @staticmethod
    def _build_claude_flow_prompt(ep: ViralEpisode, ep_dir: Path) -> str:
        lines = [
            f"Você vai animar as 3 imagens do Episódio {ep.episode_number} ({ep.theme}) no Google Flow "
            f"(https://labs.google/fx/tools/flow, modo Frames / Omni 1.2 Flash, 9:16, 5s = 15 créditos cada) "
            f"e salvar os 3 clipes em `{ep_dir}` como `cena1.mp4`, `cena2.mp4` e `cena3.mp4`.",
            "",
            "Regras:",
            "- Use apenas créditos gratuitos já disponíveis no Google Flow.",
            "- Se o Chrome bloquear upload da pasta Documents, copie temporariamente para `C:\\Users\\Acer\\Downloads\\flow_tmp` e apague depois.",
            "",
        ]
        for sc in ep.scenes:
            lines.extend(
                [
                    f"Cena {sc.index} (`{ep_dir / f'cena{sc.index}.jpg'}` -> salvar como `{ep_dir / f'cena{sc.index}.mp4'}`):",
                    f"  Prompt de movimento: `{sc.motion_prompt}`",
                    "",
                ]
            )
        lines.append(
            f"Ao terminar, rode no terminal: `python main.py --render-viral-episode \"{ep_dir}\"` "
            "e me confirme que o vídeo final MP4 foi renderizado!"
        )
        return "\n".join(lines)

    @staticmethod
    def _build_claude_publish_prompt(ep: ViralEpisode, ep_dir: Path) -> str:
        final_mp4 = ep_dir.parent.parent / "shorts" / f"{ep.slug}.mp4"
        return (
            f"Você vai publicar o vídeo viral animado `{final_mp4}` no TikTok (`@achadinhos_ofertas_7316`) "
            f"e no YouTube Shorts (`@achadinhoseofertasrelampago`).\n\n"
            f"1. TikTok (https://www.tiktok.com/tiktokstudio/upload):\n"
            f"   - Legenda: `{ep.tiktok_caption}`\n"
            f"   - Marque 'Conteúdo gerado por IA' E divulgação comercial ('Sua marca').\n"
            f"   - Publique como Público.\n\n"
            f"2. YouTube Shorts (https://studio.youtube.com):\n"
            f"   - Título: `{ep.youtube_title}`\n"
            f"   - Descrição: `{ep.youtube_description}`\n"
            f"   - Marque 'Não é conteúdo para crianças' e publique como Público.\n\n"
            f"3. Me informe os links dos dois vídeos publicados!"
        )

