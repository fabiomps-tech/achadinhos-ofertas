import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scraper import preco_antigo_confiavel  # noqa: E402

PROTETOR = "Protetor Solar Facial Neutrogena Sun Fresh Derm Care, Sem Cor, FPS 70, 40g"


def test_preco_por_quilo_nao_e_preco_antigo():
    assert not preco_antigo_confiavel(PROTETOR, 38.79, 969.75)
    assert not preco_antigo_confiavel("Shampoo 400ml", 20.0, 50.0)


def test_desconto_normal_continua_valendo():
    assert preco_antigo_confiavel("Shampoo 400ml", 20.0, 39.9)
    assert preco_antigo_confiavel("Camiseta Puma", 89.98, 399.99)
    assert preco_antigo_confiavel("Sem preço antigo", 10.0, None)


def test_fila_real_nao_perde_descontos_verdadeiros():
    fila = json.loads((Path(__file__).resolve().parents[1] / "data/ofertas_fila.json").read_text(encoding="utf-8"))
    ruins = [d["title"] for d in fila if not preco_antigo_confiavel(d["title"], d["price"] or 0, d.get("original_price"))]
    assert all("Neutrogena" in t for t in ruins), ruins
