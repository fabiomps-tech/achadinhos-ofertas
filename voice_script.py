"""Roteiro de narração dos Shorts (técnicas de marketing de voz) e teste A/B de voz.

Estrutura (≈ 9–12 s): gancho com o produto → benefício em 1 frase → âncora de preço em reais
→ aviso honesto de preço → chamada única ("procure o número N no link na bio").
Sem IA paga: o benefício sai de frases prontas por tipo de produto.
"""

from __future__ import annotations

import hashlib
import os
import re
import unicodedata

from scraper import achadinho_num

# Vozes do teste A/B (edge-tts, gratuitas). A escolha é fixa por oferta, para o relatório comparar.
VOICES = {
    "A": "pt-BR-ThalitaMultilingualNeural",
    "B": "en-US-AndrewMultilingualNeural",
}

HOOKS = (
    "Olha esse preço: {nome}!",
    "Achadinho do dia: {nome}!",
    "Você precisa ver esse preço: {nome}!",
    "Baixou o preço: {nome}!",
)

# Ganchos orientados a dor/benefício (primeiros 2s do vídeo e título do YouTube Shorts).
HOOKS_BY_TYPE: tuple[tuple[tuple[str, ...], str], ...] = (
    (("ventilador", "climatizador", "circulador", "ar condicionado"), "Chega de passar calor!"),
    (("lavadora de alta", "lavadora alta", "lava jato", "karcher", "wap"), "Limpeza pesada sem esforço!"),
    (("copo termico", "copo stanley", "quencher", "garrafa", "squeeze", "caneca termica"), "Bebida gelada o dia inteiro!"),
    (("air fryer", "airfryer", "fritadeira"), "Comida crocante quase sem óleo!"),
    (("parafusadeira", "furadeira", "chave", "ferramenta", "maleta", "sparta", "trena", "serra"), "Resolva consertos em casa!"),
    (("guarda sol", "guarda-sol", "cadeira de praia", "cooler", "barraca", "camping"), "Vai curtir o verão gastando menos?"),
    (("serum", "hidratante", "cerave", "protetor solar", "creme", "shampoo", "oleo capilar", "elseve", "maquiagem"), "O queridinho de cuidados baixou!"),
    (("perfume", "colonia", "desodorante", "body splash"), "Cheiro marcante gastando bem menos!"),
    (("fone", "headphone", "earbuds", "tws", "airdots"), "Som sem fio por preço de achadinho!"),
    (("caixa de som", "jbl", "soundbar"), "Som potente que baixou de preço!"),
    (("carregador", "power bank", "cabo usb", "fonte turbo"), "Nunca mais fique sem bateria!"),
    (("smartwatch", "relogio inteligente", "mi band", "smart band"), "Smartwatch bom por bem menos!"),
    (("panela", "frigideira", "prato", "copos", "xicara", "jogo de jantar", "aparelho de jantar", "talheres", "pote", "marmita"), "Renove a cozinha gastando pouco!"),
    (("cafeteira", "espresso", "dolce gusto", "nespresso"), "Café de cafeteria em casa!"),
    (("liquidificador", "mixer", "processador", "batedeira"), "Mais praticidade na cozinha!"),
    (("aspirador", "robo aspirador", "mop", "extratora", "vassoura", "organizador"), "Casa limpa em metade do tempo!"),
    (("purificador", "filtro de agua", "bebedouro"), "Água gelada e filtrada todo dia!"),
    (("tenis", "camiseta", "camisa", "mochila", "chinelo", "calca", "bermuda", "bolsa", "meia", "cueca"), "Original de marca com desconto!"),
    (("bicicleta", "patinete", "barra fixa", "halter", "anilha", "massageador", "pistola", "esteira"), "Treino e saúde sem gastar muito!"),
    (("colchao", "travesseiro", "lencol", "edredom", "cobertor", "toalha"), "Mais conforto gastando menos!"),
    (("camera", "fechadura", "lampada", "echo", "alexa", "kindle", "fire tv"), "Casa mais segura e inteligente!"),
    (("celular", "smartphone", "galaxy", "iphone", "motorola", "redmi", "xiaomi", "poco "), "Olha o preço desse celular!"),
    (("boneca", "brinquedo", "lego", "carrinho", "pelucia", "pista", "cama elastica"), "Presente garantido gastando pouco!"),
    (("chapinha", "prancha", "secador", "escova secadora", "modelador", "babyliss"), "Cabelo arrumado gastando pouco!"),
    (("barbeador", "aparador", "oneblade", "depilador"), "Barba feita em casa sem gastar!"),
)

