"""Testes da coleta da Shopee pela Affiliate Open API (resposta GraphQL simulada, sem rede)."""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auto_abastecer_fila as aaf  # noqa: E402
import fila_ml  # noqa: E402
import shopee_api as sa  # noqa: E402


def no(item_id=1, nome="Ventilador de Mesa Arno 40cm", preco="100.00", preco_max=None, desconto=40, vendas=5000, **extra):
    return {
        "itemId": item_id,
        "shopId": 77,
        "productName": nome,
        "priceMin": preco,
        "priceMax": preco_max or preco,
        "priceDiscountRate": desconto,
        "sales": vendas,
        "imageUrl": f"https://cf.shopee.com.br/file/{item_id}",
        "productLink": f"https://shopee.com.br/product/77/{item_id}",
        **extra,
    }


class RespostaFalsa:
    def __init__(self, corpo, status=200):
        self.corpo, self.status_code = corpo, status

    def json(self):
        if self.corpo is None:
            raise ValueError("não é JSON")
        return self.corpo


class ShopeeFalsa:
    """Substitui requests.post: guarda os pedidos e devolve sempre os mesmos produtos (ou erros)."""

    def __init__(self, nos=(), respostas=()):
        self.nos, self.respostas, self.pedidos = list(nos), list(respostas), []

    def __call__(self, url, data=None, headers=None, timeout=None):
        self.pedidos.append({"url": url, "data": data, "headers": headers})
        if self.respostas:
            return self.respostas.pop(0)
        return RespostaFalsa({"data": {"productOfferV2": {"nodes": self.nos}}})


def erro(codigo, mensagem="falhou"):
    return RespostaFalsa({"errors": [{"message": mensagem, "extensions": {"code": codigo, "message": mensagem}}]})


@pytest.fixture
def shopee(monkeypatch, tmp_path):
    """Liga a API falsa, credenciais de teste e uma fila vazia temporária."""
    monkeypatch.setenv("SHOPEE_APP_ID", " 123456 \n")
    monkeypatch.setenv("SHOPEE_APP_SECRET", " segredo-teste ")
    monkeypatch.setattr(sa, "load_dotenv", lambda: None)
    monkeypatch.setattr(sa.time, "sleep", lambda s: None)
    fila = tmp_path / "ofertas_fila.json"
    fila.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(aaf, "FILA_PATH", fila)

    def ligar(nos=(), respostas=(), fila_atual=()):
        falsa = ShopeeFalsa(nos, respostas)
        monkeypatch.setattr(sa.requests, "post", falsa)
        fila.write_text(json.dumps(list(fila_atual)), encoding="utf-8")
        return falsa

    return ligar


# --- assinatura e credenciais ---

def test_assinatura_e_sha256_de_appid_timestamp_corpo_e_segredo():
    esperada = hashlib.sha256(b'1231700000000{"query":"{a}"}segredo').hexdigest()
    assert sa.assinar("123", "segredo", '{"query":"{a}"}', 1700000000) == (
        f"SHA256 Credential=123, Timestamp=1700000000, Signature={esperada}"
    )


def test_pedido_assina_exatamente_o_corpo_enviado_com_acentos(shopee, monkeypatch):
    falsa = shopee()
    monkeypatch.setattr(sa.time, "time", lambda: 1700000000.9)
    sa.consultar(sa.montar_query(keyword='garrafa térmica "1L"'))
    pedido = falsa.pedidos[0]
    corpo = pedido["data"]
    assinatura = hashlib.sha256(b"123456" + b"1700000000" + corpo + b"segredo-teste").hexdigest()
    assert pedido["url"] == "https://open-api.affiliate.shopee.com.br/graphql"
    assert pedido["headers"]["Authorization"] == (
        f"SHA256 Credential=123456, Timestamp=1700000000, Signature={assinatura}"
    )
    assert 'keyword: "garrafa térmica \\"1L\\""' in json.loads(corpo)["query"]


