# -*- coding: utf-8 -*-
"""Esqueletos oficiais (MDF 15ª Ed.) para os 18 demonstrativos (12 RREO + 6 RGF).

Garante que ``obter_preview_relatorio`` retorne sempre a estrutura completa
(4 KPIs, badge_regra, quadros oficiais, 2 cards inferiores e mapeamento_linhas),
mesmo quando a MSC ainda não foi carregada (valores zerados em ``0,00``).
"""
from __future__ import annotations

from typing import Any, Dict, List

__all__ = ["construir_estrutura_base"]


def _linha(rotulo: str, ncols: int, nivel: int = 0, destaque: str = "", origem: str = "msc") -> Dict[str, Any]:
    return {
        "nivel": nivel,
        "rotulo": rotulo,
        "valores": ["R$ 0,00" for _ in range(ncols)],
        "destaque": destaque,
        "origem": origem,
    }


def _estrutura_padrao(rid: str, titulo: str) -> Dict[str, Any]:
    if rid.startswith("RREO-"):
        badge = "MDF 15ª Ed. — MSC 2026"
        if rid == "RREO-01":
            colunas = ["Receitas / Despesas", "Previsão / Dotação Inicial", "Previsão / Dotação Atualizada", "Realizada / Liquidada", "Saldo"]
            linhas = [
                _linha("RECEITAS CORRENTES", 4, 0, "grupo"),
                _linha("Receita Tributária", 4, 1),
                _linha("Transferências Correntes", 4, 1),
                _linha("RECEITAS DE CAPITAL", 4, 0, "grupo"),
                _linha("TOTAL DAS RECEITAS (I)", 4, 0, "total", "formula"),
                _linha("DESPESAS CORRENTES", 4, 0, "grupo"),
                _linha("Pessoal e Encargos Sociais", 4, 1),
                _linha("Outras Despesas Correntes", 4, 1),
                _linha("DESPESAS DE CAPITAL", 4, 0, "grupo"),
                _linha("TOTAL DAS DESPESAS (II)", 4, 0, "total", "formula"),
            ]
        elif rid == "RREO-02":
            colunas = ["Função / Subfunção", "Dotação Inicial", "Dotação Atualizada", "Despesa Liquidada", "Inscrita em RPNP"]
            linhas = [
                _linha("DESPESAS (EXCETO INTRA-ORÇAMENTÁRIAS)", 4, 0, "grupo"),
                _linha("01 - Legislativa", 4, 1),
                _linha("02 - Judiciária", 4, 1),
                _linha("04 - Administração", 4, 1),
                _linha("10 - Saúde", 4, 1),
                _linha("12 - Educação", 4, 1),
                _linha("TOTAL GERAL", 4, 0, "total", "formula"),
            ]
        elif rid == "RREO-03":
            colunas = ["Especificação", "Total (Últimos 12 Meses)"]
            linhas = [
                _linha("RECEITA CORRENTE LÍQUIDA", 1, 0, "grupo"),
                _linha("Receitas Correntes", 1, 1),
                _linha("(-) Deduções da Receita Corrente", 1, 1, "deducao"),
                _linha("RECEITA CORRENTE LÍQUIDA (RCL)", 1, 0, "total", "formula"),
                _linha("RCL Ajustada para Cálculo de Endividamento", 1, 0, "total", "formula"),
                _linha("RCL Ajustada para Cálculo de Despesa com Pessoal", 1, 0, "total", "formula"),
            ]
        else:
            colunas = ["Especificação", "Previsão / Dotação", "Realizado / Liquidado", "Saldo"]
            linhas = [
                _linha(f"{titulo} — Grupo Principal", 3, 0, "grupo"),
                _linha("Parcela Apurada na MSC", 3, 1, "", "msc"),
                _linha("(-) Deduções / Ajustes", 3, 1, "deducao", "complementar"),
                _linha("TOTAL LÍQUIDO", 3, 0, "total", "formula"),
            ]
        kpis = [
            {"label": "Receita / Base", "valor": "R$ 0,00", "subtitulo": "Apuração MSC (Classe 5/6)", "tom": "neutro"},
            {"label": "Execução / Liquidado", "valor": "R$ 0,00", "subtitulo": "period_change acumulado", "tom": "emerald"},
            {"label": "Resultado / Saldo", "valor": "R$ 0,00", "subtitulo": "LRF art. 52/53", "tom": "sky"},
            {"label": "Conformidade", "valor": "0,00%", "subtitulo": "MDF 15ª Ed.", "tom": "amber"},
        ]
        cards_inf = [
            {
                "titulo": "Apuração Legal (LRF)",
                "subtitulo": "Art. 52 e 53 da LRF — MDF 15ª Ed.",
                "linhas": [
                    {"rotulo": "Base de Cálculo", "valor": "R$ 0,00", "destaque": ""},
                    {"rotulo": "Total Apurado", "valor": "R$ 0,00", "destaque": "total"},
                ],
            },
            {
                "titulo": "Resumo de Validação",
                "subtitulo": "Checagens contábeis MSC",
                "linhas": [
                    {"rotulo": "Fonte Principal", "valor": "MSC Siconfi", "destaque": ""},
                    {"rotulo": "Status", "valor": "Aguardando dados", "destaque": ""},
                ],
            },
        ]
    else:
        badge = "LRF art. 19/20 — MDF 15ª Ed." if rid == "RGF-01" else "LRF art. 55 — MDF 15ª Ed."
        if rid == "RGF-01":
            colunas = ["Despesa com Pessoal", "Total (Últimos 12 Meses)", "% sobre RCL Ajustada"]
            linhas = [
                _linha("DESPESA BRUTA COM PESSOAL (I)", 2, 0, "grupo"),
                _linha("Pessoal Ativo", 2, 1, "", "msc"),
                _linha("Pessoal Inativo e Pensionistas", 2, 1, "", "complementar"),
                _linha("(-) DESPESAS NÃO COMPUTADAS (II)", 2, 0, "deducao", "complementar"),
                _linha("DESPESA LÍQUIDA COM PESSOAL (III = I - II)", 2, 0, "total", "formula"),
                _linha("RECEITA CORRENTE LÍQUIDA AJUSTADA (RCL)", 2, 0, "grupo", "msc"),
                _linha("% DA DESPESA TOTAL COM PESSOAL SOBRE A RCL", 2, 0, "total", "formula"),
            ]
        elif rid == "RGF-02":
            colunas = ["Dívida Consolidada", "Saldo Anterior", "Saldo do Quadrimestre"]
            linhas = [
                _linha("DÍVIDA CONSOLIDADA - DC (I)", 2, 0, "grupo", "complementar"),
                _linha("DEDUÇÕES (II)", 2, 0, "deducao", "complementar"),
                _linha("Disponibilidade de Caixa Bruta", 2, 1, "", "msc"),
                _linha("(-) Restos a Pagar Processados", 2, 1, "deducao", "complementar"),
                _linha("DÍVIDA CONSOLIDADA LÍQUIDA - DCL (III = I - II)", 2, 0, "total", "formula"),
            ]
        else:
            colunas = ["Especificação", "Valor Apurado", "% sobre RCL"]
            linhas = [
                _linha(f"{titulo} — Grupo Principal", 2, 0, "grupo"),
                _linha("Parcela MSC", 2, 1, "", "msc"),
                _linha("TOTAL APURADO", 2, 0, "total", "formula"),
            ]
        kpis = [
            {"label": "Valor Apurado", "valor": "R$ 0,00", "subtitulo": "Janela móvel / Encerramento", "tom": "neutro"},
            {"label": "RCL Ajustada", "valor": "R$ 0,00", "subtitulo": "RREO Anexo 03", "tom": "sky"},
            {"label": "% sobre RCL", "valor": "0,00%", "subtitulo": "Limite LRF", "tom": "emerald"},
            {"label": "Margem / Alerta", "valor": "0,00%", "subtitulo": "90% do Limite Máximo", "tom": "amber"},
        ]
        cards_inf = [
            {
                "titulo": "Limites Legais (LRF)",
                "subtitulo": "Art. 19, 20 e 55 da LRF",
                "linhas": [
                    {"rotulo": "Limite Máximo", "valor": "49,00%" if rid == "RGF-01" else "200,00%", "destaque": ""},
                    {"rotulo": "Limite Prudencial (95%)", "valor": "46,55%" if rid == "RGF-01" else "190,00%", "destaque": ""},
                    {"rotulo": "Limite de Alerta (90%)", "valor": "44,10%" if rid == "RGF-01" else "180,00%", "destaque": "total"},
                ],
            },
            {
                "titulo": "Composição da Base",
                "subtitulo": "MSC + Documentos Complementares",
                "linhas": [
                    {"rotulo": "Fonte Contábil", "valor": "MSC Siconfi", "destaque": ""},
                    {"rotulo": "Status", "valor": "Aguardando dados", "destaque": ""},
                ],
            },
        ]

    mapeamento = [
        {
            "linha": ln["rotulo"],
            "contas_msc": "Classes 5/6 (RREO)" if rid.startswith("RREO-") else "Classes 1/2/3/4/6/8 (RGF)",
            "filtros": "PO, FR, ND, NR, FS",
            "complementar": "Nenhum" if ln["origem"] != "complementar" else "Requer complementar",
            "status": "Pronto" if ln["origem"] != "complementar" else "Pendente",
        }
        for ln in linhas
    ]

    return {
        "badge_regra": badge,
        "kpis": kpis,
        "quadros": [
            {
                "id": f"q_oficial_{rid.lower().replace('-', '_')}",
                "titulo": titulo,
                "colunas": colunas,
                "linhas": linhas,
            }
        ],
        "cards_inferiores": cards_inf,
        "mapeamento_linhas": mapeamento,
    }


def construir_estrutura_base(relatorio_id: str, titulo: str) -> Dict[str, Any]:
    """Retorna o esqueleto oficial completo para qualquer um dos 18 demonstrativos."""
    return _estrutura_padrao(relatorio_id.upper().strip(), titulo)
