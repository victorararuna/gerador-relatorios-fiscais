# -*- coding: utf-8 -*-
import hashlib
import io
import json
import os
import sys
import unittest
import zipfile

from openpyxl import load_workbook

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

import exportador_siconfi_stn as exp


def _preview_exemplo(rid: str = "RGF-01"):
    return {
        "relatorio_id": rid,
        "titulo": "Demonstrativo da Despesa com Pessoal",
        "modo_usado": "complementar",
        "quadros": [
            {
                "id": "q1",
                "titulo": "Despesa com Pessoal",
                "colunas": ["Despesa com Pessoal", "Set/25", "Out/25", "TOTAL (ÚLT. 12M)", "RPNP"],
                "linhas": [
                    {"nivel": 0, "rotulo": "DESPESA BRUTA COM PESSOAL (I)", "valores": ["R$ 100,50", "R$ 200,00", "R$ 300,50", "R$ 0,00"], "destaque": "grupo"},
                    {"nivel": 1, "rotulo": "Vencimentos", "valores": ["R$ 80,00", "R$ 150,00", "R$ 230,00", "-"], "destaque": ""},
                    {"nivel": 0, "rotulo": "DESPESA TOTAL COM PESSOAL - DTP (VI)", "valores": ["-", "-", "R$ 300,50", "R$ 0,00"], "destaque": "total"},
                ],
            }
        ],
        "cards_inferiores": [
            {
                "titulo": "Limites Legais (LRF)",
                "linhas": [
                    {"rotulo": "% DTP Apurado", "valor": "45,20%", "destaque": "total"},
                ],
            }
        ],
        "validacao": {"checks": [{"nome": "RCL", "ok": True, "valor": "R$ 1.000,00"}]},
    }


class TestExportadorSiconfiStn(unittest.TestCase):
    def test_gerar_xlsx_stn_estrutura(self):
        dados = exp.gerar_xlsx_stn([_preview_exemplo("RGF-01")], "RGF", "RN", 2026, 2)
        wb = load_workbook(io.BytesIO(dados))
        self.assertIn("RGF-Anexo 01", wb.sheetnames)
        self.assertIn("Metadados_STN", wb.sheetnames)
        ws = wb["RGF-Anexo 01"]
        textos_col_a = [str(ws.cell(r, 1).value or "") for r in range(1, ws.max_row + 1)]
        self.assertTrue(any("VERSÃO:" in t for t in textos_col_a))
        self.assertTrue(any(t.startswith("Grupo:") for t in textos_col_a))
        self.assertTrue(any(t.startswith("Quadro:") for t in textos_col_a))
        self.assertIn("Rótulo: Padrão", textos_col_a)

    def test_gerar_csv_stn_formato_americano(self):
        csv_bytes = exp.gerar_csv_stn(_preview_exemplo("RREO-03"), "RN", 2026, 5)
        texto = csv_bytes.decode("utf-8-sig")
        linhas = texto.strip().splitlines()
        self.assertGreater(len(linhas), 2)
        self.assertTrue(linhas[0].startswith("exercicio;demonstrativo;periodicidade;"))
        self.assertIn("100.50", texto)
        self.assertIn("RREO-Anexo 03", texto)

    def test_gerar_pacote_zip_stn_manifesto(self):
        zbytes, manifesto = exp.gerar_pacote_zip_stn(
            [_preview_exemplo("RGF-01"), _preview_exemplo("RGF-02")],
            "RGF",
            "RN",
            2026,
            2,
        )
        self.assertEqual(manifesto["versao_stn"], "v14")
        with zipfile.ZipFile(io.BytesIO(zbytes), "r") as zf:
            nomes = zf.namelist()
            self.assertIn("manifesto_siconfi.json", nomes)
            self.assertTrue(any(n.endswith(".xlsx") for n in nomes))
            self.assertTrue(any(n.endswith(".csv") for n in nomes))
            man_lido = json.loads(zf.read("manifesto_siconfi.json").decode("utf-8"))
            for arq in man_lido["arquivos"]:
                conteudo = zf.read(arq["arquivo"])
                self.assertEqual(hashlib.sha256(conteudo).hexdigest(), arq["sha256"])


if __name__ == "__main__":
    unittest.main()
