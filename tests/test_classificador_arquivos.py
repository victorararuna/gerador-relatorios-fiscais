# -*- coding: utf-8 -*-
import io
import json
import os
import sys
import unittest
import zipfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)
if os.path.join(RAIZ, "app") not in sys.path:
    sys.path.insert(0, os.path.join(RAIZ, "app"))

import openpyxl
from app.classificador_arquivos import classificar_arquivo, classificar_lote


def _pdf_simples(texto: str) -> bytes:
    """Gera um PDF mínimo válido em memória com texto extraível por leitor_pdf."""
    conteudo = f"BT /F1 12 Tf 72 720 Td ({texto}) Tj ET".encode("latin-1")
    return (
        b"%PDF-1.4\n"
        b"1 0 obj\n<< /Length " + str(len(conteudo)).encode("ascii") + b" >>\n"
        b"stream\n" + conteudo + b"\nendstream\nendobj\n%%EOF\n"
    )


def _xlsx_simples(linhas: list[list[str]]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    for linha in linhas:
        ws.append(linha)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class TestClassificadorArquivos(unittest.TestCase):
    def test_pdf_sigef_comparativo_despesa_e_divergencia_exercicio(self):
        pdf = _pdf_simples("Comparativo da Despesa Ano Base: 2024 Mes Referencia Dezembro UG 123456")
        res = classificar_arquivo("comp.pdf", pdf, contexto_msc={"ano": 2025})
        self.assertEqual(res["doc_id"], "sigef_comparativo_despesa")
        self.assertEqual(res["categoria"], "complementar")
        self.assertEqual(res["status"], "alerta")
        self.assertEqual(res["informacoes_detectadas"]["ano"], 2024)
        self.assertIn("2024", res["motivo"])
        self.assertIn("2025", res["motivo"])

    def test_pdf_sigef_comparativo_despesa_sem_preposicao_nao_vira_ppp(self):
        pdf = _pdf_simples("Comparativo Despesa Autorizada Empenhada Liquidada e Paga Ano Base: 2025 ppp_ref")
        res = classificar_arquivo(
            "Pessoal/Comparativo/Comparativo Despesa Autorizada Empenhada Liquidada e Paga.pdf",
            pdf,
            contexto_msc={"ano": 2025},
        )
        self.assertEqual(res["doc_id"], "sigef_comparativo_despesa")
        self.assertEqual(res["status"], "adequado")

    def test_pdf_sigef_86331_detalhar_conta_consolidado(self):
        pdf = _pdf_simples(
            "Detalhar Conta Consolidado Conta Contabil 8.6.3.3.1.01.00.00 "
            "Despesa Com Pessoal Nao Executada Orcamentariamente Ano Base: 2025 Mes Referencia Dezembro"
        )
        res = classificar_arquivo("86331/conta.pdf", pdf, contexto_msc={"ano": 2025})
        self.assertEqual(res["doc_id"], "sigef_balancete_86331")
        self.assertEqual(res["status"], "adequado")
        self.assertEqual(res["informacoes_detectadas"]["ano"], 2025)
        self.assertEqual(res["informacoes_detectadas"]["mes"], "Dezembro")

    def test_pdf_corrompido(self):
        res = classificar_arquivo("quebrado.pdf", b"nao e pdf")
        self.assertEqual(res["status"], "inadequado")
        self.assertEqual(res["doc_id"], "desconhecido")
        self.assertEqual(res["confianca"], 0)

    def test_xlsx_siope_valido_e_corrompido(self):
        xlsx = _xlsx_simples([["SIOPE - Manutencao e Desenvolvimento do Ensino"], ["Ano Base: 2025"]])
        res = classificar_arquivo("siope.xlsx", xlsx, contexto_msc={"ano": 2025})
        self.assertEqual(res["doc_id"], "complementar_siope")
        self.assertEqual(res["status"], "adequado")
        self.assertIn("RREO-08", res["relatorios_atendidos"])

        res_bad = classificar_arquivo("ruim.xlsx", b"lixo")
        self.assertEqual(res_bad["status"], "inadequado")

    def test_xls_corrompido(self):
        res = classificar_arquivo("antigo.xls", b"nao e ole2")
        self.assertEqual(res["status"], "inadequado")
        self.assertIn("corrompido", res["motivo"].lower())

    def test_json_rascunho_e_corrompido(self):
        payload = json.dumps({"exercicio": 2025, "ente": "RN", "anexos": []}).encode("utf-8")
        res = classificar_arquivo("rascunho.json", payload, contexto_msc={"ano": 2025})
        self.assertEqual(res["doc_id"], "siconfi_rascunho")
        self.assertEqual(res["categoria"], "siconfi")
        self.assertEqual(res["status"], "adequado")

        res_bad = classificar_arquivo("bad.json", b"{invalido")
        self.assertEqual(res_bad["status"], "inadequado")

    def test_zip_misto_e_zip_corrompido(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("ieo.pdf", _pdf_simples("IEO 162233 Ano Base: 2025"))
            zf.writestr("desconhecido.txt", b"oi")

        resultados = classificar_lote(
            [
                {"name": "pacote.zip", "content": buf.getvalue()},
                {"name": "quebrado.zip", "content": b"not a zip"},
            ],
            contexto_msc={"ano": 2025},
        )
        self.assertEqual(len(resultados), 3)
        self.assertEqual(resultados[0]["doc_id"], "sigef_ieo_162233")
        self.assertEqual(resultados[0]["origem_zip"], "pacote.zip")
        self.assertEqual(resultados[0]["status"], "adequado")
        self.assertEqual(resultados[1]["status"], "inadequado")
        self.assertEqual(resultados[1]["origem_zip"], "pacote.zip")
        self.assertEqual(resultados[2]["status"], "inadequado")
        self.assertEqual(resultados[2]["origem_zip"], "quebrado.zip")


if __name__ == "__main__":
    unittest.main()
