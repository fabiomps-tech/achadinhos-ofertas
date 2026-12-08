import json
from price_check import fetch_zoom_buscape_history
fila = json.load(open("ofertas_fila.json", encoding="utf-8"))
itens = fila if isinstance(fila, list) else fila.get("ofertas", fila.get("items", []))
ok = 0
for it in itens[:5]:
    t = it.get("title") or it.get("titulo"); p = float(it.get("price") or it.get("preco") or 0)
    try:
        h = fetch_zoom_buscape_history(t, p)
    except Exception as e:
        h = None; print("ERRO", e)
    print(("COM GRAFICO" if h else "sem grafico"), "|", t[:60]); ok += bool(h)
print("TOTAL_COM_GRAFICO", ok, "de", min(5, len(itens)))
