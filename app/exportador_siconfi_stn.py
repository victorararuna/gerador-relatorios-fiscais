# -*- coding: utf-8 -*-
"""Exportador de demonstrativos fiscais no padrão oficial STN / SICONFI.

Gera:
1. Planilha Excel (.xlsx) no layout STN v14 (compatível com rascunhos SICONFI);
2. CSV longo padrão SICONFI (uma linha por conta/coluna, ponto decimal);
3. Pacote ZIP completo com planilha consolidada, CSVs por anexo e manifesto SHA-256.
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import re
import zipfile
from typing import Any, Dict, List, Optional, Tuple

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

VERSAO_STN = "v14"
VIGENCIA_STN = "05/01/2026"

ENTES_BR: Dict[str, Tuple[str, str, str, str]] = {
    "AC": ("12", "Acre", "171", "Governo do Estado do Acre"),
    "AL": ("27", "Alagoas", "171", "Governo do Estado de Alagoas"),
    "AM": ("13", "Amazonas", "171", "Governo do Estado do Amazonas"),
    "AP": ("16", "Amapá", "171", "Governo do Estado do Amapá"),
    "BA": ("29", "Bahia", "171", "Governo do Estado da Bahia"),
    "CE": ("23", "Ceará", "171", "Governo do Estado do Ceará"),
    "DF": ("53", "Distrito Federal", "171", "Governo do Distrito Federal"),
    "ES": ("32", "Espírito Santo", "171", "Governo do Estado do Espírito Santo"),
    "GO": ("52", "Goiás", "171", "Governo do Estado de Goiás"),
    "MA": ("21", "Maranhão", "171", "Governo do Estado do Maranhão"),
    "MG": ("31", "Minas Gerais", "171", "Governo do Estado de Minas Gerais"),
    "MS": ("50", "Mato Grosso do Sul", "171", "Governo do Estado de Mato Grosso do Sul"),
    "MT": ("51", "Mato Grosso", "171", "Governo do Estado de Mato Grosso"),
    "PA": ("15", "Pará", "171", "Governo do Estado do Pará"),
    "PB": ("25", "Paraíba", "171", "Governo do Estado da Paraíba"),
    "PE": ("26", "Pernambuco", "171", "Governo do Estado de Pernambuco"),
    "PI": ("22", "Piauí", "171", "Governo do Estado do Piauí"),
    "PR": ("41", "Paraná", "171", "Governo do Estado do Paraná"),
    "RJ": ("33", "Rio de Janeiro", "171", "Governo do Estado do Rio de Janeiro"),
    "RN": ("24", "Rio Grande do Norte", "171", "Governo do Estado do Rio Grande do Norte"),
    "RO": ("11", "Rondônia", "171", "Governo do Estado de Rondônia"),
    "RR": ("14", "Roraima", "171", "Governo do Estado de Roraima"),
    "RS": ("43", "Rio Grande do Sul", "171", "Governo do Estado do Rio Grande do Sul"),
    "SC": ("42", "Santa Catarina", "171", "Governo do Estado de Santa Catarina"),
    "SE": ("28", "Sergipe", "171", "Governo do Estado de Sergipe"),
    "SP": ("35", "São Paulo", "171", "Governo do Estado de São Paulo"),
    "TO": ("17", "Tocantins", "171", "Governo do Estado do Tocantins"),
}

_FMT_MOEDA = '#,##0.00;[Red]-#,##0.00;"-"'
_FMT_PCT = "0.00%"
_BORDA = Border(*[Side(style="thin", color="FFCBD5E1")] * 4)
_FILL_TIT = PatternFill("solid", fgColor="FFBDD7EE")
_FILL_CAB = PatternFill("solid", fgColor="FFD9E1F2")
_FILL_GRP = PatternFill("solid", fgColor="FFF1F5F9")
_FILL_DED = PatternFill("solid", fgColor="FFECFDF5")
_FILL_TOT = PatternFill("solid", fgColor="FFFFF2CC")


def _info_ente(uf: str, instituicao: Optional[str] = None) -> Dict[str, str]:
    sigla = (uf or "RN").strip().upper()
    cod_ibge, nome_ente, cod_inst, nome_inst = ENTES_BR.get(
        sigla, ("00", sigla, "171", f"Governo do Estado ({sigla})")
    )
    inst_str = instituicao.strip() if instituicao and instituicao.strip() else f"{cod_inst} - {nome_inst}"
    return {
        "uf": sigla,
        "cod_ibge": cod_ibge,
        "ente": f"{cod_ibge} - {nome_ente}",
        "instituicao": inst_str,
    }


def _parse_valor_preview(texto: Any) -> Tuple[Optional[float], bool]:
    """Converte string formatada (R$ 1.234,56 ou 54,10%) em (float, is_pct)."""
    if texto is None:
        return None, False
    if isinstance(texto, (int, float)):
        return float(texto), False
    s = str(texto).strip()
    if not s or s in ("-", "—", "N/A"):
        return None, False
    is_pct = s.endswith("%")
    limpo = s.replace("R$", "").replace("%", "").strip()
    if "," in limpo:
        limpo = limpo.replace(".", "").replace(",", ".")
    limpo = re.sub(r"[^\d.\-]", "", limpo)
    if not limpo or limpo in ("-", "."):
        return None, is_pct
    try:
        val = float(limpo)
        return (val / 100.0 if is_pct else val), is_pct
    except ValueError:
        return None, is_pct


def _nome_aba_stn(relatorio_id: str) -> str:
    m = re.match(r"^(RREO|RGF)-(\d+)$", (relatorio_id or "").strip().upper())
    if m:
        return f"{m.group(1)}-Anexo {int(m.group(2)):02d}"
    return (relatorio_id or "Anexo")[:31]


def _metadados_cabecalho(
    relatorio_id: str,
    uf: str,
    exercicio: int,
    periodo: int,
    poder: str = "E - Executivo",
    instituicao: Optional[str] = None,
) -> List[Tuple[str, str]]:
    doc = "RGF" if str(relatorio_id).upper().startswith("RGF") else "RREO"
    titulo_doc = (
        "RELATÓRIO DE GESTÃO FISCAL"
        if doc == "RGF"
        else "RELATÓRIO RESUMIDO DA EXECUÇÃO ORÇAMENTÁRIA"
    )
    periodicidade = "QUADRIMESTRAL" if doc == "RGF" else "BIMESTRAL"
    periodo_txt = f"{periodo}º quadrimestre" if doc == "RGF" else f"{periodo}º bimestre"
    ente_info = _info_ente(uf, instituicao)
    return [
        (doc, titulo_doc),
        ("VERSÃO", VERSAO_STN),
        ("VIGÊNCIA", VIGENCIA_STN),
        ("Ente", ente_info["ente"]),
        ("Poder", poder),
        ("Instituição", ente_info["instituicao"]),
        ("Exercício", str(exercicio)),
        ("Periodicidade", periodicidade),
        ("Período", periodo_txt),
    ]


def _colunas_stn_rgf1(cols: List[str]) -> List[str]:
    if len(cols) == 15 and cols[0].lower().startswith("despesa"):
        return [
            cols[0],
            "<MR-11>", "<MR-10>", "<MR-9>", "<MR-8>",
            "<MR-7>", "<MR-6>", "<MR-5>", "<MR-4>",
            "<MR-3>", "<MR-2>", "<MR-1>", "<MR>",
            "TOTAL (ÚLTIMOS 12 MESES) (a)",
            "INSCRITAS EM RESTOS A PAGAR NÃO PROCESSADOS (b)",
        ]
    return cols


def gerar_xlsx_stn(
    previews: List[Dict[str, Any]],
    tipo: str,
    uf: str,
    exercicio: int,
    periodo: int,
    poder: str = "E - Executivo",
    instituicao: Optional[str] = None,
) -> bytes:
    """Gera planilha Excel (.xlsx) consolidada no padrão STN v14."""
    wb = Workbook()
    wb.remove(wb.active)

    meta_anexos: List[Dict[str, Any]] = []

    for preview in previews:
        rid = str(preview.get("relatorio_id") or "ANEXO")
        aba_nome = _nome_aba_stn(rid)
        ws = wb.create_sheet(aba_nome)
        ws.sheet_view.showGridLines = False

        lin = 1
        for rot, val in _metadados_cabecalho(rid, uf, exercicio, periodo, poder, instituicao):
            c_rot = ws.cell(lin, 1, f"{rot}:" if rot not in ("RGF", "RREO") else rot)
            c_val = ws.cell(lin, 2, val)
            is_top = rot in ("RGF", "RREO")
            c_rot.font = Font(name="Arial", size=10 if is_top else 8, bold=True)
            c_val.font = Font(name="Arial", size=10 if is_top else 8, bold=is_top)
            lin += 1
        lin += 1

        quadros = preview.get("quadros") or []
        max_cols_aba = 2
        for q_idx, q in enumerate(quadros, start=1):
            cols_orig = [str(c) for c in (q.get("colunas") or ["Especificação", "Valor"])]
            cols = _colunas_stn_rgf1(cols_orig) if rid == "RGF-01" else cols_orig
            ncols = max(2, len(cols))
            max_cols_aba = max(max_cols_aba, ncols)

            titulo_anexo = str(preview.get("titulo") or rid)
            titulo_quadro = str(q.get("titulo") or f"Quadro {q_idx}")

            for texto in (
                f"Grupo: Tabela {q_idx}.0 - {titulo_anexo}",
                f"Quadro: {titulo_quadro}",
                "Rótulo: Padrão",
            ):
                c = ws.cell(lin, 1, texto)
                c.font = Font(name="Arial", size=8, italic=True)
                lin += 1

            c_tit = ws.cell(lin, 1, f"{aba_nome} — {titulo_quadro}")
            c_tit.font = Font(name="Arial", size=9, bold=True)
            c_tit.fill = _FILL_TIT
            c_tit.alignment = Alignment(horizontal="center", vertical="center")
            ws.merge_cells(start_row=lin, start_column=1, end_row=lin, end_column=ncols)
            lin += 1

            for j, col_nome in enumerate(cols, start=1):
                cel = ws.cell(lin, j, col_nome)
                cel.font = Font(name="Arial", size=8, bold=True)
                cel.fill = _FILL_CAB
                cel.alignment = Alignment(
                    horizontal="left" if j == 1 else "center",
                    vertical="center",
                    wrap_text=True,
                )
                cel.border = _BORDA
            ws.row_dimensions[lin].height = 28
            lin += 1

            for row_item in q.get("linhas") or []:
                rotulo = str(row_item.get("rotulo") or "")
                nivel = int(row_item.get("nivel") or 0)
                destaque = str(row_item.get("destaque") or "")
                is_bold = destaque in ("total", "grupo")

                c0 = ws.cell(lin, 1, rotulo)
                c0.font = Font(name="Arial", size=8, bold=is_bold)
                c0.alignment = Alignment(horizontal="left", vertical="center", indent=nivel * 2, wrap_text=True)
                c0.border = _BORDA

                fill_row = None
                if destaque == "total":
                    fill_row = _FILL_TOT
                elif destaque == "deducao":
                    fill_row = _FILL_DED
                elif destaque == "grupo":
                    fill_row = _FILL_GRP
                if fill_row:
                    c0.fill = fill_row

                vals = row_item.get("valores") or []
                for j in range(2, ncols + 1):
                    raw_v = vals[j - 2] if (j - 2) < len(vals) else None
                    num_v, is_pct = _parse_valor_preview(raw_v)
                    cel = ws.cell(lin, j, round(num_v, 4 if is_pct else 2) if num_v is not None else None)
                    cel.font = Font(name="Arial", size=8, bold=is_bold)
                    cel.border = _BORDA
                    cel.alignment = Alignment(horizontal="right", vertical="center")
                    if num_v is not None:
                        cel.number_format = _FMT_PCT if is_pct else _FMT_MOEDA
                    if fill_row:
                        cel.fill = fill_row
                ws.row_dimensions[lin].height = 22 if len(rotulo) > 65 else 15
                lin += 1
            lin += 1

        cards_inf = preview.get("cards_inferiores") or []
        if cards_inf:
            c_lim = ws.cell(lin, 1, "Quadro: Apuração Legal e Limites (LRF)")
            c_lim.font = Font(name="Arial", size=8, italic=True)
            lin += 1
            for card in cards_inf:
                c_sub = ws.cell(lin, 1, str(card.get("titulo") or "Apuração Legal"))
                c_sub.font = Font(name="Arial", size=8, bold=True)
                c_sub.fill = _FILL_CAB
                c_sub.border = _BORDA
                c_val_h = ws.cell(lin, 2, "Valor / Referência")
                c_val_h.font = Font(name="Arial", size=8, bold=True)
                c_val_h.fill = _FILL_CAB
                c_val_h.border = _BORDA
                lin += 1
                for item in card.get("linhas") or []:
                    c_r = ws.cell(lin, 1, str(item.get("rotulo") or ""))
                    c_r.font = Font(name="Arial", size=8, bold=bool(item.get("destaque")))
                    c_r.border = _BORDA
                    num_v, is_pct = _parse_valor_preview(item.get("valor"))
                    c_v = ws.cell(lin, 2, round(num_v, 4 if is_pct else 2) if num_v is not None else str(item.get("valor") or ""))
                    c_v.font = Font(name="Arial", size=8, bold=bool(item.get("destaque")))
                    c_v.border = _BORDA
                    c_v.alignment = Alignment(horizontal="right", vertical="center")
                    if num_v is not None:
                        c_v.number_format = _FMT_PCT if is_pct else _FMT_MOEDA
                    lin += 1
                lin += 1

        ws.column_dimensions["A"].width = 58
        for j in range(2, max_cols_aba + 1):
            ws.column_dimensions[get_column_letter(j)].width = 18

        checks = (preview.get("validacao") or {}).get("checks") or []
        meta_anexos.append({
            "relatorio_id": rid,
            "aba": aba_nome,
            "modo_usado": preview.get("modo_usado") or "estrutura",
            "checks_ok": sum(1 for c in checks if c.get("ok")),
            "checks_total": len(checks),
        })

    # Aba de metadados STN
    ws_meta = wb.create_sheet("Metadados_STN")
    ws_meta.sheet_view.showGridLines = False
    ws_meta.append(["Campo", "Valor"])
    for k, v in (
        ("Versão Layout STN", VERSAO_STN),
        ("Vigência", VIGENCIA_STN),
        ("Demonstrativo", tipo),
        ("UF", uf.upper()),
        ("Exercício", str(exercicio)),
        ("Período", str(periodo)),
        ("Gerado em (UTC)", dt.datetime.now(dt.timezone.utc).isoformat()),
    ):
        ws_meta.append([k, v])
    ws_meta.append([])
    ws_meta.append(["Anexo", "Aba", "Modo de Apuração", "Checagens OK", "Total Checagens"])
    for m in meta_anexos:
        ws_meta.append([m["relatorio_id"], m["aba"], m["modo_usado"], m["checks_ok"], m["checks_total"]])
    ws_meta.column_dimensions["A"].width = 24
    ws_meta.column_dimensions["B"].width = 36
    ws_meta.column_dimensions["C"].width = 20

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def gerar_csv_stn(
    preview: Dict[str, Any],
    uf: str,
    exercicio: int,
    periodo: int,
    poder: str = "E - Executivo",
    instituicao: Optional[str] = None,
) -> bytes:
    """Gera CSV longo padrão SICONFI (UTF-8-SIG, delimitador ';', ponto decimal)."""
    rid = str(preview.get("relatorio_id") or "ANEXO")
    doc = "RGF" if rid.upper().startswith("RGF") else "RREO"
    periodicidade = "QUADRIMESTRAL" if doc == "RGF" else "BIMESTRAL"
    ente_info = _info_ente(uf, instituicao)
    aba = _nome_aba_stn(rid)

    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";", lineterminator="\n")
    writer.writerow([
        "exercicio",
        "demonstrativo",
        "periodicidade",
        "periodo",
        "uf",
        "cod_ibge",
        "poder",
        "instituicao",
        "anexo",
        "quadro",
        "rotulo",
        "conta",
        "coluna",
        "valor",
    ])

    for q in preview.get("quadros") or []:
        quadro_nome = str(q.get("titulo") or "Quadro")
        cols_orig = [str(c) for c in (q.get("colunas") or [])]
        cols = _colunas_stn_rgf1(cols_orig) if rid == "RGF-01" else cols_orig
        for row_item in q.get("linhas") or []:
            conta = str(row_item.get("rotulo") or "").strip()
            vals = row_item.get("valores") or []
            for idx, raw_v in enumerate(vals):
                col_nome = cols[idx + 1] if (idx + 1) < len(cols) else f"Coluna {idx + 1}"
                num_v, is_pct = _parse_valor_preview(raw_v)
                if num_v is None:
                    continue
                val_str = f"{(num_v * 100.0 if is_pct else num_v):.2f}"
                writer.writerow([
                    exercicio,
                    doc,
                    periodicidade,
                    periodo,
                    ente_info["uf"],
                    ente_info["cod_ibge"],
                    poder,
                    ente_info["instituicao"],
                    aba,
                    quadro_nome,
                    "Padrão",
                    conta,
                    col_nome,
                    val_str,
                ])

    return buf.getvalue().encode("utf-8-sig")


def gerar_pacote_zip_stn(
    previews: List[Dict[str, Any]],
    tipo: str,
    uf: str,
    exercicio: int,
    periodo: int,
    poder: str = "E - Executivo",
    instituicao: Optional[str] = None,
) -> Tuple[bytes, Dict[str, Any]]:
    """Gera pacote ZIP SICONFI com .xlsx consolidado, CSVs por anexo e manifesto SHA-256."""
    ente_info = _info_ente(uf, instituicao)
    tipo_up = (tipo or "RREO").strip().upper()
    suf_per = f"Q{periodo}" if tipo_up == "RGF" else f"B{periodo}"
    xlsx_nome = f"SICONFI_{tipo_up}_{ente_info['cod_ibge']}_{exercicio}_{suf_per}.xlsx"
    xlsx_bytes = gerar_xlsx_stn(previews, tipo_up, uf, exercicio, periodo, poder, instituicao)

    arquivos_manifesto: List[Dict[str, Any]] = [
        {
            "arquivo": xlsx_nome,
            "tipo": "xlsx_stn",
            "tamanho_bytes": len(xlsx_bytes),
            "sha256": hashlib.sha256(xlsx_bytes).hexdigest(),
        }
    ]

    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(xlsx_nome, xlsx_bytes)
        for p in previews:
            rid = str(p.get("relatorio_id") or "ANEXO")
            aba = _nome_aba_stn(rid).replace(" ", "_")
            csv_nome = f"csv/{aba}_{ente_info['cod_ibge']}_{exercicio}_p{periodo}.csv"
            csv_bytes = gerar_csv_stn(p, uf, exercicio, periodo, poder, instituicao)
            zf.writestr(csv_nome, csv_bytes)
            arquivos_manifesto.append({
                "arquivo": csv_nome,
                "relatorio_id": rid,
                "tipo": "csv_siconfi",
                "tamanho_bytes": len(csv_bytes),
                "sha256": hashlib.sha256(csv_bytes).hexdigest(),
            })

        manifesto: Dict[str, Any] = {
            "versao_stn": VERSAO_STN,
            "vigencia_stn": VIGENCIA_STN,
            "demonstrativo": tipo_up,
            "uf": ente_info["uf"],
            "cod_ibge": ente_info["cod_ibge"],
            "ente": ente_info["ente"],
            "poder": poder,
            "instituicao": ente_info["instituicao"],
            "exercicio": exercicio,
            "periodo": periodo,
            "gerado_em_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "anexos": [str(p.get("relatorio_id")) for p in previews],
            "arquivos": arquivos_manifesto,
        }
        zf.writestr("manifesto_siconfi.json", json.dumps(manifesto, ensure_ascii=False, indent=2).encode("utf-8"))

    return zbuf.getvalue(), manifesto
