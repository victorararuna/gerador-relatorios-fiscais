# -*- coding: utf-8 -*-
"""Renderizador oficial do RREO (5º Bimestre/2026) em XLSX padrão de publicação Siconfi.

Gera um workbook completo com 13 abas:
  - Capa e Validação
  - Anexo 01 (Balanço Orçamentário)
  - Anexo 02 (Despesa por Função e Subfunção)
  - Anexo 03 (Receita Corrente Líquida)
  - Anexo 04 (Receitas e Despesas Previdenciárias)
  - Anexo 06 (Resultados Primário e Nominal)
  - Anexo 07 (Restos a Pagar por Poder e Órgão)
  - Anexo 08 (MDE)
  - Anexo 09 (Operações de Crédito × Despesas de Capital)
  - Anexo 11 (Alienação de Ativos)
  - Anexo 12 (ASPS)
  - Anexo 13 (PPP)
  - Anexo 14 (Demonstrativo Simplificado)
"""
from __future__ import annotations

import os
from typing import Dict, List, Optional, Sequence, Tuple

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

FMT_VAL = '#,##0.00;[Red]-#,##0.00;"-"'
FMT_PCT = '0.00%'

BORDA_FINA = Border(
    left=Side(style="thin", color="FFD0D7DE"),
    right=Side(style="thin", color="FFD0D7DE"),
    top=Side(style="thin", color="FFD0D7DE"),
    bottom=Side(style="thin", color="FFD0D7DE"),
)

FILL_CAB = PatternFill("solid", fgColor="FF1F4E78")
FILL_SEC = PatternFill("solid", fgColor="FFD9E1F2")
FILL_TOT = PatternFill("solid", fgColor="FFFFF2CC")
FILL_SUB = PatternFill("solid", fgColor="FFF2F2F2")
FILL_OK = PatternFill("solid", fgColor="FFC6EFCE")
FILL_ERR = PatternFill("solid", fgColor="FFFFC7CE")

FONT_INST = Font(name="Calibri", size=11, bold=True, color="FF1F4E78")
FONT_SUB = Font(name="Calibri", size=9, italic=True, color="FF4A5568")
FONT_CAB = Font(name="Calibri", size=9, bold=True, color="FFFFFFFF")
FONT_N0 = Font(name="Calibri", size=9, bold=True, color="FF111827")
FONT_N1 = Font(name="Calibri", size=9, bold=True, color="FF1F2937")
FONT_N2 = Font(name="Calibri", size=9, bold=False, color="FF374151")
FONT_NOTA = Font(name="Calibri", size=8, italic=True, color="FF4A5568")


def _cab_institucional(ws, meta: dict, titulo: str, base_legal: str, ncols: int, nota: str = "") -> int:
    ws.views.sheetView[0].showGridLines = True
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True

    ws["A1"] = f"{meta['nome_ente']} (IBGE {meta['ibge']} / {meta['uf']})"
    ws["A1"].font = FONT_INST
    ws["A2"] = "RELATÓRIO RESUMIDO DA EXECUÇÃO ORÇAMENTÁRIA — ORÇAMENTOS FISCAL E DA SEGURIDADE SOCIAL"
    ws["A2"].font = FONT_N1
    ws["A3"] = f"{titulo} — {meta['bimestre']}º Bimestre de {meta['ano']} (Janeiro a Outubro/{meta['ano']})"
    ws["A3"].font = FONT_N0
    ws["A4"] = f"{base_legal} | Fonte: Matriz de Saldos Contábeis (MSC/Siconfi) — Janela RCL: {meta['janela_rcl']}"
    ws["A4"].font = FONT_SUB
    ws.cell(4, ncols, "Em Reais").font = FONT_SUB
    ws.cell(4, ncols).alignment = Alignment(horizontal="right")
    if nota:
        ws["A5"] = nota
        ws["A5"].font = FONT_NOTA
        return 7
    return 6


def _header_row(ws, lin: int, colunas: Sequence[str], larguras: Sequence[int]) -> None:
    ws.row_dimensions[lin].height = 28
    for idx, (titulo, larg) in enumerate(zip(colunas, larguras), start=1):
        c = ws.cell(lin, idx, titulo)
        c.font = FONT_CAB
        c.fill = FILL_CAB
        c.border = BORDA_FINA
        c.alignment = Alignment(
            horizontal="left" if idx == 1 else "center",
            vertical="center",
            wrap_text=True,
        )
        ws.column_dimensions[get_column_letter(idx)].width = larg


def _cel_num(ws, lin: int, col: int, val: Optional[float], nivel: int,
             fmt: str = FMT_VAL, fill: Optional[PatternFill] = None) -> None:
    c = ws.cell(lin, col)
    c.border = BORDA_FINA
    if fill:
        c.fill = fill
    if val is None:
        c.value = "N/D"
        c.font = FONT_SUB
        c.alignment = Alignment(horizontal="right", vertical="center")
        return
    c.value = float(val)
    c.number_format = fmt
    c.font = FONT_N0 if nivel == 0 else (FONT_N1 if nivel == 1 else FONT_N2)
    c.alignment = Alignment(horizontal="right", vertical="center")


def _cel_txt(ws, lin: int, col: int, txt: str, nivel: int, fill: Optional[PatternFill] = None) -> None:
    c = ws.cell(lin, col, txt)
    c.border = BORDA_FINA
    if fill:
        c.fill = fill
    c.font = FONT_N0 if nivel == 0 else (FONT_N1 if nivel == 1 else FONT_N2)
    c.alignment = Alignment(horizontal="left", vertical="center", wrap_text=False)


def _fill_nivel(nivel: int, rotulo: str = "") -> Optional[PatternFill]:
    r_up = (rotulo or "").upper()
    if nivel == 0:
        if r_up.startswith(("TOTAL", "SUBTOTAL", "RECEITA CORRENTE LÍQUIDA", "RESULTADO")):
            return FILL_TOT
        return FILL_SEC
    if nivel == 1:
        return FILL_SUB
    return None