# (palavras-chave sem acento, benefício falado)
BENEFITS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("lavadora de alta", "lavadora alta", "karcher", "wap ousada"), "Lava carro, quintal e calçada sem esforço."),
    (("ventilador", "climatizador", "circulador"), "Alivia o calor dentro de casa."),
    (("copo termico", "copo stanley", "quencher", "garrafa", "squeeze", "caneca termica"), "Mantém a bebida gelada ou quente por horas."),
    (("air fryer", "airfryer", "fritadeira"), "Faz comida crocante quase sem óleo."),
    (("celular", "smartphone", "galaxy", "iphone", "motorola", "redmi", "xiaomi", "poco "), "Celular bom gastando bem menos."),
    (("panela", "frigideira", "prato", "copos", "xicara", "jogo de jantar", "aparelho de jantar", "talheres", "pote", "marmita"), "Deixa a cozinha mais prática no dia a dia."),
    (("cafeteira", "espresso", "dolce gusto", "nespresso"), "Café de cafeteria sem sair de casa."),
    (("liquidificador", "mixer", "processador", "batedeira"), "Agiliza as receitas do dia a dia."),
    (("boneca", "brinquedo", "lego", "carrinho", "pelucia", "patinete", "cama elastica", "pula pula", "bicicleta infantil"), "Presente que a criançada adora."),
    (("purificador", "filtro de agua", "bebedouro"), "Água gelada e filtrada em casa."),
    (("parafusadeira", "furadeira", "chave", "ferramenta", "maleta", "sparta", "trena", "serra"), "Resolve os consertos de casa sem chamar ninguém."),
    (("carregador de bateria", "auxiliar de partida", "calibrador", "compressor de ar"), "Salva o carro numa emergência."),
    (("fone", "headphone", "earbuds", "tws", "airdots"), "Som bom e sem fio para o dia a dia."),
    (("caixa de som", "jbl", "soundbar"), "Som forte para qualquer lugar."),
    (("carregador", "power bank", "cabo usb", "fonte turbo"), "Carrega rápido e não te deixa na mão."),
    (("smartwatch", "relogio inteligente", "mi band", "smart band"), "Acompanha passos, sono e notificações no pulso."),
    (("echo", "alexa", "kindle", "fire tv"), "Deixa a casa mais esperta e prática."),
    (("mouse", "teclado", "webcam", "monitor", "ssd", "pendrive", "pen drive"), "Deixa o computador mais rápido e confortável."),
    (("ps5", "playstation", "xbox", "nintendo", "controle", "jogo ", "gamer", "headset"), "Para jogar mais gastando menos."),
    (("chapinha", "prancha", "secador", "escova secadora", "modelador", "babyliss"), "Cabelo arrumado em poucos minutos."),
    (("perfume", "colonia", "desodorante", "body splash"), "Perfume bom por um preço que cabe no bolso."),
    (("serum", "hidratante", "protetor solar", "creme", "shampoo", "oleo capilar", "elseve", "maquiagem"), "Cuidado de salão gastando pouco."),
    (("barbeador", "aparador", "oneblade", "depilador"), "Barba e pelos aparados em casa, sem irritar."),
    (("meia", "cueca", "camiseta", "calca", "bermuda", "tenis", "chinelo", "mochila", "bolsa"), "Qualidade de marca por bem menos."),
    (("colchao", "travesseiro", "lencol", "edredom", "cobertor", "toalha"), "Mais conforto para dormir e descansar."),
    (("barra fixa", "halter", "anilha", "elastico", "tapete de yoga", "esteira", "bicicleta ergometrica", "massageador", "pistola"), "Para treinar e se cuidar em casa."),
    (("vara de pesca", "molinete", "barraca", "camping", "cooler", "lanterna"), "Para o passeio e o lazer do fim de semana."),
    (("aspirador", "robo aspirador", "mop", "vassoura", "organizador", "cabideiro", "closet", "prateleira", "sapateira"), "Casa limpa e organizada com menos trabalho."),
    (("balanca", "termometro", "medidor"), "Para acompanhar sua saúde de perto."),
)

_DROP_WORDS = {"ram", "original", "novo", "nova", "lacrado", "lacrada", "oficial", "promocao", "oferta"}
_STOP_TAIL = {"de", "da", "do", "das", "dos", "com", "e", "para", "em", "a", "o", "na", "no"}
_PRODUCT_NAME_CUTS = (" - ", ",", "(", "|", " com ", " para ", " c/ ")


def _norm(text: str) -> str:
    return unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii").lower()


def _seed(deal_id: str, title: str) -> int:
    return int(hashlib.md5(f"{deal_id}|{title}".encode("utf-8")).hexdigest()[:8], 16)


def voice_variant(deal_id: str, title: str = "") -> str:
    """'A' ou 'B', fixo por oferta. VOICE_AB=off desliga o teste (sempre A)."""
    if (os.getenv("VOICE_AB") or "on").strip().lower() in {"off", "0", "false", "nao", "não"}:
        return "A"
    return "A" if _seed(str(deal_id or ""), "" if deal_id else title) % 2 == 0 else "B"


def voice_for(deal_id: str, title: str = "") -> str:
    return VOICES[voice_variant(deal_id, title)]


