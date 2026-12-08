# Teste: renderiza 1 Short "REAL ou FALSA?" com grafico real, SEM publicar nada.
from config import Settings
from scraper import *  # noqa
from bf_video import BlackFridayCheckVideo
from media_generator import MediaGenerator
from price_check import evaluate_discount, fetch_zoom_buscape_history
import scraper as sc
s = Settings.from_env()
cls = [getattr(sc, n) for n in dir(sc) if hasattr(getattr(sc, n), "load_queue_deals")][0]
deals = cls(s).load_queue_deals()
gen = MediaGenerator(s); r = BlackFridayCheckVideo(gen)
for d in deals[:8]:
    ext = fetch_zoom_buscape_history(d.title, d.price)
    if not ext: print("sem historico:", d.title[:50]); continue
    v = evaluate_discount(d.price, d.original_price, ext.points)
    print(d.title[:50], "| preco", d.price, "| de", d.original_price, "| pontos", len(ext.points), "| veredito", v.kind, v.label if hasattr(v,"label") else "")
    if v.kind == "inconclusivo": continue
    p = r.render(d, v, ext.points, ext.source, with_audio=True, fetch_remote_image=True)
    print("VIDEO_GERADO", p); break