def _render_capa(wb: Workbook, res: dict) -> None:
    meta = res["meta"]
    ws = wb.create_sheet("Capa e Validação")
    ws.views.sheetView[0].showGridLines = True
    ws.column_dimensions["A"].width = 56
    ws.column_dimensions["B"].width = 24
    ws.column_dimensions["C"].width = 16
    ws.column_dimensions["D"].width = 58

    ws["A1"] = f"RREO {meta['ano']} — {meta['bimestre']}º Bimestre — {meta['nome_ente']} ({meta['uf']})"
    ws["A1"].font = Font(name="Calibri", size=14, bold=True, color="FF1F4E78")
    ws["A2"] = "Demonstrativo gerado integralmente a partir das Matrizes de Saldos Contábeis (MSC/Siconfi), sem gabarito."
    ws["A2"].font = FONT_SUB

    _header_row(ws, 4, ["Indicador / Identificação", "Valor", "Unidade", "Observação"], [56, 24, 16, 58])
    r1 = res["A1"]["resumo"]
    a3 = res["A3"]
    a6ac = res["A6"]["resultados_acima"]
    a6ab = res["A6"]["abaixo"]
    a8i = res["A8"]["indicadores"]
    a12 = res["A12"]
    a13 = res["A13"]

    resumo_rows = [
        ("Ente Federativo", f"{meta['nome_ente']} ({meta['uf']})", "IBGE " + str(meta["ibge"]), "Esfera Estadual"),
        ("Período de Referência", f"{meta['bimestre']}º Bimestre/{meta['ano']}", "Jan–Out/2026", f"Janela RCL: {meta['janela_rcl']}"),
        ("Arquivos MSC Lidos", meta["arquivos_msc"], "CSVs", "Classes 1, 2, 3, 4, 5, 6 e 8"),
        ("Receitas Realizadas Totais (Anexo 01 - V)", r1["rec_total_v"], "R$", "Exceto intra + Intra + Refinanciamento"),
        ("Despesas Empenhadas Totais (Anexo 01 - XII)", r1["emp_ate_total"], "R$", "Bate ao centavo com Anexo 02 (III)"),
        ("Despesas Liquidadas Totais (Anexo 01 - XII)", r1["liq_ate_total"], "R$", "Bate ao centavo com Anexo 02 (III)"),
        ("Despesas Pagas Totais (Anexo 01 - XII)", r1["pago_ate_total"], "R$", "Conta 6.2.2.1.3.04.00"),
        ("Receita Corrente Líquida — RCL (Anexo 03 - III)", a3["rcl"], "R$", "Últimos 12 meses (Nov/2025 a Out/2026)"),
        ("Resultado Primário Acima da Linha (Sem RPPS)", a6ac["rp_sem_rpps"], "R$", "Anexo 06 — Linha XXXV"),
        ("Dívida Consolidada Líquida — DCL (Out/2026)", a6ab["atu"]["dcl"], "R$", "Anexo 06 — Linha XLII(b)"),
        ("% Aplicação em MDE até o Bimestre", a8i["pct_mde"], "%", "Anexo 08 — Limite constitucional 25%"),
        ("% Aplicação em ASPS até o Bimestre", a12["pct_aplicado"], "%", "Anexo 12 — Limite LC 141/2012 12%"),
        ("% Despesas de PPP sobre RCL", a13["pct_limite"], "%", "Anexo 13 — Limite Lei 11.079/2004 5%"),
    ]
    lin = 5
    for k, v, un, obs in resumo_rows:
        _cel_txt(ws, lin, 1, k, 1)
        if isinstance(v, (int, float)) and un != "CSVs":
            _cel_num(ws, lin, 2, v, 1, FMT_PCT if un == "%" else FMT_VAL)
        else:
            c = ws.cell(lin, 2, v)
            c.border = BORDA_FINA
            c.font = FONT_N1
            c.alignment = Alignment(horizontal="right")
        _cel_txt(ws, lin, 3, un, 2)
        _cel_txt(ws, lin, 4, obs, 2)
        lin += 1

    lin += 1
    _header_row(ws, lin, ["Checagem de Consistência Contábil Interna", "Diferença / Valor", "Status", "Critério MDF 15ª Ed."], [56, 24, 16, 58])
    lin += 1
    for chk in res["verificacoes"]:
        _cel_txt(ws, lin, 1, chk["nome"], 2)
        _cel_num(ws, lin, 2, chk["valor"], 2)
        c = ws.cell(lin, 3, "OK" if chk["ok"] else "FALHA")
        c.border = BORDA_FINA
        c.fill = FILL_OK if chk["ok"] else FILL_ERR
        c.font = FONT_N0
        c.alignment = Alignment(horizontal="center", vertical="center")
        _cel_txt(ws, lin, 4, chk.get("obs") or "Identidade contábil verificada sem gabarito", 2)
        lin += 1