def store_phrase(source: str) -> str:
    """Loja com a preposição certa: 'no Mercado Livre', 'na Amazon'."""
    s = (source or "").strip()
    low = s.lower()
    if "mercado" in low:
        return "no Mercado Livre"
    if "amazon" in low:
        return "na Amazon"
    if "shopee" in low:
        return "na Shopee"
    if "magazine" in low or "magalu" in low:
        return "na Magalu"
    if "netshoes" in low:
        return "na Netshoes"
    return f"na loja {s}" if s else "na loja"


def spoken_name(title: str, max_words: int = 5) -> str:
    """Nome falado curto: tira medidas, códigos e o resto do título de catálogo."""
    t = title or ""
    low = t.lower()
    cut = len(t)
    for sep in _PRODUCT_NAME_CUTS:
        i = low.find(sep)
        if 0 < i < cut:
            cut = i
    # tira medidas e códigos (1500, 140W, 1,18L, 128GB), mas mantém modelos (A15, G305, PS5)
    words = [
        w for w in t[:cut].split()
        if not re.fullmatch(r"[\d.,/x-]+[a-zA-Zµ]{0,3}", w) and w.lower() not in _DROP_WORDS
    ]
    words = words[:max_words]
    while words and words[-1].lower() in _STOP_TAIL:
        words.pop()
    return " ".join(words) or (title or "oferta")[:40]


def benefit_for(title: str) -> str:
    n = _norm(title)
    for keys, phrase in BENEFITS:
        if any(k in n for k in keys):
            return phrase
    return ""


def hook_for(title: str) -> str:
    """Retorna gancho de dor/benefício para o tipo de produto, ou string vazia."""
    n = _norm(title)
    for keys, phrase in HOOKS_BY_TYPE:
        if any(k in n for k in keys):
            return phrase
    return ""


def cta_variant(deal_id: str, title: str = "") -> str:
    """Teste A/B do CTA final: 'A' = link na bio clássico; 'B' = grupo no link na bio."""
    if (os.getenv("CTA_AB") or "on").strip().lower() in {"off", "0", "false", "nao", "não"}:
        return "A"
    # Usa um bit diferente do voice_variant para não correlacionar voz com CTA.
    return "A" if ((_seed(str(deal_id or ""), "" if deal_id else title) >> 1) % 2 == 0) else "B"


def build_youtube_title(deal) -> str:
    """Gera título curto orientado a dor/benefício para YouTube Shorts (<= 95 chars)."""
    nome = spoken_name(deal.title, max_words=5)
    pain_hook = hook_for(deal.title)
    discount = int(getattr(deal, "discount_percent", 0) or 0)
    price = float(getattr(deal, "price", 0) or 0)

    if not pain_hook:
        if discount >= 50:
            pain_hook = "Desconto absurdo!"
        elif discount >= 35:
            pain_hook = "Baixou muito!"
        else:
            pain_hook = "Achadinho:"

    price_str = f"R$ {price:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") if price > 0 else ""
    disc_str = f" (-{discount}% OFF)" if discount > 0 else ""
    suffix = " #shorts"

    if price_str:
        candidate = f"{pain_hook} {nome} por {price_str}{disc_str}{suffix}"
        if len(candidate) > 95:
            candidate = f"{pain_hook} {nome} por {price_str}{suffix}"
        if len(candidate) > 95:
            max_nome = max(12, 95 - len(f"{pain_hook}  por {price_str}{suffix}"))
            candidate = f"{pain_hook} {nome[:max_nome].strip()} por {price_str}{suffix}"
    else:
        candidate = f"{pain_hook} {nome}{disc_str}{suffix}"

    return candidate[:95].strip()


def build_script(deal) -> str:
    """Roteiro completo da narração de um Short."""
    nome = spoken_name(deal.title)
    seed = _seed(str(deal.deal_id or ""), deal.title)
    pain_hook = hook_for(deal.title)
    if pain_hook:
        hook = f"{pain_hook} {nome}!"
    else:
        hook = HOOKS[seed % len(HOOKS)].format(nome=nome)
    parts = [hook]
    benefit = benefit_for(deal.title)
    if benefit:
        parts.append(benefit)
    loja = store_phrase(deal.source)
    price = int(round(deal.price or 0))
    if deal.original_price and deal.original_price > (deal.price or 0) > 0:
        old = int(round(deal.original_price))
        parts.append(f"De {old} por {price} reais {loja}!")  # a economia já aparece na tela
    elif price > 0:
        parts.append(f"Por {price} reais {loja}!")
    else:
        parts.append(f"Oferta {loja}!")
    parts.append("O preço pode mudar a qualquer momento.")
    num = achadinho_num(deal.deal_id)
    use_group_cta = cta_variant(str(deal.deal_id or ""), deal.title) == "B"
    if num:
        if use_group_cta:
            parts.append(f"Procure o {num} ou entre no grupo pelo link na bio!")
        else:
            parts.append(f"Procure o {num} no link na bio!")
    else:
        if use_group_cta:
            parts.append("Entre no grupo de ofertas pelo link na bio!")
        else:
            parts.append("O link está na bio!")
    return " ".join(parts)