@pytest.mark.parametrize("faltando", ["SHOPEE_APP_ID", "SHOPEE_APP_SECRET"])
def test_sem_credencial_nao_chama_a_api_e_explica_onde_pegar(shopee, monkeypatch, faltando):
    falsa = shopee()
    monkeypatch.setenv(faltando, "")
    with pytest.raises(sa.ShopeeApiError, match="affiliate.shopee.com.br"):
        sa.buscar_ofertas()
    assert falsa.pedidos == []


def test_erro_nao_mostra_o_segredo(shopee):
    shopee(respostas=[erro(10020, "Invalid Signature")])
    with pytest.raises(sa.ShopeeApiError) as exc:
        sa.buscar_ofertas()
    assert exc.value.codigo == 10020
    assert "segredo-teste" not in str(exc.value)


def test_resposta_que_nao_e_json_vira_erro_claro(shopee):
    shopee(respostas=[RespostaFalsa(None, 503)])
    with pytest.raises(sa.ShopeeApiError, match="503"):
        sa.consultar("{x}")


# --- busca ---

def test_busca_pede_os_mais_vendidos(shopee):
    falsa = shopee()
    sa.buscar_ofertas()
    consultas = [json.loads(p["data"])["query"] for p in falsa.pedidos]
    assert consultas and all("productOfferV2" in c for c in consultas)
    # Documentação oficial: a lista de destaques (listType) não aceita ordenação junto
    assert all(("sortType: 2" in c) != ("listType: 2" in c) for c in consultas)


def test_erro_em_uma_busca_nao_derruba_as_outras(shopee):
    shopee(nos=[no()], respostas=[erro(11001)])
    assert len(sa.buscar_ofertas()) == 1


def test_limite_de_uso_para_a_busca_e_aproveita_o_que_ja_veio(shopee):
    cheia = RespostaFalsa({"data": {"productOfferV2": {"nodes": [no()]}}})
    falsa = shopee(respostas=[cheia, erro(10030)])
    assert len(sa.buscar_ofertas()) == 1
    assert len(falsa.pedidos) == 2


# --- filtros e formato ---

def test_oferta_no_formato_da_fila():
    oferta = sa.para_oferta(no(item_id=99, preco="67.99", desconto=48, vendas=1234))
    adicionado = oferta.pop("added_at")
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d-03:00", adicionado)
    assert oferta == {
        "title": "Ventilador de Mesa Arno 40cm",
        "source": "Shopee",
        "price": 67.99,
        "original_price": 130.75,
        "discount_percent": 48,
        "url": "https://shopee.com.br/product/77/99",
        "image_url": "https://cf.shopee.com.br/file/99",
        "vendidos": 1234,
    }


@pytest.mark.parametrize("vendas,desconto,entra", [
    (5000, 15, True),    # mais vendido: 15%
    (5000, 14, False),
    (500, 30, True),     # boa saída: 30%
    (500, 29, False),
    (99, 60, False),     # quase sem venda: não entra
])
def test_desconto_minimo_depende_das_vendas(vendas, desconto, entra):
    assert bool(sa.para_oferta(no(vendas=vendas, desconto=desconto))) is entra


def test_respeita_faixa_de_preco():
    assert not sa.para_oferta(no(preco=f"{fila_ml.MIN_PRICE - 0.01:.2f}"))
    assert sa.para_oferta(no(preco=f"{fila_ml.MIN_PRICE:.2f}"))
    assert sa.para_oferta(no(preco=f"{fila_ml.MAX_PRICE:.2f}"))
    assert not sa.para_oferta(no(preco=f"{fila_ml.MAX_PRICE + 0.01:.2f}"))


def test_respeita_nao_serve():
    assert not sa.para_oferta(no(nome="Whey Protein 1kg"))
    assert not sa.para_oferta(no(nome="Capinha para Celular", vendas=500))
    assert sa.para_oferta(no(nome="Capinha para Celular", vendas=5000))


def test_recusa_anuncio_com_preco_que_muda_conforme_a_variacao():
    assert not sa.para_oferta(no(preco="29.90", preco_max="199.90"))
    assert sa.para_oferta(no(preco="100.00", preco_max="105.00"))


def test_recusa_desconto_absurdo():
    assert not sa.para_oferta(no(desconto=90))


