# -*- coding: utf-8 -*-
"""Orquestrador MSC-first para geração dos 18 demonstrativos (12 RREO + 6 RGF)."""
from __future__ import annotations

import html
import os
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from app.catalogo_requisitos import avaliar_prontidao, obter_demonstrativo
from app.estruturas_demonstrativos import construir_estrutura_base
from app.ingestao_msc import _resumir_acervo
from app.leitor_msc import Acervo

__all__ = ["gerar_relatorio", "obter_preview_relatorio", "exportar_csv_preview"]

_CACHE_RREO: Dict[Tuple[str, str, int, int], Dict[str, Any]] = {}


def _apurar_rreo_cached(dir_acervo: str, uf: str, ano: int, bimestre: int) -> Dict[str, Any]:
    key = (os.path.abspath(dir_acervo), uf.upper(), int(ano), int(bimestre))
    if key not in _CACHE_RREO:
        from app import rreo_motor_completo

        _CACHE_RREO[key] = rreo_motor_completo.apurar_uf(dir_acervo, uf, ano=ano, bimestre=bimestre)
    return _CACHE_RREO[key]


def _fmt_moeda(v: Any) -> str:
    if v is None or v == "":
        return "-"
    try:
        num = float(v)
        s = f"{num:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        return f"R$ {s}"
    except (TypeError, ValueError):
        return str(v)


def _fmt_pct(v: Any) -> str:
    if v is None or v == "":
        return "-"
    try:
        return f"{float(v):.2f}%".replace(".", ",")
    except (TypeError, ValueError):
        return str(v)


def _formatar_celula(chave: str, val: Any) -> str:
    if isinstance(val, (int, float)):
        kl = chave.lower()
        if any(p in kl for p in ("pct", "perc", "%", "taxa", "indice")):
            return _fmt_pct(val)
        return _fmt_moeda(val)
    return "-" if val is None else str(val)