def _render_anexo1(wb: Workbook, res: dict) -> None:
    ws = wb.create_sheet("Anexo 01")
    a1 = res["A1"]
    lin = _cab_institucional(
        ws, res["meta"], "BALANÇO ORÇAMENTÁRIO",
        "RREO - Anexo 1 (LRF, Art. 52, inciso I, alíneas 'a' e 'b' do inciso II e § 1º)", 11,
    )
    cols_rec = [
        "RECEITAS ORÇAMENTÁRIAS", "PREVISÃO INICIAL", "PREVISÃO ATUALIZADA (a)",
        "NO BIMESTRE (b)", "% (b/a)", "ATÉ O BIMESTRE (c)", "% (c/a)", "SALDO (a - c)",
    ]
    w_rec = [58, 17, 17, 17, 10, 17, 10, 17]
    _header_row(ws, lin, cols_rec, w_rec)
    lin += 1
    for row in a1["receitas"]:
        fl = _fill_nivel(row["nivel"], row["rotulo"])
        _cel_txt(ws, lin, 1, row["rotulo"], row["nivel"], fl)
        _cel_num(ws, lin, 2, row["prev_ini"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 3, row["prev_atu"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 4, row["no_bim"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 5, row["pct_bim"], row["nivel"], FMT_PCT, fl)
        _cel_num(ws, lin, 6, row["ate_bim"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 7, row["pct_ate"], row["nivel"], FMT_PCT, fl)
        _cel_num(ws, lin, 8, row["saldo"], row["nivel"], FMT_VAL, fl)
        lin += 1

    lin += 1
    cols_desp = [
        "DESPESAS ORÇAMENTÁRIAS", "DOTAÇÃO INICIAL (d)", "DOTAÇÃO ATUALIZADA (e)",
        "EMPENHADAS NO BIM.", "EMPENHADAS ATÉ BIM. (f)", "SALDO (g) = (e - f)",
        "LIQUIDADAS NO BIM.", "LIQUIDADAS ATÉ BIM. (h)", "SALDO (i) = (e - h)",
        "PAGAS ATÉ BIM. (j)", "INSCRITAS EM RPNP (k)",
    ]
    w_desp = [58, 17, 17, 17, 17, 17, 17, 17, 17, 17, 17]
    _header_row(ws, lin, cols_desp, w_desp)
    lin += 1
    for row in a1["despesas"]:
        fl = _fill_nivel(row["nivel"], row["rotulo"])
        _cel_txt(ws, lin, 1, row["rotulo"], row["nivel"], fl)
        _cel_num(ws, lin, 2, row["dot_ini"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 3, row["dot_atu"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 4, row["emp_bim"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 5, row["emp_ate"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 6, row["saldo_emp"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 7, row["liq_bim"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 8, row["liq_ate"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 9, row["saldo_liq"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 10, row["pago_ate"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 11, row["rp_np"], row["nivel"], FMT_VAL, fl)
        lin += 1

    lin += 1
    _header_row(ws, lin, ["QUADRO DE RECEITAS INTRA-ORÇAMENTÁRIAS (Detalhamento II)"] + cols_rec[1:], w_rec)
    lin += 1
    for row in a1["receitas_intra"]:
        fl = _fill_nivel(row["nivel"], row["rotulo"])
        _cel_txt(ws, lin, 1, row["rotulo"], row["nivel"], fl)
        _cel_num(ws, lin, 2, row["prev_ini"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 3, row["prev_atu"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 4, row["no_bim"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 5, row["pct_bim"], row["nivel"], FMT_PCT, fl)
        _cel_num(ws, lin, 6, row["ate_bim"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 7, row["pct_ate"], row["nivel"], FMT_PCT, fl)
        _cel_num(ws, lin, 8, row["saldo"], row["nivel"], FMT_VAL, fl)
        lin += 1

    lin += 1
    _header_row(ws, lin, ["QUADRO DE DESPESAS INTRA-ORÇAMENTÁRIAS (Detalhamento IX)"] + cols_desp[1:], w_desp)
    lin += 1
    for row in a1["despesas_intra"]:
        fl = _fill_nivel(row["nivel"], row["rotulo"])
        _cel_txt(ws, lin, 1, row["rotulo"], row["nivel"], fl)
        _cel_num(ws, lin, 2, row["dot_ini"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 3, row["dot_atu"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 4, row["emp_bim"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 5, row["emp_ate"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 6, row["saldo_emp"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 7, row["liq_bim"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 8, row["liq_ate"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 9, row["saldo_liq"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 10, row["pago_ate"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 11, row["rp_np"], row["nivel"], FMT_VAL, fl)
        lin += 1
    ws.freeze_panes = "B7"


def _render_anexo2(wb: Workbook, res: dict) -> None:
    ws = wb.create_sheet("Anexo 02")
    a2 = res["A2"]
    lin = _cab_institucional(
        ws, res["meta"], "DEMONSTRATIVO DA EXECUÇÃO DAS DESPESAS POR FUNÇÃO/SUBFUNÇÃO",
        "RREO - Anexo 2 (LRF, Art. 52, inciso II, alínea 'c')", 12,
    )
    cols = [
        "FUNÇÃO / SUBFUNÇÃO", "DOTAÇÃO INICIAL", "DOTAÇÃO ATUALIZADA (a)",
        "EMPENHADAS NO BIM.", "EMPENHADAS ATÉ BIM. (b)", "% (b/total)",
        "SALDO (c) = (a - b)", "LIQUIDADAS NO BIM.", "LIQUIDADAS ATÉ BIM. (d)",
        "% (d/total)", "SALDO (e) = (a - d)", "INSCRITAS EM RPNP (f)",
    ]
    w = [52, 16, 16, 16, 16, 10, 16, 16, 16, 10, 16, 16]
    _header_row(ws, lin, cols, w)
    lin += 1
    for row in a2["linhas"]:
        fl = _fill_nivel(row["nivel"], row["rotulo"])
        _cel_txt(ws, lin, 1, row["rotulo"], row["nivel"], fl)
        _cel_num(ws, lin, 2, row["dot_ini"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 3, row["dot_atu"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 4, row["emp_bim"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 5, row["emp_ate"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 6, row["pct_emp"], row["nivel"], FMT_PCT, fl)
        _cel_num(ws, lin, 7, row["saldo_emp"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 8, row["liq_bim"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 9, row["liq_ate"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 10, row["pct_liq"], row["nivel"], FMT_PCT, fl)
        _cel_num(ws, lin, 11, row["saldo_liq"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 12, row["rp_np"], row["nivel"], FMT_VAL, fl)
        lin += 1
    ws.freeze_panes = "B7"


def _render_anexo3(wb: Workbook, res: dict) -> None:
    ws = wb.create_sheet("Anexo 03")
    a3 = res["A3"]
    lin = _cab_institucional(
        ws, res["meta"], "DEMONSTRATIVO DA RECEITA CORRENTE LÍQUIDA",
        "RREO - Anexo 3 (LRF, Art. 53, inciso I)", 15,
    )
    cols = ["ESPECIFICAÇÃO"] + a3["meses_labels"] + ["TOTAL (12 MESES)", "PREVISÃO ATUALIZADA 2026"]
    w = [56] + [14] * 12 + [18, 18]
    _header_row(ws, lin, cols, w)
    lin += 1
    for row in a3["linhas"]:
        fl = _fill_nivel(row["nivel"], row["rotulo"])
        _cel_txt(ws, lin, 1, row["rotulo"], row["nivel"], fl)
        for k, v in enumerate(row["meses"], start=2):
            _cel_num(ws, lin, k, v, row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 14, row["total"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 15, row["previsao"], row["nivel"], FMT_VAL, fl)
        lin += 1
    ws.freeze_panes = "B7"


def _render_anexo4(wb: Workbook, res: dict) -> None:
    ws = wb.create_sheet("Anexo 04")
    a4 = res["A4"]
    lin = _cab_institucional(
        ws, res["meta"], "DEMONSTRATIVO DAS RECEITAS E DESPESAS PREVIDENCIÁRIAS DO RPPS E DOS MILITARES",
        "RREO - Anexo 4 (LRF, Art. 53, inciso II)", 6,
        nota="Nota: Exercício corrente apurado integralmente na MSC (Out/2026). Colunas do exercício anterior dependem das MSCs mensais históricas do mesmo bimestre do ano anterior.",
    )

    def _rec_bloco(titulo: str, linhas: List[dict]) -> None:
        nonlocal lin
        _header_row(ws, lin, [titulo, "PREVISÃO ATUALIZADA (a)", "RECEITAS REALIZADAS ATÉ BIM. (b)", "", "", ""], [56, 18, 20, 16, 16, 16])
        lin += 1
        for row in linhas:
            fl = _fill_nivel(row["nivel"], row["rotulo"])
            _cel_txt(ws, lin, 1, row["rotulo"], row["nivel"], fl)
            _cel_num(ws, lin, 2, row["prev"], row["nivel"], FMT_VAL, fl)
            _cel_num(ws, lin, 3, row["real"], row["nivel"], FMT_VAL, fl)
            lin += 1

    def _desp_bloco(titulo: str, linhas: List[dict], resultado: dict) -> None:
        nonlocal lin
        _header_row(ws, lin, [titulo, "DOTAÇÃO ATUALIZADA", "EMPENHADAS ATÉ BIM.", "LIQUIDADAS ATÉ BIM.", "PAGAS ATÉ BIM.", "INSCRITAS EM RPNP"], [56, 18, 18, 18, 18, 18])
        lin += 1
        for row in linhas:
            fl = _fill_nivel(row["nivel"], row["rotulo"])
            _cel_txt(ws, lin, 1, row["rotulo"], row["nivel"], fl)
            _cel_num(ws, lin, 2, row["dot"], row["nivel"], FMT_VAL, fl)
            _cel_num(ws, lin, 3, row["emp"], row["nivel"], FMT_VAL, fl)
            _cel_num(ws, lin, 4, row["liq"], row["nivel"], FMT_VAL, fl)
            _cel_num(ws, lin, 5, row["pag"], row["nivel"], FMT_VAL, fl)
            _cel_num(ws, lin, 6, row["rpnp"], row["nivel"], FMT_VAL, fl)
            lin += 1
        fl = FILL_TOT
        _cel_txt(ws, lin, 1, resultado["rotulo"], 0, fl)
        _cel_num(ws, lin, 2, resultado["prev"], 0, FMT_VAL, fl)
        _cel_num(ws, lin, 4, resultado["real"], 0, FMT_VAL, fl)
        lin += 1

    def _extra_bloco(titulo: str, col2: str, itens: List[dict]) -> None:
        nonlocal lin
        _header_row(ws, lin, [titulo, col2], [56, 20])
        lin += 1
        for it in itens:
            _cel_txt(ws, lin, 1, it["rotulo"], 2)
            _cel_num(ws, lin, 2, it["valor"], 2)
            lin += 1

    _rec_bloco("FUNDO EM CAPITALIZAÇÃO — RECEITAS PREVIDENCIÁRIAS", a4["capitalizacao"]["receitas"])
    _desp_bloco("FUNDO EM CAPITALIZAÇÃO — DESPESAS PREVIDENCIÁRIAS", a4["capitalizacao"]["despesas"], a4["capitalizacao"]["resultado"])
    _extra_bloco("FUNDO EM CAPITALIZAÇÃO — APORTES DE RECURSOS", "APORTES REALIZADOS", a4["capitalizacao"]["aportes"])
    _extra_bloco("FUNDO EM CAPITALIZAÇÃO — BENS E DIREITOS DO RPPS", "SALDO ATUAL", a4["capitalizacao"]["bens"])
    lin += 1

    _rec_bloco("FUNDO EM REPARTIÇÃO — RECEITAS PREVIDENCIÁRIAS", a4["reparticao"]["receitas"])
    _desp_bloco("FUNDO EM REPARTIÇÃO — DESPESAS PREVIDENCIÁRIAS", a4["reparticao"]["despesas"], a4["reparticao"]["resultado"])
    _extra_bloco("FUNDO EM REPARTIÇÃO — APORTES DE RECURSOS", "APORTES REALIZADOS", a4["reparticao"]["aportes"])
    _extra_bloco("FUNDO EM REPARTIÇÃO — BENS E DIREITOS DO RPPS", "SALDO ATUAL", a4["reparticao"]["bens"])
    lin += 1

    _rec_bloco("ADMINISTRAÇÃO DO RPPS — RECEITAS", a4["administracao"]["receitas"])
    _desp_bloco("ADMINISTRAÇÃO DO RPPS — DESPESAS", a4["administracao"]["despesas"], a4["administracao"]["resultado"])
    _extra_bloco("ADMINISTRAÇÃO DO RPPS — BENS E DIREITOS", "SALDO ATUAL", a4["administracao"]["bens"])
    lin += 1

    _rec_bloco("BENEFÍCIOS PREVIDENCIÁRIOS MANTIDOS PELO TESOURO — RECEITAS", a4["tesouro"]["receitas"])
    _desp_bloco("BENEFÍCIOS PREVIDENCIÁRIOS MANTIDOS PELO TESOURO — DESPESAS", a4["tesouro"]["despesas"], a4["tesouro"]["resultado"])
    lin += 1

    _rec_bloco("SISTEMA DE PROTEÇÃO SOCIAL DOS MILITARES — RECEITAS", a4["militares"]["receitas"])
    _desp_bloco("SISTEMA DE PROTEÇÃO SOCIAL DOS MILITARES — DESPESAS", a4["militares"]["despesas"], a4["militares"]["resultado"])
    ws.freeze_panes = "B7"


def _render_anexo6(wb: Workbook, res: dict) -> None:
    ws = wb.create_sheet("Anexo 06")
    a6 = res["A6"]
    lin = _cab_institucional(
        ws, res["meta"], "DEMONSTRATIVO DOS RESULTADOS PRIMÁRIO E NOMINAL",
        "RREO - Anexo 6 (LRF, Art. 53, inciso III)", 8,
        nota="Nota: Meta Fiscal fixada na LDO é dado externo à MSC (marcada como N/D).",
    )

    _header_row(ws, lin, ["ACIMA DA LINHA — RECEITAS PRIMÁRIAS", "PREVISÃO ATUALIZADA", "RECEITAS REALIZADAS (a)"], [64, 20, 20])
    lin += 1
    for row in a6["receitas"]:
        fl = _fill_nivel(row["nivel"], row["rotulo"])
        _cel_txt(ws, lin, 1, row["rotulo"], row["nivel"], fl)
        _cel_num(ws, lin, 2, row["prev"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 3, row["real"], row["nivel"], FMT_VAL, fl)
        lin += 1

    lin += 1
    _header_row(
        ws, lin,
        ["ACIMA DA LINHA — DESPESAS PRIMÁRIAS", "DOTAÇÃO ATUALIZADA", "DESPESAS EMPENHADAS",
         "DESPESAS LIQUIDADAS", "DESPESAS PAGAS (a)", "RPP PAGOS (b)", "RPNP LIQUIDADOS", "RPNP PAGOS (c)"],
        [64, 17, 17, 17, 17, 17, 17, 17],
    )
    lin += 1
    for row in a6["despesas"]:
        fl = _fill_nivel(row["nivel"], row["rotulo"])
        _cel_txt(ws, lin, 1, row["rotulo"], row["nivel"], fl)
        _cel_num(ws, lin, 2, row["dot"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 3, row["emp"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 4, row["liq"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 5, row["pag"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 6, row["rpp_pagos"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 7, row["rp_liq"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 8, row["rp_pagos"], row["nivel"], FMT_VAL, fl)
        lin += 1

    lin += 1
    ac = a6["resultados_acima"]
    _header_row(ws, lin, ["RESULTADOS E JUROS NOMINAIS — ACIMA DA LINHA", "VALOR"], [64, 20])
    lin += 1
    for rot, val in (
        ("RESULTADO PRIMÁRIO (COM RPPS) - Acima da Linha (XXXIV)", ac["rp_com_rpps"]),
        ("RESULTADO PRIMÁRIO (SEM RPPS) - Acima da Linha (XXXV)", ac["rp_sem_rpps"]),
        ("Meta fixada no Anexo de Metas Fiscais da LDO (Primário)", None),
        ("Juros, Encargos e Variações Monetárias Ativos (Exceto RPPS) (XXXVI)", ac["juros_ativos"]),
        ("Juros, Encargos e Variações Monetárias Passivos (Exceto RPPS) (XXXVII)", ac["juros_passivos"]),
        ("RESULTADO NOMINAL (SEM RPPS) - Acima da Linha (XXXVIII)", ac["res_nom_acima"]),
    ):
        fl = FILL_TOT if rot.startswith("RESULTADO") else None
        _cel_txt(ws, lin, 1, rot, 0 if fl else 1, fl)
        _cel_num(ws, lin, 2, val, 0 if fl else 1, FMT_VAL, fl)
        lin += 1

    lin += 1
    ant, atu = a6["abaixo"]["ant"], a6["abaixo"]["atu"]
    _header_row(ws, lin, ["ABAIXO DA LINHA — CÁLCULO DO RESULTADO NOMINAL", "Em 31/Dez/2025 (a)", "Até o Bimestre/2026 (b)"], [64, 20, 20])
    lin += 1
    for niv, rot, va, vb in (
        (0, "DÍVIDA CONSOLIDADA (XXXIX)", ant["dc"], atu["dc"]),
        (0, "DEDUÇÕES (XL)", ant["deducoes"], atu["deducoes"]),
        (1, "  Disponibilidade de Caixa", ant["disp_liq"], atu["disp_liq"]),
        (2, "    Disponibilidade de Caixa Bruta", ant["caixa_bruta"], atu["caixa_bruta"]),
        (2, "    (-) Restos a Pagar Processados (XLI)", ant["rpp"], atu["rpp"]),
        (2, "    (-) Depósitos Restituíveis e Valores Vinculados", ant["dep"], atu["dep"]),
        (1, "  Demais Haveres Financeiros", ant["haveres"], atu["haveres"]),
        (0, "DÍVIDA CONSOLIDADA LÍQUIDA (XLII) = (XXXIX - XL)", ant["dcl"], atu["dcl"]),
    ):
        fl = _fill_nivel(niv, rot)
        _cel_txt(ws, lin, 1, rot, niv, fl)
        _cel_num(ws, lin, 2, va, niv, FMT_VAL, fl)
        _cel_num(ws, lin, 3, vb, niv, FMT_VAL, fl)
        lin += 1

    ab = a6["abaixo"]
    _header_row(ws, lin + 1, ["AJUSTE METODOLÓGICO E RESULTADOS ABAIXO DA LINHA", "Até o Bimestre/2026"], [64, 20])
    lin += 2
    for rot, val in (
        ("RESULTADO NOMINAL (SEM RPPS) - Abaixo da Linha (XLIII) = (XLIIa - XLIIb)", ab["res_nom_abaixo"]),
        ("Meta fixada no Anexo de Metas Fiscais da LDO (Nominal)", None),
        ("Variação do Saldo de RPP (XLIV) = (XLIb - XLIa)", ab["var_rpp"]),
        ("Receita de Alienação de Investimentos Permanentes (XLV)", ab["rec_alien_perm"]),
        ("Variação Cambial (XLVI)", ab["var_cambial"]),
        ("RESULTADO NOMINAL (SEM RPPS) AJUSTADO - Abaixo da Linha (L)", ab["res_nom_ajust"]),
        ("RESULTADO PRIMÁRIO (SEM RPPS) - Abaixo da Linha (LI)", ab["res_prim_abaixo"]),
    ):
        fl = FILL_TOT if rot.startswith("RESULTADO") else None
        _cel_txt(ws, lin, 1, rot, 0 if fl else 1, fl)
        _cel_num(ws, lin, 2, val, 0 if fl else 1, FMT_VAL, fl)
        lin += 1

    info = a6["info_adicionais"]
    lin += 1
    _header_row(ws, lin, ["INFORMAÇÕES ADICIONAIS", "PREVISÃO / DOTAÇÃO ATUALIZADA"], [64, 20])
    lin += 1
    for rot, val in (
        ("Recursos Arrecadados em Exercícios Anteriores - RPPS", info["rec_999"]),
        ("Superávit Financeiro Utilizado para Abertura/Reabertura de Créditos", info["sup_fin"]),
        ("Reserva Orçamentária do RPPS", info["res_rpps_orc"]),
    ):
        _cel_txt(ws, lin, 1, rot, 1)
        _cel_num(ws, lin, 2, val, 1)
        lin += 1
    ws.freeze_panes = "B7"


def _render_anexo7(wb: Workbook, res: dict) -> None:
    ws = wb.create_sheet("Anexo 07")
    a7 = res["A7"]
    lin = _cab_institucional(
        ws, res["meta"], "DEMONSTRATIVO DOS RESTOS A PAGAR POR PODER E ÓRGÃO",
        "RREO - Anexo 7 (LRF, Art. 53, inciso V)", 13,
    )
    cols = [
        "PODER / ÓRGÃO",
        "RPP Ex. Ant. (a)", "RPP 31/12/2025 (b)", "RPP Pagos (c)", "RPP Cancelados (d)", "RPP Saldo e=(a+b)-(c+d)",
        "RPNP Ex. Ant. (f)", "RPNP 31/12/2025 (g)", "RPNP Liquidados (h)", "RPNP Pagos (i)", "RPNP Cancelados (j)",
        "RPNP Saldo k=(f+g)-(i+j)", "SALDO TOTAL L=(e+k)",
    ]
    w = [40] + [15] * 12
    _header_row(ws, lin, cols, w)
    lin += 1
    for row in a7["bloco_i"] + a7["bloco_ii"] + [a7["total_iii"]]:
        fl = _fill_nivel(row["nivel"], row["rotulo"])
        _cel_txt(ws, lin, 1, row["rotulo"], row["nivel"], fl)
        for idx, col in enumerate(("a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k", "L"), start=2):
            _cel_num(ws, lin, idx, row[col], row["nivel"], FMT_VAL, fl)
        lin += 1
    ws.freeze_panes = "B7"


def _render_anexo8(wb: Workbook, res: dict) -> None:
    ws = wb.create_sheet("Anexo 08 (MDE)")
    a8 = res["A8"]
    lin = _cab_institucional(
        ws, res["meta"], "DEMONSTRATIVO DAS RECEITAS E DESPESAS COM MANUTENÇÃO E DESENVOLVIMENTO DO ENSINO — MDE",
        "RREO - Anexo 8 (LDB, Art. 72)", 6,
        nota="Nota: Para Estados, o envio oficial deste anexo é feito via SIOPE; apurado aqui pela MSC (MDF 15ª ed.) para completude e alimentação do Anexo 14.",
    )
    _header_row(ws, lin, ["RECEITAS RESULTANTES DE IMPOSTOS E FUNDEB", "PREVISÃO ATUALIZADA (a)", "RECEITAS REALIZADAS (b)", "", "", ""], [60, 20, 20, 16, 16, 16])
    lin += 1
    for niv, rot, par in a8["receitas_impostos"] + a8["fundeb_receitas"]:
        fl = _fill_nivel(niv, rot)
        _cel_txt(ws, lin, 1, rot, niv, fl)
        _cel_num(ws, lin, 2, par[0], niv, FMT_VAL, fl)
        _cel_num(ws, lin, 3, par[1], niv, FMT_VAL, fl)
        lin += 1

    lin += 1
    _header_row(ws, lin, ["DESPESAS COM EDUCAÇÃO (MDE / FUNDEB)", "DOTAÇÃO ATUALIZADA", "EMPENHADAS ATÉ BIM.", "LIQUIDADAS ATÉ BIM.", "PAGAS ATÉ BIM.", "INSCRITAS RPNP"], [60, 18, 18, 18, 18, 18])
    lin += 1
    for rot, d in a8["despesas_fundeb"] + a8["despesas_mde_impostos"]:
        niv = 0 if rot.startswith(("11 -", "19 -")) else 1
        fl = _fill_nivel(niv, rot)
        _cel_txt(ws, lin, 1, rot, niv, fl)
        _cel_num(ws, lin, 2, d["dot"], niv, FMT_VAL, fl)
        _cel_num(ws, lin, 3, d["emp"], niv, FMT_VAL, fl)
        _cel_num(ws, lin, 4, d["liq"], niv, FMT_VAL, fl)
        _cel_num(ws, lin, 5, d["pag"], niv, FMT_VAL, fl)
        _cel_num(ws, lin, 6, d["rpnp"], niv, FMT_VAL, fl)
        lin += 1

    lin += 1
    ind = a8["indicadores"]
    _header_row(ws, lin, ["INDICADORES CONSTITUCIONAIS MDE / FUNDEB", "VALOR / %"], [60, 20])
    lin += 1
    for rot, val, fmt in (
        ("Base de Cálculo — Receita Líquida Resultante de Impostos (Item 4)", ind["base_impostos"], FMT_VAL),
        ("Mínimo Constitucional 25% MDE", ind["exigido_25"], FMT_VAL),
        ("Valor Aplicado em MDE até o Bimestre", ind["aplicado_mde"], FMT_VAL),
        ("% Aplicado em MDE", ind["pct_mde"], FMT_PCT),
        ("Mínimo 70% FUNDEB Remuneração Profissionais — Exigido", ind["fundeb_70_exigido"], FMT_VAL),
        ("Valor Aplicado FUNDEB 70%", ind["fundeb_70_aplicado"], FMT_VAL),
        ("% Aplicado FUNDEB 70%", ind["fundeb_70_pct"], FMT_PCT),
        ("Mínimo 15% VAAT em Capital — Exigido", ind["vaat_15_exigido"], FMT_VAL),
        ("Valor Aplicado VAAT Capital", ind["vaat_15_aplicado"], FMT_VAL),
        ("% Aplicado VAAT Capital", ind["vaat_15_pct"], FMT_PCT),
    ):
        _cel_txt(ws, lin, 1, rot, 1)
        _cel_num(ws, lin, 2, val, 1, fmt)
        lin += 1


def _render_anexo9(wb: Workbook, res: dict) -> None:
    ws = wb.create_sheet("Anexo 09")
    a9 = res["A9"]
    lin = _cab_institucional(
        ws, res["meta"], "DEMONSTRATIVO DAS RECEITAS DE OPERAÇÕES DE CRÉDITO E DESPESAS DE CAPITAL (REGRA DE OURO)",
        "RREO - Anexo 9 (LRF, Art. 53, § 1º, inciso I)", 4,
        nota="Nota: No Siconfi este anexo é publicado obrigatoriamente apenas no 6º bimestre; apurado aqui para completude.",
    )
    _header_row(ws, lin, ["RECEITAS", "PREVISÃO ATUALIZADA (a)", "RECEITAS REALIZADAS (b)", "SALDO NÃO REALIZADO (a - b)"], [56, 20, 20, 20])
    lin += 1
    _cel_txt(ws, lin, 1, "RECEITAS DE OPERAÇÕES DE CRÉDITO (I)", 0, FILL_TOT)
    _cel_num(ws, lin, 2, a9["receita_op_cred_prev"], 0, FMT_VAL, FILL_TOT)
    _cel_num(ws, lin, 3, a9["receita_op_cred_real"], 0, FMT_VAL, FILL_TOT)
    _cel_num(ws, lin, 4, a9["receita_saldo"], 0, FMT_VAL, FILL_TOT)
    lin += 2

    _header_row(ws, lin, ["DESPESAS", "DOTAÇÃO ATUALIZADA (d)", "DESPESAS EMPENHADAS (e)", "SALDO NÃO EXECUTADO (d - e)"], [56, 20, 20, 20])
    lin += 1
    for rot, par, niv in (
        ("DESPESAS DE CAPITAL", a9["despesa_capital_liq"], 0),
        ("  Investimentos", a9["investimentos"], 2),
        ("  Inversões Financeiras", a9["inversoes"], 2),
        ("  Amortização da Dívida", a9["amortizacao"], 2),
        ("(-) Incentivos Fiscais a Contribuinte (dado gerencial externo)", (0.0, 0.0), 2),
        ("DESPESA DE CAPITAL LÍQUIDA (II)", a9["despesa_capital_liq"], 0),
    ):
        fl = _fill_nivel(niv, rot)
        _cel_txt(ws, lin, 1, rot, niv, fl)
        _cel_num(ws, lin, 2, par[0], niv, FMT_VAL, fl)
        _cel_num(ws, lin, 3, par[1], niv, FMT_VAL, fl)
        _cel_num(ws, lin, 4, par[0] - par[1], niv, FMT_VAL, fl)
        lin += 1

    lin += 1
    _cel_txt(ws, lin, 1, "RESULTADO PARA APURAÇÃO DA REGRA DE OURO (III) = (II - I)", 0, FILL_TOT)
    _cel_num(ws, lin, 2, a9["regra_ouro_prev"], 0, FMT_VAL, FILL_TOT)
    _cel_num(ws, lin, 3, a9["regra_ouro_exec"], 0, FMT_VAL, FILL_TOT)
    _cel_num(ws, lin, 4, a9["regra_ouro_prev"] - a9["regra_ouro_exec"], 0, FMT_VAL, FILL_TOT)


def _render_anexo11(wb: Workbook, res: dict) -> None:
    ws = wb.create_sheet("Anexo 11")
    a11 = res["A11"]
    lin = _cab_institucional(
        ws, res["meta"], "DEMONSTRATIVO DA RECEITA DE ALIENAÇÃO DE ATIVOS E APLICAÇÃO DOS RECURSOS",
        "RREO - Anexo 11 (LRF, Art. 53, § 1º, inciso III)", 5,
        nota="Nota: No Siconfi este anexo é publicado obrigatoriamente apenas no 6º bimestre; apurado aqui para completude.",
    )
    _header_row(ws, lin, ["RECEITAS", "PREVISÃO ATUALIZADA (a)", "RECEITAS REALIZADAS (b)", "SALDO (a - b)"], [56, 20, 20, 20])
    lin += 1
    for rot, par in a11["receitas"]:
        niv = 0 if rot.startswith("RECEITAS") else 1
        fl = _fill_nivel(niv, rot)
        _cel_txt(ws, lin, 1, rot, niv, fl)
        _cel_num(ws, lin, 2, par[0], niv, FMT_VAL, fl)
        _cel_num(ws, lin, 3, par[1], niv, FMT_VAL, fl)
        _cel_num(ws, lin, 4, par[0] - par[1], niv, FMT_VAL, fl)
        lin += 1

    lin += 1
    _header_row(ws, lin, ["DESPESAS", "DOTAÇÃO ATUALIZADA (d)", "EMPENHADAS (e)", "LIQUIDADAS", "PAGAS (f)"], [56, 20, 20, 20, 20])
    lin += 1
    for rot, d in a11["despesas"]:
        niv = 0 if rot.startswith("APLICAÇÃO") else (1 if rot.startswith("  ") and not rot.startswith("    ") else 2)
        fl = _fill_nivel(niv, rot)
        _cel_txt(ws, lin, 1, rot, niv, fl)
        _cel_num(ws, lin, 2, d["dot"], niv, FMT_VAL, fl)
        _cel_num(ws, lin, 3, d["emp"], niv, FMT_VAL, fl)
        _cel_num(ws, lin, 4, d["liq"], niv, FMT_VAL, fl)
        _cel_num(ws, lin, 5, d["pag"], niv, FMT_VAL, fl)
        lin += 1


def _render_anexo12(wb: Workbook, res: dict) -> None:
    ws = wb.create_sheet("Anexo 12 (ASPS)")
    a12 = res["A12"]
    lin = _cab_institucional(
        ws, res["meta"], "DEMONSTRATIVO DAS RECEITAS E DESPESAS COM AÇÕES E SERVIÇOS PÚBLICOS DE SAÚDE — ASPS",
        "RREO - Anexo 12 (LC nº 141/2012, Art. 35)", 7,
        nota="Nota: Para Estados, o envio oficial deste anexo é feito via SIOPS; apurado aqui pela MSC (MDF 15ª ed.) para completude e Anexo 14.",
    )
    _header_row(ws, lin, ["RECEITAS RESULTANTES DE IMPOSTOS E TRANSF. CONSTITUCIONAIS", "PREVISÃO INICIAL", "PREVISÃO ATUALIZADA (a)", "RECEITAS REALIZADAS (b)", "% (b/a)"], [60, 18, 18, 18, 10])
    lin += 1
    for niv, rot, tri in a12["receitas"]:
        fl = _fill_nivel(niv, rot)
        _cel_txt(ws, lin, 1, rot, niv, fl)
        _cel_num(ws, lin, 2, tri[0], niv, FMT_VAL, fl)
        _cel_num(ws, lin, 3, tri[1], niv, FMT_VAL, fl)
        _cel_num(ws, lin, 4, tri[2], niv, FMT_VAL, fl)
        _cel_num(ws, lin, 5, (tri[2] / tri[1]) if tri[1] else 0.0, niv, FMT_PCT, fl)
        lin += 1

    lin += 1
    _header_row(ws, lin, ["DESPESAS COM ASPS POR SUBFUNÇÃO", "DOTAÇÃO INICIAL", "DOTAÇÃO ATUALIZADA (c)", "EMPENHADAS (d)", "LIQUIDADAS (e)", "PAGAS (f)", "INSCRITAS RPNP (g)"], [60, 17, 17, 17, 17, 17, 17])
    lin += 1
    for rot, dt, dc, dk in a12["subfuncoes"]:
        _cel_txt(ws, lin, 1, rot, 1, FILL_SUB)
        for j, k in enumerate(("dot_ini", "dot_atu", "emp", "liq", "pag", "rpnp"), start=2):
            _cel_num(ws, lin, j, dt[k], 1, FMT_VAL, FILL_SUB)
        lin += 1
        for s_rot, sd in (("  Despesas Correntes", dc), ("  Despesas de Capital", dk)):
            _cel_txt(ws, lin, 1, s_rot, 2)
            for j, k in enumerate(("dot_ini", "dot_atu", "emp", "liq", "pag", "rpnp"), start=2):
                _cel_num(ws, lin, j, sd[k], 2)
            lin += 1

    _cel_txt(ws, lin, 1, "TOTAL DAS DESPESAS COM ASPS (XII)", 0, FILL_TOT)
    for j, k in enumerate(("dot_ini", "dot_atu", "emp", "liq", "pag", "rpnp"), start=2):
        _cel_num(ws, lin, j, a12["total_xii"][k], 0, FMT_VAL, FILL_TOT)
    lin += 2

    _header_row(ws, lin, ["APURAÇÃO DO LIMITE MÍNIMO CONSTITUCIONAL (LC 141/2012 - 12%)", "VALOR LIQUIDADAS / %"], [60, 20])
    lin += 1
    for rot, val, fmt in (
        ("Total das Despesas com ASPS (XIII) = (XII)", a12["total_xii"]["liq"], FMT_VAL),
        ("(-) Despesas Custeadas com Recursos Vinculados a Resto Mínimo Anterior (XV)", a12["ded_xv"]["liq"], FMT_VAL),
        ("(-) Despesas Custeadas com Disponibilidade Vinculada a RP Cancelados (XVI)", a12["ded_xvi"]["liq"], FMT_VAL),
        ("(=) VALOR APLICADO EM ASPS (XVII)", a12["aplicado_liq"], FMT_VAL),
        ("Despesa Mínima a ser Aplicada em ASPS (XVIII) = 12% x (IV)", a12["exigido_12"], FMT_VAL),
        ("Diferença entre Valor Aplicado e Mínimo (XIX)", a12["diferenca"], FMT_VAL),
        ("% Aplicado em ASPS sobre (IV)", a12["pct_aplicado"], FMT_PCT),
    ):
        _cel_txt(ws, lin, 1, rot, 1 if "(=)" in rot or "%" in rot else 2)
        _cel_num(ws, lin, 2, val, 1 if "(=)" in rot or "%" in rot else 2, fmt)
        lin += 1


def _render_anexo13(wb: Workbook, res: dict) -> None:
    ws = wb.create_sheet("Anexo 13")
    a13 = res["A13"]
    lin = _cab_institucional(
        ws, res["meta"], "DEMONSTRATIVO DAS PARCERIAS PÚBLICO-PRIVADAS (PPP)",
        "RREO - Anexo 13 (Lei nº 11.079/2004, Arts. 22, 25 e 28)", 12,
    )
    _header_row(ws, lin, ["IMPACTOS DAS CONTRATAÇÕES DE PPP (QUADRO I)", "SALDO EM 31/12/2025", "SALDO FINAL ATÉ O BIMESTRE/2026"], [56, 20, 22])
    lin += 1
    for row in a13["quadro1"]:
        fl = _fill_nivel(row["nivel"], row["rotulo"])
        _cel_txt(ws, lin, 1, row["rotulo"], row["nivel"], fl)
        _cel_num(ws, lin, 2, row["ant"], row["nivel"], FMT_VAL, fl)
        _cel_num(ws, lin, 3, row["atu"], row["nivel"], FMT_VAL, fl)
        lin += 1

    lin += 1
    cols_q2 = ["DESPESAS DE PPP (QUADRO II)", "EXERCÍCIO 2026"] + [f"202{6 + k} (EC+{k})" if 2026 + k < 2030 else f"{2026 + k} (EC+{k})" for k in range(1, 10)]
    w_q2 = [56] + [15] * 10
    _header_row(ws, lin, cols_q2, w_q2)
    lin += 1

    tot_ppp = [a13["desp_i1_cor"] + a13["desp_ii1_cor"]] + [a13["proj_i1"][k] + a13["proj_ii1"][k] for k in range(9)]
    for niv, rot, vals in (
        (0, "DO ENTE FEDERADO, EXCETO ESTATAIS NÃO DEPENDENTES (I)", [a13["desp_i1_cor"]] + a13["proj_i1"]),
        (1, "  Contratadas (I.1)", [a13["desp_i1_cor"]] + a13["proj_i1"]),
        (0, "DAS ESTATAIS NÃO-DEPENDENTES (II)", [a13["desp_ii1_cor"]] + a13["proj_ii1"]),
        (1, "  Contratadas (II.1)", [a13["desp_ii1_cor"]] + a13["proj_ii1"]),
        (0, "TOTAL DAS DESPESAS DE PPP (III) = (I + II)", tot_ppp),
        (0, "RECEITA CORRENTE LÍQUIDA (RCL) (IV)", [a13["rcl_base"]] + a13["rcl_proj"]),
        (0, "TOTAL DAS DESPESAS CONSIDERADAS PARA O LIMITE (I)", [a13["desp_i1_cor"]] + a13["proj_i1"]),
    ):
        fl = _fill_nivel(niv, rot)
        _cel_txt(ws, lin, 1, rot, niv, fl)
        for j, v in enumerate(vals, start=2):
            _cel_num(ws, lin, j, v, niv, FMT_VAL, fl)
        lin += 1

    _cel_txt(ws, lin, 1, "DESPESAS CONSIDERADAS PARA O LIMITE / RCL (%) (V) = (I / IV)", 0, FILL_TOT)
    _cel_num(ws, lin, 2, a13["pct_limite"], 0, FMT_PCT, FILL_TOT)
    for k in range(9):
        pct_k = (a13["proj_i1"][k] / a13["rcl_proj"][k]) if a13["rcl_proj"][k] else 0.0
        _cel_num(ws, lin, 3 + k, pct_k, 0, FMT_PCT, FILL_TOT)
    ws.freeze_panes = "B7"


def _render_anexo14(wb: Workbook, res: dict) -> None:
    ws = wb.create_sheet("Anexo 14")
    a14 = res["A14"]
    lin = _cab_institucional(
        ws, res["meta"], "DEMONSTRATIVO SIMPLIFICADO DO RELATÓRIO RESUMIDO DA EXECUÇÃO ORÇAMENTÁRIA",
        "RREO - Anexo 14 (LRF, Art. 48)", 5,
    )

    def _bloco_simples(titulo: str, rows: List[Tuple[str, Optional[float]]]) -> None:
        nonlocal lin
        _header_row(ws, lin, [titulo, "ATÉ O BIMESTRE / APURADO"], [64, 22])
        lin += 1
        for rot, val in rows:
            niv = 0 if val is None else (1 if not rot.startswith("  ") else 2)
            fl = FILL_SEC if val is None else None
            _cel_txt(ws, lin, 1, rot, niv, fl)
            if val is None:
                ws.cell(lin, 2, "").border = BORDA_FINA
                if fl:
                    ws.cell(lin, 2).fill = fl
            else:
                fmt = FMT_PCT if "(%)" in rot else FMT_VAL
                _cel_num(ws, lin, 2, val, niv, fmt)
            lin += 1
        lin += 1

    _bloco_simples("BALANÇO ORÇAMENTÁRIO", a14["balanco_orcamentario"])
    _bloco_simples("RECEITA CORRENTE LÍQUIDA — RCL", a14["rcl"])
    _bloco_simples("RECEITAS E DESPESAS DO REGIME PRÓPRIO DE PREVIDÊNCIA E MILITARES", a14["rpps"])
    _bloco_simples("RESULTADOS NOMINAL E PRIMÁRIO", a14["resultados_nominal_primario"])

    _header_row(ws, lin, ["RESTOS A PAGAR POR PODER E MINISTÉRIO PÚBLICO", "INSCRIÇÃO / SALDO RPP", "PAGOS RPP", "CANCELADOS RPP", "SALDO TOTAL RP (e+k)"], [64, 18, 18, 18, 18])
    lin += 1
    for r in a14["restos_a_pagar"]:
        niv = 0 if r["rotulo"] == "TOTAL" else 1
        fl = FILL_TOT if niv == 0 else None
        _cel_txt(ws, lin, 1, r["rotulo"], niv, fl)
        _cel_num(ws, lin, 2, r["e"], niv, FMT_VAL, fl)
        _cel_num(ws, lin, 3, r["c"], niv, FMT_VAL, fl)
        _cel_num(ws, lin, 4, r["d"], niv, FMT_VAL, fl)
        _cel_num(ws, lin, 5, r["L"], niv, FMT_VAL, fl)
        lin += 1
    lin += 1

    _bloco_simples("DESPESAS COM MANUTENÇÃO E DESENVOLVIMENTO DO ENSINO — MDE", a14["mde"])
    _bloco_simples("DESPESAS COM AÇÕES E SERVIÇOS PÚBLICOS DE SAÚDE — ASPS", a14["asps"])
    _bloco_simples("OPERAÇÕES DE CRÉDITO E DESPESAS DE CAPITAL", a14["op_credito_capital"])
    _bloco_simples("PARCERIAS PÚBLICO-PRIVADAS — PPP", a14["ppp"])


def gerar_xlsx_publicacao(res: dict, destino: str) -> str:
    wb = Workbook()
    wb.remove(wb.active)

    _render_capa(wb, res)
    _render_anexo1(wb, res)
    _render_anexo2(wb, res)
    _render_anexo3(wb, res)
    _render_anexo4(wb, res)
    _render_anexo6(wb, res)
    _render_anexo7(wb, res)
    _render_anexo8(wb, res)
    _render_anexo9(wb, res)
    _render_anexo11(wb, res)
    _render_anexo12(wb, res)
    _render_anexo13(wb, res)
    _render_anexo14(wb, res)

    os.makedirs(os.path.dirname(os.path.abspath(destino)), exist_ok=True)
    wb.save(destino)
    return destino
