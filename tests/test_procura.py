"""Escolha de ofertas pela procura (mais vendidos), sem olhar o preço."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fila_ml as f


class TestProcura(unittest.TestCase):
    def test_ler_cartao(self):
        self.assertEqual(f.ler_procura("1º MAIS VENDIDO\nLiquidificador 4.8 | +250mil vendidos"), (1, 250000))
        self.assertEqual(f.ler_procura("12º MAIS VENDIDO Fone | +1,5 mil vendidos"), (12, 1500))
        self.assertEqual(f.ler_procura("Cabo +500 vendidos"), (0, 500))
        self.assertEqual(f.ler_procura("Copo +1M vendidos"), (0, 1000000))
        self.assertEqual(f.ler_procura("MAIS VENDIDO Ventilador R$ 199"), (0, 0))

    def test_procura_ganha_de_comissao_e_desconto(self):
        campeao = f.pontuar("Liquidificador Mondial", 106, 20, posicao=1, vendidos=250000)
        self.assertGreater(campeao, f.pontuar("Patinete Infantil", 372, 60))

    def test_preco_nao_decide(self):
        barato = f.pontuar("Air Fryer Mondial", 90, 30, 3, 50000)
        caro = f.pontuar("Air Fryer Mondial", 900, 30, 3, 50000)
        self.assertLessEqual(abs(barato - caro), 10)

    def test_nao_repete_familia(self):
        rec = {f.familia("Patinete Skatenet Max")}
        self.assertLess(f.pontuar("Patinetes Led", 300, 50, 1, 100000, rec), f.pontuar("Garrafa Stanley", 150, 25, 10, 5000, rec))
        self.assertEqual(f.familia("Kit 2 Ventiladores Arno"), "ventilador")

    def test_filtros(self):
        self.assertTrue(f.nao_serve("Smartphone Motorola"))
        self.assertFalse(f.nao_serve("Smartphone Motorola", procura=True))
        self.assertFalse(f.nao_serve("Armário de Cozinha", procura=True))
        for ruim in (
            "Whey Protein 1kg",
            "Xbox Gift Card R$ 100 (Digital)",
            "Placa mãe LGA 1700 - Gigabyte B760M Aorus Elite DDR5 (Micro ATX)",
            "Aperitivo Aperol 750ml",
            "Café Gourmet Grãos 100% Arábica 1kg Torra Média",
            "Carrinho Miniatura Burago F1 1:43 Red Bull Rb20",
            "Bburago 1:43 Race Formula Mercedes W16 w/Helmet (2025) Antonelli #12",
            "1/43 F-1 2025 MERCEDES - AMG W16#63 RUSSELL COM PILOTO",
            "Café Especial Orfeu Varietais Acauã Grãos 250g",
            "Kit de 4 pneus Pirelli Cinturato P1 195/65R15",
            "Macaco Hidraulico Tipo Jacare Até 2 Toneladas",
            "Processador AMD Ryzen 5 5600 AM4",
            "Placa de Video RTX 4060 8GB",
            "Red Bull Energético Pomelo Sem Açúcar 4 latas",
        ):
            self.assertTrue(f.nao_serve(ruim, procura=True), f"Deveria bloquear: {ruim}")
        # Não dar falso positivo em produtos de cozinha e verão
        for bom in (
            "Processador de Alimentos Philips Walita",
            "Caixa Térmica Cooler Mor 34 Litros",
            "Ventilador de Mesa Mondial 40cm",
        ):
            self.assertFalse(f.nao_serve(bom, procura=True), f"Não deveria bloquear: {bom}")
        self.assertEqual(f.min_desconto_para("Air Fryer", True), 15)
        self.assertEqual(f.min_desconto_para("Air Fryer"), 30)

    def test_kits_liberados_e_bonificados(self):
        self.assertTrue(f.is_kit("Kit 5 Camisetas Basicas Algodao"))
        self.assertTrue(f.is_kit("Conjunto 10 Potes Hermeticos"))
        self.assertTrue(f.is_kit("Jogo de Toalhas 4 Pecas"))
        self.assertFalse(f.is_kit("Cueca Boxer Lupo Avulsa"))
        self.assertFalse(f.is_kit("Jogo PS5 Spider-Man"))

        # Avulsos baratos continuam fora sem procura; em formato de kit passam
        self.assertTrue(f.nao_serve("Cueca Boxer Lupo"))
        self.assertFalse(f.nao_serve("Kit 5 Cuecas Boxer Lupo"))
        self.assertTrue(f.nao_serve("Pote Hermetico 500ml"))
        self.assertFalse(f.nao_serve("Kit 10 Potes Hermeticos"))
        self.assertFalse(f.nao_serve("Kit 4 Toalhas de Banho"))

        # Bloqueados e acessórios de celular continuam barrados mesmo sendo kit
        self.assertTrue(f.nao_serve("Kit 6 Cervejas Heineken", procura=True))
        self.assertTrue(f.nao_serve("Kit Capinha + Pelicula iPhone"))

        # Bônus leve para kits (e extra até R$ 120), sem atropelar um campeão muito mais procurado
        avulso = f.pontuar("Liquidificador Mondial", 89, 40, 0, 5000)
        kit_impulso = f.pontuar("Kit 5 Camisetas Algodao", 89, 40, 0, 5000)
        kit_caro = f.pontuar("Kit 5 Camisetas Algodao", 200, 40, 0, 5000)
        self.assertGreater(kit_impulso, avulso)
        self.assertGreater(kit_impulso, kit_caro)

    def test_destaques_vitrine_prioridade(self):
        for bom in (
            "Passadeira a Vapor Oster Portátil 240ml",
            "Aspirador Automotivo Portátil USB Forte Sucção",
            "Soprador de Ar Portátil Recarregável",
            "Organizador Giratório de Bambu com 2 Andares",
            "Kit 6 Potes Herméticos Vidro 640ml",
            "Kit 50 Cabides de Veludo Slim Antideslizante",
        ):
            self.assertFalse(f.nao_serve(bom), f"Deveria aceitar: {bom}")
            self.assertTrue(f.is_prioridade(bom), f"Deveria ser prioridade: {bom}")
            self.assertTrue(f.is_atrativo(bom), f"Deveria ser atrativo: {bom}")


if __name__ == "__main__":
    unittest.main()