@pytest.mark.parametrize("campo", ["productName", "priceMin", "imageUrl", "shopId", "itemId", "priceDiscountRate", "sales"])
def test_produto_com_campo_vazio_e_ignorado(campo):
    assert sa.para_oferta(no(**{campo: None}) if campo not in {"itemId"} else {**no(), "itemId": None}) is None


# --- integração com auto_abastecer_fila ---

def test_nao_repete_produto_nem_titulo_da_fila(shopee):
    fila = [
        {"title": "Outro nome qualquer aqui agora", "url": "https://shopee.com.br/product/77/1"},
        {"title": "Garrafa Termica Inox 1 Litro Azul", "url": "https://www.mercadolivre.com.br/p/MLB1"},
    ] + [{"title": f"Produto{chr(97 + i) * 3}", "url": ""} for i in range(10)]
    shopee(nos=[no(1), no(2, "Garrafa Térmica Inox 1 Litro Preta"), no(3, "Cooler 32 Litros")], fila_atual=fila)
    cands = aaf._collect_shopee_candidates(aaf._load_existing_keys(fila))
    assert [c["url"] for c in cands] == ["https://shopee.com.br/product/77/3"]


def test_nao_repete_familia_das_ultimas_ofertas(shopee):
    fila = [{"title": "Kit 2 Ventiladores Mondial", "url": ""}]
    shopee(nos=[no(1), no(2, "Cooler 32 Litros")], fila_atual=fila)
    assert [c["title"] for c in aaf._collect_shopee_candidates(set())] == ["Cooler 32 Litros"]


def test_verao_vem_primeiro_na_temporada(shopee, monkeypatch):
    monkeypatch.setattr(fila_ml, "is_temporada_verao", lambda hoje=None: True)
    shopee(nos=[no(1, "Teclado Mecânico RGB"), no(2, "Ventilador de Mesa 40cm")])
    assert [c["title"] for c in aaf._collect_shopee_candidates(set())] == ["Ventilador de Mesa 40cm", "Teclado Mecânico RGB"]


def rodar_so_shopee(monkeypatch, n=2):
    def sem_navegador(**k):
        raise AssertionError("a Shopee não deve abrir o navegador")

    monkeypatch.setattr(aaf, "open_browser_context", sem_navegador)
    return aaf.main(["--shopee", str(n), "--ml", "0", "--magalu", "0", "--netshoes", "0",
                     "--pelando", "0", "--hardmob", "0", "--dry-run"])


def test_dry_run_traz_familias_diferentes_sem_navegador_e_sem_gravar(shopee, monkeypatch, capsys):
    shopee(nos=[no(1, vendas=90000), no(2, "Ventilador de Coluna 50cm", vendas=80000), no(3, "Cooler 32 Litros")])
    assert rodar_so_shopee(monkeypatch) == 0
    saida = capsys.readouterr().out
    ofertas = json.loads(saida[saida.index("\n[\n"):])
    assert sorted(o["url"][-1] for o in ofertas) == ["1", "3"]
    assert aaf.FILA_PATH.read_text(encoding="utf-8") == "[]"


def test_sem_credencial_a_rodada_avisa_e_termina_sem_quebrar(shopee, monkeypatch, capsys):
    shopee()
    monkeypatch.setenv("SHOPEE_APP_ID", "")
    assert rodar_so_shopee(monkeypatch) == 0
    assert "SHOPEE_APP_ID" in capsys.readouterr().out


def test_oferta_do_pelando_na_shopee_e_conferida_pela_api(shopee):
    falsa = shopee(nos=[no(5, desconto=20, vendas=10)])
    prod = aaf._verify_pelando_candidate(None, {"loja": "shopee", "url": "https://shopee.com.br/x-i.77.5"}, dry_run=True)
    assert prod["url"] == "https://shopee.com.br/product/77/5"
    consulta = json.loads(falsa.pedidos[0]["data"])["query"]
    assert "itemId: 5" in consulta and "shopId: 77" in consulta


def test_pelando_nao_aceita_outro_produto_devolvido_pela_api(shopee):
    shopee(nos=[no(6)])
    assert aaf._verify_pelando_candidate(None, {"loja": "shopee", "url": "https://shopee.com.br/x-i.77.5"}, dry_run=True) is None
