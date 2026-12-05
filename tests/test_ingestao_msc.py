# -*- coding: utf-8 -*-
import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)
if os.path.join(RAIZ, "app") not in sys.path:
    sys.path.insert(0, os.path.join(RAIZ, "app"))

from app.classificador_arquivos import classificar_arquivo, classificar_lote


class TestIngestaoMSC(unittest.TestCase):
    def test_msc_longo_valido(self):
        csv_bytes = (
            "conta_contabil;poder_orgao;valor;natureza_valor\n"
            "622130300;10111;1500.00;C\n"
        ).encode("utf-8")
        nome = "MSC_24_2025_m12_MSCC_msc_orcamentaria_classe6_period_change.csv"
        res = classificar_arquivo(nome, csv_bytes, contexto_msc={"ano": 2025})
        self.assertEqual(res["doc_id"], "msc_longo")
        self.assertEqual(res["categoria"], "msc")
        self.assertEqual(res["status"], "adequado")
        self.assertEqual(res["informacoes_detectadas"]["ano"], 2025)
        self.assertEqual(res["informacoes_detectadas"]["mes"], 12)
        self.assertEqual(res["informacoes_detectadas"]["classes"], [6])

    def test_msc_16col_valido(self):
        csv_bytes = (
            "24;2025-12\n"
            "CONTA;IC1;TIPO1;IC2;TIPO2;IC3;TIPO3;IC4;TIPO4;IC5;TIPO5;IC6;TIPO6;VALOR;TIPO_VALOR;NAT\n"
            "622130300;10111;PO;;;;;;;;;;;;100.00;period_change;C\n"
        ).encode("utf-8")
        res = classificar_arquivo("instancia.csv", csv_bytes, contexto_msc={"ano": 2025})
        self.assertEqual(res["doc_id"], "msc_16col")
        self.assertEqual(res["status"], "adequado")
        self.assertEqual(res["informacoes_detectadas"]["ano"], 2025)
        self.assertEqual(res["informacoes_detectadas"]["mes"], 12)

    def test_msc_colunas_ausentes_e_divergencia_exercicio(self):
        csv_incompleto = b"conta_contabil;valor\n622130300;100.00\n"
        res_incomp = classificar_arquivo("msc_quebrada.csv", csv_incompleto)
        self.assertEqual(res_incomp["status"], "inadequado")
        self.assertIn("colunas obrigatórias", res_incomp["motivo"].lower())

        csv_2024 = (
            "conta_contabil;poder_orgao;valor;natureza_valor\n"
            "622130300;10111;1500.00;C\n"
        ).encode("utf-8")
        lote = classificar_lote(
            [{"name": "MSC_24_2024_m12_MSCC_msc_orcamentaria_classe6_ending_balance.csv", "content": csv_2024}],
            contexto_msc={"ano": 2025},
        )
        self.assertEqual(lote[0]["status"], "alerta")
        self.assertIn("2024", lote[0]["motivo"])


if __name__ == "__main__":
    unittest.main()
