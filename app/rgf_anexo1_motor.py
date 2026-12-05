# -*- coding: utf-8 -*-
"""Motor unificado do Demonstrativo da Despesa com Pessoal (RGF Anexo 1 — SEFAZ/RN).

Reúne em Python puro (`app/leitor_pdf.py`, `app/leitor_xls.py` e `openpyxl`):
  1. Leitura e detecção automática de PDFs do SIGEF/RN (por conteúdo):
     - Comparativo Despesa Autorizada, Empenhada, Liquidada e Paga (Liquidada no Mês)
     - IEO UG 162233 (FUNFIRN) e UG 162011 (IPERN), com conciliação automática de estornos
     - Detalhar Conta Consolidado 8.6.3.3.1.01 e 8.6.3.3.1.02 (não executada orçamentariamente)
  2. Avaliação integral das 337 linhas da aba MAPA (L4..L340) e do Quadro Oficial (L17..L34),
     incluindo regra DEA STN/Dezembro vs Mensal, dupla dedução, EC 127/2022 por ano de
     competência (81% em 2025, 72% em 2026), RCL Ajustada, Limites LRF e Trajetória LC 178/2021.
  3. Validação cruzada SIGEF × MSC / Rascunho SICONFI RGF Anexo 1 (.xls, .xlsx e MSC .csv).
  4. Exportação para XLSX (`QUADRO` + `MAPA`, `MAPA`, `CONCILIACAO`) e CSV.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)

import leitor_pdf as LP  # noqa: E402
import leitor_xls as LX  # noqa: E402

with open(os.path.join(AQUI, "mapa_skeleton_rgf1.json"), encoding="utf-8") as _fh:
    MAPA_SKELETON: List[Dict[str, Any]] = json.load(_fh)

MAPA_POR_LINHA: Dict[int, Dict[str, Any]] = {item["r"]: item for item in MAPA_SKELETON}

MESES_COMPLETOS = [
    "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
    "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
]
MESES_CURTOS = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]

QUADRO_ROWS_SPEC: List[Dict[str, Any]] = [
    {"row": 17, "label": "DESPESA BRUTA COM PESSOAL (I)", "nivel": 0, "bold": True},
    {"row": 18, "label": "Pessoal Ativo", "nivel": 1, "bold": True},
    {"row": 19, "label": "Vencimentos, Vantagens e Outras Despesas Variáveis", "nivel": 2, "bold": False},
    {"row": 20, "label": "Obrigações Patronais", "nivel": 2, "bold": False},
    {"row": 21, "label": "Pessoal Inativo e Pensionistas", "nivel": 1, "bold": True},
    {"row": 22, "label": "Aposentadorias, Reserva e Reformas", "nivel": 2, "bold": False},
    {"row": 23, "label": "Pensões", "nivel": 2, "bold": False},
    {"row": 24, "label": "Outras Despesas de Pessoal decorrentes de Contratos de Terceirização (§ 1º do art. 18 da LRF)", "nivel": 1, "bold": False},
    {"row": 25, "label": "Despesa com Pessoal não Executada Orçamentariamente", "nivel": 1, "bold": False},
    {"row": 26, "label": "DESPESAS NÃO COMPUTADAS (II) (§ 1º do art. 19 da LRF)", "nivel": 0, "bold": True},
    {"row": 27, "label": "Indenizações por Demissão e Incentivos à Demissão Voluntária", "nivel": 1, "bold": False},
    {"row": 28, "label": "Decorrentes de Decisão Judicial de período anterior ao da apuração", "nivel": 1, "bold": False},
    {"row": 29, "label": "Despesas de Exercícios Anteriores de período anterior ao da apuração", "nivel": 1, "bold": False},
    {"row": 30, "label": "Inativos e Pensionistas com Recursos Vinculados", "nivel": 1, "bold": False},
    {"row": 31, "label": "Agentes Comunitários de Saúde e de Combate às Endemias com Recursos Vinculados (CF, art. 198, §11)", "nivel": 1, "bold": False},
    {"row": 32, "label": "Parcela dedutível referente ao piso salarial do Enfermeiro, Técnico de Enfermagem, Auxiliar de Enfermagem e Parteira (ADCT, art. 38, § 2º)", "nivel": 1, "bold": False},
    {"row": 33, "label": "Outras Deduções Constitucionais ou Legais", "nivel": 1, "bold": False},
    {"row": 34, "label": "DESPESA LÍQUIDA COM PESSOAL (III) = (I - II)", "nivel": 0, "bold": True},
]

PISO_ENFERMAGEM_EC127 = {
    2023: 100.0, 2024: 90.0, 2025: 81.0, 2026: 72.0, 2027: 63.0,
    2028: 54.0, 2029: 45.0, 2030: 36.0, 2031: 27.0, 2032: 18.0, 2033: 9.0,
}

SUBACOES_EXPURGO = {
    "218401", "221201", "222201", "222401", "222501",
    "408701", "408801", "408901", "409101",
    "412301", "412401", "412501", "412601", "412701",
}

FONTES_RPPS_ALL = ("8.00", "8.01", "8.02", "8.03", "8.04")
FONTES_RPPS_SEM_802 = ("8.00", "8.01", "8.03", "8.04")

RE_NAT = re.compile(r"^(31|33)\.\d{2}\.\d{2}\.\d{2}$")
RE_FONTE = re.compile(r"^\d\.\d\.\d{2}\.\d{6}$")
RE_NUM = re.compile(r"^-?\d{1,3}(?:\.\d{3})*,\d{2}$|^-?\d+,\d{2}$")
RE_CODIGO_6 = re.compile(r"^(\d{6})(?:\s|$)")
RE_ELEMENTO_6 = re.compile(r"\b(31\.90\.01|31\.90\.03|31\.90\.92|31\.91\.13)\b")
RE_MAPA_NAT = re.compile(r"\b(\d{2}\.(?:\d{2}|XX)\.\d{2}\.\d{2})\b")

MAPA_RULES: Dict[str, List[str]] = {
    "venc_add": [
        "31.XX.04.00", "31.XX.08.00", "31.XX.11.00", "31.XX.12.00", "31.XX.16.00", "31.XX.17.00",
        "31.XX.41.00", "31.XX.67.00", "31.XX.96.00", "31.XX.99.00", "31.20.00.00", "31.22.00.00",
        "31.31.00.00", "31.32.00.00", "31.35.00.00", "31.36.00.00", "31.40.00.00", "31.41.00.00",
        "31.42.00.00", "31.45.00.00", "31.46.00.00", "31.50.00.00", "31.60.00.00", "31.67.00.00",
        "31.71.00.00", "31.72.00.00", "31.73.00.00", "31.74.00.00", "31.75.00.00", "31.76.00.00",
        "31.90.91.01", "31.90.91.02", "31.90.91.08", "31.90.91.11", "31.90.91.14", "31.90.91.17",
        "31.90.91.20", "31.90.91.25", "31.90.91.26", "31.90.91.27", "31.90.91.40", "31.90.91.41",
        "31.90.91.45", "31.90.91.97", "31.90.91.99", "31.90.92.04", "31.90.92.11", "31.90.92.12",
        "31.90.92.16", "31.90.92.17", "31.90.92.20", "31.90.92.21", "31.90.92.47", "31.90.92.87",
        "31.90.92.89", "31.90.92.91", "31.90.92.93", "31.90.92.94", "31.90.92.96", "31.90.92.98",
        "31.90.92.99", "31.90.93.01", "31.90.94.01", "31.90.94.02", "31.90.94.07", "31.90.94.09",
        "31.90.94.10", "31.90.94.11", "31.90.94.12", "31.90.94.14", "31.90.94.15", "31.90.94.98",
        "31.90.94.99", "31.91.91.99", "31.91.92.04", "31.91.92.91", "31.91.92.96", "31.91.92.98",
        "31.91.92.99", "31.91.94.98", "31.91.94.99", "31.92.00.00", "31.93.00.00", "31.94.00.00",
        "31.95.91.00", "31.95.92.00", "31.95.94.00", "31.96.91.00", "31.96.92.00", "31.96.94.00",
        "31.99.00.00", "33.90.04.00",
    ],
    "venc_sub": ["31.90.04.15"],
    "pat_add": [
        "31.XX.07.00", "31.90.13.01", "31.90.13.02", "31.90.13.03", "31.90.13.05", "31.90.13.09",
        "31.90.13.17", "31.90.13.18", "31.90.13.19", "31.90.13.26", "31.90.13.27", "31.90.13.30",
        "31.90.13.32", "31.90.13.34", "31.90.13.38", "31.90.13.99", "31.90.04.15", "31.90.92.07",
        "31.90.92.05", "31.90.92.13", "31.90.92.18", "31.91.13.03", "31.91.13.09", "31.91.13.11",
        "31.91.13.13", "31.91.13.21", "31.91.13.22", "31.91.13.23", "31.91.13.24", "31.91.13.25",
        "31.91.13.43", "31.91.13.44", "31.91.13.45", "31.91.13.46", "31.91.13.48", "31.91.13.49",
        "31.91.13.50", "31.91.13.51", "31.91.13.53", "31.91.13.70", "31.91.13.71", "31.91.13.72",
        "31.91.13.73", "31.91.13.75", "31.91.13.76", "31.91.91.51", "31.91.91.52", "31.91.91.53",
        "31.91.91.54", "31.91.92.05", "31.91.92.06", "31.91.92.07", "31.91.92.08", "31.91.92.09",
        "31.91.92.10", "31.91.92.11", "31.91.92.12", "31.91.92.13", "31.91.92.15", "31.91.92.51",
        "31.91.94.51",
    ],
    "pat_sub": [
        "31.91.13.22", "31.91.13.43", "31.91.13.49", "31.91.13.46", "31.91.13.25", "31.91.13.48",
        "31.91.13.53", "31.91.13.23", "31.91.13.44", "31.91.13.50", "31.91.13.24", "31.91.13.45",
        "31.91.13.51", "31.91.13.71", "31.91.13.72", "31.91.13.73", "31.91.13.75",
    ],
}


def pct_enfermagem_para_ano(ano: int) -> float:
    """Retorna percentual (0..100) dedutível do piso da enfermagem (EC 127/2022)."""
    if ano <= 2023:
        return 100.0
    if ano >= 2034:
        return 0.0
    return PISO_ENFERMAGEM_EC127.get(ano, 72.0)


def _sem_acento(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower()


def _parse_pt_num(txt: str) -> float:
    return float(txt.strip().replace(".", "").replace(",", "."))


def _ler_pdf_bytes(dados: bytes) -> List[LP.Pagina]:
    paginas: List[LP.Pagina] = []
    for n, stream in enumerate(LP._streams_de_conteudo(dados), start=1):
        itens = LP._itens_de_stream(stream, n)
        if itens:
            paginas.append(LP.Pagina(n, itens))
    return paginas


def _make_key(ano: int, mes_idx: int) -> str:
    return f"{ano:04d}-{mes_idx + 1:02d}"


def _detect_ano_mes(texto: str, nome_arquivo: str, ano_padrao: int = 2026) -> Tuple[int, int]:
    m_ano = re.search(r"(?:ano\s+base|exerc[ií]cio|ano)\s*:?\s*(20\d{2})", texto, re.I)
    if m_ano:
        ano = int(m_ano.group(1))
    else:
        m_fn = re.search(r"(?:^|[^0-9])(20\d{2})(?:[^0-9]|$)", nome_arquivo or "")
        if m_fn:
            ano = int(m_fn.group(1))
        else:
            m_dt = re.search(r"\b\d{2}/\d{2}/(20\d{2})\b", texto)
            ano = int(m_dt.group(1)) if m_dt else ano_padrao

    mapa_meses = [
        ("janeiro", 0), ("fevereiro", 1), ("março", 2), ("marco", 2),
        ("abril", 3), ("maio", 4), ("junho", 5), ("julho", 6),
        ("agosto", 7), ("setembro", 8), ("outubro", 9), ("novembro", 10), ("dezembro", 11),
    ]
    lower_t = texto.lower()
    for nome, idx in mapa_meses:
        if re.search(rf"(?:m[êe]s\s+refer[êe]ncia|refer[êe]ncia|m[êe]s\s*:?)\s*{nome}", lower_t):
            return ano, idx
    lower_fn = (nome_arquivo or "").lower()
    for nome, idx in mapa_meses:
        if nome in lower_fn:
            return ano, idx
    for nome, idx in mapa_meses:
        if nome in lower_t:
            return ano, idx
    return ano, -1


def _match_wildcard_code(pat: str, code: str) -> bool:
    if not pat or not code:
        return False
    if pat == code:
        return True
    p = pat.split(".")
    c = code.split(".")
    if len(p) != 4 or len(c) != 4:
        return False
    for pi, ci in zip(p, c):
        if pi == "XX":
            continue
        if pi != ci:
            return False
    return True


def _expand_nat_total(pat: str, nat_totals: Dict[str, float]) -> float:
    if pat in nat_totals:
        return nat_totals[pat]
    if ".XX." in pat:
        parts = pat.split(".")
        prefix = parts[0] + "."
        suffix = "." + parts[2] + "." + parts[3]
        return round(sum(v for k, v in nat_totals.items() if k.startswith(prefix) and k.endswith(suffix)), 2)
    return 0.0


def _sum_nat_patterns(
    patterns: List[str],
    nat_totals: Dict[str, float],
    by_nat_fonte: Dict[Tuple[str, str], float],
    fontes: Optional[Tuple[str, ...]] = None,
) -> float:
    if not fontes:
        return round(sum(_expand_nat_total(p, nat_totals) for p in patterns), 2)
    fontes_set = set(fontes)
    total = 0.0
    for (nat, f_short), val in by_nat_fonte.items():
        if f_short not in fontes_set:
            continue
        if any(_match_wildcard_code(pat, nat) for pat in patterns):
            total += val
    return round(total, 2)


@dataclass
class CompetenciaRaw:
    has_comp: bool = False
    has_ieo33: bool = False
    has_ieo11: bool = False
    has_86331: bool = False
    mapa_leaf: Dict[int, float] = field(default_factory=dict)
    dea_leaf: Dict[int, float] = field(default_factory=dict)
    ieo33_rows: Dict[int, float] = field(default_factory=dict)
    ieo11_rows: Dict[int, float] = field(default_factory=dict)
    ieo33_dea_poderes: float = 0.0
    ieo11_dea_poderes: float = 0.0
    cont_86331_01_net: Optional[float] = None
    cont_86331_02_net: Optional[float] = None
    json_overrides: Dict[int, float] = field(default_factory=dict)


class EstadoRgfAnexo1:
    """Mantém o acervo importado, parâmetros fiscais e gera o demonstrativo completo."""

    def __init__(self) -> None:
        self.month_store: Dict[str, CompetenciaRaw] = {}
        self.log_importacao: List[Dict[str, Any]] = []
        self.msc_store: Dict[str, Dict[int, float]] = {}
        self.msc_raw_cache: Dict[str, Dict[str, Any]] = {}
        self.msc_log: List[Dict[str, Any]] = []
        self.config: Dict[str, Any] = {
            "ano_exercicio": 2026,
            "periodicidade": "Q3",
            "mes_ref": 10,
            "modo_dea": "stn_dez",
            "abater_dea_poderes": False,
            "pct_enf_prev": 81.0,
            "pct_enf_cur": 72.0,
            "rcl_bruta": 0.0,
            "emendas_indiv": 0.0,
            "emendas_bancada": 0.0,
            "transf_acs": 0.0,
            "rpnp": 0.0,
            "msc_po_filter": "exec",
        }
        self._ultimo_calculo: Optional[Dict[str, Any]] = None

    def limpar(self) -> None:
        self.month_store.clear()
        self.log_importacao.clear()
        self._ultimo_calculo = None

    def limpar_msc(self) -> None:
        self.msc_store.clear()
        self.msc_raw_cache.clear()
        self.msc_log.clear()

    def _get_or_create(self, ano: int, mes_idx: int) -> CompetenciaRaw:
        k = _make_key(ano, mes_idx)
        if k not in self.month_store:
            self.month_store[k] = CompetenciaRaw()
        return self.month_store[k]

    def atualizar_config(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        for k in (
            "ano_exercicio", "mes_ref",
        ):
            if k in patch and patch[k] is not None:
                self.config[k] = int(patch[k])
        for k in ("periodicidade", "modo_dea", "msc_po_filter"):
            if k in patch and patch[k] is not None:
                self.config[k] = str(patch[k])
        if "abater_dea_poderes" in patch and patch["abater_dea_poderes"] is not None:
            self.config["abater_dea_poderes"] = bool(patch["abater_dea_poderes"])
        for k in ("pct_enf_prev", "pct_enf_cur", "rcl_bruta", "emendas_indiv", "emendas_bancada", "transf_acs", "rpnp"):
            if k in patch and patch[k] is not None:
                self.config[k] = float(patch[k])

        # Se mudou ano_exercicio sem override explícito nos percentuais da EC 127, ajusta automaticamente
        if "ano_exercicio" in patch and "pct_enf_cur" not in patch:
            ano = self.config["ano_exercicio"]
            self.config["pct_enf_prev"] = pct_enfermagem_para_ano(ano - 1)
            self.config["pct_enf_cur"] = pct_enfermagem_para_ano(ano)

        if "msc_po_filter" in patch and self.msc_raw_cache:
            self._reprocessar_msc_csvs()

        return self.calcular()

    # ------------------------------------------------------------------ parsers SIGEF
    def _preencher_mapa_comparativo(
        self,
        nat_totals: Dict[str, float],
        by_nat_fonte: Dict[Tuple[str, str], float],
        st: CompetenciaRaw,
    ) -> Dict[str, Any]:
        for item in MAPA_SKELETON:
            if item.get("isF"):
                continue
            r = item["r"]
            if (9 <= r <= 101) or (103 <= r <= 180) or (183 <= r <= 202) or (210 <= r <= 227) or (246 <= r <= 248):
                m_nat = RE_MAPA_NAT.search(item["b"])
                code = m_nat.group(1) if m_nat else None
                st.mapa_leaf[r] = _sum_nat_patterns([code], nat_totals, by_nat_fonte, None) if code else 0.0

        # Indenizações (94): L254..L261
        st.mapa_leaf[254] = _sum_nat_patterns(["31.XX.94.00"], nat_totals, by_nat_fonte, None)
        st.mapa_leaf[255] = _sum_nat_patterns(["31.XX.94.00"], nat_totals, by_nat_fonte, ("8.00",))
        st.mapa_leaf[256] = _sum_nat_patterns(["31.XX.94.00"], nat_totals, by_nat_fonte, ("8.01",))
        st.mapa_leaf[257] = _sum_nat_patterns(["31.XX.94.00"], nat_totals, by_nat_fonte, ("8.03",))
        st.mapa_leaf[258] = _sum_nat_patterns(["31.XX.94.00"], nat_totals, by_nat_fonte, ("8.04",))
        st.mapa_leaf[259] = _sum_nat_patterns(["31.XX.94.00"], nat_totals, by_nat_fonte, ("6.04",))
        st.mapa_leaf[260] = _sum_nat_patterns(["31.XX.94.00"], nat_totals, by_nat_fonte, ("6.05",))
        st.mapa_leaf[261] = 0.0

        # Decisões Judiciais (91): L263..L273
        st.mapa_leaf[263] = _sum_nat_patterns(["31.XX.91.00"], nat_totals, by_nat_fonte, None)
        st.mapa_leaf[264] = _sum_nat_patterns(["31.XX.91.00"], nat_totals, by_nat_fonte, ("8.00",))
        st.mapa_leaf[265] = _sum_nat_patterns(["31.XX.91.00"], nat_totals, by_nat_fonte, ("8.01",))
        st.mapa_leaf[266] = _sum_nat_patterns(["31.XX.91.00"], nat_totals, by_nat_fonte, ("8.03",))
        st.mapa_leaf[267] = _sum_nat_patterns(["31.XX.91.00"], nat_totals, by_nat_fonte, ("8.04",))
        st.mapa_leaf[268] = _sum_nat_patterns(["31.XX.91.00"], nat_totals, by_nat_fonte, ("6.04",))
        st.mapa_leaf[269] = _sum_nat_patterns(["31.XX.91.00"], nat_totals, by_nat_fonte, ("6.05",))
        st.mapa_leaf[270] = 0.0
        st.mapa_leaf[271] = _sum_nat_patterns(["33.90.91.34"], nat_totals, by_nat_fonte, None)
        st.mapa_leaf[272] = _sum_nat_patterns(["33.90.91.34"], nat_totals, by_nat_fonte, ("6.04",))
        st.mapa_leaf[273] = _sum_nat_patterns(["33.90.91.34"], nat_totals, by_nat_fonte, ("6.05",))

        # DEA (92): armazena bruto mensal em st.dea_leaf (L275..L285)
        st.dea_leaf[275] = _sum_nat_patterns(["31.XX.92.00"], nat_totals, by_nat_fonte, None)
        st.dea_leaf[276] = _sum_nat_patterns(["31.XX.92.00"], nat_totals, by_nat_fonte, ("8.00",))
        st.dea_leaf[277] = _sum_nat_patterns(["31.XX.92.00"], nat_totals, by_nat_fonte, ("8.01",))
        st.dea_leaf[278] = _sum_nat_patterns(["31.XX.92.00"], nat_totals, by_nat_fonte, ("8.03",))
        st.dea_leaf[279] = _sum_nat_patterns(["31.XX.92.00"], nat_totals, by_nat_fonte, ("8.04",))
        st.dea_leaf[280] = _sum_nat_patterns(["31.XX.92.00"], nat_totals, by_nat_fonte, ("6.04",))
        st.dea_leaf[281] = _sum_nat_patterns(["31.XX.92.00"], nat_totals, by_nat_fonte, ("6.05",))
        st.dea_leaf[282] = 0.0
        st.dea_leaf[283] = _sum_nat_patterns(["33.90.92.34"], nat_totals, by_nat_fonte, None)
        st.dea_leaf[284] = _sum_nat_patterns(["33.90.92.34"], nat_totals, by_nat_fonte, ("6.04",))
        st.dea_leaf[285] = _sum_nat_patterns(["33.90.92.34"], nat_totals, by_nat_fonte, ("6.05",))

        # Inativos e Pensionistas com Recursos Vinculados (L288..L323)
        st.mapa_leaf[288] = _sum_nat_patterns(["31.XX.01.00"], nat_totals, by_nat_fonte, FONTES_RPPS_ALL)
        st.mapa_leaf[295] = _sum_nat_patterns(["31.XX.03.00"], nat_totals, by_nat_fonte, FONTES_RPPS_ALL)
        st.mapa_leaf[302] = _sum_nat_patterns(["31.XX.86.00"], nat_totals, by_nat_fonte, FONTES_RPPS_SEM_802)
        st.mapa_leaf[309] = _sum_nat_patterns(["31.XX.91.00"], nat_totals, by_nat_fonte, FONTES_RPPS_SEM_802)
        st.mapa_leaf[316] = _sum_nat_patterns(["31.XX.92.00"], nat_totals, by_nat_fonte, FONTES_RPPS_SEM_802)
        st.mapa_leaf[323] = _sum_nat_patterns(["31.XX.94.00"], nat_totals, by_nat_fonte, FONTES_RPPS_SEM_802)

        # ACS FR 604 (L330..L333)
        st.mapa_leaf[330] = _sum_nat_patterns(["31.00.00.00"], nat_totals, by_nat_fonte, ("6.04",))
        st.mapa_leaf[331] = _sum_nat_patterns(["33.XX.34.00"], nat_totals, by_nat_fonte, ("6.04",))
        st.mapa_leaf[332] = _sum_nat_patterns(["33.90.91.34"], nat_totals, by_nat_fonte, ("6.04",))
        st.mapa_leaf[333] = _sum_nat_patterns(["33.90.92.34"], nat_totals, by_nat_fonte, ("6.04",))

        # Piso da Enfermagem FR 605 (L335..L338)
        st.mapa_leaf[335] = _sum_nat_patterns(["31.00.00.00"], nat_totals, by_nat_fonte, ("6.05",))
        st.mapa_leaf[336] = _sum_nat_patterns(["33.XX.34.00"], nat_totals, by_nat_fonte, ("6.05",))
        st.mapa_leaf[337] = _sum_nat_patterns(["33.90.91.34"], nat_totals, by_nat_fonte, ("6.05",))
        st.mapa_leaf[338] = _sum_nat_patterns(["33.90.92.34"], nat_totals, by_nat_fonte, ("6.05",))

        venc_sum = round(
            _sum_nat_patterns(MAPA_RULES["venc_add"], nat_totals, by_nat_fonte)
            - _sum_nat_patterns(MAPA_RULES["venc_sub"], nat_totals, by_nat_fonte),
            2,
        )
        pat_sum = round(
            _sum_nat_patterns(MAPA_RULES["pat_add"], nat_totals, by_nat_fonte)
            - _sum_nat_patterns(MAPA_RULES["pat_sub"], nat_totals, by_nat_fonte),
            2,
        )
        return {"nat_count": len(nat_totals), "vencimentos": venc_sum, "patronais": pat_sum}

    def _parse_comparativo(self, paginas: List[LP.Pagina], ano: int, mes_idx: int) -> Dict[str, Any]:
        nat_totals: Dict[str, float] = {}
        by_nat_fonte: Dict[Tuple[str, str], float] = {}

        for pag in paginas:
            liq_x = next((it.x for it in pag.itens if "Liquidada no Mês" in it.texto), 642.2)
            liq_min, liq_max = liq_x - 35.0, liq_x + 75.0
            for toks in pag.linhas(tolerancia=3.0):
                nat = fonte = liq_mes = None
                for it in toks:
                    tx = it.texto.strip()
                    if it.x < 115 and RE_NAT.match(tx):
                        nat = tx
                    elif 115 <= it.x < 190 and RE_FONTE.match(tx):
                        fonte = tx
                    elif liq_min <= it.x <= liq_max and RE_NUM.match(tx):
                        liq_mes = _parse_pt_num(tx)
                if nat and liq_mes is not None:
                    if not fonte:
                        nat_totals[nat] = liq_mes
                    else:
                        key = (nat, fonte[2:6])
                        by_nat_fonte[key] = round(by_nat_fonte.get(key, 0.0) + liq_mes, 2)

        st = self._get_or_create(ano, mes_idx)
        st.has_comp = True
        return self._preencher_mapa_comparativo(nat_totals, by_nat_fonte, st)

    def _parse_ieo(self, paginas: List[LP.Pagina], ano: int, mes_idx: int, ug: str) -> Dict[str, Any]:
        records: List[Dict[str, Any]] = []
        subacao_cands: Dict[str, List[float]] = {}

        for pag in paginas:
            hdr_liq = next((it.x for it in pag.itens if it.texto.strip() == "Liquidado"), 604.6)
            hdr_disp = next((it.x for it in pag.itens if it.texto.strip() == "Disponível"), None)
            hdr_pago = next((it.x for it in pag.itens if it.texto.strip() == "Pago"), None)
            liq_min = (hdr_disp + 32.0) if hdr_disp is not None else max(545.0, hdr_liq - 32.0)
            liq_max = (hdr_pago - 28.0) if hdr_pago is not None else (hdr_liq + 38.0)

            cur_sub: Optional[str] = None
            cur_fonte: Optional[str] = None
            for toks in pag.linhas(tolerancia=3.5):
                line_text = " ".join(t.texto for t in toks)
                liq_val: Optional[float] = None
                for ti, tok in enumerate(toks):
                    tx = tok.texto.strip()
                    if liq_min <= tok.x <= liq_max and RE_NUM.match(tx):
                        v = _parse_pt_num(tx)
                        if ti > 0 and toks[ti - 1].texto.strip() == "-" and (tok.x - toks[ti - 1].x) < 12:
                            v = -abs(v)
                        liq_val = v
                        break

                first_tok = toks[0] if toks else None
                m_sub = RE_CODIGO_6.match(first_tok.texto.strip()) if (first_tok and first_tok.x < 55) else None
                if m_sub:
                    cod = m_sub.group(1)
                    cur_sub = cod if cod in SUBACOES_EXPURGO else None
                    cur_fonte = None
                    if cur_sub:
                        if liq_val is not None:
                            subacao_cands[cur_sub] = [liq_val]
                        else:
                            all_nums = RE_NUM.findall(line_text)
                            if len(all_nums) >= 4:
                                subacao_cands[cur_sub] = [_parse_pt_num(all_nums[-4]), _parse_pt_num(all_nums[-3])]
                            elif len(all_nums) >= 3:
                                subacao_cands[cur_sub] = [_parse_pt_num(all_nums[-3])]
                    continue

                if not cur_sub:
                    continue

                m_fonte = re.search(r"\b(\d\.\d\.\d{2}\.\d{6})\b", line_text)
                if m_fonte:
                    cur_fonte = m_fonte.group(1)
                    # nota: se o elemento estiver na mesma linha (raro), continua checando
                m_elem = RE_ELEMENTO_6.search(line_text)
                if m_elem and cur_sub and cur_fonte and liq_val is not None:
                    records.append({
                        "subacao": cur_sub,
                        "fonte": cur_fonte,
                        "elemento": m_elem.group(1),
                        "liquidado": liq_val,
                    })

        # Conciliação automática de sinal de estornos (ex.: Fev/2026 MPRN -17.144,40)
        for sub, cands in subacao_cands.items():
            sub_recs = [r for r in records if r["subacao"] == sub]
            soma_recs = round(sum(r["liquidado"] for r in sub_recs), 2)
            if any(abs(soma_recs - c) <= 0.05 for c in cands):
                continue
            for c in cands:
                diff = round(soma_recs - c, 2)
                if diff > 0.01:
                    for r in sub_recs:
                        if r["liquidado"] > 0 and abs(r["liquidado"] * 2 - diff) <= 0.05:
                            r["liquidado"] = -abs(r["liquidado"])
                            break
                    break

        def sum_ieo(subs: Tuple[str, ...], elems: Tuple[str, ...], only_8: bool = False) -> float:
            total = 0.0
            for r in records:
                if r["subacao"] in subs and r["elemento"] in elems:
                    if only_8 and ".8." not in r["fonte"]:
                        continue
                    total += r["liquidado"]
            return round(total, 2)

        st = self._get_or_create(ano, mes_idx)
        if ug == "162233":
            st.has_ieo33 = True
            st.ieo33_rows = {
                203: sum_ieo(("222201",), ("31.90.01",)),
                204: sum_ieo(("218401",), ("31.90.01",)),
                205: sum_ieo(("222401",), ("31.90.01",)),
                206: sum_ieo(("222501",), ("31.90.01",)),
                207: sum_ieo(("222501",), ("31.90.92",)),
                208: sum_ieo(("221201",), ("31.90.01",)),
                228: sum_ieo(("409101",), ("31.90.03",)),
                230: sum_ieo(("409101",), ("31.90.92",)),
                232: sum_ieo(("408701",), ("31.90.03",)),
                234: sum_ieo(("408701",), ("31.90.92",)),
                237: sum_ieo(("408901",), ("31.90.03",)),
                239: sum_ieo(("408901",), ("31.90.92",)),
                240: sum_ieo(("408801",), ("31.90.03",)),
                244: sum_ieo(("408801",), ("31.90.92",)),
                289: sum_ieo(("222201",), ("31.90.01",), True),
                290: sum_ieo(("218401",), ("31.90.01",), True),
                291: sum_ieo(("222401",), ("31.90.01",), True),
                292: sum_ieo(("222501",), ("31.90.01",), True),
                293: sum_ieo(("221201",), ("31.90.01",), True),
                296: sum_ieo(("409101",), ("31.90.03",), True),
                298: sum_ieo(("408701",), ("31.90.03",), True),
                299: sum_ieo(("408901",), ("31.90.03",), True),
                300: sum_ieo(("408801",), ("31.90.03",), True),
            }
            st.ieo33_dea_poderes = round(sum(st.ieo33_rows[k] for k in (207, 230, 234, 239, 244)), 2)
            tot_bruta = round(sum(
                st.ieo33_rows[k] for k in (203, 204, 205, 206, 207, 208, 228, 230, 232, 234, 237, 239, 240, 244)
            ), 2)
            return {"count": len(records), "total_ded_bruta": tot_bruta}

        st.has_ieo11 = True
        st.ieo11_rows = {
            229: sum_ieo(("412301",), ("31.90.03",)),
            230: sum_ieo(("412301",), ("31.90.92",)),
            233: sum_ieo(("412401",), ("31.90.03",)),
            234: sum_ieo(("412401",), ("31.90.92",)),
            238: sum_ieo(("412501",), ("31.90.03",)),
            239: sum_ieo(("412501",), ("31.90.92",)),
            241: sum_ieo(("412601", "412701"), ("31.90.03",)),
            244: sum_ieo(("412601", "412701"), ("31.90.92",)),
            296: sum_ieo(("412301",), ("31.90.03",), True),
            298: sum_ieo(("412401",), ("31.90.03",), True),
            299: sum_ieo(("412501",), ("31.90.03",), True),
            300: sum_ieo(("412601", "412701"), ("31.90.03",), True),
        }
        st.ieo11_dea_poderes = round(sum(st.ieo11_rows[k] for k in (230, 234, 239, 244)), 2)
        tot_bruta = round(sum(st.ieo11_rows[k] for k in (229, 230, 233, 234, 238, 239, 241, 244)), 2)
        return {"count": len(records), "total_ded_bruta": tot_bruta}

    def _parse_contabil_86331(self, paginas: List[LP.Pagina], texto_p1: str, ano: int, mes_idx: int) -> Dict[str, Any]:
        is_01 = "8.6.3.3.1.01" in texto_p1
        is_02 = "8.6.3.3.1.02" in texto_p1
        mov_devedor = 0.0
        mov_credor = 0.0
        found_hdr = False

        for pag in paginas:
            for toks in pag.linhas(tolerancia=3.5):
                lt = " ".join(t.texto for t in toks)
                if "Mov. Devedor" in lt and "Mov. Credor" in lt:
                    found_hdr = True
                    continue
                if found_hdr or "8.6.3.3.1.01.00.00" in lt or "8.6.3.3.1.02.00.00" in lt:
                    num_toks = [t for t in toks if RE_NUM.match(t.texto.strip())]
                    if len(num_toks) >= 2:
                        mov_devedor = _parse_pt_num(num_toks[0].texto)
                        mov_credor = _parse_pt_num(num_toks[1].texto)
                        break
            if mov_devedor or mov_credor:
                break

        st = self._get_or_create(ano, mes_idx)
        st.has_86331 = True

        if is_01:
            net = round(mov_credor - mov_devedor, 2)
            st.cont_86331_01_net = net
            return {"conta": "8.6.3.3.1.01", "devedor": mov_devedor, "credor": mov_credor, "net": net}
        if is_02:
            # Expurgo obrigatório dos encargos patronais do 13º dos demais Poderes (R$ 1.337.759,24):
            # Em Dez/2025 entra no Crédito (subtrai); em Abr/2026 entra no Débito (abate do débito).
            cred_exec = mov_credor
            dev_exec = mov_devedor
            if ano == 2025 and mes_idx == 11 and mov_credor > 600_000_000:
                cred_exec = round(mov_credor - 1_337_759.24, 2)
            elif mes_idx == 3 and mov_devedor > 600_000_000:
                dev_exec = round(mov_devedor - 1_337_759.24, 2)
            net = round(cred_exec - dev_exec, 2)
            st.cont_86331_02_net = net
            return {"conta": "8.6.3.3.1.02", "devedor": mov_devedor, "credor": mov_credor, "net": net}
        return {"conta": "8.6.3.3.1", "devedor": mov_devedor, "credor": mov_credor, "net": 0.0}

    def importar_arquivo(self, nome_arquivo: str, dados: bytes) -> Dict[str, Any]:
        lower = nome_arquivo.lower()
        if lower.endswith(".json"):
            parsed = json.loads(dados.decode("utf-8-sig"))
            ano_def = int(self.config["ano_exercicio"])
            qtd = 0
            if isinstance(parsed, dict) and isinstance(parsed.get("quadro"), list):
                for qr in parsed["quadro"]:
                    r_num = qr.get("row")
                    if r_num in (19, 20, 22, 23, 24, 25, 27, 28, 29, 30, 31, 32, 33) and isinstance(qr.get("months"), list):
                        for m in range(min(12, len(qr["months"]))):
                            st = self._get_or_create(ano_def, m)
                            st.json_overrides[r_num] = float(qr["months"][m] or 0.0)
                            st.has_comp = True
                        qtd += 1
            entry = {"arquivo": nome_arquivo, "tipo": "JSON Quadro", "competencia": str(ano_def), "ok": True, "detalhe": f"{qtd} linhas carregadas"}
            self.log_importacao.append(entry)
            return entry

        if not lower.endswith(".pdf"):
            entry = {"arquivo": nome_arquivo, "tipo": "Ignorado", "competencia": "-", "ok": False, "detalhe": "Formato não suportado para importação SIGEF"}
            self.log_importacao.append(entry)
            return entry

        paginas = _ler_pdf_bytes(dados)
        if not paginas:
            entry = {"arquivo": nome_arquivo, "tipo": "PDF vazio", "competencia": "-", "ok": False, "detalhe": "Nenhum texto extraído"}
            self.log_importacao.append(entry)
            return entry

        texto_p1 = re.sub(r"\s+", " ", paginas[0].texto())
        ano, mes_idx = _detect_ano_mes(texto_p1, nome_arquivo, self.config["ano_exercicio"])
        if mes_idx < 0:
            entry = {"arquivo": nome_arquivo, "tipo": "PDF não reconhecido", "competencia": "?", "ok": False, "detalhe": "Mês de referência não identificado"}
            self.log_importacao.append(entry)
            return entry

        comp_str = f"{MESES_CURTOS[mes_idx]}/{ano}"
        t_low = _sem_acento(texto_p1)

        if "comparativo despesa autorizada" in t_low:
            res = self._parse_comparativo(paginas, ano, mes_idx)
            entry = {
                "arquivo": nome_arquivo,
                "tipo": "Comparativo Despesa",
                "competencia": comp_str,
                "ok": True,
                "detalhe": f"{res['nat_count']} naturezas | Venc: R$ {res['vencimentos']:,.2f}",
            }
        elif "imprimir execucao orcamentaria" in t_low or "ieo" in t_low:
            if "162233" in texto_p1 or "funfirn" in t_low:
                ug = "162233"
            elif "162011" in texto_p1 or "ipern" in t_low:
                ug = "162011"
            else:
                entry = {"arquivo": nome_arquivo, "tipo": "IEO (outra UG)", "competencia": comp_str, "ok": False, "detalhe": "UG não é 162233 nem 162011"}
                self.log_importacao.append(entry)
                return entry
            res = self._parse_ieo(paginas, ano, mes_idx, ug)
            entry = {
                "arquivo": nome_arquivo,
                "tipo": f"IEO UG {ug}",
                "competencia": comp_str,
                "ok": True,
                "detalhe": f"{res['count']} registros | Expurgo bruto: R$ {res['total_ded_bruta']:,.2f}",
            }
        elif "8.6.3.3.1" in texto_p1 or "detalhar conta consolidado" in t_low:
            res = self._parse_contabil_86331(paginas, texto_p1, ano, mes_idx)
            entry = {
                "arquivo": nome_arquivo,
                "tipo": f"Contábil {res['conta']}",
                "competencia": comp_str,
                "ok": True,
                "detalhe": f"Créd - Déb = R$ {res['net']:,.2f}",
            }
        else:
            entry = {"arquivo": nome_arquivo, "tipo": "PDF desconhecido", "competencia": comp_str, "ok": False, "detalhe": "Cabeçalho SIGEF não reconhecido"}

        self.log_importacao.append(entry)
        return entry

    def importar_pasta(self, pasta: str) -> List[Dict[str, Any]]:
        if not os.path.isdir(pasta):
            raise FileNotFoundError(f"Pasta não encontrada: {pasta}")
        logs = []
        arquivos: List[str] = []
        for root, _, files in os.walk(pasta):
            for fn in sorted(files):
                if fn.lower().endswith((".pdf", ".json")):
                    arquivos.append(os.path.join(root, fn))
        for caminho in arquivos:
            rel = os.path.relpath(caminho, pasta)
            with open(caminho, "rb") as fh:
                logs.append(self.importar_arquivo(rel, fh.read()))
        return logs

    # ------------------------------------------------------------------ cálculo 12M
    def _slots_janela(self) -> Tuple[List[Dict[str, Any]], int, int]:
        ano_ref = int(self.config.get("ano_exercicio") or 2026)
        per = str(self.config.get("periodicidade") or "Q3")
        if per == "Q1":
            end_m = 3  # Abril
        elif per == "Q2":
            end_m = 7  # Agosto
        elif per == "mes":
            end_m = max(0, min(11, int(self.config.get("mes_ref") or 10) - 1))
        else:
            end_m = 11  # Dezembro

        slots: List[Dict[str, Any]] = []
        for k in range(11, -1, -1):
            offset = end_m - k
            if offset < 0:
                m_idx = offset + 12
                yr = ano_ref - 1
            else:
                m_idx = offset
                yr = ano_ref
            slots.append({
                "year": yr,
                "month_idx": m_idx,
                "key": _make_key(yr, m_idx),
                "short_label": f"{MESES_CURTOS[m_idx]}/{str(yr)[-2:]}",
                "full_label": f"{MESES_COMPLETOS[m_idx]}/{yr}",
            })
        return slots, ano_ref, end_m

    def _dea_anual_folha(self, year: int, r_dea: int, abater_dea_poderes: bool) -> float:
        total = 0.0
        for m in range(12):
            st = self.month_store.get(_make_key(year, m))
            if not st:
                continue
            if r_dea == 282:
                total += (st.ieo33_dea_poderes + st.ieo11_dea_poderes) if abater_dea_poderes else 0.0
            else:
                total += st.dea_leaf.get(r_dea, 0.0)
        return round(total, 2)

    def calcular(self) -> Dict[str, Any]:
        slots, ano_ref, _ = self._slots_janela()
        dea_mode = str(self.config.get("modo_dea") or "stn_dez")
        abater_dea = bool(self.config.get("abater_dea_poderes"))
        pct_cur = float(self.config.get("pct_enf_cur", 72.0)) / 100.0
        pct_prev = float(self.config.get("pct_enf_prev", 81.0)) / 100.0

        mapa_computed: Dict[int, Dict[str, Any]] = {
            item["r"]: {"months": [0.0] * 12, "total": 0.0} for item in MAPA_SKELETON
        }

        def get_m(col: int, rn: int) -> float:
            return mapa_computed[rn]["months"][col] if rn in mapa_computed else 0.0

        def set_m(col: int, rn: int, val: float) -> None:
            if rn in mapa_computed:
                mapa_computed[rn]["months"][col] = round(float(val), 2)

        def sum_range(col: int, r1: int, r2: int) -> float:
            return round(sum(get_m(col, r) for r in range(r1, r2 + 1)), 2)

        quadro_vals: Dict[int, List[float]] = {sp["row"]: [0.0] * 12 for sp in QUADRO_ROWS_SPEC}

        for i, sl in enumerate(slots):
            st = self.month_store.get(sl["key"], CompetenciaRaw())

            # 1. Copiar folhas do Comparativo (exceto 275..285)
            for rn, val in st.mapa_leaf.items():
                if 275 <= rn <= 285:
                    continue
                set_m(i, rn, val)

            # 2. Mesclar IEO 162233 + IEO 162011
            for rn in set(st.ieo33_rows.keys()) | set(st.ieo11_rows.keys()):
                set_m(i, rn, st.ieo33_rows.get(rn, 0.0) + st.ieo11_rows.get(rn, 0.0))

            # 3. Não executada orçamentariamente (L251)
            ne_val = (st.cont_86331_01_net or 0.0) + (st.cont_86331_02_net or 0.0)
            set_m(i, 251, ne_val)

            # 4. DEA L275..L285 (STN Dezembro vs Mensal)
            for r_dea in range(275, 286):
                if dea_mode == "stn_dez":
                    val_dea = self._dea_anual_folha(sl["year"], r_dea, abater_dea) if sl["month_idx"] == 11 else 0.0
                else:
                    if r_dea == 282:
                        val_dea = (st.ieo33_dea_poderes + st.ieo11_dea_poderes) if abater_dea else 0.0
                    else:
                        val_dea = st.dea_leaf.get(r_dea, 0.0)
                set_m(i, r_dea, val_dea)

            # 5. Fórmulas exatas da MAPA
            set_m(i, 8, sum_range(i, 11, 101) + get_m(i, 9) - get_m(i, 10))
            set_m(i, 102, sum_range(i, 103, 163) - sum_range(i, 164, 180))
            set_m(i, 7, get_m(i, 8) + get_m(i, 102))
            set_m(i, 182, sum_range(i, 183, 202) - sum_range(i, 203, 208))
            set_m(i, 209, sum_range(i, 210, 227) - sum_range(i, 228, 244))
            set_m(i, 181, get_m(i, 182) + get_m(i, 209))
            set_m(i, 245, sum_range(i, 246, 249))
            set_m(i, 250, get_m(i, 251))
            set_m(i, 6, get_m(i, 7) + get_m(i, 181) + get_m(i, 245) + get_m(i, 250))
            set_m(i, 5, get_m(i, 8) + sum_range(i, 103, 163) + sum_range(i, 183, 202) + sum_range(i, 210, 227))
            set_m(i, 4, get_m(i, 5) - get_m(i, 6))

            set_m(i, 253, get_m(i, 254) - sum_range(i, 255, 261))
            set_m(i, 262, get_m(i, 263) - sum_range(i, 264, 270) + get_m(i, 271) - get_m(i, 272) - get_m(i, 273))
            set_m(i, 274, get_m(i, 275) - sum_range(i, 276, 282) + get_m(i, 283) - get_m(i, 284) - get_m(i, 285))

            set_m(i, 287, get_m(i, 288) - sum_range(i, 289, 293))
            set_m(i, 294, get_m(i, 295) - sum_range(i, 296, 300))
            set_m(i, 301, get_m(i, 302) - sum_range(i, 303, 307))
            set_m(i, 308, get_m(i, 309) - sum_range(i, 310, 314))
            set_m(i, 315, get_m(i, 316) - sum_range(i, 317, 321))
            set_m(i, 322, get_m(i, 323) - sum_range(i, 324, 328))
            set_m(i, 286, get_m(i, 287) + get_m(i, 294) + get_m(i, 301) + get_m(i, 308) + get_m(i, 315) + get_m(i, 322))

            set_m(i, 329, sum_range(i, 330, 333))
            slot_pct = pct_prev if sl["year"] < ano_ref else pct_cur
            set_m(i, 334, round(sum_range(i, 335, 338) * slot_pct, 2))
            set_m(i, 339, get_m(i, 340))
            set_m(i, 252, get_m(i, 253) + get_m(i, 262) + get_m(i, 274) + get_m(i, 286) + get_m(i, 329) + get_m(i, 334) + get_m(i, 339))

            # 6. Alimenta QUADRO
            jv = st.json_overrides
            lig = {
                19: 8, 20: 102, 22: 182, 23: 209, 24: 245, 25: 250,
                27: 253, 28: 262, 29: 274, 30: 286, 31: 329, 32: 334, 33: 339,
            }
            for q_row, m_row in lig.items():
                quadro_vals[q_row][i] = round(jv[q_row] if q_row in jv else get_m(i, m_row), 2)

            quadro_vals[18][i] = round(quadro_vals[19][i] + quadro_vals[20][i], 2)
            quadro_vals[21][i] = round(quadro_vals[22][i] + quadro_vals[23][i], 2)
            quadro_vals[17][i] = round(quadro_vals[18][i] + quadro_vals[21][i] + quadro_vals[24][i] + quadro_vals[25][i], 2)
            quadro_vals[26][i] = round(sum(quadro_vals[k][i] for k in range(27, 34)), 2)
            quadro_vals[34][i] = round(quadro_vals[17][i] - quadro_vals[26][i], 2)

        for rn, obj in mapa_computed.items():
            obj["total"] = round(sum(obj["months"]), 2)

        quadro_rows = []
        rpnp = float(self.config.get("rpnp") or 0.0)
        for sp in QUADRO_ROWS_SPEC:
            rn = sp["row"]
            ms = quadro_vals[rn]
            tot = round(sum(ms), 2)
            rpnp_col = rpnp if rn in (17, 24, 34) else None
            quadro_rows.append({
                "row": rn,
                "label": sp["label"],
                "nivel": sp["nivel"],
                "bold": sp["bold"],
                "months": ms,
                "total": tot,
                "rpnp": rpnp_col,
            })

        mapa_rows = []
        for item in MAPA_SKELETON:
            rn = item["r"]
            comp = mapa_computed[rn]
            mapa_rows.append({
                "r": rn,
                "b": item["b"],
                "c": item.get("c", ""),
                "sec": item["sec"],
                "isF": bool(item.get("isF")),
                "lvl": int(item.get("lvl", 0)),
                "months": comp["months"],
                "total": comp["total"],
            })

        rcl_bruta = float(self.config.get("rcl_bruta") or 0.0)
        em_ind = float(self.config.get("emendas_indiv") or 0.0)
        em_banc = float(self.config.get("emendas_bancada") or 0.0)
        transf_acs = float(self.config.get("transf_acs") or 0.0)
        rcl_ajustada = round(rcl_bruta - em_ind - em_banc - transf_acs, 2)

        desp_bruta = round(sum(quadro_vals[17]), 2)
        desp_nao_comp = round(sum(quadro_vals[26]), 2)
        desp_liq_a = round(sum(quadro_vals[34]), 2)
        dtp = round(desp_liq_a + rpnp, 2)

        pct_dtp = round((dtp / rcl_ajustada) * 100.0, 2) if rcl_ajustada > 0 else 0.0
        lim_max_rs = round(rcl_ajustada * 0.49, 2) if rcl_ajustada > 0 else 0.0
        lim_prud_rs = round(lim_max_rs * 0.95, 2) if rcl_ajustada > 0 else 0.0
        lim_alerta_rs = round(lim_max_rs * 0.90, 2) if rcl_ajustada > 0 else 0.0

        import mapa_anexo1 as _M  # noqa: E402
        traj = _M.trajetoria_lc178(ano_ref, pct_dtp, rcl_ajustada)

        cobertura = []
        for sl in slots:
            st = self.month_store.get(sl["key"])
            cobertura.append({
                "key": sl["key"],
                "short_label": sl["short_label"],
                "full_label": sl["full_label"],
                "comp": bool(st and st.has_comp),
                "ieo33": bool(st and st.has_ieo33),
                "ieo11": bool(st and st.has_ieo11),
                "c86331": bool(st and st.has_86331),
                "c86331_val": round(((st.cont_86331_01_net or 0.0) + (st.cont_86331_02_net or 0.0)), 2) if st else 0.0,
            })

        res = {
            "config": {**self.config, "rcl_ajustada": rcl_ajustada},
            "periodo_titulo": f"{slots[0]['full_label'].upper()} A {slots[-1]['full_label'].upper()}",
            "slots": slots,
            "quadro": quadro_rows,
            "mapa": mapa_rows,
            "kpis": {
                "despesa_bruta": desp_bruta,
                "despesas_nao_computadas": desp_nao_comp,
                "despesa_liquida": desp_liq_a,
                "rpnp": rpnp,
                "dtp": dtp,
                "rcl_bruta": rcl_bruta,
                "rcl_ajustada": rcl_ajustada,
                "pct_dtp": pct_dtp,
                "limite_max_pct": 49.00,
                "limite_max_rs": lim_max_rs,
                "limite_prud_pct": 46.55,
                "limite_prud_rs": lim_prud_rs,
                "limite_alerta_pct": 44.10,
                "limite_alerta_rs": lim_alerta_rs,
                "trava_l4": mapa_computed[4]["total"],
            },
            "trajetoria": traj,
            "cobertura": cobertura,
            "log_importacao": list(self.log_importacao),
            "msc_comparacao": self.comparar_msc(slots, quadro_rows),
        }
        self._ultimo_calculo = res
        return res

    # ------------------------------------------------------------------ MSC / SICONFI
    @staticmethod
    def _match_quadro_row_por_rotulo(rotulo: str) -> Optional[int]:
        n = _sem_acento(rotulo).strip()
        if not n:
            return None
        if "despesa bruta com pessoal" in n:
            return 17
        if n == "pessoal ativo":
            return 18
        if "vencimentos" in n and "vantagens" in n:
            return 19
        if "obrigacoes patronais" in n:
            return 20
        if "pessoal inativo e pensionistas" in n:
            return 21
        if "aposentadorias" in n:
            return 22
        if n == "pensoes" or n.startswith("pensoes"):
            return 23
        if "contratos de terceirizacao" in n or "contratacao de forma indireta" in n:
            return 24
        if "nao executada orcamentariamente" in n:
            return 25
        if "despesas nao computadas" in n:
            return 26
        if "indenizacoes por demissao" in n:
            return 27
        if "decisao judicial" in n:
            return 28
        if "despesas de exercicios anteriores" in n:
            return 29
        if "inativos e pensionistas com recursos vinculados" in n:
            return 30
        if "agentes comunitarios" in n:
            return 31
        if "piso salarial do enfermeiro" in n:
            return 32
        if "outras deducoes constitucionais" in n:
            return 33
        if "despesa liquida com pessoal" in n or "(iii) = (i - ii)" in n:
            return 34
        return None

    @staticmethod
    def _parse_celula_num(val: Any) -> float:
        if val is None or val == "":
            return 0.0
        if isinstance(val, (int, float)):
            return round(float(val), 2)
        s = str(val).strip()
        if not s or s == "-":
            return 0.0
        if "," in s and "." in s:
            return _parse_pt_num(s)
        if "," in s:
            return float(s.replace(",", "."))
        try:
            return round(float(s), 2)
        except ValueError:
            return 0.0

    def _ler_planilha_siconfi_matriz(self, nome_arquivo: str, dados: bytes) -> Dict[str, Any]:
        rows: List[List[Any]] = []
        lower = nome_arquivo.lower()
        if lower.endswith(".xls"):
            wb = LX.ler_xls(dados)
            aba = next((a for a in wb.abas if "anexo 01" in a.nome.lower() or "anexo 1" in a.nome.lower()), wb.abas[0])
            max_r = max((r for (r, _) in aba.celulas), default=-1)
            max_c = max((c for (_, c) in aba.celulas), default=0)
            for r in range(max_r + 1):
                rows.append([aba.celulas.get((r, c), "") for c in range(max_c + 1)])
        else:
            wb_x = openpyxl.load_workbook(io.BytesIO(dados), data_only=True)
            ws = next((wb_x[n] for n in wb_x.sheetnames if "anexo" in n.lower() or "quadro" in n.lower()), wb_x.active)
            for row in ws.iter_rows(values_only=True):
                rows.append(list(row))

        start_col = -1
        for r in range(min(30, len(rows))):
            for c, cell in enumerate(rows[r]):
                if "<MR-11>" in str(cell or "").upper():
                    start_col = c
                    break
            if start_col >= 0:
                break

        matrix: Dict[int, List[float]] = {sp["row"]: [0.0] * 12 for sp in QUADRO_ROWS_SPEC}
        matched_set = set()
        matched_lines = 0
        exercicio_meta = ""
        periodo_meta = ""

        for r in range(min(20, len(rows))):
            c0 = str(rows[r][0] or "").strip() if rows[r] else ""
            if re.match(r"^exerc[ií]cio\s*:", c0, re.I):
                exercicio_meta = c0.split(":", 1)[1].strip()
            if re.match(r"^per[ií]odo\s*:", c0, re.I):
                periodo_meta = c0.split(":", 1)[1].strip()

        for row in rows:
            first_lbl = str((row[0] if len(row) > 0 and row[0] else (row[1] if len(row) > 1 else "")) or "").strip()
            norm_lbl = _sem_acento(first_lbl)
            if matched_lines > 0 and any(x in norm_lbl for x in ("apuracao do cumprimento", "consorcios publicos", "tabela 1.2", "tabela 1.4")):
                break
            r_num = self._match_quadro_row_por_rotulo(first_lbl)
            if not r_num or r_num in matched_set:
                continue
            vals: List[float] = []
            if start_col >= 0:
                for i in range(12):
                    raw = row[start_col + i] if (start_col + i) < len(row) else 0.0
                    vals.append(self._parse_celula_num(raw))
            else:
                nums = [x for x in row[1:] if x not in (None, "") and isinstance(x, (int, float))]
                for i in range(12):
                    vals.append(self._parse_celula_num(nums[i] if i < len(nums) else 0.0))
            matrix[r_num] = vals
            matched_set.add(r_num)
            matched_lines += 1
            if r_num == 34:
                break

        ano = int(re.search(r"20\d{2}", exercicio_meta).group(0)) if re.search(r"20\d{2}", exercicio_meta) else int(self.config["ano_exercicio"])
        pm_low = periodo_meta.lower()
        end_m = 7 if "2" in pm_low else (3 if "1" in pm_low else 11)
        if "abril" in pm_low:
            end_m = 3
        elif "agosto" in pm_low:
            end_m = 7
        elif "dezembro" in pm_low:
            end_m = 11

        for k in range(11, -1, -1):
            off = end_m - k
            sl_yr = ano - 1 if off < 0 else ano
            sl_m = off + 12 if off < 0 else off
            mk = _make_key(sl_yr, sl_m)
            idx_col = 11 - k
            dest = self.msc_store.setdefault(mk, {})
            for rn, arr in matrix.items():
                dest[rn] = arr[idx_col]

        return {"matched_lines": matched_lines, "exercicio": ano, "periodo": periodo_meta or f"fim mês {end_m + 1}"}

    def _ler_msc_csv(self, nome_arquivo: str, texto: str) -> Dict[str, Any]:
        linhas = [ln for ln in texto.splitlines() if ln.strip()]
        if len(linhas) < 2:
            return {"ok": False, "detalhe": "CSV vazio"}
        ano, mes_idx = _detect_ano_mes("\n".join(linhas[:3]), nome_arquivo, self.config["ano_exercicio"])
        m_meta = re.search(r"(20\d{2})[-_/]m?(\d{2})", linhas[0], re.I)
        if m_meta:
            ano = int(m_meta.group(1))
            mes_idx = int(m_meta.group(2)) - 1
        elif re.search(r"(20\d{2})[-_]?m?(\d{2})", nome_arquivo, re.I):
            m_fn = re.search(r"(20\d{2})[-_]?m?(\d{2})", nome_arquivo, re.I)
            ano = int(m_fn.group(1))
            mes_idx = int(m_fn.group(2)) - 1

        hdr_idx = 0
        for i in range(min(5, len(linhas))):
            up = linhas[i].upper()
            if ("CONTA" in up or "CONTA_CONTABIL" in up) and "VALOR" in up:
                hdr_idx = i
                break
        sep = ";" if ";" in linhas[hdr_idx] else ","
        headers = [h.strip().upper() for h in linhas[hdr_idx].split(sep)]

        def _col_idx(*nomes: str) -> int:
            for nm in nomes:
                if nm in headers:
                    return headers.index(nm)
            return -1

        idx_conta = _col_idx("CONTA", "CONTA_CONTABIL")
        idx_valor = _col_idx("VALOR")
        if idx_conta < 0 or idx_valor < 0:
            return {"ok": False, "detalhe": "Cabeçalho CONTA/VALOR ausente"}

        idx_tv = _col_idx("TIPO_VALOR")
        idx_nv = _col_idx("NATUREZA_VALOR", "NATUREZA_CONTA")
        idx_ex = _col_idx("EXERCICIO")
        idx_mr = _col_idx("MES_REFERENCIA")
        idx_po_dir = _col_idx("PODER_ORGAO")
        idx_nd_dir = _col_idx("NATUREZA_DESPESA")
        idx_fr_dir = _col_idx("FONTE_RECURSOS")

        if (mes_idx < 0 or mes_idx > 11) and len(linhas) > hdr_idx + 1 and idx_mr >= 0:
            first_cols = linhas[hdr_idx + 1].split(sep)
            if idx_ex >= 0 and idx_ex < len(first_cols) and first_cols[idx_ex].strip().isdigit():
                ano = int(first_cols[idx_ex].strip())
            if idx_mr < len(first_cols) and first_cols[idx_mr].strip().isdigit():
                mes_idx = int(first_cols[idx_mr].strip()) - 1

        if mes_idx < 0 or mes_idx > 11:
            return {"ok": False, "detalhe": "Mês não identificado no CSV"}

        ic_pairs = []
        for k in range(1, 7):
            if f"IC{k}" in headers and f"TIPO{k}" in headers:
                ic_pairs.append((headers.index(f"IC{k}"), headers.index(f"TIPO{k}")))

        po_filter = str(self.config.get("msc_po_filter") or "exec")
        nat_totals: Dict[str, float] = {}
        by_nat_fonte: Dict[Tuple[str, str], float] = {}
        conta_86331 = 0.0
        recs = 0

        for ln in linhas[hdr_idx + 1:]:
            cols = ln.split(sep)
            if len(cols) <= idx_valor:
                continue
            conta = cols[idx_conta].strip()
            tv = cols[idx_tv].strip().lower() if idx_tv >= 0 else "period_change"
            if tv and tv != "period_change":
                continue
            nv = cols[idx_nv].strip().upper() if idx_nv >= 0 else "C"
            try:
                raw_val = float(cols[idx_valor].strip().replace(",", "."))
            except ValueError:
                continue
            if abs(raw_val) < 0.005:
                continue

            po = cols[idx_po_dir].strip() if 0 <= idx_po_dir < len(cols) else ""
            nd = cols[idx_nd_dir].strip() if 0 <= idx_nd_dir < len(cols) else ""
            fr = cols[idx_fr_dir].strip() if 0 <= idx_fr_dir < len(cols) else ""
            for i_ic, i_tp in ic_pairs:
                if max(i_ic, i_tp) >= len(cols):
                    continue
                tp = cols[i_tp].strip().upper()
                ic = cols[i_ic].strip()
                if tp == "PO" and not po:
                    po = ic
                elif tp == "ND" and not nd:
                    nd = ic
                elif tp == "FR" and not fr:
                    fr = ic

            if po_filter == "exec" and po and not po.startswith("101"):
                continue

            signed = -raw_val if nv == "D" else raw_val
            if conta in ("622130300", "622130400"):
                digits = re.sub(r"\D", "", nd).ljust(8, "0")[:8]
                if len(digits) < 6:
                    continue
                nd_fmt = f"{digits[0:2]}.{digits[2:4]}.{digits[4:6]}.{digits[6:8]}"
                nat_totals[nd_fmt] = round(nat_totals.get(nd_fmt, 0.0) + signed, 2)
                if fr:
                    fr_d = re.sub(r"\D", "", fr)
                    f3 = fr_d[1:4] if len(fr_d) >= 4 else fr_d[:3]
                    if len(f3) == 3:
                        key = (nd_fmt, f"{f3[0]}.{f3[1:3]}")
                        by_nat_fonte[key] = round(by_nat_fonte.get(key, 0.0) + signed, 2)
                recs += 1
            elif conta.startswith(("8633101", "8633102")):
                conta_86331 = round(conta_86331 + signed, 2)
                recs += 1

        # Reaproveita cálculo das linhas do Quadro a partir de nat_totals e by_nat_fonte
        tmp_st = CompetenciaRaw()
        self._preencher_mapa_comparativo(nat_totals, by_nat_fonte, tmp_st)
        pct_slot = float(self.config["pct_enf_prev"] if ano < self.config["ano_exercicio"] else self.config["pct_enf_cur"]) / 100.0
        ml = tmp_st.mapa_leaf
        r19 = round(sum(ml.get(r, 0.0) for r in range(11, 102)) + ml.get(9, 0.0) - ml.get(10, 0.0), 2)
        r20 = round(sum(ml.get(r, 0.0) for r in range(103, 164)) - sum(ml.get(r, 0.0) for r in range(164, 181)), 2)
        r22 = round(sum(ml.get(r, 0.0) for r in range(183, 203)), 2)
        r23 = round(sum(ml.get(r, 0.0) for r in range(210, 228)), 2)
        r24 = round(sum(ml.get(r, 0.0) for r in range(246, 250)), 2)
        r25 = conta_86331
        r27 = round(ml.get(254, 0.0) - sum(ml.get(r, 0.0) for r in range(255, 262)), 2)
        r28 = round(ml.get(263, 0.0) - sum(ml.get(r, 0.0) for r in range(264, 271)) + ml.get(271, 0.0) - ml.get(272, 0.0) - ml.get(273, 0.0), 2)
        dl = tmp_st.dea_leaf
        r29 = round(dl.get(275, 0.0) - sum(dl.get(r, 0.0) for r in range(276, 283)) + dl.get(283, 0.0) - dl.get(284, 0.0) - dl.get(285, 0.0), 2)
        r30 = round(sum(ml.get(r, 0.0) for r in (288, 295, 302, 309, 316, 323)), 2)
        r31 = round(sum(ml.get(r, 0.0) for r in range(330, 334)), 2)
        r32 = round(sum(ml.get(r, 0.0) for r in range(335, 339)) * pct_slot, 2)
        r18 = round(r19 + r20, 2)
        r21 = round(r22 + r23, 2)
        r17 = round(r18 + r21 + r24 + r25, 2)
        r26 = round(r27 + r28 + r29 + r30 + r31 + r32, 2)
        r34 = round(r17 - r26, 2)

        mk = _make_key(ano, mes_idx)
        self.msc_store[mk] = {
            17: r17, 18: r18, 19: r19, 20: r20, 21: r21, 22: r22, 23: r23, 24: r24, 25: r25,
            26: r26, 27: r27, 28: r28, 29: r29, 30: r30, 31: r31, 32: r32, 33: 0.0, 34: r34,
        }
        return {"ok": True, "competencia": f"{MESES_CURTOS[mes_idx]}/{ano}", "detalhe": f"{recs} linhas MSC processadas"}

    def _reprocessar_msc_csvs(self) -> None:
        for nome, item in self.msc_raw_cache.items():
            self._ler_msc_csv(nome, item["text"])

    def importar_msc(self, nome_arquivo: str, dados: bytes) -> Dict[str, Any]:
        lower = nome_arquivo.lower()
        if lower.endswith(".csv"):
            texto = dados.decode("utf-8-sig", errors="replace")
            self.msc_raw_cache[nome_arquivo] = {"text": texto}
            res = self._ler_msc_csv(nome_arquivo, texto)
            entry = {"arquivo": nome_arquivo, "tipo": "MSC CSV", **res}
        elif lower.endswith((".xls", ".xlsx")):
            res = self._ler_planilha_siconfi_matriz(nome_arquivo, dados)
            entry = {
                "arquivo": nome_arquivo,
                "tipo": "Rascunho SICONFI",
                "competencia": f"{res['periodo']} ({res['exercicio']})",
                "ok": res["matched_lines"] > 0,
                "detalhe": f"{res['matched_lines']} linhas mapeadas (<MR-11>..MR)",
            }
        else:
            entry = {"arquivo": nome_arquivo, "tipo": "Ignorado", "competencia": "-", "ok": False, "detalhe": "Use .xls, .xlsx ou .csv"}
        self.msc_log.append(entry)
        return entry

    def comparar_msc(self, slots: List[Dict[str, Any]], quadro_rows: List[Dict[str, Any]], scope: str = "total") -> Dict[str, Any]:
        tem_dados = bool(self.month_store or self.msc_store)
        linhas = []
        conciliados = 0
        divergentes = 0
        diff_bruta = 0.0
        diff_liquida = 0.0

        for qr in quadro_rows:
            rn = qr["row"]
            if scope == "total":
                sigef_v = qr["total"]
                msc_v = round(sum(self.msc_store.get(sl["key"], {}).get(rn, 0.0) for sl in slots), 2)
            else:
                idx = max(0, min(11, int(scope)))
                sigef_v = qr["months"][idx]
                msc_v = round(self.msc_store.get(slots[idx]["key"], {}).get(rn, 0.0), 2)

            diff = round(sigef_v - msc_v, 2)
            pct = (diff / abs(msc_v) * 100.0) if abs(msc_v) > 0.005 else (100.0 if abs(diff) > 0.005 else 0.0)
            if rn == 17:
                diff_bruta = diff
            elif rn == 34:
                diff_liquida = diff

            if not tem_dados:
                status = "aguardando"
            elif abs(diff) <= 0.01:
                status = "conciliado"
                conciliados += 1
            else:
                status = "divergente"
                divergentes += 1

            linhas.append({
                "row": rn,
                "label": qr["label"],
                "nivel": qr["nivel"],
                "bold": qr["bold"],
                "sigef": sigef_v,
                "msc": msc_v,
                "diff": diff,
                "pct": round(pct, 2),
                "status": status,
            })

        return {
            "tem_msc": bool(self.msc_store),
            "conciliados": conciliados,
            "divergentes": divergentes,
            "diff_bruta": diff_bruta,
            "diff_liquida": diff_liquida,
            "linhas": linhas,
            "log": list(self.msc_log),
        }

    # ------------------------------------------------------------------ exportadores
    def exportar_xlsx(self, tipo: str = "completo") -> bytes:
        calc = self._ultimo_calculo or self.calcular()
        wb = openpyxl.Workbook()
        wb.remove(wb.active)

        f_hdr = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
        fill_hdr = PatternFill("solid", fgColor="0F172A")
        fill_tot = PatternFill("solid", fgColor="E2EFDA")
        fill_sec = PatternFill("solid", fgColor="F1F5F9")
        borda = Border(*[Side(style="thin", color="CBD5E1")] * 4)
        fmt_brl = '#,##0.00;[Red]-#,##0.00;"-"'

        if tipo in ("completo", "quadro"):
            ws_q = wb.create_sheet("QUADRO")
            ws_q.append(["ESTADO DO RIO GRANDE DO NORTE - PODER EXECUTIVO"])
            ws_q.append(["RELATÓRIO DE GESTÃO FISCAL - DEMONSTRATIVO DA DESPESA COM PESSOAL (ANEXO 1)"])
            ws_q.append([calc["periodo_titulo"]])
            ws_q.append([])
            hdr = ["Linha", "DESPESA COM PESSOAL"] + [s["short_label"] for s in calc["slots"]] + ["TOTAL (ÚLT. 12M)", "RPNP"]
            ws_q.append(hdr)
            for c in range(1, len(hdr) + 1):
                cel = ws_q.cell(5, c)
                cel.font = f_hdr
                cel.fill = fill_hdr
                cel.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

            for qr in calc["quadro"]:
                linha_vals = [qr["row"], ("  " * qr["nivel"]) + qr["label"]] + qr["months"] + [qr["total"], qr["rpnp"] or 0.0]
                ws_q.append(linha_vals)
                r_idx = ws_q.max_row
                for c in range(1, len(linha_vals) + 1):
                    cel = ws_q.cell(r_idx, c)
                    cel.border = borda
                    if qr["bold"]:
                        cel.font = Font(name="Calibri", size=10, bold=True)
                    if qr["row"] in (17, 26, 34):
                        cel.fill = fill_tot
                    if c >= 3:
                        cel.number_format = fmt_brl

            ws_q.column_dimensions["A"].width = 8
            ws_q.column_dimensions["B"].width = 64
            for c in range(3, len(hdr) + 1):
                ws_q.column_dimensions[get_column_letter(c)].width = 16

        if tipo in ("completo", "mapa"):
            ws_m = wb.create_sheet("MAPA")
            hdr_m = ["Linha", "Item / Fórmula", "Especificação Comparativo"] + [s["short_label"] for s in calc["slots"]] + ["TOTAL (12M)"]
            ws_m.append(hdr_m)
            for c in range(1, len(hdr_m) + 1):
                cel = ws_m.cell(1, c)
                cel.font = f_hdr
                cel.fill = fill_hdr
                cel.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            for mr in calc["mapa"]:
                row_vals = [mr["r"], mr["b"], mr["c"]] + mr["months"] + [mr["total"]]
                ws_m.append(row_vals)
                r_idx = ws_m.max_row
                for c in range(1, len(row_vals) + 1):
                    cel = ws_m.cell(r_idx, c)
                    cel.border = borda
                    if mr["isF"]:
                        cel.font = Font(name="Calibri", size=10, bold=True)
                        cel.fill = fill_sec
                    if c >= 4:
                        cel.number_format = fmt_brl
            ws_m.column_dimensions["A"].width = 8
            ws_m.column_dimensions["B"].width = 52
            ws_m.column_dimensions["C"].width = 48
            for c in range(4, len(hdr_m) + 1):
                ws_m.column_dimensions[get_column_letter(c)].width = 16

        if tipo == "conciliacao":
            ws_c = wb.create_sheet("CONCILIACAO_MSC_SIGEF")
            hdr_c = ["Linha", "DESPESA COM PESSOAL", "SIGEF/RN (12M)", "MSC / SICONFI (12M)", "Diferença (R$)", "Dif. (%)", "Status"]
            ws_c.append(hdr_c)
            for c in range(1, len(hdr_c) + 1):
                cel = ws_c.cell(1, c)
                cel.font = f_hdr
                cel.fill = fill_hdr
            for ln in calc["msc_comparacao"]["linhas"]:
                ws_c.append([ln["row"], ln["label"], ln["sigef"], ln["msc"], ln["diff"], ln["pct"] / 100.0, ln["status"].upper()])
                r_idx = ws_c.max_row
                for c in (3, 4, 5):
                    ws_c.cell(r_idx, c).number_format = fmt_brl
                ws_c.cell(r_idx, 6).number_format = "0.00%"
            ws_c.column_dimensions["A"].width = 8
            ws_c.column_dimensions["B"].width = 64
            for col in ("C", "D", "E"):
                ws_c.column_dimensions[col].width = 20
            ws_c.column_dimensions["F"].width = 12
            ws_c.column_dimensions["G"].width = 16

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    def exportar_csv(self) -> bytes:
        calc = self._ultimo_calculo or self.calcular()
        out = io.StringIO()
        writer = csv.writer(out, delimiter=";", lineterminator="\n")
        writer.writerow(["Linha", "Especificacao"] + [s["short_label"] for s in calc["slots"]] + ["Total_12M", "RPNP"])
        for qr in calc["quadro"]:
            fmt_m = [f"{v:.2f}".replace(".", ",") for v in qr["months"]]
            tot_s = f"{qr['total']:.2f}".replace(".", ",")
            rpnp_s = f"{(qr['rpnp'] or 0.0):.2f}".replace(".", ",")
            writer.writerow([qr["row"], qr["label"]] + fmt_m + [tot_s, rpnp_s])
        return out.getvalue().encode("utf-8-sig")
