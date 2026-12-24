from datetime import date

import vendas_lojas as vl

ML = """Cliques totais
150
1546%
Ordens estimadas
12
Vendas não efetivadas
13 vendas

Produtos
Ganho por venda
	
Status


21/dez
#2000000000000001
Kit 2 Câmeras De Segurança Woosh A28b Full Hd Dupla Lente Com Visão Noturna Colorida
Categoria: Segurança para Casa
	
WOOSH
	
R$
100
,
40
1 unidade
	
R$
12
,
50
Venda direta: 12%
	

EM REVISÃO



11/dez
#2000000000000002
Pulseira Para Relógio
Categoria: Acessórios
	
LOJA
	
R$
1.032
1 unidade
	
R$
2
,
76
Venda indireta: 10.5%
	

EM REVISÃO

09/dez
#2000000000000003
Patinete Infantil Dobrável
Categoria: Patinetes
	
LOJA
	
R$
198
,
90
1 unidade
	
R$
0
Venda direta: 18%

CANCELADA
Por devolução

1
2
Seguinte
"""
MAGALU = """Pedido:
1000000000000001
Faturado
Data

30/08/2025

Cliente

Fulano De Tal

Smartphone Samsung Galaxy A36 256GB
Valor total

R$ 1.500,10

Comissão inicial

R$ 50,05

Desconto cupom

- R$ 30,00

Sua comissão

R$ 20,05
"""


def test_mercado_livre():
    v = vl.ler_ml(ML, date(2026, 12, 24))
    assert [(x["dia"], x["valor"], x["ganho"], x["direta"], x["status"]) for x in v] == [
        ("2026-12-21", 100.40, 12.50, 1, "em revisão"), ("2026-12-11", 1032.0, 2.76, 0, "em revisão"), ("2026-12-09", 198.90, 0.0, 1, "cancelada")]
    assert vl.ler_ml_cliques(ML) == 150
    assert vl.ler_ml(ML, date(2027, 1, 3))[0]["dia"] == "2026-12-21"


def test_magalu_sem_dado_do_cliente():
    v = vl.ler_magalu(MAGALU)
    assert len(v) == 1 and (v[0]["dia"], v[0]["valor"], v[0]["ganho"]) == ("2025-08-30", 1500.10, 20.05)
    assert v[0]["titulo"].startswith("Smartphone") and "Fulano" not in str(v) and "1000000000000001" not in str(v)


def test_liga_venda_ao_achadinho():
    fila = [{"title": "Kit 2 Câmeras de Segurança Woosh A28B Full HD Dupla Lente", "source": "Mercado Livre", "added_at": "2026-12-18"},
            {"title": "Pulseira Para Relógio Preta Lisa", "source": "Mercado Livre", "added_at": "2026-12-01"}]
    v = vl.ler_ml(ML, date(2026, 12, 24))
    assert [vl.achar_oferta(x, fila) for x in v] == [1, None, None]


def test_etiquetas():
    t = "Vendas\nEtiquetas de rastreamento\nEtiqueta de rastreamento\n\t\nCliques\n\t\nUnidades vendidas\n\t\nTaxa de conversão\n\t\nGanho estimado\n\n\nachadinhoswhatsapp\n\t\n1.214\n\t\n12\n\t\n5,61%\n\t\nR$87,20\n\n\nachadinhosvitrine\n\t\n3\n\t\n0\n\t\n0%\n\t\nR$0"
    assert vl.ler_ml_etiquetas(t) == [{"nome": "achadinhoswhatsapp", "cliques": 1214, "vendas": 12, "ganho": 87.20},
                                      {"nome": "achadinhosvitrine", "cliques": 3, "vendas": 0, "ganho": 0.0}]
