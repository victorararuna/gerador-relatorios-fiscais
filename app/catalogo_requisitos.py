# -*- coding: utf-8 -*-
"""Catálogo de requisitos MSC-first dos 18 demonstrativos (12 RREO + 6 RGF)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterable, List, Optional

__all__ = [
    "RequisitoComplementar",
    "DemonstrativoSpec",
    "CATALOGO_REQUISITOS",
    "listar_catalogo",
    "obter_demonstrativo",
    "avaliar_prontidao",
]


@dataclass(frozen=True)
class RequisitoComplementar:
    doc_id: str
    nome: str
    formatos: List[str]
    obrigatorio: bool
    fornece: List[str]
    impacto_sem_arquivo: str


@dataclass(frozen=True)
class DemonstrativoSpec:
    id: str
    documento: str
    numero: int
    titulo: str
    periodicidade: str
    modo_geracao: str  # "so_msc" | "msc_plus_comp"
    requisitos_msc: Dict[str, Any] = field(default_factory=dict)
    complementares: List[RequisitoComplementar] = field(default_factory=list)


_SPECS: List[DemonstrativoSpec] = [
    # --- RREO (12 anexos: 01, 02, 03, 04, 06, 07, 08, 09, 11, 12, 13, 14) ---
    DemonstrativoSpec(
        id="RREO-01",
        documento="RREO",
        numero=1,
        titulo="Balanço Orçamentário",
        periodicidade="bimestral",
        modo_geracao="so_msc",
        requisitos_msc={"classes": [5, 6], "tipos_valor": ["ending_balance", "period_change"], "janela_meses": 1},
        complementares=[],
    ),
    DemonstrativoSpec(
        id="RREO-02",
        documento="RREO",
        numero=2,
        titulo="Demonstrativo da Execução das Despesas por Função/Subfunção",
        periodicidade="bimestral",
        modo_geracao="so_msc",
        requisitos_msc={"classes": [5, 6], "tipos_valor": ["ending_balance", "period_change"], "janela_meses": 1},
        complementares=[],
    ),
    DemonstrativoSpec(
        id="RREO-03",
        documento="RREO",
        numero=3,
        titulo="Demonstrativo da Receita Corrente Líquida",
        periodicidade="bimestral",
        modo_geracao="so_msc",
        requisitos_msc={"classes": [6], "tipos_valor": ["period_change"], "janela_meses": 12},
        complementares=[],
    ),
    DemonstrativoSpec(
        id="RREO-04",
        documento="RREO",
        numero=4,
        titulo="Demonstrativo das Receitas e Despesas Previdenciárias do RPPS",
        periodicidade="bimestral",
        modo_geracao="so_msc",
        requisitos_msc={"classes": [5, 6], "tipos_valor": ["ending_balance", "period_change"], "janela_meses": 1},
        complementares=[],
    ),
    DemonstrativoSpec(
        id="RREO-06",
        documento="RREO",
        numero=6,
        titulo="Demonstrativo dos Resultados Primário e Nominal",
        periodicidade="bimestral",
        modo_geracao="msc_plus_comp",
        requisitos_msc={"classes": [1, 2, 3, 4, 5, 6], "tipos_valor": ["ending_balance", "period_change"], "janela_meses": 1},
        complementares=[
            RequisitoComplementar(
                doc_id="ldo_metas_fiscais",
                nome="Anexo de Metas Fiscais da LDO",
                formatos=["xlsx", "csv", "pdf"],
                obrigatorio=False,
                fornece=["X: Metas de Resultado Primário e Nominal fixadas na LDO"],
                impacto_sem_arquivo="Coluna 'Meta Fixada no AMF/LDO' fica zerada/em branco.",
            ),
            RequisitoComplementar(
                doc_id="ajuste_metodologico_rreo06",
                nome="Ajuste Metodológico de Variação Cambial / Depósitos Restituíveis",
                formatos=["xlsx", "csv", "json"],
                obrigatorio=False,
                fornece=["Y: Ajuste metodológico da linha XLVI e depósitos/haveres"],
                impacto_sem_arquivo="Possível divergência pontual na linha XLVI e DCL/Resultado Nominal abaixo da linha.",
            ),
        ],
    ),
    DemonstrativoSpec(
        id="RREO-07",
        documento="RREO",
        numero=7,
        titulo="Demonstrativo dos Restos a Pagar por Poder e Órgão",
        periodicidade="bimestral",
        modo_geracao="so_msc",
        requisitos_msc={"classes": [5, 6], "tipos_valor": ["ending_balance"], "janela_meses": 1},
        complementares=[],
    ),
    DemonstrativoSpec(
        id="RREO-08",
        documento="RREO",
        numero=8,
        titulo="Demonstrativo das Receitas e Despesas com MDE",
        periodicidade="bimestral",
        modo_geracao="msc_plus_comp",
        requisitos_msc={"classes": [5, 6], "tipos_valor": ["ending_balance", "period_change"], "janela_meses": 1},
        complementares=[
            RequisitoComplementar(
                doc_id="siope_mde",
                nome="Base/Extrato SIOPE (MDE e FUNDEB 70%)",
                formatos=["csv", "xlsx", "pdf"],
                obrigatorio=False,
                fornece=["X: Validação oficial de MDE e FUNDEB 70% no Siconfi"],
                impacto_sem_arquivo="Apuração 100% via MSC (CO 1001/1070/1071/1072), mas pode divergir do percentual homologado no SIOPE.",
            ),
            RequisitoComplementar(
                doc_id="rpnp_cancelados_mde",
                nome="RPNP Cancelados de Exercícios Anteriores / Superávit FUNDEB",
                formatos=["csv", "xlsx", "pdf"],
                obrigatorio=False,
                fornece=["Y: RPNP cancelados vinculados a MDE/FUNDEB e superávit financeiro"],
                impacto_sem_arquivo="Diferença na recomposição de restos a pagar cancelados quando não segregados por CO/FR.",
            ),
        ],
    ),
    DemonstrativoSpec(
        id="RREO-09",
        documento="RREO",
        numero=9,
        titulo="Demonstrativo das Receitas de Operações de Crédito e Despesas de Capital",
        periodicidade="bimestral",
        modo_geracao="so_msc",
        requisitos_msc={"classes": [5, 6], "tipos_valor": ["ending_balance", "period_change"], "janela_meses": 1},
        complementares=[],
    ),
    DemonstrativoSpec(
        id="RREO-11",
        documento="RREO",
        numero=11,
        titulo="Demonstrativo da Receita de Alienação de Ativos e Aplicação dos Recursos",
        periodicidade="bimestral",
        modo_geracao="so_msc",
        requisitos_msc={"classes": [5, 6], "tipos_valor": ["ending_balance", "period_change"], "janela_meses": 1},
        complementares=[],
    ),
    DemonstrativoSpec(
        id="RREO-12",
        documento="RREO",
        numero=12,
        titulo="Demonstrativo das Receitas e Despesas com ASPS",
        periodicidade="bimestral",
        modo_geracao="msc_plus_comp",
        requisitos_msc={"classes": [5, 6], "tipos_valor": ["ending_balance", "period_change"], "janela_meses": 1},
        complementares=[
            RequisitoComplementar(
                doc_id="siops_asps",
                nome="Base/Extrato SIOPS (ASPS)",
                formatos=["csv", "xlsx", "pdf"],
                obrigatorio=False,
                fornece=["X: Base oficial de ASPS no Siconfi"],
                impacto_sem_arquivo="Pequena diferença percentual em relação ao SIOPS; sem CO=1002 na MSC, ASPS cai para 0,00%.",
            ),
            RequisitoComplementar(
                doc_id="rpnp_cancelados_asps",
                nome="RPNP Cancelados de ASPS de Exercícios Anteriores",
                formatos=["csv", "xlsx", "pdf"],
                obrigatorio=False,
                fornece=["Z: RPNP cancelados de ASPS de exercícios anteriores"],
                impacto_sem_arquivo="Não recomposição de RPNP cancelados de ASPS.",
            ),
        ],
    ),
    DemonstrativoSpec(
        id="RREO-13",
        documento="RREO",
        numero=13,
        titulo="Demonstrativo das Parcerias Público-Privadas (PPP)",
        periodicidade="bimestral",
        modo_geracao="msc_plus_comp",
        requisitos_msc={"classes": [2, 8], "tipos_valor": ["ending_balance"], "janela_meses": 1},
        complementares=[
            RequisitoComplementar(
                doc_id="ppp_fluxo_futuro",
                nome="Cronograma de Despesas Futuras Contratadas de PPP (+1 a +10 anos)",
                formatos=["xlsx", "csv"],
                obrigatorio=False,
                fornece=["X: Fluxo de despesas futuras de PPP", "Y: RCL projetada"],
                impacto_sem_arquivo="Quadro I fecha 100% pela MSC, mas Quadro II (projeções plurianuais da RCL) fica incompleto.",
            ),
        ],
    ),
    DemonstrativoSpec(
        id="RREO-14",
        documento="RREO",
        numero=14,
        titulo="Demonstrativo Simplificado do RREO",
        periodicidade="bimestral",
        modo_geracao="msc_plus_comp",
        requisitos_msc={"classes": [1, 2, 3, 4, 5, 6, 8], "tipos_valor": ["ending_balance", "period_change"], "janela_meses": 12},
        complementares=[
            RequisitoComplementar(
                doc_id="consolidacao_rreo",
                nome="Complementares dos Anexos 06, 08 e 12 (quando aplicável)",
                formatos=["xlsx", "csv", "pdf"],
                obrigatorio=False,
                fornece=["Consolidação das linhas de DCL/Nominal, MDE e ASPS"],
                impacto_sem_arquivo="Herda eventuais divergências externas dos Anexos 06, 08 e 12.",
            ),
        ],
    ),
    # --- RGF (6 anexos: 01..06) ---
    DemonstrativoSpec(
        id="RGF-01",
        documento="RGF",
        numero=1,
        titulo="Demonstrativo da Despesa com Pessoal",
        periodicidade="quadrimestral",
        modo_geracao="msc_plus_comp",
        requisitos_msc={"classes": [3, 4, 6, 8], "tipos_valor": ["ending_balance", "period_change"], "janela_meses": 12},
        complementares=[
            RequisitoComplementar(
                doc_id="comparativo_despesa_sigef",
                nome="Comparativo da Despesa Autorizada/Empenhada/Liquidada/Paga (SIGEF)",
                formatos=["pdf"],
                obrigatorio=True,
                fornece=["X: Liquidado no mês por subelemento (8 dígitos) e Fonte"],
                impacto_sem_arquivo="Erro na separação vencimentos/patronal (.71-.75/.22-.53) e nas deduções por fonte vinculada.",
            ),
            RequisitoComplementar(
                doc_id="ieo_funfirn_ipern",
                nome="IEO UG 162233 (FUNFIRN) e IEO UG 162011 (IPERN) (SIGEF)",
                formatos=["pdf"],
                obrigatorio=True,
                fornece=["Y: Liquidado por Subação × Fonte × Elemento (expurgo inativos outros Poderes)"],
                impacto_sem_arquivo="Inativos de outros Poderes inflam Despesa Bruta e deduções do Executivo.",
            ),
            RequisitoComplementar(
                doc_id="razao_86331",
                nome="Balancetes/Razão 8.6.3.3.1.01 e 8.6.3.3.1.02 (SIGEF Contabilidade)",
                formatos=["pdf"],
                obrigatorio=True,
                fornece=["Z: Mov. Credor - Mov. Devedor (folha não executada orçamentariamente)"],
                impacto_sem_arquivo="Dupla contagem da folha de dezembro na janela móvel de 12 meses.",
            ),
            RequisitoComplementar(
                doc_id="rreo_anexo3_rcl",
                nome="RREO Anexo 3 (RCL Ajustada para Pessoal)",
                formatos=["csv", "xlsx"],
                obrigatorio=False,
                fornece=["W: RCL Ajustada para Pessoal (% DTP e limites)"],
                impacto_sem_arquivo="Calculado automaticamente via MSC quando ausente.",
            ),
        ],
    ),
    DemonstrativoSpec(
        id="RGF-02",
        documento="RGF",
        numero=2,
        titulo="Demonstrativo da Dívida Consolidada Líquida",
        periodicidade="quadrimestral",
        modo_geracao="msc_plus_comp",
        requisitos_msc={"classes": [1, 2], "tipos_valor": ["ending_balance"], "janela_meses": 1},
        complementares=[
            RequisitoComplementar(
                doc_id="balancete_sigef_xls",
                nome="Balancete de Encerramento SIGEF (.xls, conta 8 segmentos)",
                formatos=["xls", "xlsx"],
                obrigatorio=True,
                fornece=["X: Saldo analítico por conta de 8 segmentos (15 de 16 linhas da DCL)"],
                impacto_sem_arquivo="DCL subavaliada (~-11,4%) por falta de abertura da classe 2 na MSC.",
            ),
            RequisitoComplementar(
                doc_id="exec_orc_rp_poder",
                nome="Execução Orçamentária por Fonte com Bloco de RP por Poder (SIGEF)",
                formatos=["pdf", "xlsx", "xls"],
                obrigatorio=True,
                fornece=["Y: RP Processados (6.3.2.1.1 + 6.3.1.3.1) por Poder e Fonte"],
                impacto_sem_arquivo="Linha '(-) Restos a Pagar Processados' não fecha (desvio ~37% em dezembro).",
            ),
        ],
    ),
    DemonstrativoSpec(
        id="RGF-03",
        documento="RGF",
        numero=3,
        titulo="Demonstrativo das Garantias e Contragarantias de Valores",
        periodicidade="quadrimestral",
        modo_geracao="so_msc",
        requisitos_msc={"classes": [6, 8], "tipos_valor": ["ending_balance", "period_change"], "janela_meses": 12},
        complementares=[],
    ),
    DemonstrativoSpec(
        id="RGF-04",
        documento="RGF",
        numero=4,
        titulo="Demonstrativo das Operações de Crédito",
        periodicidade="quadrimestral",
        modo_geracao="so_msc",
        requisitos_msc={"classes": [6], "tipos_valor": ["ending_balance", "period_change"], "janela_meses": 12},
        complementares=[],
    ),
    DemonstrativoSpec(
        id="RGF-05",
        documento="RGF",
        numero=5,
        titulo="Demonstrativo da Disponibilidade de Caixa e dos Restos a Pagar",
        periodicidade="quadrimestral",
        modo_geracao="so_msc",
        requisitos_msc={"classes": [1, 6, 8], "tipos_valor": ["ending_balance"], "janela_meses": 1},
        complementares=[],
    ),
    DemonstrativoSpec(
        id="RGF-06",
        documento="RGF",
        numero=6,
        titulo="Demonstrativo Simplificado do RGF",
        periodicidade="quadrimestral",
        modo_geracao="msc_plus_comp",
        requisitos_msc={"classes": [1, 2, 3, 4, 6, 8], "tipos_valor": ["ending_balance", "period_change"], "janela_meses": 12},
        complementares=[
            RequisitoComplementar(
                doc_id="rgf_01_02",
                nome="Resultados de DTP (RGF-01) e DCL (RGF-02)",
                formatos=["json", "xlsx"],
                obrigatorio=False,
                fornece=["Valores consolidados de DTP e DCL para o quadro simplificado"],
                impacto_sem_arquivo="Limites de pessoal e endividamento saem 100% da MSC/RREO-03; DTP/DCL dependem dos Anexos 01 e 02.",
            ),
        ],
    ),
]

CATALOGO_REQUISITOS: Dict[str, DemonstrativoSpec] = {s.id: s for s in _SPECS}


def listar_catalogo() -> List[Dict[str, Any]]:
    return [asdict(s) for s in _SPECS]


def obter_demonstrativo(relatorio_id: str) -> Optional[DemonstrativoSpec]:
    return CATALOGO_REQUISITOS.get(relatorio_id.upper())


def avaliar_prontidao(
    msc_info: Optional[Dict[str, Any]],
    complementares_carregados: Optional[Iterable[str]] = None,
) -> Dict[str, Dict[str, Any]]:
    """Avalia a prontidão dos 18 demonstrativos dado ``msc_info`` e ``complementares_carregados``."""
    carregados = set(complementares_carregados or [])
    classes_disp = set(msc_info.get("classes", [])) if msc_info else set()
    tv_disp = set(msc_info.get("tipos_valor", [])) if msc_info else set()
    tem_msc = bool(msc_info and msc_info.get("total_arquivos", 0) > 0)

    resultado: Dict[str, Dict[str, Any]] = {}
    for spec in _SPECS:
        req_classes = set(spec.requisitos_msc.get("classes", []))
        req_tv = set(spec.requisitos_msc.get("tipos_valor", []))
        faltando_classes = sorted(req_classes - classes_disp) if tem_msc else sorted(req_classes)
        faltando_tv = sorted(req_tv - tv_disp) if tem_msc else sorted(req_tv)

        comp_obrig_faltando = [
            c.doc_id for c in spec.complementares if c.obrigatorio and c.doc_id not in carregados
        ]
        comp_opc_faltando = [
            c.doc_id for c in spec.complementares if not c.obrigatorio and c.doc_id not in carregados
        ]

        if not tem_msc or faltando_classes or faltando_tv:
            status = "bloqueado_sem_msc"
        elif comp_obrig_faltando:
            status = "parcial_sem_complementar"
        elif spec.modo_geracao == "so_msc":
            status = "pronto_msc"
        else:
            status = "pronto_completo" if not comp_opc_faltando else "pronto_msc_com_avisos"

        resultado[spec.id] = {
            "id": spec.id,
            "documento": spec.documento,
            "numero": spec.numero,
            "titulo": spec.titulo,
            "modo_geracao": spec.modo_geracao,
            "status": status,
            "faltando_classes": faltando_classes,
            "faltando_tipos_valor": faltando_tv,
            "complementares_obrigatorios_faltando": comp_obrig_faltando,
            "complementares_opcionais_faltando": comp_opc_faltando,
        }
    return resultado