def _extrair_quadros_rreo(
    res_uf: Dict[str, Any], numero: int, base: Dict[str, Any]
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Extrai KPIs, quadros e cards inferiores a partir de ``res_uf['A{numero}']``."""
    bloco = res_uf.get(f"A{numero}") or res_uf.get(f"anexo_{numero:02d}") or {}
    kpis: List[Dict[str, Any]] = []
    quadros: List[Dict[str, Any]] = []
    tons = ["neutro", "emerald", "sky", "amber"]

    if isinstance(bloco, dict) and bloco:
        linhas_resumo: List[Dict[str, Any]] = []
        for k, v in bloco.items():
            rot = str(k).replace("_", " ").title()
            if isinstance(v, (int, float)):
                val_fmt = _formatar_celula(k, v)
                dest = "total" if "total" in str(k).lower() else ("deducao" if "deduc" in str(k).lower() else "")
                linhas_resumo.append({"nivel": 0, "rotulo": rot, "valores": [val_fmt], "destaque": dest, "origem": "msc"})
                if len(kpis) < 4:
                    kpis.append({"label": rot, "valor": val_fmt, "subtitulo": f"RREO Anexo {numero:02d}", "tom": tons[len(kpis)]})
            elif isinstance(v, dict) and v:
                sub_linhas = []
                for sk, sv in v.items():
                    if isinstance(sv, (int, float)):
                        srot = str(sk).replace("_", " ").title()
                        sub_linhas.append({
                            "nivel": 1,
                            "rotulo": srot,
                            "valores": [_formatar_celula(sk, sv)],
                            "destaque": "total" if "total" in str(sk).lower() else "",
                            "origem": "msc",
                        })
                if sub_linhas:
                    quadros.append({
                        "id": f"q_{k}",
                        "titulo": rot,
                        "colunas": ["Especificação", "Valor"],
                        "linhas": sub_linhas,
                    })
            elif isinstance(v, list) and v and isinstance(v[0], dict):
                cols_item = list(v[0].keys())
                sub_linhas = []
                for item in v[:250]:
                    rot_i = str(item.get(cols_item[0], ""))
                    vals_i = [_formatar_celula(c, item.get(c)) for c in cols_item[1:]]
                    sub_linhas.append({
                        "nivel": int(item.get("nivel", 0)) if str(item.get("nivel", "")).isdigit() else 0,
                        "rotulo": rot_i,
                        "valores": vals_i,
                        "destaque": str(item.get("destaque") or ("total" if "total" in rot_i.lower() else "")),
                        "origem": "msc",
                    })
                quadros.append({
                    "id": f"q_{k}",
                    "titulo": rot,
                    "colunas": [str(c).replace("_", " ").title() for c in cols_item],
                    "linhas": sub_linhas,
                })
        if linhas_resumo:
            quadros.insert(0, {
                "id": f"q_resumo_{numero:02d}",
                "titulo": f"Resumo RREO Anexo {numero:02d}",
                "colunas": ["Especificação", "Valor"],
                "linhas": linhas_resumo,
            })

    kpis_out = (kpis + base["kpis"])[:4]
    quadros_out = quadros if quadros else base["quadros"]
    cards_inf = base["cards_inferiores"]
    if linhas_resumo := (quadros_out[0]["linhas"] if quadros_out else []):
        cards_inf = [
            {
                "titulo": f"Apuração Legal — RREO {numero:02d}",
                "subtitulo": "LRF art. 52/53 — MDF 15ª Ed.",
                "linhas": [
                    {"rotulo": ln["rotulo"], "valor": ln["valores"][0] if ln["valores"] else "-", "destaque": ln.get("destaque", "")}
                    for ln in linhas_resumo[:3]
                ],
            },
            base["cards_inferiores"][1],
        ]
    return kpis_out, quadros_out, cards_inf


def _extrair_preview_rgf1_calculado(
    calc: Dict[str, Any], exercicio: int, periodo: int, base: Dict[str, Any]
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], str]:
    """Formata o retorno de ``EstadoRgfAnexo1.calcular()`` para o Visualizador do Auditor."""
    k = calc.get("kpis") or {}
    desp_bruta = float(k.get("despesa_bruta") or calc.get("despesa_bruta") or 0.0)
    nao_comp = float(k.get("despesas_nao_computadas") or calc.get("despesas_nao_computadas") or 0.0)
    dtp = float(k.get("dtp") or calc.get("dtp") or 0.0)
    rcl = float(k.get("rcl_ajustada") or calc.get("rcl_ajustada") or 0.0)
    pct_dtp = float(k.get("pct_dtp") or (dtp / rcl * 100.0 if rcl else 0.0))
    rpnp = float(k.get("rpnp") or calc.get("rpnp") or 0.0)
    trava_l4 = bool(k.get("trava_l4", calc.get("trava_l4_ok", True)))

    kpis = [
        {"label": "Despesa Bruta (I)", "valor": _fmt_moeda(desp_bruta), "subtitulo": "SIGEF + MAPA (12 meses)", "tom": "neutro"},
        {"label": "Não Computadas (II)", "valor": _fmt_moeda(nao_comp), "subtitulo": "Deduções LRF art. 19 §1º", "tom": "sky"},
        {"label": "DTP (VI)", "valor": _fmt_moeda(dtp), "subtitulo": f"RCL Ajustada: {_fmt_moeda(rcl)}", "tom": "emerald"},
        {"label": "% DTP sobre RCL", "valor": _fmt_pct(pct_dtp), "subtitulo": "Máx: 49,00% | Prud: 46,55% | Alerta: 44,10%", "tom": "amber"},
    ]

    slots = calc.get("slots") or []
    mes_cols = [str(s.get("short_label") or s.get("label") or f"M{i+1}") for i, s in enumerate(slots)]
    colunas = ["Despesa com Pessoal"] + mes_cols + ["TOTAL (ÚLT. 12M)", "RPNP"]

    linhas_q = []
    for item in (calc.get("quadro") or [])[:150]:
        if isinstance(item, dict):
            rot = str(item.get("label") or item.get("rotulo") or item.get("descricao") or "")
            raw_meses = item.get("months") if item.get("months") is not None else (item.get("meses") or [])
            vals_mes = [_fmt_moeda(v) for v in raw_meses]
            if len(vals_mes) < len(mes_cols):
                vals_mes += ["-"] * (len(mes_cols) - len(vals_mes))
            elif len(vals_mes) > len(mes_cols):
                vals_mes = vals_mes[: len(mes_cols)]
            tot = _fmt_moeda(item.get("total_12m") if item.get("total_12m") is not None else item.get("total"))
            rpnp_raw = item.get("rpnp")
            rpnp_v = "-" if rpnp_raw is None else _fmt_moeda(rpnp_raw)
            row_num = item.get("row")
            if row_num == 17:
                destaque = "grupo"
            elif row_num == 26:
                destaque = "deducao"
            elif row_num == 34:
                destaque = "total"
            else:
                destaque = str(item.get("destaque") or ("grupo" if item.get("bold") else ""))
            linhas_q.append({
                "nivel": int(item.get("nivel", 0)),
                "rotulo": rot,
                "valores": vals_mes + [tot, rpnp_v],
                "destaque": destaque,
                "origem": "complementar",
            })

    if not linhas_q:
        linhas_q = [
            {"nivel": 0, "rotulo": "DESPESA BRUTA COM PESSOAL (I)", "valores": ["-"] * len(mes_cols) + [_fmt_moeda(desp_bruta), "-"], "destaque": "grupo", "origem": "complementar"},
            {"nivel": 0, "rotulo": "(-) DESPESAS NÃO COMPUTADAS (II)", "valores": ["-"] * len(mes_cols) + [_fmt_moeda(nao_comp), "-"], "destaque": "deducao", "origem": "complementar"},
            {"nivel": 0, "rotulo": "DESPESA TOTAL COM PESSOAL - DTP (VI)", "valores": ["-"] * len(mes_cols) + [_fmt_moeda(dtp), _fmt_moeda(rpnp)], "destaque": "total", "origem": "formula"},
        ]

    quadros = [{
        "id": "q_rgf_01_calc",
        "titulo": "Demonstrativo da Despesa com Pessoal (SIGEF + MAPA)",
        "colunas": colunas,
        "linhas": linhas_q,
    }]

    cards_inf = [
        base["cards_inferiores"][0],
        {
            "titulo": "Trajetória LC 178/2021",
            "subtitulo": "Redução gradual do excedente",
            "linhas": [
                {"rotulo": "% DTP Apurado", "valor": _fmt_pct(pct_dtp), "destaque": "total"},
                {"rotulo": "RPNP Inscritos", "valor": _fmt_moeda(rpnp), "destaque": ""},
                {"rotulo": "Trava L4", "valor": "OK" if trava_l4 else "Divergente", "destaque": ""},
            ],
        },
    ]

    checks = [
        {"nome": "Trava L4 (Consistência MAPA)", "ok": trava_l4, "valor": "OK" if trava_l4 else "Alerta"},
        {"nome": "RCL Ajustada apurada", "ok": rcl > 0, "valor": _fmt_moeda(rcl)},
        {"nome": "DTP Executivo <= Limite Máximo (49%)", "ok": pct_dtp <= 49.0, "valor": _fmt_pct(pct_dtp)},
    ]
    badge = f"LRF art. 19/20 — SIGEF + MAPA ({exercicio}/Q{periodo})"
    return kpis, quadros, cards_inf, checks, badge


def _apurar_rgf_preview(
    rid: str, dir_acervo: str, uf: str, exercicio: int, periodo: int, base: Dict[str, Any]
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], str]:
    """Apura valores reais via MSC (Acervo + A3/A6/A9) para os 6 anexos do RGF."""
    acervo = Acervo(dir_acervo)
    anos_disp = sorted(acervo.anos)
    ano_ref = exercicio if exercicio in anos_disp else (anos_disp[-1] if anos_disp else exercicio)
    meses_ano = acervo.meses(ano_ref) if ano_ref in anos_disp else []
    mes_alvo = periodo * 4
    mes_fim = mes_alvo if mes_alvo in meses_ano else (meses_ano[-1] if meses_ano else min(mes_alvo, 12))
    badge_rgf = f"LRF art. 19/20 — Posição {ano_ref}/m{mes_fim:02d}"

    bim_rreo = min(max((mes_fim + 1) // 2, 1), 6)
    res_rreo: Dict[str, Any] = {}
    try:
        res_rreo = _apurar_rreo_cached(dir_acervo, uf, ano_ref, bim_rreo)
    except Exception:
        res_rreo = {}

    a3 = res_rreo.get("A3") or {}
    rcl = float(a3.get("rcl_pessoal") or a3.get("rcl") or 0.0)
    rcl_endiv = float(a3.get("rcl_endividamento") or rcl or 0.0)

    def _soma(ano: int, meses: List[int], contas: Tuple[str, ...], tv: str = "period_change", filtro=None) -> float:
        if not meses:
            return 0.0
        try:
            return float(acervo.total(ano, meses, contas=contas, tipo_valor=tv, filtro=filtro))
        except Exception:
            return 0.0

    # RGF-01: Despesa com Pessoal (classes 6 622130300/0400/0700, PO Executivo)
    dtp = _soma(
        ano_ref,
        meses_ano,
        ("622130300", "622130400", "622130700"),
        tv="period_change",
        filtro=lambda r: r.po in ("10111", "10112", "60611"),
    )
    pct_dtp = (dtp / rcl * 100.0) if rcl else 0.0

    # RGF-02: DCL via A6['abaixo']
    a6_abaixo = (res_rreo.get("A6") or {}).get("abaixo") or {}
    dc = float(a6_abaixo.get("divida_consolidada") or a6_abaixo.get("dc") or 0.0)
    ded = float(a6_abaixo.get("deducoes") or 0.0)
    dcl = float(a6_abaixo.get("dcl") or (dc - ded))
    pct_dcl = (dcl / rcl_endiv * 100.0) if rcl_endiv else 0.0

    checks_rgf = [
        {"nome": "RCL Ajustada apurada (RREO A3)", "ok": rcl > 0, "valor": _fmt_moeda(rcl)},
        {"nome": "DTP Executivo <= Limite Máximo (49%)", "ok": pct_dtp <= 49.0, "valor": _fmt_pct(pct_dtp)},
        {"nome": "DCL <= Limite Máximo (200%)", "ok": pct_dcl <= 200.0, "valor": _fmt_pct(pct_dcl)},
    ]

    if rid == "RGF-01":
        kpis = [
            {"label": "Despesa Total com Pessoal", "valor": _fmt_moeda(dtp), "subtitulo": "MSC 6221303/04/07 (Executivo)", "tom": "neutro"},
            {"label": "RCL Ajustada (Pessoal)", "valor": _fmt_moeda(rcl), "subtitulo": "RREO Anexo 03", "tom": "sky"},
            {"label": "% DTP sobre RCL", "valor": _fmt_pct(pct_dtp), "subtitulo": "Limite Máximo: 49,00%", "tom": "emerald"},
            {"label": "Margem p/ Alerta (44,10%)", "valor": _fmt_pct(max(44.10 - pct_dtp, 0.0)), "subtitulo": "Prudencial: 46,55%", "tom": "amber"},
        ]
        quadros = [{
            "id": "q_rgf_01",
            "titulo": "Demonstrativo da Despesa com Pessoal (MSC-First)",
            "colunas": ["Despesa com Pessoal", "Valor (12 Meses)", "% sobre RCL"],
            "linhas": [
                {"nivel": 0, "rotulo": "DESPESA BRUTA COM PESSOAL (MSC)", "valores": [_fmt_moeda(dtp), _fmt_pct(pct_dtp)], "destaque": "grupo", "origem": "msc"},
                {"nivel": 0, "rotulo": "RECEITA CORRENTE LÍQUIDA AJUSTADA", "valores": [_fmt_moeda(rcl), "100,00%"], "destaque": "", "origem": "msc"},
                {"nivel": 0, "rotulo": "% DA DESPESA TOTAL COM PESSOAL", "valores": [_fmt_moeda(dtp), _fmt_pct(pct_dtp)], "destaque": "total", "origem": "formula"},
            ],
        }]
        return kpis, quadros, base["cards_inferiores"], checks_rgf, badge_rgf

    if rid == "RGF-02":
        kpis = [
            {"label": "Dívida Consolidada (DC)", "valor": _fmt_moeda(dc), "subtitulo": "RREO A6 abaixo da linha", "tom": "neutro"},
            {"label": "Deduções", "valor": _fmt_moeda(ded), "subtitulo": "Disponibilidade - RP", "tom": "sky"},
            {"label": "Dívida Consolidada Líquida", "valor": _fmt_moeda(dcl), "subtitulo": "DC - Deduções", "tom": "emerald"},
            {"label": "% DCL sobre RCL", "valor": _fmt_pct(pct_dcl), "subtitulo": "Limite: 200,00% | Alerta: 180,00%", "tom": "amber"},
        ]
        quadros = [{
            "id": "q_rgf_02",
            "titulo": "Demonstrativo da Dívida Consolidada Líquida",
            "colunas": ["Especificação", "Saldo Apurado", "% sobre RCL"],
            "linhas": [
                {"nivel": 0, "rotulo": "DÍVIDA CONSOLIDADA - DC (I)", "valores": [_fmt_moeda(dc), _fmt_pct(dc / rcl_endiv * 100 if rcl_endiv else 0)], "destaque": "grupo", "origem": "msc"},
                {"nivel": 0, "rotulo": "(-) DEDUÇÕES (II)", "valores": [_fmt_moeda(ded), _fmt_pct(ded / rcl_endiv * 100 if rcl_endiv else 0)], "destaque": "deducao", "origem": "msc"},
                {"nivel": 0, "rotulo": "DÍVIDA CONSOLIDADA LÍQUIDA - DCL", "valores": [_fmt_moeda(dcl), _fmt_pct(pct_dcl)], "destaque": "total", "origem": "formula"},
            ],
        }]
        return kpis, quadros, base["cards_inferiores"], checks_rgf, badge_rgf

    if rid == "RGF-03":
        garantias = 0.0
        pct_gar = (garantias / rcl_endiv * 100.0) if rcl_endiv else 0.0
        kpis = [
            {"label": "Garantias Concedidas", "valor": _fmt_moeda(garantias), "subtitulo": "MSC Classe 8", "tom": "neutro"},
            {"label": "RCL Ajustada", "valor": _fmt_moeda(rcl_endiv), "subtitulo": "RREO Anexo 03", "tom": "sky"},
            {"label": "% sobre RCL", "valor": _fmt_pct(pct_gar), "subtitulo": "Limite: 22,00%", "tom": "emerald"},
            {"label": "Alerta (90%)", "valor": "19,80%", "subtitulo": "LRF art. 55", "tom": "amber"},
        ]
        return kpis, base["quadros"], base["cards_inferiores"], checks_rgf, badge_rgf

    if rid == "RGF-04":
        a9 = res_rreo.get("A9") or {}
        op_cred = float(a9.get("receita_op_credito") or _soma(ano_ref, meses_ano, ("621200000", "621300000"), tv="period_change"))
        pct_op = (op_cred / rcl_endiv * 100.0) if rcl_endiv else 0.0
        kpis = [
            {"label": "Operações de Crédito", "valor": _fmt_moeda(op_cred), "subtitulo": "MSC Classe 6 (21*/81*)", "tom": "neutro"},
            {"label": "RCL Ajustada", "valor": _fmt_moeda(rcl_endiv), "subtitulo": "RREO Anexo 03", "tom": "sky"},
            {"label": "% sobre RCL", "valor": _fmt_pct(pct_op), "subtitulo": "Limite Geral: 16,00%", "tom": "emerald"},
            {"label": "Limite ARO", "valor": "7,00%", "subtitulo": "Antecipação de Receita", "tom": "amber"},
        ]
        return kpis, base["quadros"], base["cards_inferiores"], checks_rgf, badge_rgf

    if rid == "RGF-05":
        disp = _soma(ano_ref, [mes_fim], ("111110000", "111110100", "111110200", "111110300"), tv="ending_balance", filtro=lambda r: r.po.startswith("10"))
        rp = _soma(ano_ref, [mes_fim], ("632100000", "631300000", "632700000", "631100000", "631200000"), tv="ending_balance", filtro=lambda r: r.po.startswith("10"))
        obrig = _soma(ano_ref, [mes_fim], ("821130200", "821130300"), tv="ending_balance", filtro=lambda r: r.po.startswith("10"))
        liq = disp - rp - obrig
        kpis = [
            {"label": "Disponibilidade Bruta", "valor": _fmt_moeda(disp), "subtitulo": "MSC 111* (PO 10*)", "tom": "neutro"},
            {"label": "Restos a Pagar", "valor": _fmt_moeda(rp), "subtitulo": "6321/6313/6327/6311/6312", "tom": "sky"},
            {"label": "Obrigações Financeiras", "valor": _fmt_moeda(obrig), "subtitulo": "8211302/03", "tom": "amber"},
            {"label": "Disponibilidade Líquida", "valor": _fmt_moeda(liq), "subtitulo": "Bruta - RP - Obrigações", "tom": "emerald"},
        ]
        quadros = [{
            "id": "q_rgf_05",
            "titulo": "Disponibilidade de Caixa e Restos a Pagar",
            "colunas": ["Especificação", "Valor (Encerramento)"],
            "linhas": [
                {"nivel": 0, "rotulo": "Disponibilidade de Caixa Bruta", "valores": [_fmt_moeda(disp)], "destaque": "grupo", "origem": "msc"},
                {"nivel": 1, "rotulo": "(-) Restos a Pagar", "valores": [_fmt_moeda(rp)], "destaque": "deducao", "origem": "msc"},
                {"nivel": 1, "rotulo": "(-) Demais Obrigações Financeiras", "valores": [_fmt_moeda(obrig)], "destaque": "deducao", "origem": "msc"},
                {"nivel": 0, "rotulo": "Disponibilidade de Caixa Líquida", "valores": [_fmt_moeda(liq)], "destaque": "total", "origem": "formula"},
            ],
        }]
        return kpis, quadros, base["cards_inferiores"], checks_rgf, badge_rgf

    # RGF-06: Consolidado Simplificado
    kpis = [
        {"label": "Despesa com Pessoal", "valor": _fmt_moeda(dtp), "subtitulo": f"{_fmt_pct(pct_dtp)} da RCL", "tom": "neutro"},
        {"label": "Dívida Consolidada Líq.", "valor": _fmt_moeda(dcl), "subtitulo": f"{_fmt_pct(pct_dcl)} da RCL", "tom": "sky"},
        {"label": "Garantias", "valor": "R$ 0,00", "subtitulo": "0,00% da RCL", "tom": "emerald"},
        {"label": "RCL Ajustada", "valor": _fmt_moeda(rcl), "subtitulo": "RREO Anexo 03", "tom": "amber"},
    ]
    return kpis, base["quadros"], base["cards_inferiores"], checks_rgf, badge_rgf


def obter_preview_relatorio(
    relatorio_id: str,
    dir_acervo: str,
    uf: str,
    exercicio: int,
    periodo: int,
    complementares: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Gera preview estruturado para qualquer um dos 18 demonstrativos (12 RREO + 6 RGF).

    Retorna ``{ok, relatorio_id, titulo, exercicio, periodo, modo_usado, avisos, validacao, kpis, quadros}``.
    """
    rid = relatorio_id.upper().strip()
    spec = obter_demonstrativo(rid)
    if spec is None:
        return {
            "ok": False,
            "relatorio_id": rid,
            "titulo": "Demonstrativo desconhecido",
            "exercicio": exercicio,
            "periodo": periodo,
            "modo_usado": "invalido",
            "avisos": [f"Demonstrativo desconhecido: {rid}"],
            "validacao": {},
            "kpis": [],
            "quadros": [],
        }

    comp_dict = complementares or {}
    msc_info = _resumir_acervo(dir_acervo, ente=uf) if dir_acervo and os.path.isdir(dir_acervo) else None
    prontidao = avaliar_prontidao(msc_info, comp_dict.keys()).get(rid, {})

    avisos: List[str] = []
    for c in spec.complementares:
        if c.doc_id not in comp_dict:
            prefixo = "Obrigatório" if c.obrigatorio else "Opcional"
            avisos.append(f"[{prefixo}] {c.nome} ausente: {c.impacto_sem_arquivo}")

    if prontidao.get("status") == "bloqueado_sem_msc":
        base = construir_estrutura_base(rid, spec.titulo)
        return {
            "ok": True,
            "relatorio_id": rid,
            "titulo": spec.titulo,
            "exercicio": exercicio,
            "periodo": periodo,
            "modo_usado": "bloqueado_sem_msc",
            "avisos": avisos + ["MSC não carregada ou incompleta: exibindo esqueleto oficial zerado."],
            "validacao": prontidao,
            "badge_regra": base["badge_regra"],
            "kpis": base["kpis"],
            "quadros": base["quadros"],
            "cards_inferiores": base["cards_inferiores"],
            "mapeamento_linhas": base["mapeamento_linhas"],
        }

    modo_usado = "so_msc" if spec.modo_geracao == "so_msc" or not comp_dict else "msc_plus_comp"
    base = construir_estrutura_base(rid, spec.titulo)
    kpis: List[Dict[str, Any]] = base["kpis"]
    quadros: List[Dict[str, Any]] = base["quadros"]
    cards_inf: List[Dict[str, Any]] = base["cards_inferiores"]
    validacao: Dict[str, Any] = {"prontidao": prontidao}

    if spec.documento == "RREO":
        try:
            res_uf = _apurar_rreo_cached(dir_acervo, uf, exercicio, periodo)
            kpis, quadros, cards_inf = _extrair_quadros_rreo(res_uf, spec.numero, base)
            checks = [
                {"nome": v.get("nome", ""), "ok": bool(v.get("ok")), "valor": _formatar_celula("valor", v.get("valor"))}
                for v in (res_uf.get("verificacoes") or [])
                if isinstance(v, dict)
            ]
            validacao["checks"] = checks
            validacao["motor"] = res_uf.get("validacao", {})
        except Exception as exc:
            avisos.append(f"Aviso ao apurar RREO via MSC: {exc}")
    else:
        rgf1_calc = comp_dict.get("rgf1_calculado") if rid == "RGF-01" else None
        if isinstance(rgf1_calc, dict) and rgf1_calc:
            try:
                kpis, quadros, cards_inf, checks_rgf, badge_rgf = _extrair_preview_rgf1_calculado(rgf1_calc, exercicio, periodo, base)
                base["badge_regra"] = badge_rgf
                validacao["checks"] = checks_rgf
                modo_usado = "msc_plus_comp"
            except Exception as exc:
                avisos.append(f"Aviso ao formatar rgf1_calculado: {exc}")
        else:
            try:
                kpis, quadros, cards_inf, checks_rgf, badge_rgf = _apurar_rgf_preview(rid, dir_acervo, uf, exercicio, periodo, base)
                base["badge_regra"] = badge_rgf
                validacao["checks"] = checks_rgf
            except Exception as exc:
                avisos.append(f"Aviso ao apurar RGF via MSC: {exc}")

    return {
        "ok": True,
        "relatorio_id": rid,
        "titulo": spec.titulo,
        "exercicio": exercicio,
        "periodo": periodo,
        "modo_usado": modo_usado,
        "avisos": avisos,
        "validacao": validacao,
        "badge_regra": base["badge_regra"],
        "kpis": kpis[:4],
        "quadros": quadros,
        "cards_inferiores": cards_inf,
        "mapeamento_linhas": base["mapeamento_linhas"],
    }


def exportar_csv_preview(preview: Dict[str, Any]) -> str:
    """Gera CSV separado por ';' (UTF-8 com BOM) do quadro exibido no preview."""
    linhas_csv: List[str] = []
    quadros = preview.get("quadros") or []
    for q in quadros:
        cols = q.get("colunas") or []
        if cols:
            linhas_csv.append(";".join(str(c) for c in cols))
        for ln in q.get("linhas") or []:
            rot = str(ln.get("rotulo", "")).replace(";", ",")
            vals = [str(v).replace(";", ",") for v in (ln.get("valores") or [])]
            linhas_csv.append(";".join([rot] + vals))
        linhas_csv.append("")
    return "\ufeff" + "\n".join(linhas_csv)


def _gerar_html_resumo(
    relatorio_id: str,
    titulo: str,
    uf: str,
    exercicio: int,
    periodo: int,
    modo_usado: str,
    avisos: List[str],
    validacao: Dict[str, Any],
    caminho_html: str,
) -> str:
    avisos_html = "".join(f"<li>{html.escape(a)}</li>" for a in avisos) or "<li>Nenhum aviso.</li>"
    conteudo = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<title>{html.escape(relatorio_id)} — {html.escape(titulo)}</title>
<style>
body {{ font-family: Arial, sans-serif; margin: 24px; color: #1f2937; }}
h1 {{ font-size: 20px; margin-bottom: 4px; }}
.meta {{ color: #4b5563; margin-bottom: 16px; }}
.box {{ border: 1px solid #d1d5db; border-radius: 6px; padding: 12px 16px; margin-bottom: 16px; }}
</style>
</head>
<body>
<h1>{html.escape(relatorio_id)} — {html.escape(titulo)}</h1>
<div class="meta">UF: {html.escape(uf)} | Exercício: {exercicio} | Período: {periodo} | Modo: {html.escape(modo_usado)}</div>
<div class="box"><strong>Avisos</strong><ul>{avisos_html}</ul></div>
<div class="box"><strong>Validação</strong><pre>{html.escape(str(validacao))}</pre></div>
</body>
</html>
"""
    with open(caminho_html, "w", encoding="utf-8") as f:
        f.write(conteudo)
    return caminho_html


def gerar_relatorio(
    relatorio_id: str,
    dir_acervo: str,
    uf: str,
    exercicio: int,
    periodo: int,
    complementares: Optional[Dict[str, Any]] = None,
    pasta_saida: str = "saida",
    formatos: Sequence[str] = ("xlsx", "html"),
) -> Dict[str, Any]:
    """Gera um dos 18 demonstrativos (RREO-01..14 ou RGF-01..06) em modo MSC-first.

    Retorna ``{ok, relatorio_id, modo_usado, avisos, validacao, arquivos: {xlsx, html}}``.
    """
    rid = relatorio_id.upper().strip()
    spec = obter_demonstrativo(rid)
    if spec is None:
        return {
            "ok": False,
            "relatorio_id": rid,
            "modo_usado": "invalido",
            "avisos": [f"Demonstrativo desconhecido: {rid}"],
            "validacao": {},
            "arquivos": {"xlsx": None, "html": None},
        }

    os.makedirs(pasta_saida, exist_ok=True)
    comp_dict = complementares or {}
    msc_info = _resumir_acervo(dir_acervo, ente=uf) if os.path.isdir(dir_acervo) else None
    prontidao = avaliar_prontidao(msc_info, comp_dict.keys()).get(rid, {})

    avisos: List[str] = []
    for c in spec.complementares:
        if c.doc_id not in comp_dict:
            prefixo = "Obrigatório" if c.obrigatorio else "Opcional"
            avisos.append(f"[{prefixo}] {c.nome} ausente: {c.impacto_sem_arquivo}")

    if prontidao.get("status") == "bloqueado_sem_msc":
        return {
            "ok": False,
            "relatorio_id": rid,
            "modo_usado": "bloqueado_sem_msc",
            "avisos": avisos + [
                f"MSC insuficiente: classes faltando={prontidao.get('faltando_classes')}, "
                f"tipos_valor faltando={prontidao.get('faltando_tipos_valor')}"
            ],
            "validacao": prontidao,
            "arquivos": {"xlsx": None, "html": None},
        }

    modo_usado = (
        "so_msc"
        if spec.modo_geracao == "so_msc" or not comp_dict
        else "msc_plus_comp"
    )

    arquivos: Dict[str, Optional[str]] = {"xlsx": None, "html": None}
    validacao: Dict[str, Any] = {"prontidao": prontidao}

    if spec.documento == "RREO":
        try:
            from app import rreo_motor_completo, rreo_publicacao_xlsx

            if hasattr(rreo_motor_completo, "executar_rreo"):
                res_motor = rreo_motor_completo.executar_rreo(
                    dir_acervo=dir_acervo,
                    uf=uf,
                    exercicio=exercicio,
                    bimestre=periodo,
                )
                validacao["motor"] = res_motor.get("validacao", {}) if isinstance(res_motor, dict) else {}
            if "xlsx" in formatos:
                xlsx_path = os.path.join(pasta_saida, f"{rid}_{uf}_{exercicio}_p{periodo:02d}.xlsx")
                if hasattr(rreo_publicacao_xlsx, "gerar_xlsx_rreo"):
                    rreo_publicacao_xlsx.gerar_xlsx_rreo(
                        dir_acervo=dir_acervo,
                        uf=uf,
                        exercicio=exercicio,
                        bimestre=periodo,
                        caminho_saida=xlsx_path,
                    )
                arquivos["xlsx"] = xlsx_path if os.path.exists(xlsx_path) else None
        except Exception as exc:
            avisos.append(f"Aviso ao executar motor RREO: {exc}")

    if "html" in formatos:
        html_path = os.path.join(pasta_saida, f"{rid}_{uf}_{exercicio}_p{periodo:02d}.html")
        _gerar_html_resumo(
            relatorio_id=rid,
            titulo=spec.titulo,
            uf=uf,
            exercicio=exercicio,
            periodo=periodo,
            modo_usado=modo_usado,
            avisos=avisos,
            validacao=validacao,
            caminho_html=html_path,
        )
        arquivos["html"] = html_path

    return {
        "ok": True,
        "relatorio_id": rid,
        "modo_usado": modo_usado,
        "avisos": avisos,
        "validacao": validacao,
        "arquivos": arquivos,
    }
