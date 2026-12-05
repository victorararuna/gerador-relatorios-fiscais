# -*- coding: utf-8 -*-
"""Motor Nacional Completo do RREO (MDF 15ª Edição — MSC 2026) — Sem Gabarito.

Apura todos os anexos do Relatório Resumido da Execução Orçamentária (5º bimestre
de 2026, Jan–Out/2026, com janela de 12 meses Nov/2025–Out/2026 para RCL)
exclusivamente a partir das Matrizes de Saldos Contábeis (MSC) baixadas da API
aberta do Siconfi, seguindo rigorosamente os filtros e fórmulas das planilhas
oficiais de mapeamento da STN (`Mapeamentos Parte III (RREO)`).

Anexos apurados:
  01  Balanço Orçamentário (Receitas I..VII + Saldos; Despesas VIII..XIV + Reserva RPPS)
  02  Demonstrativo da Execução das Despesas por Função/Subfunção (Blocos I, II e III)
  03  Demonstrativo da Receita Corrente Líquida (12 meses + Total + Previsão Atualizada + Ajustes)
  04  Receitas e Despesas Previdenciárias (5 blocos completos + Aportes + Bens e Direitos)
  06  Demonstrativo dos Resultados Primário e Nominal (Acima da Linha + Abaixo da Linha + Info Adicionais)
  07  Demonstrativo dos Restos a Pagar por Poder e Órgão (Blocos I, II e III, colunas a..L)
  08  Manutenção e Desenvolvimento do Ensino — MDE (Impostos, FUNDEB, Limite 25%, RP, Receitas Adicionais)
  09  Operações de Crédito e Despesas de Capital (Regra de Ouro)
  11  Receita de Alienação de Ativos e Aplicação dos Recursos
  12  Ações e Serviços Públicos de Saúde — ASPS (Receitas, Despesas por Subfunção, Limite 12%, Adicionais)
  13  Parcerias Público-Privadas — PPP (Quadro I saldos + Quadro II despesas contratadas e RCL)
  14  Demonstrativo Simplificado do RREO (consolidado dos anexos anteriores)
"""
from __future__ import annotations

import os
import re
import sys
from collections import OrderedDict, defaultdict
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from coleta_msc_estados import NOMES_ESTADOS, UF2ENTE  # noqa: E402
from leitor_msc import Acervo, ErroMSC, Registro  # noqa: E402

LIQ_CONTAS = ("622130300", "622130400", "622130700")
CONTA_PAGA = "622130400"
RPNP_INSC_CONTAS = ("622130500", "622130600")
REFIN_ELEMENTS = ("76", "77")
REFIN_NRS = ("211102", "211255", "212102", "212255")
REFIN_INTRA_NRS = ("811102", "811255", "812102", "812255")
FR_RPPS_4 = ("800", "801", "802", "803", "804")
FR_RPPS_3 = ("800", "801", "802")

NOMES_FUNCOES: Dict[str, str] = {
    "01": "LEGISLATIVA",
    "02": "JUDICIÁRIA",
    "03": "ESSENCIAL À JUSTIÇA",
    "04": "ADMINISTRAÇÃO",
    "05": "DEFESA NACIONAL",
    "06": "SEGURANÇA PÚBLICA",
    "07": "RELAÇÕES EXTERIORES",
    "08": "ASSISTÊNCIA SOCIAL",
    "09": "PREVIDÊNCIA SOCIAL",
    "10": "SAÚDE",
    "11": "TRABALHO",
    "12": "EDUCAÇÃO",
    "13": "CULTURA",
    "14": "DIREITOS DA CIDADANIA",
    "15": "URBANISMO",
    "16": "HABITAÇÃO",
    "17": "SANEAMENTO",
    "18": "GESTÃO AMBIENTAL",
    "19": "CIÊNCIA E TECNOLOGIA",
    "20": "AGRICULTURA",
    "21": "ORGANIZAÇÃO AGRÁRIA",
    "22": "INDÚSTRIA",
    "23": "COMÉRCIO E SERVIÇOS",
    "24": "COMUNICAÇÕES",
    "25": "ENERGIA",
    "26": "TRANSPORTE",
    "27": "DESPORTO E LAZER",
    "28": "ENCARGOS ESPECIAIS",
}

NOMES_SUBFUNCOES: Dict[str, str] = {
    "031": "Ação Legislativa",
    "032": "Controle Externo",
    "061": "Ação Judiciária",
    "062": "Defesa do Interesse Público no Processo Judiciário",
    "091": "Defesa da Ordem Jurídica",
    "092": "Representação Judicial e Extrajudicial",
    "121": "Planejamento e Orçamento",
    "122": "Administração Geral",
    "123": "Administração Financeira",
    "124": "Controle Interno",
    "125": "Normatização e Fiscalização",
    "126": "Tecnologia da Informação",
    "127": "Ordenamento Territorial",
    "128": "Formação de Recursos Humanos",
    "129": "Administração de Receitas",
    "130": "Administração de Concessões",
    "131": "Comunicação Social",
    "151": "Defesa Aérea",
    "152": "Defesa Naval",
    "153": "Defesa Terrestre",
    "181": "Policiamento",
    "182": "Defesa Civil",
    "183": "Informação e Inteligência",
    "211": "Relações Diplomáticas",
    "212": "Cooperação Internacional",
    "241": "Assistência à Pessoa Idosa",
    "242": "Assistência à Pessoa com Deficiência",
    "243": "Assistência à Criança e ao Adolescente",
    "244": "Assistência Comunitária",
    "245": "Serviços Socioassistenciais",
    "246": "Segurança de Renda",
    "271": "Previdência Básica",
    "272": "Previdência do Regime Estatutário",
    "273": "Previdência Complementar",
    "274": "Previdência Especial",
    "301": "Atenção Básica",
    "302": "Assistência Hospitalar e Ambulatorial",
    "303": "Suporte Profilático e Terapêutico",
    "304": "Vigilância Sanitária",
    "305": "Vigilância Epidemiológica",
    "306": "Alimentação e Nutrição",
    "331": "Proteção e Benefícios ao Trabalhador",
    "332": "Relações de Trabalho",
    "333": "Empregabilidade",
    "334": "Fomento ao Trabalho",
    "361": "Ensino Fundamental",
    "362": "Ensino Médio",
    "363": "Ensino Profissional",
    "364": "Ensino Superior",
    "365": "Educação Infantil",
    "366": "Educação de Jovens e Adultos",
    "367": "Educação Especial",
    "368": "Educação Básica",
    "391": "Patrimônio Histórico, Artístico e Arqueológico",
    "392": "Difusão Cultural",
    "421": "Custódia e Reintegração Social",
    "422": "Direitos Individuais, Coletivos e Difusos",
    "423": "Assistência aos Povos Indígenas",
    "451": "Infraestrutura Urbana",
    "452": "Serviços Urbanos",
    "453": "Transportes Coletivos Urbanos",
    "481": "Habitação Rural",
    "482": "Habitação Urbana",
    "511": "Saneamento Básico Rural",
    "512": "Saneamento Básico Urbano",
    "541": "Preservação e Conservação Ambiental",
    "542": "Controle Ambiental",
    "543": "Recuperação de Áreas Degradadas",
    "544": "Recursos Hídricos",
    "545": "Meteorologia",
    "571": "Desenvolvimento Científico",
    "572": "Desenvolvimento Tecnológico e Engenharia",
    "573": "Difusão do Conhecimento Científico e Tecnológico",
    "605": "Abastecimento",
    "606": "Extensão Rural",
    "607": "Irrigação",
    "608": "Promoção da Produção Agropecuária",
    "609": "Defesa Agropecuária",
    "631": "Reforma Agrária",
    "632": "Colonização",
    "661": "Promoção Industrial",
    "662": "Produção Industrial",
    "663": "Mineração",
    "664": "Propriedade Industrial",
    "665": "Normalização e Qualidade",
    "691": "Promoção Comercial",
    "692": "Comercialização",
    "693": "Comércio Exterior",
    "694": "Serviços Financeiros",
    "695": "Turismo",
    "721": "Comunicações Postais",
    "722": "Telecomunicações",
    "751": "Conservação de Energia",
    "752": "Energia Elétrica",
    "753": "Combustíveis Minerais",
    "754": "Biocombustíveis",
    "781": "Transporte Aéreo",
    "782": "Transporte Rodoviário",
    "783": "Transporte Ferroviário",
    "784": "Transporte Hidroviário",
    "785": "Transportes Especiais",
    "811": "Desporto de Rendimento",
    "812": "Desporto Comunitário",
    "813": "Lazer",
    "841": "Refinanciamento da Dívida Interna",
    "842": "Refinanciamento da Dívida Externa",
    "843": "Serviço da Dívida Interna",
    "844": "Serviço da Dívida Externa",
    "845": "Outras Transferências",
    "846": "Outros Encargos Especiais",
    "847": "Transferências para a Educação Básica",
}

SUBFUNCOES_TIPICAS: Dict[str, Tuple[str, ...]] = {
    "01": ("031", "032", "122"),
    "02": ("061", "062", "122"),
    "03": ("091", "092", "122"),
    "04": ("121", "122", "123", "124", "125", "126", "127", "128", "129", "130", "131"),
    "05": ("151", "152", "153", "122"),
    "06": ("181", "182", "183", "122"),
    "07": ("211", "212", "122"),
    "08": ("241", "242", "243", "244", "245", "246", "122"),
    "09": ("271", "272", "273", "274", "122"),
    "10": ("301", "302", "303", "304", "305", "306", "122"),
    "11": ("331", "332", "333", "334", "122"),
    "12": ("361", "362", "363", "364", "365", "366", "367", "368", "122"),
    "13": ("391", "392", "122"),
    "14": ("421", "422", "423", "122"),
    "15": ("451", "452", "453", "122"),
    "16": ("481", "482", "122"),
    "17": ("511", "512", "122"),
    "18": ("541", "542", "543", "544", "545", "122"),
    "19": ("571", "572", "573", "122"),
    "20": ("605", "606", "607", "608", "609", "122"),
    "21": ("631", "632", "122"),
    "22": ("661", "662", "663", "664", "665", "122"),
    "23": ("691", "692", "693", "694", "695", "122"),
    "24": ("721", "722", "122"),
    "25": ("751", "752", "753", "754", "122"),
    "26": ("781", "782", "783", "784", "785", "122"),
    "27": ("811", "812", "813", "122"),
    "28": ("841", "842", "843", "844", "845", "846", "847"),
}

PODERES_A7: List[Tuple[str, int, Tuple[str, ...]]] = [
    ("PODER EXECUTIVO", 0, ("10111", "10112")),
    ("PODER LEGISLATIVO", 0, ("20211", "20212", "20213", "20214", "20215")),
    ("    Assembleia Legislativa", 1, ("20211",)),
    ("    Tribunal de Contas do Estado", 1, ("20212", "20214")),
    ("    Tribunal de Contas dos Municípios", 1, ("20213", "20215")),
    ("PODER JUDICIÁRIO", 0, ("30390", "30391")),
    ("    Tribunal de Justiça", 1, ("30390",)),
    ("    Tribunal de Justiça Militar", 1, ("30391",)),
    ("MINISTÉRIO PÚBLICO", 0, ("50511",)),
    ("DEFENSORIA PÚBLICA", 0, ("60611",)),
]

# Subelementos de inativos e pensionistas excluídos de MDE/ASPS conforme MDF 15ª ed.
INATIVOS_EXCETO_SUB = (
    "319001", "319003",
    "31909109", "31909110", "31909112", "31909113", "31909115", "31909116",
    "31909118", "31909119", "31909123", "31909124", "31909128", "31909129",
    "31909130", "31909131", "31909136", "31909137",
    "31909201", "31909203", "31909286",
    "31909403", "31909404", "31909406", "31909413",
    "31911310", "31911312", "31911321", "31911323",
)


def _fr3(r: Registro) -> str:
    fr = r.fr or ""
    if len(fr) >= 4:
        return fr[1:4]
    return fr[-3:] if len(fr) >= 3 else fr


def _fs(r: Registro) -> str:
    return f"{(r.funcao or '').zfill(2)}{(r.subfuncao or '').zfill(3)}"


def _eh_intra_desp(nd: str) -> bool:
    return len(nd) >= 4 and nd[2:4] == "91"


def _eh_intra_rec(nr: str) -> bool:
    return len(nr) >= 1 and nr[0] in ("7", "8")


def _eh_refin_desp(r: Registro) -> bool:
    nd = r.nd or ""
    if not nd.startswith("46") or _eh_intra_desp(nd):
        return False
    if nd[4:6] not in REFIN_ELEMENTS:
        return False
    sf = (r.subfuncao or "").zfill(3)
    return sf in ("841", "842", "843", "844", "846")


def _eh_inativo_mde_asps(nd: str) -> bool:
    if not nd:
        return False
    if nd.startswith(INATIVOS_EXCETO_SUB):
        return True
    if nd.startswith("31") and len(nd) >= 6 and nd[4:6] == "86":
        return True
    return False


def _janela_12m(ano: int, mes_ref: int) -> List[Tuple[int, int]]:
    meses = []
    a, m = ano, mes_ref
    for _ in range(12):
        meses.append((a, m))
        m -= 1
        if m == 0:
            a, m = a - 1, 12
    return list(reversed(meses))


def _tem(ac: Acervo, ano: int, mes: int, classe: int, tv: str, tipo: str = "MSCC") -> bool:
    return (ano, mes, tipo.upper(), classe, tv) in ac._mapa


def _ler_opcional(
    ac: Acervo, ano: int, mes: int, classe: int, tv: str, tipo: str = "MSCC"
) -> List[Registro]:
    try:
        return list(ac.ler(ano, mes, classe=classe, tipo_valor=tv, tipo=tipo))
    except ErroMSC:
        return []


def _ler_encerramento_c6(ac: Acervo, ano_ant: int) -> List[Registro]:
    regs = _ler_opcional(ac, ano_ant, 12, 6, "ending_balance", tipo="MSCC")
    if regs:
        return regs
    return _ler_opcional(ac, ano_ant, 12, 6, "ending_balance", tipo="MSCE")


@dataclass
class ContextoMSC:
    uf: str
    ibge: int
    nome_ente: str
    ano: int
    bimestre: int
    mes_ref: int
    meses_exec: List[int]
    meses_bim: List[int]
    janela_rcl: List[Tuple[int, int]]
    c1_ref: List[Registro] = field(default_factory=list)
    c2_ref: List[Registro] = field(default_factory=list)
    c3_ref: List[Registro] = field(default_factory=list)
    c4_ref: List[Registro] = field(default_factory=list)
    c5_ref: List[Registro] = field(default_factory=list)
    c6_ref: List[Registro] = field(default_factory=list)
    c8_ref: List[Registro] = field(default_factory=list)
    c1_ant: List[Registro] = field(default_factory=list)
    c2_ant: List[Registro] = field(default_factory=list)
    c6_ant: List[Registro] = field(default_factory=list)
    c8_ant: List[Registro] = field(default_factory=list)
    c6_pc_mes: Dict[Tuple[int, int], List[Registro]] = field(default_factory=dict)
    c6_pc_bim: List[Registro] = field(default_factory=list)
    arquivos_count: int = 0


def carregar_contexto(raiz: str, uf: str, ano: int = 2026, bimestre: int = 5) -> ContextoMSC:
    uf = uf.upper()
    ac = Acervo(raiz)
    mes_ref = bimestre * 2
    meses_exec = list(range(1, mes_ref + 1))
    meses_bim = meses_exec[-2:]
    janela = _janela_12m(ano, mes_ref)

    ctx = ContextoMSC(
        uf=uf,
        ibge=UF2ENTE[uf],
        nome_ente=NOMES_ESTADOS[uf],
        ano=ano,
        bimestre=bimestre,
        mes_ref=mes_ref,
        meses_exec=meses_exec,
        meses_bim=meses_bim,
        janela_rcl=janela,
        arquivos_count=len(ac._mapa),
    )

    # Validar obrigatoriedade da janela de 12 meses e saldos principais do mês de referência
    faltantes = []
    for (aa, mm) in janela:
        if not _tem(ac, aa, mm, 6, "period_change"):
            faltantes.append(f"{aa}-{mm:02d} c6 period_change")
    for cl in (5, 6):
        if not _tem(ac, ano, mes_ref, cl, "ending_balance"):
            faltantes.append(f"{ano}-{mes_ref:02d} c{cl} ending_balance")
    if faltantes:
        raise ErroMSC(f"[{uf}] acervo incompleto: {', '.join(faltantes)}")

    ctx.c1_ref = _ler_opcional(ac, ano, mes_ref, 1, "ending_balance")
    ctx.c2_ref = _ler_opcional(ac, ano, mes_ref, 2, "ending_balance")
    ctx.c3_ref = _ler_opcional(ac, ano, mes_ref, 3, "ending_balance")
    ctx.c4_ref = _ler_opcional(ac, ano, mes_ref, 4, "ending_balance")
    ctx.c5_ref = _ler_opcional(ac, ano, mes_ref, 5, "ending_balance")
    ctx.c6_ref = _ler_opcional(ac, ano, mes_ref, 6, "ending_balance")
    ctx.c8_ref = _ler_opcional(ac, ano, mes_ref, 8, "ending_balance")

    ctx.c1_ant = _ler_opcional(ac, ano - 1, 12, 1, "ending_balance")
    ctx.c2_ant = _ler_opcional(ac, ano - 1, 12, 2, "ending_balance")
    ctx.c6_ant = _ler_encerramento_c6(ac, ano - 1)
    ctx.c8_ant = _ler_opcional(ac, ano - 1, 12, 8, "ending_balance")

    for (aa, mm) in janela:
        regs = _ler_opcional(ac, aa, mm, 6, "period_change")
        ctx.c6_pc_mes[(aa, mm)] = regs
        if aa == ano and mm in meses_bim:
            ctx.c6_pc_bim.extend(regs)

    return ctx


# ==============================================================================
# ANEXO 01 — BALANÇO ORÇAMENTÁRIO
# ==============================================================================
def _apurar_anexo1(ctx: ContextoMSC) -> dict:
    # Especificação oficial MDF 15ª ed. — BO - E,DF,M
    # Receitas: (nivel, rotulo, prefixos_nr, exceto_nr, intra)
    REC_SPEC = [
        (0, "RECEITAS (EXCETO INTRA-ORÇAMENTÁRIAS) (I)", ("1", "2"), REFIN_NRS, False),
        (1, "  RECEITAS CORRENTES", ("1",), (), False),
        (2, "    IMPOSTOS, TAXAS E CONTRIBUIÇÕES DE MELHORIA", ("11",), (), False),
        (3, "      Impostos", ("111",), (), False),
        (3, "      Taxas", ("112",), (), False),
        (3, "      Contribuição de Melhoria", ("113",), (), False),
        (2, "    CONTRIBUIÇÕES", ("12",), (), False),
        (3, "      Contribuições Sociais", ("121",), (), False),
        (3, "      Contribuições Econômicas", ("122",), (), False),
        (3, "      Contribuições para Entidades Privadas de Serviço Social e de Formação Profissional", ("123",), (), False),
        (3, "      Contribuição para o Custeio do Serviço de Iluminação Pública", ("124",), (), False),
        (2, "    RECEITA PATRIMONIAL", ("13",), (), False),
        (3, "      Exploração do Patrimônio Imobiliário do Estado", ("131",), (), False),
        (3, "      Valores Mobiliários", ("132",), (), False),
        (3, "      Delegação de Serviços Públicos Mediante Concessão, Permissão, Autorização ou Licença", ("133",), (), False),
        (3, "      Exploração de Recursos Naturais", ("134",), (), False),
        (3, "      Exploração do Patrimônio Intangível", ("135",), (), False),
        (3, "      Cessão de Direitos", ("136",), (), False),
        (3, "      Demais Receitas Patrimoniais", ("139",), (), False),
        (2, "    RECEITA AGROPECUÁRIA", ("14",), (), False),
        (2, "    RECEITA INDUSTRIAL", ("15",), (), False),
        (2, "    RECEITA DE SERVIÇOS", ("16",), (), False),
        (3, "      Serviços Administrativos e Comerciais Gerais", ("161",), (), False),
        (3, "      Serviços e Atividades Referentes à Navegação e ao Transporte", ("162",), (), False),
        (3, "      Serviços e Atividades referentes à Saúde", ("163",), (), False),
        (3, "      Serviços e Atividades Financeiras", ("164",), (), False),
        (3, "      Outros Serviços", ("169",), (), False),
        (2, "    TRANSFERÊNCIAS CORRENTES", ("17",), (), False),
        (3, "      Transferências da União e de suas Entidades", ("171",), (), False),
        (3, "      Transferências dos Estados e do Distrito Federal e de suas Entidades", ("172",), (), False),
        (3, "      Transferências dos Municípios e de suas Entidades", ("173",), (), False),
        (3, "      Transferências de Instituições Privadas", ("174",), (), False),
        (3, "      Transferências de Outras Instituições Públicas", ("175",), (), False),
        (3, "      Transferências do Exterior", ("176",), (), False),
        (3, "      Demais Transferências Correntes", ("179",), (), False),
        (2, "    OUTRAS RECEITAS CORRENTES", ("19",), (), False),
        (3, "      Multas Administrativas, Contratuais e Judiciais", ("191",), (), False),
        (3, "      Indenizações, Restituições e Ressarcimentos", ("192",), (), False),
        (3, "      Bens, Direitos e Valores Incorporados ao Patrimônio Público", ("193",), (), False),
        (3, "      Multas e Juros de Mora das Receitas de Capital", ("194",), (), False),
        (3, "      Demais Receitas Correntes", ("199",), (), False),
        (1, "  RECEITAS DE CAPITAL", ("2",), REFIN_NRS, False),
        (2, "    OPERAÇÕES DE CRÉDITO", ("21",), REFIN_NRS, False),
        (3, "      Operações de Crédito - Mercado Interno", ("211",), ("211102", "211255"), False),
        (3, "      Operações de Crédito - Mercado Externo", ("212",), ("212102", "212255"), False),
        (2, "    ALIENAÇÃO DE BENS", ("22",), (), False),
        (3, "      Alienação de Bens Móveis", ("221",), (), False),
        (3, "      Alienação de Bens Imóveis", ("222",), (), False),
        (3, "      Alienação de Bens Intangíveis", ("223",), (), False),
        (2, "    AMORTIZAÇÕES DE EMPRÉSTIMOS", ("23",), (), False),
        (2, "    TRANSFERÊNCIAS DE CAPITAL", ("24",), (), False),
        (3, "      Transferências da União e de suas Entidades", ("241",), (), False),
        (3, "      Transferências dos Estados e do Distrito Federal e de suas Entidades", ("242",), (), False),
        (3, "      Transferências dos Municípios e de suas Entidades", ("243",), (), False),
        (3, "      Transferências de Instituições Privadas", ("244",), (), False),
        (3, "      Transferências de Outras Instituições Públicas", ("245",), (), False),
        (3, "      Transferências do Exterior", ("246",), (), False),
        (3, "      Demais Transferências de Capital", ("249",), (), False),
        (2, "    OUTRAS RECEITAS DE CAPITAL", ("29",), (), False),
        (3, "      Integralização do Capital Social", ("291",), (), False),
        (3, "      Remuneração das Disponibilidades do Tesouro", ("293",), (), False),
        (3, "      Resgate de Títulos do Tesouro", ("294",), (), False),
        (3, "      Demais Receitas de Capital", ("299",), (), False),
        (0, "RECEITAS (INTRA-ORÇAMENTÁRIAS) (II)", ("7", "8"), REFIN_INTRA_NRS, True),
        (1, "  RECEITAS CORRENTES - INTRA-ORÇAMENTÁRIAS", ("7",), (), True),
        (1, "  RECEITAS DE CAPITAL - INTRA-ORÇAMENTÁRIAS", ("8",), REFIN_INTRA_NRS, True),
    ]

    # Pré-agrega receita por NR para velocidade
    prev_ini_nr = defaultdict(float)
    prev_atu_nr = defaultdict(float)
    sup_fin_util = 0.0
    for r in ctx.c5_ref:
        c = r.conta
        if c.startswith("5211") and r.receita:
            prev_ini_nr[r.receita] -= r.liquido
        if c.startswith(("5211", "5212")) and r.receita:
            prev_atu_nr[r.receita] -= r.liquido
        if c.startswith("5221301"):
            sup_fin_util -= r.liquido

    real_bim_nr = defaultdict(float)
    for r in ctx.c6_pc_bim:
        if r.conta.startswith(("6212", "6213")) and r.receita:
            real_bim_nr[r.receita] += r.liquido

    real_ate_nr = defaultdict(float)
    for r in ctx.c6_ref:
        if r.conta.startswith(("6212", "6213")) and r.receita:
            real_ate_nr[r.receita] += r.liquido

    def _soma_nr(mapa: dict, prefs: Tuple[str, ...], exc: Tuple[str, ...]) -> float:
        tot = 0.0
        for nr, v in mapa.items():
            if nr.startswith(prefs) and not (exc and nr.startswith(exc)):
                tot += v
        return tot

    rec_linhas = []
    for niv, rot, prefs, exc, intra in REC_SPEC:
        pi = _soma_nr(prev_ini_nr, prefs, exc)
        pa = _soma_nr(prev_atu_nr, prefs, exc)
        rb = _soma_nr(real_bim_nr, prefs, exc)
        ra = _soma_nr(real_ate_nr, prefs, exc)
        rec_linhas.append({
            "nivel": niv, "rotulo": rot, "intra": intra,
            "prev_ini": pi, "prev_atu": pa,
            "no_bim": rb, "pct_bim": (rb / pa) if pa else 0.0,
            "ate_bim": ra, "pct_ate": (ra / pa) if pa else 0.0,
            "saldo": pa - ra,
        })

    # III = I + II
    r_i = rec_linhas[0]
    r_ii = next(x for x in rec_linhas if x["rotulo"].startswith("RECEITAS (INTRA"))
    def _comb_rec(rot: str, niv: int, a: dict, b: dict) -> dict:
        pi = a["prev_ini"] + b["prev_ini"]
        pa = a["prev_atu"] + b["prev_atu"]
        rb = a["no_bim"] + b["no_bim"]
        ra = a["ate_bim"] + b["ate_bim"]
        return {
            "nivel": niv, "rotulo": rot, "intra": False,
            "prev_ini": pi, "prev_atu": pa,
            "no_bim": rb, "pct_bim": (rb / pa) if pa else 0.0,
            "ate_bim": ra, "pct_ate": (ra / pa) if pa else 0.0,
            "saldo": pa - ra,
        }

    r_iii = _comb_rec("SUBTOTAL DAS RECEITAS (III) = (I + II)", 0, r_i, r_ii)

    # IV = Refinanciamento
    REFIN_SPEC = [
        (0, "OPERAÇÕES DE CRÉDITO / REFINANCIAMENTO (IV)", REFIN_NRS + REFIN_INTRA_NRS),
        (1, "  Operações de Crédito - Mercado Interno", ("211102", "211255", "811102", "811255")),
        (2, "    Mobiliária", ("211102", "811102")),
        (2, "    Contratual", ("211255", "811255")),
        (1, "  Operações de Crédito - Mercado Externo", ("212102", "212255", "812102", "812255")),
        (2, "    Mobiliária", ("212102", "812102")),
        (2, "    Contratual", ("212255", "812255")),
    ]
    ref_linhas = []
    for niv, rot, prefs in REFIN_SPEC:
        pi = _soma_nr(prev_ini_nr, prefs, ())
        pa = _soma_nr(prev_atu_nr, prefs, ())
        rb = _soma_nr(real_bim_nr, prefs, ())
        ra = _soma_nr(real_ate_nr, prefs, ())
        ref_linhas.append({
            "nivel": niv, "rotulo": rot, "intra": False,
            "prev_ini": pi, "prev_atu": pa,
            "no_bim": rb, "pct_bim": (rb / pa) if pa else 0.0,
            "ate_bim": ra, "pct_ate": (ra / pa) if pa else 0.0,
            "saldo": pa - ra,
        })
    r_iv = ref_linhas[0]
    r_v = _comb_rec("TOTAL DAS RECEITAS (V) = (III + IV)", 0, r_iii, r_iv)

    # Quadro Intra-Orçamentário detalhado (bloco separado no layout oficial)
    INTRA_REC_SPEC = [
        (0, "RECEITAS (INTRA-ORÇAMENTÁRIAS) (II)", ("7", "8"), REFIN_INTRA_NRS),
        (1, "  RECEITAS CORRENTES", ("7",), ()),
        (2, "    IMPOSTOS, TAXAS E CONTRIBUIÇÕES DE MELHORIA", ("71",), ()),
        (2, "    CONTRIBUIÇÕES", ("72",), ()),
        (2, "    RECEITA PATRIMONIAL", ("73",), ()),
        (2, "    RECEITA AGROPECUÁRIA", ("74",), ()),
        (2, "    RECEITA INDUSTRIAL", ("75",), ()),
        (2, "    RECEITA DE SERVIÇOS", ("76",), ()),
        (2, "    TRANSFERÊNCIAS CORRENTES", ("77",), ()),
        (2, "    OUTRAS RECEITAS CORRENTES", ("79",), ()),
        (1, "  RECEITAS DE CAPITAL", ("8",), REFIN_INTRA_NRS),
        (2, "    OPERAÇÕES DE CRÉDITO", ("811", "812"), REFIN_INTRA_NRS),
        (2, "    ALIENAÇÃO DE BENS", ("82",), ()),
        (2, "    AMORTIZAÇÕES DE EMPRÉSTIMOS", ("83",), ()),
        (2, "    TRANSFERÊNCIAS DE CAPITAL", ("84",), ()),
        (2, "    OUTRAS RECEITAS DE CAPITAL", ("89",), ()),
    ]
    rec_intra_det = []
    for niv, rot, prefs, exc in INTRA_REC_SPEC:
        pi = _soma_nr(prev_ini_nr, prefs, exc)
        pa = _soma_nr(prev_atu_nr, prefs, exc)
        rb = _soma_nr(real_bim_nr, prefs, exc)
        ra = _soma_nr(real_ate_nr, prefs, exc)
        rec_intra_det.append({
            "nivel": niv, "rotulo": rot,
            "prev_ini": pi, "prev_atu": pa,
            "no_bim": rb, "pct_bim": (rb / pa) if pa else 0.0,
            "ate_bim": ra, "pct_ate": (ra / pa) if pa else 0.0,
            "saldo": pa - ra,
        })

    # Saldos de Exercícios Anteriores
    rec_999_ini = _soma_nr(prev_ini_nr, ("999",), ())
    rec_999_atu = _soma_nr(prev_atu_nr, ("999",), ())
    saldos_ex_ant = [
        {"nivel": 0, "rotulo": "SALDOS DE EXERCÍCIOS ANTERIORES",
         "prev_ini": rec_999_ini, "prev_atu": rec_999_atu + sup_fin_util,
         "no_bim": 0.0, "pct_bim": 0.0, "ate_bim": sup_fin_util, "pct_ate": 0.0, "saldo": 0.0},
        {"nivel": 1, "rotulo": "  Recursos Arrecadados em Exercícios Anteriores - RPPS",
         "prev_ini": rec_999_ini, "prev_atu": rec_999_atu,
         "no_bim": 0.0, "pct_bim": 0.0, "ate_bim": 0.0, "pct_ate": 0.0, "saldo": rec_999_atu},
        {"nivel": 1, "rotulo": "  Superávit Financeiro Utilizado para Créditos Adicionais",
         "prev_ini": 0.0, "prev_atu": sup_fin_util,
         "no_bim": 0.0, "pct_bim": 0.0, "ate_bim": sup_fin_util, "pct_ate": 0.0, "saldo": 0.0},
    ]

    # ---------------- DESPESAS ----------------
    # Pré-agrega despesa por (nd, subfuncao)
    dot_ini_nd = defaultdict(float)
    dot_atu_nd = defaultdict(float)
    res_cont_ini = res_cont_atu = 0.0
    res_rpps_ini = res_rpps_atu = 0.0

    for r in ctx.c5_ref:
        c = r.conta
        nd = r.nd or ""
        if not nd:
            continue
        sf = (r.subfuncao or "").zfill(3)
        if nd.startswith("99"):
            if sf == "997":
                if c.startswith("52211"):
                    res_rpps_ini -= r.liquido
                if c.startswith(("52211", "52212", "52219")):
                    res_rpps_atu -= r.liquido
            else:
                # Reserva de Contingência (FS=999 ou demais 99 que não RPPS 997)
                if not _eh_intra_desp(nd):
                    if c.startswith("52211"):
                        res_cont_ini -= r.liquido
                    if c.startswith(("52211", "52212", "52219")):
                        res_cont_atu -= r.liquido
            continue
        chave = (nd, sf)
        if c.startswith("52211"):
            dot_ini_nd[chave] -= r.liquido
        if c.startswith(("52211", "52212", "52219")):
            dot_atu_nd[chave] -= r.liquido

    emp_bim_nd = defaultdict(float)
    liq_bim_nd = defaultdict(float)
    for r in ctx.c6_pc_bim:
        nd = r.nd or ""
        if not nd:
            continue
        chave = (nd, (r.subfuncao or "").zfill(3))
        if r.conta.startswith("62213"):
            emp_bim_nd[chave] += r.liquido
        if r.conta in LIQ_CONTAS:
            liq_bim_nd[chave] += r.liquido

    emp_ate_nd = defaultdict(float)
    liq_ate_nd = defaultdict(float)
    pag_ate_nd = defaultdict(float)
    rpnp_nd = defaultdict(float)
    for r in ctx.c6_ref:
        nd = r.nd or ""
        if not nd:
            continue
        chave = (nd, (r.subfuncao or "").zfill(3))
        if r.conta.startswith("62213"):
            emp_ate_nd[chave] += r.liquido
        if r.conta in LIQ_CONTAS:
            liq_ate_nd[chave] += r.liquido
        if r.conta == CONTA_PAGA:
            pag_ate_nd[chave] += r.liquido
        if r.conta in RPNP_INSC_CONTAS:
            rpnp_nd[chave] += r.liquido

    def _eh_refin_chave(nd: str, sf: str) -> bool:
        return nd.startswith("46") and not _eh_intra_desp(nd) and nd[4:6] in REFIN_ELEMENTS and sf in ("841", "842", "843", "844", "846")

    def _soma_desp(mapa: dict, prefs: Tuple[str, ...], intra: bool,
                   exc: Tuple[str, ...] = (), refin_only: Optional[Tuple[str, ...]] = None) -> float:
        tot = 0.0
        for (nd, sf), v in mapa.items():
            if refin_only is not None:
                if _eh_intra_desp(nd) or not nd.startswith("46") or nd[4:6] not in refin_only[:2]:
                    continue
                if sf not in refin_only[2:]:
                    continue
                tot += v
                continue
            if _eh_intra_desp(nd) != intra:
                continue
            if not intra and _eh_refin_chave(nd, sf):
                continue
            if not nd.startswith(prefs):
                continue
            if exc and nd.startswith(exc):
                continue
            tot += v
        return tot

    def _linha_desp(niv: int, rot: str, prefs: Tuple[str, ...], intra: bool,
                    exc: Tuple[str, ...] = (), refin_only: Optional[Tuple[str, ...]] = None) -> dict:
        di = _soma_desp(dot_ini_nd, prefs, intra, exc, refin_only)
        da = _soma_desp(dot_atu_nd, prefs, intra, exc, refin_only)
        eb = _soma_desp(emp_bim_nd, prefs, intra, exc, refin_only)
        ea = _soma_desp(emp_ate_nd, prefs, intra, exc, refin_only)
        lb = _soma_desp(liq_bim_nd, prefs, intra, exc, refin_only)
        la = _soma_desp(liq_ate_nd, prefs, intra, exc, refin_only)
        pa = _soma_desp(pag_ate_nd, prefs, intra, exc, refin_only)
        rp = _soma_desp(rpnp_nd, prefs, intra, exc, refin_only)
        return {
            "nivel": niv, "rotulo": rot, "dot_ini": di, "dot_atu": da,
            "emp_bim": eb, "emp_ate": ea, "saldo_emp": da - ea,
            "liq_bim": lb, "liq_ate": la, "saldo_liq": da - la,
            "pago_ate": pa, "rp_np": rp,
        }

    def _soma_linhas_desp(niv: int, rot: str, itens: Sequence[dict]) -> dict:
        di = sum(x["dot_ini"] for x in itens)
        da = sum(x["dot_atu"] for x in itens)
        eb = sum(x["emp_bim"] for x in itens)
        ea = sum(x["emp_ate"] for x in itens)
        lb = sum(x["liq_bim"] for x in itens)
        la = sum(x["liq_ate"] for x in itens)
        pa = sum(x["pago_ate"] for x in itens)
        rp = sum(x["rp_np"] for x in itens)
        return {
            "nivel": niv, "rotulo": rot, "dot_ini": di, "dot_atu": da,
            "emp_bim": eb, "emp_ate": ea, "saldo_emp": da - ea,
            "liq_bim": lb, "liq_ate": la, "saldo_liq": da - la,
            "pago_ate": pa, "rp_np": rp,
        }

    d_pessoal = _linha_desp(2, "    PESSOAL E ENCARGOS SOCIAIS", ("31",), False)
    d_juros = _linha_desp(2, "    JUROS E ENCARGOS DA DÍVIDA", ("32",), False)
    d_transf_mun = _linha_desp(3, "      Transferências a Municípios", ("334081",), False)
    d_demais_dc = _linha_desp(3, "      Demais Despesas Correntes", ("33",), False, exc=("334081",))
    d_odc = _soma_linhas_desp(2, "    OUTRAS DESPESAS CORRENTES", [d_transf_mun, d_demais_dc])
    d_corr = _soma_linhas_desp(1, "  DESPESAS CORRENTES", [d_pessoal, d_juros, d_odc])

    d_inv = _linha_desp(2, "    INVESTIMENTOS", ("44",), False)
    d_invers = _linha_desp(2, "    INVERSÕES FINANCEIRAS", ("45",), False)
    d_amort = _linha_desp(2, "    AMORTIZAÇÃO DA DÍVIDA", ("46",), False)
    d_cap = _soma_linhas_desp(1, "  DESPESAS DE CAPITAL", [d_inv, d_invers, d_amort])

    d_res = {
        "nivel": 1, "rotulo": "  RESERVA DE CONTINGÊNCIA",
        "dot_ini": res_cont_ini, "dot_atu": res_cont_atu,
        "emp_bim": 0.0, "emp_ate": 0.0, "saldo_emp": res_cont_atu,
        "liq_bim": 0.0, "liq_ate": 0.0, "saldo_liq": res_cont_atu,
        "pago_ate": 0.0, "rp_np": 0.0,
    }
    d_viii = _soma_linhas_desp(0, "DESPESAS (EXCETO INTRA-ORÇAMENTÁRIAS) (VIII)", [d_corr, d_cap, d_res])

    # Intra-orçamentárias (IX)
    d_ix_corr = _linha_desp(1, "  DESPESAS CORRENTES - INTRA", ("3",), True)
    d_ix_cap = _linha_desp(1, "  DESPESAS DE CAPITAL - INTRA", ("4",), True)
    d_ix = _soma_linhas_desp(0, "DESPESAS (INTRA-ORÇAMENTÁRIAS) (IX)", [d_ix_corr, d_ix_cap])
    d_x = _soma_linhas_desp(0, "SUBTOTAL DAS DESPESAS (X) = (VIII + IX)", [d_viii, d_ix])

    # XI - Refinanciamento
    d_xi_int_mob = _linha_desp(2, "    Dívida Mobiliária (Interna)", ("46",), False, refin_only=("76", "76", "841", "843"))
    d_xi_int_con = _linha_desp(2, "    Dívida Contratual (Interna)", ("46",), False, refin_only=("77", "77", "841", "843"))
    d_xi_int = _soma_linhas_desp(1, "  Amortização da Dívida Interna", [d_xi_int_mob, d_xi_int_con])

    d_xi_ext_mob = _linha_desp(2, "    Dívida Mobiliária (Externa)", ("46",), False, refin_only=("76", "76", "842", "844", "846"))
    d_xi_ext_con = _linha_desp(2, "    Dívida Contratual (Externa)", ("46",), False, refin_only=("77", "77", "842", "844", "846"))
    d_xi_ext = _soma_linhas_desp(1, "  Amortização da Dívida Externa", [d_xi_ext_mob, d_xi_ext_con])
    d_xi = _soma_linhas_desp(0, "AMORTIZAÇÃO DA DÍV. / REFINANCIAMENTO (XI)", [d_xi_int, d_xi_ext])

    d_xii = _soma_linhas_desp(0, "TOTAL DAS DESPESAS (XII) = (X + XI)", [d_x, d_xi])

    # Déficit (VI) / Superávit (XIII) pela diferença Receita Realizada (V) vs Despesa Liquidada (XII)
    dif_orc = r_v["ate_bim"] - d_xii["liq_ate"]
    deficit_ate = -dif_orc if dif_orc < 0 else 0.0
    superavit_ate = dif_orc if dif_orc > 0 else 0.0

    r_vi = {"nivel": 0, "rotulo": "DÉFICIT (VI)", "prev_ini": 0.0, "prev_atu": 0.0,
            "no_bim": 0.0, "pct_bim": 0.0, "ate_bim": deficit_ate, "pct_ate": 0.0, "saldo": 0.0}
    r_vii = _comb_rec("TOTAL COM DÉFICIT (VII) = (V + VI)", 0, r_v, r_vi)

    d_xiii = {
        "nivel": 0, "rotulo": "SUPERÁVIT (XIII)", "dot_ini": 0.0, "dot_atu": 0.0,
        "emp_bim": 0.0, "emp_ate": 0.0, "saldo_emp": 0.0,
        "liq_bim": 0.0, "liq_ate": superavit_ate, "saldo_liq": 0.0,
        "pago_ate": 0.0, "rp_np": 0.0,
    }
    d_xiv = _soma_linhas_desp(0, "TOTAL COM SUPERÁVIT (XIV) = (XII + XIII)", [d_xii, d_xiii])
    d_res_rpps = {
        "nivel": 0, "rotulo": "RESERVA DO RPPS",
        "dot_ini": res_rpps_ini, "dot_atu": res_rpps_atu,
        "emp_bim": 0.0, "emp_ate": 0.0, "saldo_emp": res_rpps_atu,
        "liq_bim": 0.0, "liq_ate": 0.0, "saldo_liq": res_rpps_atu,
        "pago_ate": 0.0, "rp_np": 0.0,
    }

    desp_linhas = [
        d_viii, d_corr, d_pessoal, d_juros, d_odc, d_transf_mun, d_demais_dc,
        d_cap, d_inv, d_invers, d_amort, d_res,
        d_ix, d_ix_corr, d_ix_cap, d_x,
        d_xi, d_xi_int, d_xi_int_mob, d_xi_int_con, d_xi_ext, d_xi_ext_mob, d_xi_ext_con,
        d_xii, d_xiii, d_xiv, d_res_rpps,
    ]

    # Detalhe intra-orçamentário de despesa (quadro separado)
    desp_intra_det = [
        d_ix,
        _linha_desp(1, "  DESPESAS CORRENTES", ("3",), True),
        _linha_desp(2, "    PESSOAL E ENCARGOS SOCIAIS", ("31",), True),
        _linha_desp(2, "    JUROS E ENCARGOS DA DÍVIDA", ("32",), True),
        _linha_desp(2, "    OUTRAS DESPESAS CORRENTES", ("33",), True),
        _linha_desp(1, "  DESPESAS DE CAPITAL", ("4",), True),
        _linha_desp(2, "    INVESTIMENTOS", ("44",), True),
        _linha_desp(2, "    INVERSÕES FINANCEIRAS", ("45",), True),
        _linha_desp(2, "    AMORTIZAÇÃO DA DÍVIDA", ("46",), True),
    ]

    receitas_completas = rec_linhas[:63] + [r_ii, r_iii] + ref_linhas + [r_v, r_vi, r_vii] + saldos_ex_ant
    # Nota: rec_linhas[:63] são as linhas de I (0..62); depois I..II..III..IV..V..VI..VII
    receitas_completas = [x for x in rec_linhas if not x["intra"]] + [r_ii, r_iii] + ref_linhas + [r_v, r_vi, r_vii] + saldos_ex_ant

    return {
        "receitas": receitas_completas,
        "receitas_intra": rec_intra_det,
        "despesas": desp_linhas,
        "despesas_intra": desp_intra_det,
        "resumo": {
            "rec_exceto_intra": r_i["ate_bim"],
            "rec_intra": r_ii["ate_bim"],
            "rec_subtotal_iii": r_iii["ate_bim"],
            "rec_refin_iv": r_iv["ate_bim"],
            "rec_total_v": r_v["ate_bim"],
            "prev_ini_total": r_v["prev_ini"],
            "prev_atu_total": r_v["prev_atu"],
            "dot_ini_total": d_xii["dot_ini"],
            "dot_atu_total": d_xii["dot_atu"],
            "emp_ate_total": d_xii["emp_ate"],
            "liq_ate_total": d_xii["liq_ate"],
            "pago_ate_total": d_xii["pago_ate"],
            "emp_exceto_intra_viii": d_viii["emp_ate"],
            "liq_exceto_intra_viii": d_viii["liq_ate"],
            "emp_intra_ix": d_ix["emp_ate"],
            "liq_intra_ix": d_ix["liq_ate"],
            "deficit": deficit_ate,
            "superavit": superavit_ate,
        },
    }


# ==============================================================================
# ANEXO 02 — DESPESA POR FUNÇÃO / SUBFUNÇÃO
# ==============================================================================
def _apurar_anexo2(ctx: ContextoMSC) -> dict:
    # Acumula por (intra, func, sf)
    # MDF Anexo 2: ND 3.1, 3.2, 3.3, 4.4, 4.5, 4.6 (inclui refinanciamento!)
    # Exceto intra: exclui ND pos 3-4 == 91; Reserva (ND 99 com SF!=997) entra apenas na linha de Reserva.
    def _v_reg_ok(r: Registro) -> Optional[Tuple[bool, str, str]]:
        nd = r.nd or ""
        if not nd:
            return None
        f = (r.funcao or "").zfill(2)
        sf = (r.subfuncao or "").zfill(3)
        if nd.startswith("99"):
            if sf == "997":
                return None  # Reserva do RPPS fica fora da tabela de Funções (MDF L018)
            return (False, "99", "999")
        if not nd.startswith(("31", "32", "33", "44", "45", "46")):
            return None
        return (_eh_intra_desp(nd), f, sf)

    dot_ini = defaultdict(float)
    dot_atu = defaultdict(float)
    for r in ctx.c5_ref:
        k = _v_reg_ok(r)
        if not k:
            continue
        if r.conta.startswith("52211"):
            dot_ini[k] -= r.liquido
        if r.conta.startswith(("52211", "52212", "52219")):
            dot_atu[k] -= r.liquido

    emp_bim = defaultdict(float)
    liq_bim = defaultdict(float)
    for r in ctx.c6_pc_bim:
        k = _v_reg_ok(r)
        if not k:
            continue
        if r.conta.startswith("62213"):
            emp_bim[k] += r.liquido
        if r.conta in LIQ_CONTAS:
            liq_bim[k] += r.liquido

    emp_ate = defaultdict(float)
    liq_ate = defaultdict(float)
    rp_np = defaultdict(float)
    for r in ctx.c6_ref:
        k = _v_reg_ok(r)
        if not k:
            continue
        if r.conta.startswith("62213"):
            emp_ate[k] += r.liquido
        if r.conta in LIQ_CONTAS:
            liq_ate[k] += r.liquido
        if r.conta in RPNP_INSC_CONTAS:
            rp_np[k] += r.liquido

    chaves_todas = set(dot_ini) | set(dot_atu) | set(emp_bim) | set(emp_ate) | set(liq_bim) | set(liq_ate) | set(rp_np)
    tot_emp_geral = sum(emp_ate.values())
    tot_liq_geral = sum(liq_ate.values())

    def _montar_bloco(intra: bool) -> Tuple[List[dict], dict]:
        chaves = [k for k in chaves_todas if k[0] == intra]
        linhas = []
        tot_b = {"dot_ini": 0.0, "dot_atu": 0.0, "emp_bim": 0.0, "emp_ate": 0.0,
                 "liq_bim": 0.0, "liq_ate": 0.0, "rp_np": 0.0}
        for k in chaves:
            for m_nome, m_dict in (("dot_ini", dot_ini), ("dot_atu", dot_atu),
                                   ("emp_bim", emp_bim), ("emp_ate", emp_ate),
                                   ("liq_bim", liq_bim), ("liq_ate", liq_ate), ("rp_np", rp_np)):
                tot_b[m_nome] += m_dict.get(k, 0.0)

        for f_cod, f_nome in NOMES_FUNCOES.items():
            sfs_f = [k[2] for k in chaves if k[1] == f_cod]
            if not sfs_f:
                continue
            tipicas = SUBFUNCOES_TIPICAS.get(f_cod, ())
            f_vals = {m: sum(d.get((intra, f_cod, sf), 0.0) for sf in set(sfs_f))
                      for m, d in (("dot_ini", dot_ini), ("dot_atu", dot_atu),
                                   ("emp_bim", emp_bim), ("emp_ate", emp_ate),
                                   ("liq_bim", liq_bim), ("liq_ate", liq_ate), ("rp_np", rp_np))}
            linhas.append({
                "nivel": 1, "func": f_cod, "sf": "",
                "rotulo": f"  {f_cod} - {f_nome}",
                **f_vals,
                "pct_emp": (f_vals["emp_ate"] / tot_emp_geral) if tot_emp_geral else 0.0,
                "saldo_emp": f_vals["dot_atu"] - f_vals["emp_ate"],
                "pct_liq": (f_vals["liq_ate"] / tot_liq_geral) if tot_liq_geral else 0.0,
                "saldo_liq": f_vals["dot_atu"] - f_vals["liq_ate"],
            })
            # Subfunções típicas que têm movimento/dotação
            demais_vals = defaultdict(float)
            sfs_ordenados = [sf for sf in tipicas if sf in sfs_f]
            for sf in sfs_ordenados:
                v = {m: d.get((intra, f_cod, sf), 0.0)
                     for m, d in (("dot_ini", dot_ini), ("dot_atu", dot_atu),
                                  ("emp_bim", emp_bim), ("emp_ate", emp_ate),
                                  ("liq_bim", liq_bim), ("liq_ate", liq_ate), ("rp_np", rp_np))}
                linhas.append({
                    "nivel": 2, "func": f_cod, "sf": sf,
                    "rotulo": f"    {sf} - {NOMES_SUBFUNCOES.get(sf, 'Subfunção ' + sf)}",
                    **v,
                    "pct_emp": (v["emp_ate"] / tot_emp_geral) if tot_emp_geral else 0.0,
                    "saldo_emp": v["dot_atu"] - v["emp_ate"],
                    "pct_liq": (v["liq_ate"] / tot_liq_geral) if tot_liq_geral else 0.0,
                    "saldo_liq": v["dot_atu"] - v["liq_ate"],
                })
            # Demais subfunções (atípicas combinadas com f_cod)
            atipicas = [sf for sf in set(sfs_f) if sf not in tipicas]
            if atipicas:
                for sf in atipicas:
                    for m, d in (("dot_ini", dot_ini), ("dot_atu", dot_atu),
                                 ("emp_bim", emp_bim), ("emp_ate", emp_ate),
                                 ("liq_bim", liq_bim), ("liq_ate", liq_ate), ("rp_np", rp_np)):
                        demais_vals[m] += d.get((intra, f_cod, sf), 0.0)
                linhas.append({
                    "nivel": 2, "func": f_cod, "sf": "DEMAIS",
                    "rotulo": "    Demais Subfunções",
                    **demais_vals,
                    "pct_emp": (demais_vals["emp_ate"] / tot_emp_geral) if tot_emp_geral else 0.0,
                    "saldo_emp": demais_vals["dot_atu"] - demais_vals["emp_ate"],
                    "pct_liq": (demais_vals["liq_ate"] / tot_liq_geral) if tot_liq_geral else 0.0,
                    "saldo_liq": demais_vals["dot_atu"] - demais_vals["liq_ate"],
                })

        # Reserva de Contingência no bloco Exceto Intra
        if not intra and (False, "99", "999") in chaves:
            v = {m: d.get((False, "99", "999"), 0.0)
                 for m, d in (("dot_ini", dot_ini), ("dot_atu", dot_atu),
                              ("emp_bim", emp_bim), ("emp_ate", emp_ate),
                              ("liq_bim", liq_bim), ("liq_ate", liq_ate), ("rp_np", rp_np))}
            linhas.append({
                "nivel": 1, "func": "99", "sf": "999",
                "rotulo": "  RESERVA DE CONTINGÊNCIA",
                **v,
                "pct_emp": (v["emp_ate"] / tot_emp_geral) if tot_emp_geral else 0.0,
                "saldo_emp": v["dot_atu"] - v["emp_ate"],
                "pct_liq": (v["liq_ate"] / tot_liq_geral) if tot_liq_geral else 0.0,
                "saldo_liq": v["dot_atu"] - v["liq_ate"],
            })

        cab_bloco = {
            "nivel": 0, "func": "", "sf": "",
            "rotulo": "DESPESAS (INTRA-ORÇAMENTÁRIAS) (II)" if intra else "DESPESAS (EXCETO INTRA-ORÇAMENTÁRIAS) (I)",
            **tot_b,
            "pct_emp": (tot_b["emp_ate"] / tot_emp_geral) if tot_emp_geral else 0.0,
            "saldo_emp": tot_b["dot_atu"] - tot_b["emp_ate"],
            "pct_liq": (tot_b["liq_ate"] / tot_liq_geral) if tot_liq_geral else 0.0,
            "saldo_liq": tot_b["dot_atu"] - tot_b["liq_ate"],
        }
        return [cab_bloco] + linhas, cab_bloco

    bloco_i, cab_i = _montar_bloco(False)
    bloco_ii, cab_ii = _montar_bloco(True)
    total_iii = {
        "nivel": 0, "func": "", "sf": "",
        "rotulo": "TOTAL (III) = (I + II)",
        "dot_ini": cab_i["dot_ini"] + cab_ii["dot_ini"],
        "dot_atu": cab_i["dot_atu"] + cab_ii["dot_atu"],
        "emp_bim": cab_i["emp_bim"] + cab_ii["emp_bim"],
        "emp_ate": cab_i["emp_ate"] + cab_ii["emp_ate"],
        "pct_emp": 1.0 if tot_emp_geral else 0.0,
        "saldo_emp": (cab_i["dot_atu"] + cab_ii["dot_atu"]) - (cab_i["emp_ate"] + cab_ii["emp_ate"]),
        "liq_bim": cab_i["liq_bim"] + cab_ii["liq_bim"],
        "liq_ate": cab_i["liq_ate"] + cab_ii["liq_ate"],
        "pct_liq": 1.0 if tot_liq_geral else 0.0,
        "saldo_liq": (cab_i["dot_atu"] + cab_ii["dot_atu"]) - (cab_i["liq_ate"] + cab_ii["liq_ate"]),
        "rp_np": cab_i["rp_np"] + cab_ii["rp_np"],
    }
    return {
        "linhas": bloco_i + bloco_ii + [total_iii],
        "bloco_i": cab_i,
        "bloco_ii": cab_ii,
        "total": total_iii,
    }


# ==============================================================================
# ANEXO 03 — RECEITA CORRENTE LÍQUIDA (RCL)
# ==============================================================================
def _apurar_anexo3(ctx: ContextoMSC) -> dict:
    # Contas de receita da RCL (MDF L016): 6212, 62132, 62133, 62138, 62139
    CONTAS_RCL_REC = ("6212", "62132", "62133", "62138", "62139")
    # Previsão Atualizada RCL (MDF L014): 52111,5211202,5211299,5212101,5212102,5212104,5212199,52128,52129
    CONTAS_PREV_RCL = ("52111", "5211202", "5211299", "5212101", "5212102", "5212104", "5212199", "52128", "52129")

    SPEC_REC = [
        (2, "    ICMS", lambda nr, r: nr.startswith(("1114501", "1114502"))),
        (2, "    IPVA", lambda nr, r: nr.startswith("111251")),
        (2, "    ITCD", lambda nr, r: nr.startswith("111252")),
        (2, "    IBS", lambda nr, r: nr.startswith("1115")),
        (2, "    IRRF", lambda nr, r: nr.startswith("111303")),
        (2, "    Outros Impostos, Taxas e Contribuições de Melhoria",
         lambda nr, r: nr.startswith("11") and not nr.startswith(("1114501", "1114502", "111251", "111252", "111303", "1115"))),
        (1, "  Contribuições", lambda nr, r: nr.startswith("12")),
        (2, "    Rendimentos de Aplicação Financeira",
         lambda nr, r: nr.startswith(("132101", "132102", "132103", "132104", "132105", "132999"))),
        (2, "    Outras Receitas Patrimoniais",
         lambda nr, r: nr.startswith("13") and not nr.startswith(("132101", "132102", "132103", "132104", "132105", "132999"))),
        (1, "  Receita Agropecuária", lambda nr, r: nr.startswith("14")),
        (1, "  Receita Industrial", lambda nr, r: nr.startswith("15")),
        (1, "  Receita de Serviços", lambda nr, r: nr.startswith("16")),
        (2, "    Cota-Parte do FPE", lambda nr, r: nr.startswith("171150")),
        (2, "    Transferências da LC 61/1989", lambda nr, r: nr.startswith("171153")),
        (2, "    Transferências do FUNDEB", lambda nr, r: nr.startswith(("175150", "1715"))),
        (2, "    Outras Transferências Correntes",
         lambda nr, r: nr.startswith("17") and not nr.startswith(("171150", "171153", "175150", "1715"))),
        (1, "  Outras Receitas Correntes", lambda nr, r: nr.startswith("19")),
    ]

    CONTRIB_PREVID_NRS = (
        "121501", "121502", "121503", "121504",
        "121550", "121551", "121552", "121553", "121554", "121555", "121556", "121950",
    )

    meses_labels = [f"{aa}-{mm:02d}" for (aa, mm) in ctx.janela_rcl]
    vals_rec = {rot: [0.0] * 12 for _, rot, _ in SPEC_REC}
    prev_rec = {rot: 0.0 for _, rot, _ in SPEC_REC}

    ded_transf = [0.0] * 12
    ded_prev_serv = [0.0] * 12
    ded_comp_prev = [0.0] * 12
    ded_rend_prev = [0.0] * 12
    ded_fundeb = [0.0] * 12

    emendas_ind = [0.0] * 12
    emendas_banc = [0.0] * 12
    transf_acs = [0.0] * 12

    for idx, (aa, mm) in enumerate(ctx.janela_rcl):
        for r in ctx.c6_pc_mes.get((aa, mm), []):
            c = r.conta
            nr = r.receita or ""
            nd = r.nd or ""
            if c.startswith(CONTAS_RCL_REC) and nr:
                for _, rot, fn in SPEC_REC:
                    if fn(nr, r):
                        vals_rec[rot][idx] += r.liquido
                        break
                if nr.startswith(CONTRIB_PREVID_NRS):
                    ded_prev_serv[idx] += r.liquido
                if nr.startswith("199903"):
                    ded_comp_prev[idx] += r.liquido
                if nr.startswith("132104"):
                    ded_rend_prev[idx] += r.liquido
                if nr.startswith("171"):
                    if (r.compl or "") in ("3110", "3111"):
                        emendas_ind[idx] += r.liquido
                    if (r.compl or "") in ("3120", "3121") and _fr3(r) != "604":
                        emendas_banc[idx] += r.liquido
                    if _fr3(r) == "604":
                        transf_acs[idx] += r.liquido
            if c.startswith("6213102"):
                ded_transf[idx] -= r.liquido
            if c in ("622130300", "622130400", "622130500") and nd.startswith("334081"):
                ded_transf[idx] += r.liquido
            if c.startswith("6213101"):
                ded_fundeb[idx] -= r.liquido

    # Previsão Atualizada 2026
    prev_ded_transf = prev_ded_fundeb = 0.0
    prev_ded_prev_serv = prev_ded_comp_prev = prev_ded_rend_prev = 0.0
    prev_em_ind = prev_em_banc = prev_acs = 0.0
    for r in ctx.c5_ref:
        c = r.conta
        nr = r.receita or ""
        nd = r.nd or ""
        if c.startswith(CONTAS_PREV_RCL) and nr:
            v = -r.liquido
            for _, rot, fn in SPEC_REC:
                if fn(nr, r):
                    prev_rec[rot] += v
                    break
            if nr.startswith(CONTRIB_PREVID_NRS):
                prev_ded_prev_serv += v
            if nr.startswith("199903"):
                prev_ded_comp_prev += v
            if nr.startswith("132104"):
                prev_ded_rend_prev += v
            if nr.startswith("171"):
                if (r.compl or "") in ("3110", "3111"):
                    prev_em_ind += v
                if (r.compl or "") in ("3120", "3121") and _fr3(r) != "604":
                    prev_em_banc += v
                if _fr3(r) == "604":
                    prev_acs += v
        if c.startswith(("521120102", "521210302")):
            prev_ded_transf += r.liquido  # conta credora de dedução -> positiva
        if c.startswith(("52211", "52212", "52219")) and nd.startswith("334081"):
            prev_ded_transf -= r.liquido
        if c.startswith(("521120101", "521210301")):
            prev_ded_fundeb += r.liquido

    def _mk(niv: int, rot: str, meses_v: List[float], prev_v: float) -> dict:
        return {"nivel": niv, "rotulo": rot, "meses": meses_v, "total": sum(meses_v), "previsao": prev_v}

    def _sum_rows(niv: int, rot: str, itens: Sequence[dict]) -> dict:
        return {
            "nivel": niv, "rotulo": rot,
            "meses": [sum(x["meses"][k] for x in itens) for k in range(12)],
            "total": sum(x["total"] for x in itens),
            "previsao": sum(x["previsao"] for x in itens),
        }

    # Monta hierarquia oficial da Tabela 3.1
    l_imp_filhos = [_mk(2, rot, vals_rec[rot], prev_rec[rot]) for _, rot, _ in SPEC_REC[:6]]
    l_imp = _sum_rows(1, "  Impostos, Taxas e Contribuições de Melhoria", l_imp_filhos)
    l_contrib = _mk(1, "  Contribuições", vals_rec["  Contribuições"], prev_rec["  Contribuições"])
    l_pat_filhos = [_mk(2, rot, vals_rec[rot], prev_rec[rot]) for _, rot, _ in SPEC_REC[7:9]]
    l_pat = _sum_rows(1, "  Receita Patrimonial", l_pat_filhos)
    l_agro = _mk(1, "  Receita Agropecuária", vals_rec["  Receita Agropecuária"], prev_rec["  Receita Agropecuária"])
    l_ind = _mk(1, "  Receita Industrial", vals_rec["  Receita Industrial"], prev_rec["  Receita Industrial"])
    l_serv = _mk(1, "  Receita de Serviços", vals_rec["  Receita de Serviços"], prev_rec["  Receita de Serviços"])
    l_tr_filhos = [_mk(2, rot, vals_rec[rot], prev_rec[rot]) for _, rot, _ in SPEC_REC[12:16]]
    l_tr = _sum_rows(1, "  Transferências Correntes", l_tr_filhos)
    l_outras = _mk(1, "  Outras Receitas Correntes", vals_rec["  Outras Receitas Correntes"], prev_rec["  Outras Receitas Correntes"])

    l_i = _sum_rows(0, "RECEITAS CORRENTES (I)", [l_imp, l_contrib, l_pat, l_agro, l_ind, l_serv, l_tr, l_outras])

    l_d1 = _mk(1, "  Transferências Constitucionais e Legais", ded_transf, prev_ded_transf)
    l_d2 = _mk(1, "  Contrib. do Servidor para o Plano de Previdência", ded_prev_serv, prev_ded_prev_serv)
    l_d3 = _mk(1, "  Compensação Financ. entre Regimes Previdência", ded_comp_prev, prev_ded_comp_prev)
    l_d4 = _mk(1, "  Rendimentos de Aplicações de Recursos Previdenciários", ded_rend_prev, prev_ded_rend_prev)
    l_d5 = _mk(1, "  Dedução de Receita para Formação do FUNDEB", ded_fundeb, prev_ded_fundeb)
    l_ii = _sum_rows(0, "DEDUÇÕES (II)", [l_d1, l_d2, l_d3, l_d4, l_d5])

    l_iii = {
        "nivel": 0, "rotulo": "RECEITA CORRENTE LÍQUIDA (III) = (I - II)",
        "meses": [l_i["meses"][k] - l_ii["meses"][k] for k in range(12)],
        "total": l_i["total"] - l_ii["total"],
        "previsao": l_i["previsao"] - l_ii["previsao"],
    }
    l_iv = _mk(0, "(-) Transferências obrigatórias da União relativas às emendas individuais (art. 166-A, § 1º, da CF) (IV)",
               emendas_ind, prev_em_ind)
    l_v = {
        "nivel": 0, "rotulo": "RECEITA CORRENTE LÍQUIDA AJUSTADA PARA CÁLCULO DOS LIMITES DE ENDIVIDAMENTO (V) = (III - IV)",
        "meses": [l_iii["meses"][k] - l_iv["meses"][k] for k in range(12)],
        "total": l_iii["total"] - l_iv["total"],
        "previsao": l_iii["previsao"] - l_iv["previsao"],
    }
    l_vi = _mk(0, "(-) Transferências obrigatórias da União relativas às emendas de bancada (art. 166, § 16, da CF) (VI)",
               emendas_banc, prev_em_banc)
    l_vii = _mk(0, "(-) Transferências da União relativas à remuneração dos agentes comunitários de saúde e de combate às endemias (VII)",
                transf_acs, prev_acs)
    l_viii = _mk(0, "(-) Outras Deduções Constitucionais ou Legais (VIII)", [0.0] * 12, 0.0)
    l_ix = {
        "nivel": 0, "rotulo": "RECEITA CORRENTE LÍQUIDA AJUSTADA PARA CÁLCULO DOS LIMITES DA DESPESA COM PESSOAL (IX) = (V - VI - VII - VIII)",
        "meses": [l_v["meses"][k] - l_vi["meses"][k] - l_vii["meses"][k] - l_viii["meses"][k] for k in range(12)],
        "total": l_v["total"] - l_vi["total"] - l_vii["total"] - l_viii["total"],
        "previsao": l_v["previsao"] - l_vi["previsao"] - l_vii["previsao"] - l_viii["previsao"],
    }

    linhas = (
        [l_i, l_imp] + l_imp_filhos + [l_contrib, l_pat] + l_pat_filhos +
        [l_agro, l_ind, l_serv, l_tr] + l_tr_filhos + [l_outras, l_ii, l_d1, l_d2, l_d3, l_d4, l_d5,
                                                       l_iii, l_iv, l_v, l_vi, l_vii, l_viii, l_ix]
    )
    return {
        "meses_labels": meses_labels,
        "linhas": linhas,
        "rec_corr": l_i["total"],
        "deducoes": l_ii["total"],
        "rcl": l_iii["total"],
        "rcl_previsao": l_iii["previsao"],
        "rcl_endividamento": l_v["total"],
        "rcl_pessoal": l_ix["total"],
    }


# ==============================================================================
# ANEXO 04 — RECEITAS E DESPESAS PREVIDENCIÁRIAS (RPPS E MILITARES)
# ==============================================================================
def _apurar_anexo4(ctx: ContextoMSC) -> dict:
    # Despesas e receitas usam ending_balance de Out/2026 (classe 5 e 6), mais classe 1 e 4
    def _rec_prev(fr_alvo: str, pred) -> Tuple[float, float]:
        prev = real = 0.0
        for r in ctx.c5_ref:
            if r.conta.startswith(("5211", "5212")) and _fr3(r) == fr_alvo and r.receita and pred(r.receita):
                prev -= r.liquido
        for r in ctx.c6_ref:
            if r.conta.startswith(("6212", "6213")) and _fr3(r) == fr_alvo and r.receita and pred(r.receita):
                real += r.liquido
        return prev, real

    def _desp_prev(pred_reg) -> Dict[str, float]:
        dot = emp = liq = pag = rpnp = 0.0
        for r in ctx.c5_ref:
            if r.conta.startswith(("52211", "52212", "52219")) and r.nd and pred_reg(r):
                dot -= r.liquido
        for r in ctx.c6_ref:
            if not r.nd or not pred_reg(r):
                continue
            if r.conta.startswith("62213"):
                emp += r.liquido
            if r.conta in LIQ_CONTAS:
                liq += r.liquido
            if r.conta == CONTA_PAGA:
                pag += r.liquido
            if r.conta in RPNP_INSC_CONTAS:
                rpnp += r.liquido
        return {"dot": dot, "emp": emp, "liq": liq, "pag": pag, "rpnp": rpnp}

    def _bloco_fundo_rec(fr: str) -> List[dict]:
        # MDF Anexo 4 — Receitas do Fundo em Capitalização (800) / Repartição (801)
        items = [
            (2, "      Ativo (Segurados)",
             lambda nr: nr.startswith(("1215011", "1215014", "121503", "7215011", "7215014", "721503"))),
            (2, "      Inativo (Segurados)",
             lambda nr: nr.startswith(("1215012", "1215015", "7215012", "7215015"))),
            (2, "      Pensionista (Segurados)",
             lambda nr: nr.startswith(("1215013", "1215016", "7215013", "7215016"))),
            (2, "      Ativo (Patronal)",
             lambda nr: nr.startswith(("121502", "1215511", "721502", "7215511"))),
            (2, "      Inativo (Patronal)",
             lambda nr: nr.startswith(("1215501", "1215503", "1215512", "7215501", "7215503", "7215512"))),
            (2, "      Pensionista (Patronal)",
             lambda nr: nr.startswith(("1215502", "1215504", "1215513", "7215502", "7215504", "7215513"))),
            (2, "      Receitas Imobiliárias", lambda nr: nr.startswith(("131", "731"))),
            (2, "      Receitas de Valores Mobiliários", lambda nr: nr.startswith(("132", "732"))),
            (2, "      Outras Receitas Patrimoniais",
             lambda nr: nr.startswith(("13", "73")) and not nr.startswith(("131", "132", "731", "732"))),
            (1, "    Receita de Serviços", lambda nr: nr.startswith(("16", "76"))),
            (2, "      Compensação Financeira entre os Regimes", lambda nr: nr.startswith(("199903", "799903"))),
            (2, "      Aportes Periódicos para Amortização de Déficit Atuarial",
             lambda nr: nr.startswith(("199901", "799901")) if fr == "800" else False),
            (2, "      Demais Receitas Correntes",
             lambda nr: nr.startswith(("19", "79", "1219509", "7219509")) and not nr.startswith(("199903", "799903", "199901", "799901"))),
            (2, "      Alienação de Bens, Direitos e Ativos", lambda nr: nr.startswith(("22", "82"))),
            (2, "      Amortização de Empréstimos", lambda nr: nr.startswith(("23", "83"))),
            (2, "      Outras Receitas de Capital",
             lambda nr: nr.startswith(("2", "8")) and not nr.startswith(("22", "23", "82", "83"))),
        ]
        res = {}
        for niv, rot, fn in items:
            p, rl = _rec_prev(fr, fn)
            res[rot] = {"nivel": niv, "rotulo": rot, "prev": p, "real": rl}

        def _sum(niv: int, rot: str, keys: Sequence[str]) -> dict:
            return {"nivel": niv, "rotulo": rot,
                    "prev": sum(res[k]["prev"] for k in keys),
                    "real": sum(res[k]["real"] for k in keys)}

        seg = _sum(1, "    Receita de Contribuições dos Segurados",
                   ["      Ativo (Segurados)", "      Inativo (Segurados)", "      Pensionista (Segurados)"])
        pat = _sum(1, "    Receita de Contribuições Patronais",
                   ["      Ativo (Patronal)", "      Inativo (Patronal)", "      Pensionista (Patronal)"])
        rpat = _sum(1, "    Receita Patrimonial",
                    ["      Receitas Imobiliárias", "      Receitas de Valores Mobiliários", "      Outras Receitas Patrimoniais"])
        rserv = res["    Receita de Serviços"]
        outras_keys = ["      Compensação Financeira entre os Regimes", "      Demais Receitas Correntes"]
        if fr == "800":
            outras_keys.insert(1, "      Aportes Periódicos para Amortização de Déficit Atuarial")
        rou = _sum(1, "    Outras Receitas Correntes", outras_keys)
        rcorr = _sum(0, "  RECEITAS CORRENTES", [])
        rcorr["prev"] = seg["prev"] + pat["prev"] + rpat["prev"] + rserv["prev"] + rou["prev"]
        rcorr["real"] = seg["real"] + pat["real"] + rpat["real"] + rserv["real"] + rou["real"]
        rcap = _sum(0, "  RECEITAS DE CAPITAL",
                    ["      Alienação de Bens, Direitos e Ativos", "      Amortização de Empréstimos", "      Outras Receitas de Capital"])
        aporte = res["      Aportes Periódicos para Amortização de Déficit Atuarial"] if fr == "800" else {"prev": 0.0, "real": 0.0}
        tot = {
            "nivel": 0,
            "rotulo": "TOTAL DAS RECEITAS (IV) = (I + III - II)" if fr == "800" else "TOTAL DAS RECEITAS (IX) = (VII + VIII)",
            "prev": rcorr["prev"] + rcap["prev"] - aporte["prev"],
            "real": rcorr["real"] + rcap["real"] - aporte["real"],
        }
        linhas = [rcorr, seg, res["      Ativo (Segurados)"], res["      Inativo (Segurados)"], res["      Pensionista (Segurados)"],
                  pat, res["      Ativo (Patronal)"], res["      Inativo (Patronal)"], res["      Pensionista (Patronal)"],
                  rpat, res["      Receitas Imobiliárias"], res["      Receitas de Valores Mobiliários"], res["      Outras Receitas Patrimoniais"],
                  rserv, rou] + [res[k] for k in outras_keys] + [
                  rcap, res["      Alienação de Bens, Direitos e Ativos"], res["      Amortização de Empréstimos"],
                  res["      Outras Receitas de Capital"], tot]
        return linhas

    APOS_SUB = ("0101", "0106", "0118", "0151", "0199", "9109", "9115", "9123", "9128", "9201", "9403")
    PENS_SUB = ("0301", "0303", "0305", "0351", "0399", "9110", "9116", "9130", "9136", "9203", "9413")
    COMP_NDS = ("319086", "31909286", "319186")
    CO_RPPS = ("1111", "1121", "1122", "1123", "1124", "1125", "1131", "1132", "1141", "1151")
    EXC_DEMAIS = (
        "319001", "319003", "319086", "319186",
        "31909109", "31909110", "31909115", "31909116", "31909123", "31909128",
        "31909130", "31909136", "31909201", "31909203", "31909286", "31909403", "31909413",
    )

    def _bloco_fundo_desp(fr: str) -> List[dict]:
        def _compl_ok(r: Registro) -> bool:
            return _fr3(r) not in FR_RPPS_4 and (r.compl or "") in CO_RPPS and (r.subfuncao or "").zfill(3) == "272"

        d_apos = _desp_prev(lambda r: (r.nd.startswith("3190") and r.nd[4:8] in APOS_SUB) and (_fr3(r) == fr or _compl_ok(r)))
        d_pens = _desp_prev(lambda r: (r.nd.startswith("3190") and r.nd[4:8] in PENS_SUB) and (_fr3(r) == fr or _compl_ok(r)))
        d_comp = _desp_prev(lambda r: r.nd.startswith(COMP_NDS) and (_fr3(r) == fr or _compl_ok(r)))
        d_demais = _desp_prev(lambda r: r.nd.startswith(("3", "4")) and not _eh_intra_desp(r.nd)
                              and not r.nd.startswith(EXC_DEMAIS) and (_fr3(r) == fr or _compl_ok(r)))
        d_ben = {k: d_apos[k] + d_pens[k] for k in d_apos}
        d_outras = {k: d_comp[k] + d_demais[k] for k in d_comp}
        d_tot = {k: d_ben[k] + d_outras[k] for k in d_ben}
        return [
            {"nivel": 1, "rotulo": "  Benefícios", **d_ben},
            {"nivel": 2, "rotulo": "    Aposentadorias", **d_apos},
            {"nivel": 2, "rotulo": "    Pensões por Morte", **d_pens},
            {"nivel": 1, "rotulo": "  Outras Despesas Previdenciárias", **d_outras},
            {"nivel": 2, "rotulo": "    Compensação Financeira entre os Regimes", **d_comp},
            {"nivel": 2, "rotulo": "    Demais Despesas Previdenciárias", **d_demais},
            {"nivel": 0, "rotulo": f"TOTAL DAS DESPESAS ({'V' if fr == '800' else 'X'})", **d_tot},
        ]

    # Capitalização (800) e Repartição (801)
    rec_cap = _bloco_fundo_rec("800")
    desp_cap = _bloco_fundo_desp("800")
    res_cap = {"nivel": 0, "rotulo": "RESULTADO PREVIDENCIÁRIO - FUNDO EM CAPITALIZAÇÃO (VI) = (IV - V)",
               "prev": rec_cap[-1]["prev"] - desp_cap[-1]["dot"],
               "real": rec_cap[-1]["real"] - desp_cap[-1]["liq"]}

    rec_rep = _bloco_fundo_rec("801")
    desp_rep = _bloco_fundo_desp("801")
    res_rep = {"nivel": 0, "rotulo": "RESULTADO PREVIDENCIÁRIO - FUNDO EM REPARTIÇÃO (XI) = (IX - X)",
               "prev": rec_rep[-1]["prev"] - desp_rep[-1]["dot"],
               "real": rec_rep[-1]["real"] - desp_rep[-1]["liq"]}

    # Aportes (classe 4 ending_balance) e Bens e Direitos (classe 1 ending_balance)
    def _soma_c4(prefs: Tuple[str, ...]) -> float:
        return sum(r.liquido for r in ctx.c4_ref if r.conta.startswith(prefs))

    def _soma_c1(prefs: Tuple[str, ...], fr: Optional[str] = None) -> float:
        return sum(-r.liquido for r in ctx.c1_ref if r.conta.startswith(prefs) and (fr is None or _fr3(r) == fr))

    aportes_cap = [
        {"rotulo": "Plano de Amortização - Contribuição Patronal Suplementar", "valor": _soma_c4(("451320205",))},
        {"rotulo": "Plano de Amortização - Aporte Periódico de Valores Predefinidos", "valor": _soma_c4(("451320202",))},
        {"rotulo": "Outros Aportes para o RPPS", "valor": _soma_c4(("451320206", "451320299", "4513299"))},
        {"rotulo": "Recursos para Cobertura de Déficit Financeiro", "valor": _soma_c4(("451320201",))},
    ]
    aportes_rep = [
        {"rotulo": "Recursos para Cobertura de Insuficiências Financeiras", "valor": _soma_c4(("451320101", "451320199"))},
        {"rotulo": "Recursos para Formação de Reserva", "valor": _soma_c4(("451320102",))},
    ]
    bens_cap = [
        {"rotulo": "Caixa e Equivalentes de Caixa", "valor": _soma_c1(("111110603", "1111153", "111113"), "800")},
        {"rotulo": "Investimentos e Aplicações",
         "valor": _soma_c1(("1144101", "1144102", "1144103", "1144104", "1144105", "1144106", "1144107", "1144199",
                            "1149105", "1149107", "1213109", "1213110", "1213111", "1213112", "1213113", "1213114",
                            "1213115", "1213131", "121319905", "121319907", "1223101", "1223102", "1223105", "1229103"))},
        {"rotulo": "Outros Bens e Direitos",
         "valor": _soma_c1(("112410701", "112410702", "112410703", "112410704", "112410709", "112410711",
                            "1124207", "1124307", "1124407", "1124507", "113610101", "113610201", "1136199",
                            "113620101", "113620102", "113620201", "113620202", "1136204", "1136205", "1136209",
                            "1136299", "11363", "11364", "11365", "121110303", "121110304", "121110309",
                            "121110310", "1211106", "121110313", "121110315", "121119906", "121120601",
                            "121120602", "121120603", "121120604", "121120605", "121120698", "121120699",
                            "1211208", "1211306", "1211406", "1211506", "121140305", "121140306", "121140307",
                            "121140308", "121150305", "121150306", "121150307", "121150308"))},
    ]
    bens_rep = [
        {"rotulo": "Caixa e Equivalentes de Caixa", "valor": _soma_c1(("111110602", "1111151", "111113"), "801")},
        {"rotulo": "Investimentos e Aplicações",
         "valor": _soma_c1(("1144111", "1144112", "1144113", "1144114", "1144115", "1144116", "1144117",
                            "1149106", "1149108", "1213116", "1213117", "1213118", "1213119", "121312",
                            "1213121", "1213122", "121319906", "121319908", "1223103", "1223104", "1229105"))},
        {"rotulo": "Outros Bens e Direitos",
         "valor": _soma_c1(("112410705", "112410706", "112410707", "112410708", "112410710", "112410712",
                            "112910702", "112910704", "113610102", "113610202", "113620103", "113620104",
                            "113620203", "113620204", "113620600", "121110305", "121110306", "121110311",
                            "121110312", "121110314", "121110316", "121119907", "121120606", "121120607",
                            "121120608", "121120609", "121120610", "121120696", "121120697", "121140311",
                            "121140312", "121140313", "121140314"))},
    ]

    # Administração do RPPS (FR 802 + PO 10112 exceto RPPS 800/801/803/804 e exceto FS 272/274)
    p_adm, r_adm = _rec_prev("802", lambda nr: nr.startswith(("1", "7")))
    rec_adm = [
        {"nivel": 1, "rotulo": "  Receitas Correntes", "prev": p_adm, "real": r_adm},
        {"nivel": 0, "rotulo": "TOTAL DAS RECEITAS DA ADMINISTRAÇÃO RPPS (XII)", "prev": p_adm, "real": r_adm},
    ]
    EXC_ADM_31 = EXC_DEMAIS + (
        "31909112", "31909113", "31909118", "31909119", "31909124", "31909129", "31909131", "31909137",
        "31909291", "31909294", "31909404", "31909406",
    )

    def _adm_po_ok(r: Registro) -> bool:
        return (_fr3(r) not in FR_RPPS_4 and (r.po or "").startswith("10112")
                and not (r.compl or "").strip() and (r.subfuncao or "").zfill(3) not in ("272", "274"))

    d_adm_pes = _desp_prev(lambda r: r.nd.startswith("31") and not r.nd.startswith(EXC_ADM_31)
                           and (_fr3(r) == "802" or _adm_po_ok(r)))
    d_adm_odc = _desp_prev(lambda r: r.nd.startswith(("32", "33"))
                           and (_fr3(r) == "802" or _adm_po_ok(r)))
    d_adm_corr = {k: d_adm_pes[k] + d_adm_odc[k] for k in d_adm_pes}
    d_adm_cap = _desp_prev(lambda r: r.nd.startswith("4") and not _eh_intra_desp(r.nd)
                           and (_fr3(r) == "802" or _adm_po_ok(r)))
    d_adm_tot = {k: d_adm_corr[k] + d_adm_cap[k] for k in d_adm_corr}
    desp_adm = [
        {"nivel": 1, "rotulo": "  Despesas Correntes (XIII)", **d_adm_corr},
        {"nivel": 2, "rotulo": "    Pessoal e Encargos Sociais", **d_adm_pes},
        {"nivel": 2, "rotulo": "    Demais Despesas Correntes", **d_adm_odc},
        {"nivel": 1, "rotulo": "  Despesas de Capital (XIV)", **d_adm_cap},
        {"nivel": 0, "rotulo": "TOTAL DAS DESPESAS DA ADMINISTRAÇÃO RPPS (XV) = (XIII + XIV)", **d_adm_tot},
    ]
    res_adm = {"nivel": 0, "rotulo": "RESULTADO DA ADMINISTRAÇÃO RPPS (XVI) = (XII - XV)",
               "prev": p_adm - d_adm_tot["dot"], "real": r_adm - d_adm_tot["liq"]}
    bens_adm = [
        {"rotulo": "Caixa e Equivalentes de Caixa", "valor": _soma_c1(("111110604", "1111152", "111113"), "802")},
        {"rotulo": "Investimentos e Aplicações", "valor": _soma_c1(("1144130", "1149109", "121313", "121319909"))},
    ]

    # Benefícios Mantidos pelo Tesouro (FR 804 + complementar FS 274)
    p_tes, r_tes = _rec_prev("804", lambda nr: nr.startswith(("1219501", "1219509", "7219501", "7219509")))
    rec_tes = [
        {"nivel": 1, "rotulo": "  Contribuições dos Servidores", "prev": p_tes, "real": r_tes},
        {"nivel": 0, "rotulo": "TOTAL DAS RECEITAS (BENEFÍCIOS MANTIDOS PELO TESOURO) (XVII)", "prev": p_tes, "real": r_tes},
    ]
    def _tes_compl_ok(r: Registro) -> bool:
        return _fr3(r) not in FR_RPPS_4 and not (r.compl or "").strip() and (r.subfuncao or "").zfill(3) == "274"
    d_tes_apos = _desp_prev(lambda r: r.nd.startswith("3190") and r.nd[4:8] in APOS_SUB and (_fr3(r) == "804" or _tes_compl_ok(r)))
    d_tes_pens = _desp_prev(lambda r: r.nd.startswith("3190") and r.nd[4:8] in PENS_SUB and (_fr3(r) == "804" or _tes_compl_ok(r)))
    d_tes_outr = _desp_prev(lambda r: r.nd.startswith(("3", "4")) and not _eh_intra_desp(r.nd)
                            and not r.nd.startswith(EXC_DEMAIS) and (_fr3(r) == "804" or _tes_compl_ok(r)))
    d_tes_tot = {k: d_tes_apos[k] + d_tes_pens[k] + d_tes_outr[k] for k in d_tes_apos}
    desp_tes = [
        {"nivel": 1, "rotulo": "  Aposentadorias", **d_tes_apos},
        {"nivel": 1, "rotulo": "  Pensões", **d_tes_pens},
        {"nivel": 1, "rotulo": "  Outras Despesas Previdenciárias", **d_tes_outr},
        {"nivel": 0, "rotulo": "TOTAL DAS DESPESAS (BENEFÍCIOS MANTIDOS PELO TESOURO) (XVIII)", **d_tes_tot},
    ]
    res_tes = {"nivel": 0, "rotulo": "RESULTADO DOS BENEFÍCIOS MANTIDOS PELO TESOURO (XIX) = (XVII - XVIII)",
               "prev": p_tes - d_tes_tot["dot"], "real": r_tes - d_tes_tot["liq"]}

    # Militares (FR 803 + complementar CO=2211 e FS=274)
    p_ma, r_ma = _rec_prev("803", lambda nr: nr.startswith(("1215521", "1215531", "1215534", "1215541", "7215521", "7215531", "7215534", "7215541")))
    p_mi, r_mi = _rec_prev("803", lambda nr: nr.startswith(("1215522", "1215532", "1215535", "1215542", "7215522", "7215532", "7215535", "7215542")))
    p_mp, r_mp = _rec_prev("803", lambda nr: nr.startswith(("1215523", "1215533", "1215536", "1215543", "7215523", "7215533", "7215536", "7215543")))
    rec_mil = [
        {"nivel": 1, "rotulo": "  Contribuição sobre a remuneração dos militares ativos", "prev": p_ma, "real": r_ma},
        {"nivel": 1, "rotulo": "  Contribuição sobre a remuneração dos militares inativos", "prev": p_mi, "real": r_mi},
        {"nivel": 1, "rotulo": "  Contribuição sobre a remuneração dos pensionistas", "prev": p_mp, "real": r_mp},
        {"nivel": 0, "rotulo": "TOTAL DAS CONTRIBUIÇÕES DOS MILITARES (XX)", "prev": p_ma + p_mi + p_mp, "real": r_ma + r_mi + r_mp},
    ]
    INAT_MIL_NDS = ("31900121", "31900123", "31900126", "31900152", "31900189",
                    "31909112", "31909118", "31909124", "31909129", "31909201",
                    "31909291", "31909294", "31909404")
    PENS_MIL_SUB = ("0302", "0304", "0308", "0352", "0389", "9113", "9119", "9131", "9137", "9203", "9406")
    EXC_MIL_DEMAIS = INAT_MIL_NDS + (
        "319001", "319003", "319086", "319186",
        "31909113", "31909119", "31909131", "31909137", "31909203", "31909286", "31909406",
    )
    def _mil_compl_ok(r: Registro) -> bool:
        return _fr3(r) not in FR_RPPS_4 and (r.compl or "") == "2211" and (r.subfuncao or "").zfill(3) == "274"
    d_mil_inat = _desp_prev(lambda r: r.nd.startswith(INAT_MIL_NDS) and (_fr3(r) == "803" or _mil_compl_ok(r)))
    d_mil_pens = _desp_prev(lambda r: r.nd.startswith("3190") and r.nd[4:8] in PENS_MIL_SUB and (_fr3(r) == "803" or _mil_compl_ok(r)))
    d_mil_comp = _desp_prev(lambda r: r.nd.startswith(COMP_NDS) and (_fr3(r) == "803" or _mil_compl_ok(r)))
    d_mil_outr = _desp_prev(lambda r: r.nd.startswith("3") and not _eh_intra_desp(r.nd)
                            and not r.nd.startswith(EXC_MIL_DEMAIS) and (_fr3(r) == "803" or _mil_compl_ok(r)))
    d_mil_tot = {k: d_mil_inat[k] + d_mil_pens[k] + d_mil_comp[k] + d_mil_outr[k] for k in d_mil_inat}
    desp_mil = [
        {"nivel": 1, "rotulo": "  Inatividade", **d_mil_inat},
        {"nivel": 1, "rotulo": "  Pensões", **d_mil_pens},
        {"nivel": 1, "rotulo": "  Compensação Financeira entre os Regimes", **d_mil_comp},
        {"nivel": 1, "rotulo": "  Outras Despesas Correntes", **d_mil_outr},
        {"nivel": 0, "rotulo": "TOTAL DAS DESPESAS COM INATIVOS E PENSIONISTAS MILITARES (XXI)", **d_mil_tot},
    ]
    res_mil = {"nivel": 0, "rotulo": "RESULTADO ASSOCIADO ÀS PENSÕES E AOS INATIVOS MILITARES (XXII) = (XX - XXI)",
               "prev": rec_mil[-1]["prev"] - d_mil_tot["dot"], "real": rec_mil[-1]["real"] - d_mil_tot["liq"]}

    return {
        "capitalizacao": {"receitas": rec_cap, "despesas": desp_cap, "resultado": res_cap, "aportes": aportes_cap, "bens": bens_cap},
        "reparticao": {"receitas": rec_rep, "despesas": desp_rep, "resultado": res_rep, "aportes": aportes_rep, "bens": bens_rep},
        "administracao": {"receitas": rec_adm, "despesas": desp_adm, "resultado": res_adm, "bens": bens_adm},
        "tesouro": {"receitas": rec_tes, "despesas": desp_tes, "resultado": res_tes},
        "militares": {"receitas": rec_mil, "despesas": desp_mil, "resultado": res_mil},
        "totais_simples": {
            "rpps_receitas": rec_cap[-1]["real"] + rec_rep[-1]["real"],
            "rpps_despesas": desp_cap[-1]["liq"] + desp_rep[-1]["liq"],
            "mil_receitas": rec_mil[-1]["real"],
            "mil_despesas": desp_mil[-1]["liq"],
        },
    }


# ==============================================================================
# ANEXO 06 — RESULTADOS PRIMÁRIO E NOMINAL (ACIMA E ABAIXO DA LINHA)
# ==============================================================================
def _apurar_anexo6(ctx: ContextoMSC) -> dict:
    # ---- ACIMA DA LINHA ----
    def _rec_a6(pred) -> Tuple[float, float]:
        prev = real = 0.0
        for r in ctx.c5_ref:
            if r.conta.startswith(("5211", "5212")) and r.receita and pred(r):
                prev -= r.liquido
        for r in ctx.c6_ref:
            if r.conta.startswith(("6212", "6213")) and r.receita and pred(r):
                real += r.liquido
        return prev, real

    def _desp_a6(pred) -> Dict[str, float]:
        dot = emp = liq = pag = rpp = rpl = rppg = 0.0
        for r in ctx.c5_ref:
            if r.conta.startswith(("52211", "52212", "52219")) and pred(r):
                dot -= r.liquido
        for r in ctx.c6_ref:
            if not pred(r):
                continue
            c = r.conta
            if c.startswith("62213"):
                emp += r.liquido
            if c in LIQ_CONTAS:
                liq += r.liquido
            if c == CONTA_PAGA:
                pag += r.liquido
            if c.startswith("6322"):
                rpp += r.liquido
            if c.startswith(("6313", "6314")):
                rpl += r.liquido
            if c.startswith("6314"):
                rppg += r.liquido
        return {"dot": dot, "emp": emp, "liq": liq, "pag": pag, "rpp_pagos": rpp, "rp_liq": rpl, "rp_pagos": rppg}

    def _exc_rpps(r: Registro) -> bool:
        return _fr3(r) not in FR_RPPS_3

    def _com_rpps(r: Registro) -> bool:
        return _fr3(r) in FR_RPPS_3

    APL_FIN = ("132101", "132102", "132103", "132104", "132105", "132999",
               "732101", "732102", "732103", "732104", "732105", "732999")
    OUT_FIN = ("164101", "164103", "1922012", "1922064", "1922142", "1944", "199911", "1999993",
               "764101", "764103", "7922012", "7922064", "7922142", "7944", "799911", "7999993")
    CONV_CAP = ("2414", "2422", "2432", "244150", "244151", "8414", "8422", "8432", "844150", "844151")

    r_icms = _rec_a6(lambda r: r.receita.startswith(("1114501", "1114502", "7114501", "7114502")))
    r_ipva = _rec_a6(lambda r: r.receita.startswith(("111251", "711251")))
    r_itcd = _rec_a6(lambda r: r.receita.startswith(("111252", "711252")))
    r_irrf = _rec_a6(lambda r: r.receita.startswith(("111303", "711303")) and _exc_rpps(r))
    r_imp_out = _rec_a6(lambda r: r.receita.startswith(("11", "71")) and not r.receita.startswith(("1114501", "1114502", "111251", "111252", "111303", "7114501", "7114502", "711251", "711252", "711303")))
    r_imp = (r_icms[0] + r_ipva[0] + r_itcd[0] + r_irrf[0] + r_imp_out[0],
             r_icms[1] + r_ipva[1] + r_itcd[1] + r_irrf[1] + r_imp_out[1])
    r_contrib = _rec_a6(lambda r: r.receita.startswith(("12", "72")) and _exc_rpps(r))
    r_apl = _rec_a6(lambda r: r.receita.startswith(APL_FIN) and _exc_rpps(r))
    r_pat_out = _rec_a6(lambda r: r.receita.startswith(("13", "73")) and not r.receita.startswith(APL_FIN) and _exc_rpps(r))
    r_pat = (r_apl[0] + r_pat_out[0], r_apl[1] + r_pat_out[1])
    r_fpe = _rec_a6(lambda r: r.receita.startswith(("171150", "771150")))
    r_lc61 = _rec_a6(lambda r: r.receita.startswith(("171153", "771153")))
    r_fundeb = _rec_a6(lambda r: r.receita.startswith(("1715", "1751", "7715", "7751")))
    r_tr_out = _rec_a6(lambda r: r.receita.startswith(("17", "77")) and not r.receita.startswith(("171150", "171153", "1715", "1751", "771150", "771153", "7715", "7751")) and _exc_rpps(r))
    r_tr = (r_fpe[0] + r_lc61[0] + r_fundeb[0] + r_tr_out[0], r_fpe[1] + r_lc61[1] + r_fundeb[1] + r_tr_out[1])
    r_ofin = _rec_a6(lambda r: r.receita.startswith(OUT_FIN) and _exc_rpps(r))
    r_rest = _rec_a6(lambda r: r.receita.startswith(("14", "15", "16", "19", "74", "75", "76", "79")) and not r.receita.startswith(OUT_FIN) and _exc_rpps(r))
    r_dem = (r_ofin[0] + r_rest[0], r_ofin[1] + r_rest[1])

    r_i = (r_imp[0] + r_contrib[0] + r_pat[0] + r_tr[0] + r_dem[0],
           r_imp[1] + r_contrib[1] + r_pat[1] + r_tr[1] + r_dem[1])
    r_iv = (r_i[0] - r_apl[0] - r_ofin[0], r_i[1] - r_apl[1] - r_ofin[1])
    r_v = _rec_a6(lambda r: r.receita.startswith(("11", "12", "13", "14", "15", "16", "17", "19", "71", "72", "73", "74", "75", "76", "77", "79"))
                  and not r.receita.startswith(APL_FIN + OUT_FIN) and _com_rpps(r))
    r_vi = _rec_a6(lambda r: r.receita.startswith(APL_FIN + OUT_FIN) and _com_rpps(r))

    # Capital
    r_viii = _rec_a6(lambda r: r.receita.startswith(("21", "81")) and _exc_rpps(r))
    r_ix = _rec_a6(lambda r: r.receita.startswith(("23", "83")) and _exc_rpps(r))
    r_x = _rec_a6(lambda r: r.receita.startswith(("221101", "821101")) and _exc_rpps(r))
    r_xi = _rec_a6(lambda r: r.receita.startswith(("221102", "821102")) and _exc_rpps(r))
    r_al_out = _rec_a6(lambda r: r.receita.startswith(("22", "82")) and not r.receita.startswith(("221101", "221102", "821101", "821102")) and _exc_rpps(r))
    r_al = (r_x[0] + r_xi[0] + r_al_out[0], r_x[1] + r_xi[1] + r_al_out[1])
    r_conv = _rec_a6(lambda r: r.receita.startswith(CONV_CAP) and _exc_rpps(r))
    r_tc_out = _rec_a6(lambda r: r.receita.startswith(("24", "84")) and not r.receita.startswith(CONV_CAP) and _exc_rpps(r))
    r_tc = (r_conv[0] + r_tc_out[0], r_conv[1] + r_tc_out[1])
    r_xii = _rec_a6(lambda r: r.receita.startswith(("292", "293", "294", "892", "893", "894")) and _exc_rpps(r))
    r_oc_prim = _rec_a6(lambda r: r.receita.startswith(("291", "299", "891", "899")) and _exc_rpps(r))
    r_oc = (r_xii[0] + r_oc_prim[0], r_xii[1] + r_oc_prim[1])

    r_vii = (r_viii[0] + r_ix[0] + r_al[0] + r_tc[0] + r_oc[0],
             r_viii[1] + r_ix[1] + r_al[1] + r_tc[1] + r_oc[1])
    r_xiii = (r_vii[0] - r_viii[0] - r_ix[0] - r_x[0] - r_xi[0] - r_xii[0],
              r_vii[1] - r_viii[1] - r_ix[1] - r_x[1] - r_xi[1] - r_xii[1])
    r_xiv = _rec_a6(lambda r: r.receita.startswith(("22", "24", "291", "299", "82", "84", "891", "899"))
                    and not r.receita.startswith(("221101", "221102", "821101", "821102")) and _com_rpps(r))
    r_xv = _rec_a6(lambda r: r.receita.startswith(("21", "23", "221101", "221102", "292", "293", "294", "81", "83", "821101", "821102", "892", "893", "894"))
                   and _com_rpps(r))
    r_xvi = (r_iv[0] + r_v[0] + r_xiii[0] + r_xiv[0], r_iv[1] + r_v[1] + r_xiii[1] + r_xiv[1])
    r_xvii = (r_iv[0] + r_xiii[0], r_iv[1] + r_xiii[1])

    # Despesas Primárias
    d_pes = _desp_a6(lambda r: r.nd.startswith("31") and _exc_rpps(r))
    d_xix = _desp_a6(lambda r: r.nd.startswith("32") and _exc_rpps(r))
    d_tr_mun = _desp_a6(lambda r: r.nd.startswith("334081") and _exc_rpps(r))
    d_dc_dem = _desp_a6(lambda r: r.nd.startswith("33") and not r.nd.startswith("334081") and _exc_rpps(r))
    d_odc = {k: d_tr_mun[k] + d_dc_dem[k] for k in d_tr_mun}
    d_xviii = {k: d_pes[k] + d_xix[k] + d_odc[k] for k in d_pes}
    d_xx = {k: d_xviii[k] - d_xix[k] for k in d_xviii}
    d_xxi = _desp_a6(lambda r: r.nd.startswith(("31", "33")) and _com_rpps(r))
    d_xxii = _desp_a6(lambda r: r.nd.startswith("32") and _com_rpps(r))

    d_inv = _desp_a6(lambda r: r.nd.startswith("44") and _exc_rpps(r))
    d_xxiv = _desp_a6(lambda r: (r.nd.startswith("45") and r.nd[4:6] == "66" or r.nd.startswith("45909266")) and _exc_rpps(r))
    d_xxv = _desp_a6(lambda r: (r.nd.startswith("45") and r.nd[4:6] == "64" or r.nd.startswith("45909264")) and _exc_rpps(r))
    d_xxvi = _desp_a6(lambda r: (r.nd.startswith("45") and r.nd[4:6] == "63" or r.nd.startswith("45909263")) and _exc_rpps(r))
    DEA_EX = ("45909263", "45909264", "45909266")
    d_inv_dem = _desp_a6(lambda r: r.nd.startswith("45") and r.nd[4:6] not in ("63", "64", "66") and not r.nd.startswith(DEA_EX) and _exc_rpps(r))
    d_invs = {k: d_xxiv[k] + d_xxv[k] + d_xxvi[k] + d_inv_dem[k] for k in d_xxiv}
    d_xxvii = _desp_a6(lambda r: r.nd.startswith("46") and _exc_rpps(r))
    d_xxiii = {k: d_inv[k] + d_invs[k] + d_xxvii[k] for k in d_inv}
    d_xxviii = {k: d_xxiii[k] - d_xxiv[k] - d_xxv[k] - d_xxvi[k] - d_xxvii[k] for k in d_xxiii}
    d_xxix = _desp_a6(lambda r: r.nd.startswith("99") and (r.subfuncao or "").zfill(3) == "999")
    for k in ("emp", "liq", "pag", "rpp_pagos", "rp_liq", "rp_pagos"):
        d_xxix[k] = 0.0
    d_xxx = _desp_a6(lambda r: (r.nd.startswith("44") or (r.nd.startswith("45") and r.nd[4:6] not in ("63", "64", "66") and not r.nd.startswith(DEA_EX))) and _com_rpps(r))
    d_xxxi = _desp_a6(lambda r: (r.nd.startswith("46") or (r.nd.startswith("45") and (r.nd[4:6] in ("63", "64", "66") or r.nd.startswith(DEA_EX)))) and _com_rpps(r))

    d_xxxii = {k: d_xx[k] + d_xxi[k] + d_xxviii[k] + d_xxix[k] + d_xxx[k] for k in d_xx}
    d_xxxiii = {k: d_xx[k] + d_xxviii[k] + d_xxix[k] for k in d_xx}

    rp_com_rpps = r_xvi[1] - (d_xxxii["pag"] + d_xxxii["rpp_pagos"] + d_xxxii["rp_pagos"])
    rp_sem_rpps = r_xvii[1] - (d_xxxiii["pag"] + d_xxxiii["rpp_pagos"] + d_xxxiii["rp_pagos"])

    # Juros Nominais (XXXVI ativos, XXXVII passivos)
    JUROS_ATIVOS = (
        "4411199", "44113", "44114", "44115", "44121", "44123", "44124", "44125",
        "44131", "44133", "44134", "44135", "44141", "44211", "44213", "44214", "44215",
        "44221", "44261", "44263", "44264", "44265", "4431101", "4431199", "4431301",
        "4431401", "4431501", "4432101", "4433101", "4433199", "4433301", "4433401",
        "4433501", "4434101", "4435101", "4435301", "4435401", "4435501", "443910170",
        "443930170", "443930171", "44511", "44521", "44611", "44613", "44614", "44615",
        "44621", "44623", "44624", "44625",
    )
    JUROS_PASSIVOS = (
        "34111", "34113", "34114", "34115", "34121", "34131", "34133", "34134", "34135",
        "34141", "34181", "34183", "34184", "34185", "34191", "34211", "34213", "34214",
        "34215", "34221", "3425202", "34261", "34263", "34264", "34265", "3431101",
        "3431301", "3431401", "3431501", "3432101", "3433101", "3433301", "3433401",
        "3433501", "3434101", "3435101", "3435301", "3435401", "3435501", "343910170",
        "343930170", "343930171", "34511", "34521", "34611", "34613", "34614", "34615",
        "34911", "34913", "34914", "34915",
    )
    PO_EXC_RPPS = ("10112", "10122", "10132")
    juros_ativos = sum(r.liquido for r in ctx.c4_ref if r.conta.startswith(JUROS_ATIVOS) and not (r.po or "").startswith(PO_EXC_RPPS))
    juros_passivos = sum(-r.liquido for r in ctx.c3_ref if r.conta.startswith(JUROS_PASSIVOS) and not (r.po or "").startswith(PO_EXC_RPPS))
    res_nom_acima = rp_sem_rpps + (juros_ativos - juros_passivos)

    # ---- ABAIXO DA LINHA ----
    DC_CONTAS = (
        "1135108", "2121101", "2121301", "2121401", "2121501", "2122101", "21841", "21843", "21844", "21845",
        "2221101", "2221301", "2221401", "2221501", "2222101", "22831", "22833", "22834", "22835",
        "212110201", "212110298", "2121103", "212130201", "212130298", "2121399", "212140201", "212140298",
        "2121403", "212150201", "212150298", "2121503", "2125101", "2125102", "212530199", "212530299",
        "2125401", "2125402", "2125501", "2125502", "2128101", "212830101", "212830199", "2128401",
        "2221102", "2221103", "2221302", "2221399", "2221402", "2221403", "2221502", "2221503",
        "2225101", "2225102", "22253", "22254", "22255", "2228101", "2228301", "2228401", "2228501",
        "2122102", "2122103", "2126101", "2126102", "2129101", "2222102", "2222103", "2226101", "2226102", "2229101",
        "2121304", "2121305", "212530101", "212530201", "2221304", "2221305",
        "2123101", "2123102", "2123301", "2123302", "2123401", "2123402", "21235",
        "2125103", "2125104", "2125303", "2125304", "2125403", "2125404", "2125503", "2125504",
        "2128102", "2128302", "2128402", "21285", "213110102", "213110302", "213210102", "213210202",
        "22231", "22233", "22234", "22235", "2225103", "2225104", "2228102", "2228302", "2228402", "2228502",
        "223110102", "223111002", "223210102", "223210202", "21241", "2126103", "2126104", "2129102",
        "22241", "2226103", "2226104", "2229102", "2141112", "2141312", "2142103", "2142403", "2143103",
        "2143503", "2241102", "2241302", "2242101", "2242401", "2243101", "2243501",
        "211410102", "2114106", "2114202", "211430102", "2114306", "2114406", "2114506",
        "2214101", "2214201", "2214202", "221430101", "2114107", "2114307", "2214102", "2214302",
        "2114109", "2214103", "213110103", "213110303", "213210103", "213210203", "223110103",
        "223111003", "223210103", "223210203", "21811", "21813", "21814", "21815",
        "22811", "22813", "22814", "22815", "211110402", "211110502", "2111107",
        "211210402", "211210502", "2112107", "211310302", "211310402", "213110502",
        "213110602", "213110702", "213110802", "2131111", "221110302", "221110402",
        "2211107", "221210202", "221210302", "221310202", "221310302", "223110402",
        "223110502", "223110602", "223110702", "2231111", "8537", "86321", "86322",
        "218910105", "218910108", "218930105", "218940105", "218950105",
        "22821", "22823", "22824", "22825",
    )
    CAIXA_BRUTA = (
        "1111101", "1111102", "1111106", "1111107", "1111119", "1111130",
        "1111150", "1111151", "1111152", "1111153", "1112101", "1112102", "1112103", "11131",
    )
    DEPOSITOS_CONTAS = ("21881", "21883", "21884", "21885", "22881", "22883", "22884", "22885")
    HAVERES_CONTAS = (
        "1124101", "1124102", "1124103", "1124199", "1124301", "1124302", "1124303", "1124399",
        "1124401", "1124402", "1124403", "1124499", "1124501", "1124502", "1124503", "1124599",
        "1129103", "1129303", "1129403", "1129503", "1141101", "1141102", "1141103", "1141104",
        "1141105", "1141199", "1142", "1143", "1149101", "1149102", "1149103", "1149104", "1149199",
        "121110301", "121110302", "121110307", "121110308", "121110399", "1211197", "121119903", "121119999",
        "1211303", "1211397", "121139903", "121139999", "121140301", "121140302", "121140303", "121140304",
        "121140399", "1211497", "121149903", "121149999", "121150301", "121150302", "121150303", "121150304",
        "121150399", "1211597", "121159903", "121159999", "1213101", "1213102", "1213103", "1213104",
        "1213198", "1213199",
    )

    def _abaixo_periodo(c1: List[Registro], c2: List[Registro], c6: List[Registro], c8: List[Registro]) -> dict:
        dc = 0.0
        for r in c1:
            if r.conta.startswith("1135108") and not (r.po or "").startswith(PO_EXC_RPPS):
                dc += r.liquido  # Ativo devedor (garantia precatórios) entra com +r.liquido na lista credora da DC (deduz dívida)
        for r in c2:
            if r.conta.startswith(DC_CONTAS) and not (r.po or "").startswith(PO_EXC_RPPS):
                dc += r.liquido
        for r in c8:
            if r.conta.startswith(("8537", "86321", "86322")) and not (r.po or "").startswith(PO_EXC_RPPS):
                dc += r.liquido

        caixa_bruta = sum(-r.liquido for r in c1 if r.conta.startswith(CAIXA_BRUTA) and _exc_rpps(r))
        rpp = sum(r.liquido for r in c6
                  if r.conta.startswith(("6221307", "6313", "6321"))
                  and (r.nd or "").startswith(("31", "33", "44", "45"))
                  and _exc_rpps(r))
        dep = sum(r.liquido for r in c2 if r.conta.startswith(DEPOSITOS_CONTAS) and _exc_rpps(r))
        disp_liq = caixa_bruta - rpp - dep
        haveres = sum(-r.liquido for r in c1 if r.conta.startswith(HAVERES_CONTAS) and not (r.po or "").startswith(PO_EXC_RPPS))
        deducoes = disp_liq + haveres
        dcl = dc - deducoes
        return {
            "dc": dc, "deducoes": deducoes, "disp_liq": disp_liq,
            "caixa_bruta": caixa_bruta, "rpp": rpp, "dep": dep,
            "haveres": haveres, "dcl": dcl,
        }

    ab_ant = _abaixo_periodo(ctx.c1_ant, ctx.c2_ant, ctx.c6_ant, ctx.c8_ant)
    ab_atu = _abaixo_periodo(ctx.c1_ref, ctx.c2_ref, ctx.c6_ref, ctx.c8_ref)
    res_nom_abaixo = ab_ant["dcl"] - ab_atu["dcl"]

    VAR_CAMB = (
        "3431102", "3431302", "3431402", "3431502", "3432102", "3433102", "3433402",
        "3434102", "3435102", "3435302", "3435402", "3435502",
        "4431102", "4431302", "4431402", "4431502", "4432102", "4433102", "4433302",
        "4433402", "4433502", "4434102", "4435102", "4435302", "4435402", "4435502",
    )
    var_rpp = ab_atu["rpp"] - ab_ant["rpp"]
    rec_alien_perm = r_xi[1]
    var_cambial = (
        sum(r.liquido for r in ctx.c4_ref if r.conta.startswith(VAR_CAMB) and r.conta.startswith("4"))
        - sum(-r.liquido for r in ctx.c3_ref if r.conta.startswith(VAR_CAMB) and r.conta.startswith("3"))
    )
    res_nom_ajust = res_nom_abaixo + (var_rpp - rec_alien_perm - var_cambial)
    res_prim_abaixo = res_nom_ajust - (juros_ativos - juros_passivos)

    # Informações adicionais
    rec_999 = sum(-r.liquido for r in ctx.c5_ref if r.conta.startswith(("5211", "5212")) and (r.receita or "").startswith("999"))
    sup_fin = sum(-r.liquido for r in ctx.c5_ref if r.conta.startswith("5221301"))
    res_rpps_orc = sum(-r.liquido for r in ctx.c5_ref
                       if r.conta.startswith(("52211", "52212", "52219"))
                       and (r.nd or "").startswith("99") and (r.subfuncao or "").zfill(3) == "997")

    def _rec_row(niv: int, rot: str, par: Tuple[float, float]) -> dict:
        return {"nivel": niv, "rotulo": rot, "prev": par[0], "real": par[1]}

    def _desp_row(niv: int, rot: str, d: dict) -> dict:
        return {"nivel": niv, "rotulo": rot, **d}

    receitas_a6 = [
        _rec_row(0, "RECEITAS CORRENTES (EXCETO FONTES RPPS) (I)", r_i),
        _rec_row(1, "  Impostos, Taxas e Contribuições de Melhoria", r_imp),
        _rec_row(2, "    ICMS", r_icms),
        _rec_row(2, "    IPVA", r_ipva),
        _rec_row(2, "    ITCD", r_itcd),
        _rec_row(2, "    IRRF", r_irrf),
        _rec_row(2, "    Outros Impostos, Taxas e Contribuições de Melhoria", r_imp_out),
        _rec_row(1, "  Contribuições", r_contrib),
        _rec_row(1, "  Receita Patrimonial", r_pat),
        _rec_row(2, "    Aplicações Financeiras (II)", r_apl),
        _rec_row(2, "    Outras Receitas Patrimoniais", r_pat_out),
        _rec_row(1, "  Transferências Correntes", r_tr),
        _rec_row(2, "    Cota-Parte do FPE", r_fpe),
        _rec_row(2, "    Transferências da LC 61/1989", r_lc61),
        _rec_row(2, "    Transferências do FUNDEB", r_fundeb),
        _rec_row(2, "    Outras Transferências Correntes", r_tr_out),
        _rec_row(1, "  Demais Receitas Correntes", r_dem),
        _rec_row(2, "    Outras Receitas Financeiras (III)", r_ofin),
        _rec_row(2, "    Receitas Correntes Restantes", r_rest),
        _rec_row(0, "RECEITAS PRIMÁRIAS CORRENTES (EXCETO FONTES RPPS) (IV) = [I - (II + III)]", r_iv),
        _rec_row(0, "RECEITAS PRIMÁRIAS CORRENTES (COM FONTES RPPS) (V)", r_v),
        _rec_row(0, "RECEITAS NÃO PRIMÁRIAS CORRENTES (COM FONTES RPPS) (VI)", r_vi),
        _rec_row(0, "RECEITAS DE CAPITAL (EXCETO FONTES RPPS) (VII)", r_vii),
        _rec_row(1, "  Operações de Crédito (VIII)", r_viii),
        _rec_row(1, "  Amortização de Empréstimos (IX)", r_ix),
        _rec_row(1, "  Alienação de Bens", r_al),
        _rec_row(2, "    Receitas de Alienação de Investimentos Temporários (X)", r_x),
        _rec_row(2, "    Receitas de Alienação de Investimentos Permanentes (XI)", r_xi),
        _rec_row(2, "    Outras Alienações de Bens", r_al_out),
        _rec_row(1, "  Transferências de Capital", r_tc),
        _rec_row(2, "    Convênios", r_conv),
        _rec_row(2, "    Outras Transferências de Capital", r_tc_out),
        _rec_row(1, "  Outras Receitas de Capital", r_oc),
        _rec_row(2, "    Outras Receitas de Capital Não Primárias (XII)", r_xii),
        _rec_row(2, "    Outras Receitas de Capital Primárias", r_oc_prim),
        _rec_row(0, "RECEITAS PRIMÁRIAS DE CAPITAL (EXCETO FONTES RPPS) (XIII) = [VII - (VIII + IX + X + XI + XII)]", r_xiii),
        _rec_row(0, "RECEITAS PRIMÁRIAS DE CAPITAL (COM FONTES RPPS) (XIV)", r_xiv),
        _rec_row(0, "RECEITAS NÃO PRIMÁRIAS DE CAPITAL (COM FONTES RPPS) (XV)", r_xv),
        _rec_row(0, "RECEITA PRIMÁRIA TOTAL (XVI) = (IV + V + XIII + XIV)", r_xvi),
        _rec_row(0, "RECEITA PRIMÁRIA TOTAL (EXCETO FONTES RPPS) (XVII) = (IV + XIII)", r_xvii),
    ]

    despesas_a6 = [
        _desp_row(0, "DESPESAS CORRENTES (EXCETO FONTES RPPS) (XVIII)", d_xviii),
        _desp_row(1, "  Pessoal e Encargos Sociais", d_pes),
        _desp_row(1, "  Juros e Encargos da Dívida (XIX)", d_xix),
        _desp_row(1, "  Outras Despesas Correntes", d_odc),
        _desp_row(2, "    Transferências Constitucionais e Legais", d_tr_mun),
        _desp_row(2, "    Demais Despesas Correntes", d_dc_dem),
        _desp_row(0, "DESPESAS PRIMÁRIAS CORRENTES (EXCETO FONTES RPPS) (XX) = (XVIII - XIX)", d_xx),
        _desp_row(0, "DESPESAS PRIMÁRIAS CORRENTES (COM FONTES RPPS) (XXI)", d_xxi),
        _desp_row(0, "DESPESAS NÃO PRIMÁRIAS CORRENTES (COM FONTES RPPS) (XXII)", d_xxii),
        _desp_row(0, "DESPESAS DE CAPITAL (EXCETO FONTES RPPS) (XXIII)", d_xxiii),
        _desp_row(1, "  Investimentos", d_inv),
        _desp_row(1, "  Inversões Financeiras", d_invs),
        _desp_row(2, "    Concessão de Empréstimos e Financiamentos (XXIV)", d_xxiv),
        _desp_row(2, "    Aquisição de Título de Capital já Integralizado (XXV)", d_xxv),
        _desp_row(2, "    Aquisição de Título de Crédito (XXVI)", d_xxvi),
        _desp_row(2, "    Demais Inversões Financeiras", d_inv_dem),
        _desp_row(1, "  Amortização da Dívida (XXVII)", d_xxvii),
        _desp_row(0, "DESPESAS PRIMÁRIAS DE CAPITAL (EXCETO FONTES RPPS) (XXVIII) = [XXIII - (XXIV + XXV + XXVI + XXVII)]", d_xxviii),
        _desp_row(0, "RESERVA DE CONTINGÊNCIA (XXIX)", d_xxix),
        _desp_row(0, "DESPESAS PRIMÁRIAS DE CAPITAL (COM FONTES RPPS) (XXX)", d_xxx),
        _desp_row(0, "DESPESAS NÃO PRIMÁRIAS DE CAPITAL (COM FONTES RPPS) (XXXI)", d_xxxi),
        _desp_row(0, "DESPESA PRIMÁRIA TOTAL (XXXII) = (XX + XXI + XXVIII + XXIX + XXX)", d_xxxii),
        _desp_row(0, "DESPESA PRIMÁRIA TOTAL (EXCETO FONTES RPPS) (XXXIII) = (XX + XXVIII + XXIX)", d_xxxiii),
    ]

    return {
        "receitas": receitas_a6,
        "despesas": despesas_a6,
        "resultados_acima": {
            "rp_com_rpps": rp_com_rpps,
            "rp_sem_rpps": rp_sem_rpps,
            "juros_ativos": juros_ativos,
            "juros_passivos": juros_passivos,
            "res_nom_acima": res_nom_acima,
        },
        "abaixo": {
            "ant": ab_ant,
            "atu": ab_atu,
            "res_nom_abaixo": res_nom_abaixo,
            "var_rpp": var_rpp,
            "rec_alien_perm": rec_alien_perm,
            "var_cambial": var_cambial,
            "res_nom_ajust": res_nom_ajust,
            "res_prim_abaixo": res_prim_abaixo,
        },
        "info_adicionais": {
            "rec_999": rec_999,
            "sup_fin": sup_fin,
            "res_rpps_orc": res_rpps_orc,
        },
    }


# ==============================================================================
# ANEXO 07 — RESTOS A PAGAR POR PODER E ÓRGÃO (MDF L018–L056)
# ==============================================================================
def _apurar_anexo7(ctx: ContextoMSC) -> dict:
    # MDF L018/L043:
    # (a) 5322, (b) 5321+5326, (c) 6322, (d) 6329+6326, e = (a+b)-(c+d)
    # (f) 5312, (g) 5311+5316, (h) 6313+6314, (i) 6314, (j) 63191+63199+6316, k = (f+g)-(i+j), L = e+k
    def _v_bloco(intra: bool) -> List[dict]:
        linhas = []
        for rot, niv, pos in PODERES_A7:
            a = b = c = d = f = g = h = i = j = 0.0
            for r in ctx.c5_ref:
                nd = r.nd or ""
                if nd and not nd.startswith(("3", "4")):
                    continue
                if _eh_intra_desp(nd) != intra:
                    continue
                if not (r.po or "").startswith(pos):
                    continue
                cc = r.conta
                v = -r.liquido  # Classe 5 (53*) tem natureza D -> saldo positivo = -liquido
                if cc.startswith("5322"):
                    a += v
                elif cc.startswith(("5321", "5326")):
                    b += v
                elif cc.startswith("5312"):
                    f += v
                elif cc.startswith(("5311", "5316")):
                    g += v

            for r in ctx.c6_ref:
                nd = r.nd or ""
                if nd and not nd.startswith(("3", "4")):
                    continue
                if _eh_intra_desp(nd) != intra:
                    continue
                if not (r.po or "").startswith(pos):
                    continue
                cc = r.conta
                v = r.liquido   # Classe 6 (63*) tem natureza C -> saldo positivo = +liquido
                if cc.startswith("6322"):
                    c += v
                elif cc.startswith(("6329", "6326")):
                    d += v
                elif cc.startswith(("6313", "6314")):
                    h += v
                    if cc.startswith("6314"):
                        i += v
                elif cc.startswith(("63191", "63199", "6316")):
                    j += v

            e = (a + b) - (c + d)
            k = (f + g) - (i + j)
            linhas.append({
                "nivel": niv, "rotulo": rot,
                "a": a, "b": b, "c": c, "d": d, "e": e,
                "f": f, "g": g, "h": h, "i": i, "j": j, "k": k, "L": e + k,
            })

        # Linha agregada do bloco (nivel == 0 apenas, para não duplicar subórgãos!)
        principais = [x for x in linhas if x["nivel"] == 0]
        cab = {
            "nivel": 0,
            "rotulo": "RESTOS A PAGAR (INTRA-ORÇAMENTÁRIOS) (II)" if intra else "RESTOS A PAGAR (EXCETO INTRA-ORÇAMENTÁRIOS) (I)",
        }
        for col in ("a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k", "L"):
            cab[col] = sum(x[col] for x in principais)
        return [cab] + linhas, cab

    bloco_i, cab_i = _v_bloco(False)
    bloco_ii, cab_ii = _v_bloco(True)
    total_iii = {"nivel": 0, "rotulo": "TOTAL (III) = (I + II)"}
    for col in ("a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k", "L"):
        total_iii[col] = cab_i[col] + cab_ii[col]

    # Resumo por Poder (I + II) para o Anexo 14
    por_poder_total = []
    for x1, x2 in zip(bloco_i[1:], bloco_ii[1:]):
        if x1["nivel"] == 0:
            por_poder_total.append({
                "rotulo": x1["rotulo"],
                "e": x1["e"] + x2["e"],
                "c": x1["c"] + x2["c"],
                "d": x1["d"] + x2["d"],
                "k": x1["k"] + x2["k"],
                "i": x1["i"] + x2["i"],
                "j": x1["j"] + x2["j"],
                "L": x1["L"] + x2["L"],
            })

    return {
        "bloco_i": bloco_i,
        "bloco_ii": bloco_ii,
        "total_iii": total_iii,
        "por_poder_total": por_poder_total,
    }


# ==============================================================================
# ANEXO 08 — MDE (MANUTENÇÃO E DESENVOLVIMENTO DO ENSINO)
# ==============================================================================
def _apurar_anexo8(ctx: ContextoMSC) -> dict:
    def _rec(pred, excluir_ded_const: bool = False) -> Tuple[float, float]:
        prev = real = 0.0
        for r in ctx.c5_ref:
            if r.conta.startswith(("5211", "5212")) and r.receita and pred(r):
                if excluir_ded_const and r.conta.startswith(("5211201", "5212103")):
                    continue
                prev -= r.liquido
        for r in ctx.c6_ref:
            if r.conta.startswith(("6212", "6213")) and r.receita and pred(r):
                if excluir_ded_const and r.conta.startswith("62131"):
                    continue
                real += r.liquido
        return prev, real

    def _rec_imp(pred) -> Tuple[float, float]:
        return _rec(pred, excluir_ded_const=True)

    def _desp(pred) -> Dict[str, float]:
        dot = emp = liq = pag = rpnp = 0.0
        for r in ctx.c5_ref:
            if r.conta.startswith(("52211", "52212", "52219")) and r.nd and pred(r):
                dot -= r.liquido
        for r in ctx.c6_ref:
            if not r.nd or not pred(r):
                continue
            if r.conta.startswith("62213"):
                emp += r.liquido
            if r.conta in LIQ_CONTAS:
                liq += r.liquido
            if r.conta == CONTA_PAGA:
                pag += r.liquido
            if r.conta in RPNP_INSC_CONTAS:
                rpnp += r.liquido
        return {"dot": dot, "emp": emp, "liq": liq, "pag": pag, "rpnp": rpnp}

    no_5001 = lambda r: (r.compl or "") != "5001"
    r111 = _rec_imp(lambda r: r.receita.startswith(("1114501", "7114501")) and no_5001(r))
    r112 = _rec_imp(lambda r: r.receita.startswith(("1114502", "7114502")) and no_5001(r))
    r11 = (r111[0] + r112[0], r111[1] + r112[1])
    r12 = _rec_imp(lambda r: r.receita.startswith(("111252", "711252")) and no_5001(r))
    r13 = _rec_imp(lambda r: r.receita.startswith(("111251", "711251")) and no_5001(r))
    r14 = _rec_imp(lambda r: r.receita.startswith(("111303", "711303")))
    r1 = (r11[0] + r12[0] + r13[0] + r14[0], r11[1] + r12[1] + r13[1] + r14[1])

    r21 = _rec_imp(lambda r: r.receita.startswith("171150"))
    r22 = _rec_imp(lambda r: r.receita.startswith("171153"))
    r23 = _rec_imp(lambda r: r.receita.startswith("171155"))
    r24 = _rec_imp(lambda r: r.receita.startswith(("171961", "171962", "171963")))
    r2 = (r21[0] + r22[0] + r23[0] + r24[0], r21[1] + r22[1] + r23[1] + r24[1])

    # Deduções constitucionais aos municípios (regra legal equivalente ou dedução efetiva na MSC)
    r31 = (r111[0] * 0.25 + r24[0] * 0.25, r111[1] * 0.25 + r24[1] * 0.25)
    r32 = (r13[0] * 0.50, r13[1] * 0.50)
    r33 = (r22[0] * 0.25, r22[1] * 0.25)
    r3 = (r31[0] + r32[0] + r33[0], r31[1] + r32[1] + r33[1])

    r4 = (r1[0] + r2[0] - r3[0], r1[1] + r2[1] - r3[1])
    base_fundeb = ((r11[0] - r31[0]) + r12[0] + (r13[0] - r32[0]) + r21[0] + (r22[0] - r33[0]) + r24[0],
                   (r11[1] - r31[1]) + r12[1] + (r13[1] - r32[1]) + r21[1] + (r22[1] - r33[1]) + r24[1])
    r5 = (base_fundeb[0] * 0.20, base_fundeb[1] * 0.20)
    r6 = (base_fundeb[0] * 0.05, base_fundeb[1] * 0.05)

    # FUNDEB Recebido
    REND_NRS = ("132101", "132102", "132103", "132105", "132999")
    r711 = _rec(lambda r: _fr3(r) == "540" and r.receita.startswith("175150"))
    r712 = _rec(lambda r: _fr3(r) == "540" and r.receita.startswith(REND_NRS))
    r713 = _rec(lambda r: _fr3(r) == "540" and r.receita.startswith(("192251", "792251")))
    r71 = (r711[0] + r712[0] + r713[0], r711[1] + r712[1] + r713[1])

    r721 = _rec(lambda r: (_fr3(r) == "541" and r.receita.startswith("171551")) or (_fr3(r) == "546" and r.receita.startswith("171553")))
    r722 = _rec(lambda r: _fr3(r) in ("541", "546") and r.receita.startswith(REND_NRS))
    r723 = _rec(lambda r: _fr3(r) in ("541", "546") and r.receita.startswith(("192251", "792251")))
    r72 = (r721[0] + r722[0] + r723[0], r721[1] + r722[1] + r723[1])

    r731 = _rec(lambda r: _fr3(r) == "542" and r.receita.startswith("171550"))
    r732 = _rec(lambda r: _fr3(r) == "542" and r.receita.startswith(REND_NRS))
    r733 = _rec(lambda r: _fr3(r) == "542" and r.receita.startswith(("192251", "792251")))
    r73 = (r731[0] + r732[0] + r733[0], r731[1] + r732[1] + r733[1])

    r741 = _rec(lambda r: _fr3(r) == "543" and r.receita.startswith("171552"))
    r742 = _rec(lambda r: _fr3(r) == "543" and r.receita.startswith(REND_NRS))
    r743 = _rec(lambda r: _fr3(r) == "543" and r.receita.startswith(("192251", "792251")))
    r74 = (r741[0] + r742[0] + r743[0], r741[1] + r742[1] + r743[1])

    r7 = (r71[0] + r72[0] + r73[0] + r74[0], r71[1] + r72[1] + r73[1] + r74[1])
    r8 = (r711[0] - r5[0], r711[1] - r5[1])

    # Despesas FUNDEB (item 11) + Indicadores 12, 13, 14
    FR_FUNDEB = ("540", "541", "542", "543", "546")

    def _mde_nd_ok(nd: str) -> bool:
        if len(nd) >= 4 and nd[2:4] == "71":
            return False
        if nd.startswith("3"):
            return not _eh_inativo_mde_asps(nd)
        return nd.startswith("4")

    d11_1 = _desp(lambda r: _fr3(r) in FR_FUNDEB and (r.compl or "") in ("1070", "1072") and r.nd.startswith("31") and _mde_nd_ok(r.nd) and (r.funcao or "").zfill(2) == "12")
    d11_2 = _desp(lambda r: _fr3(r) in FR_FUNDEB and (r.compl or "") not in ("1070", "1072") and _mde_nd_ok(r.nd) and ((r.funcao or "").zfill(2) == "12" or (_fs(r) in ("28843", "28844") and r.nd.startswith(("32", "46")))))
    d11 = {k: d11_1[k] + d11_2[k] for k in d11_1}

    # Item 12: despesas custeadas com receitas FUNDEB do exercício (FR 1.540..1.546)
    def _fr_ex_fundeb(r: Registro, alvo: Tuple[str, ...]) -> bool:
        fr = r.fr or ""
        return len(fr) >= 4 and fr[0] == "1" and fr[1:4] in alvo

    d12_1 = _desp(lambda r: _fr_ex_fundeb(r, ("540",)) and _mde_nd_ok(r.nd))
    d12_2 = _desp(lambda r: _fr_ex_fundeb(r, ("541", "546")) and _mde_nd_ok(r.nd))
    d12_3 = _desp(lambda r: _fr_ex_fundeb(r, ("542",)) and _mde_nd_ok(r.nd))
    d12_4 = _desp(lambda r: _fr_ex_fundeb(r, ("543",)) and _mde_nd_ok(r.nd))
    d12 = {k: d12_1[k] + d12_2[k] + d12_3[k] + d12_4[k] for k in d12_1}

    d13_1 = _desp(lambda r: _fr_ex_fundeb(r, ("540", "541", "542", "546")) and (r.compl or "") in ("1070", "1072") and r.nd.startswith("31") and _mde_nd_ok(r.nd))
    d13_2 = _desp(lambda r: _fr_ex_fundeb(r, FR_FUNDEB) and (r.compl or "") in ("1071", "1072") and _mde_nd_ok(r.nd))
    d14 = _desp(lambda r: _fr_ex_fundeb(r, ("542",)) and r.nd.startswith("4") and not (len(r.nd) >= 4 and r.nd[2:4] == "71"))

    # Item 19: Despesas MDE custeadas com Receitas de Impostos (FR 500/502/718, CO 1001/2301/2302/2303/2305)
    def _imp_mde_ok(r: Registro) -> bool:
        return (_fr3(r) in ("500", "502", "718")
                and (r.compl or "") in ("1001", "2301", "2302", "2303", "2305")
                and _mde_nd_ok(r.nd)
                and ((r.funcao or "").zfill(2) == "12" or (_fs(r) in ("28843", "28844") and r.nd.startswith(("32", "46")))))

    SUB_19 = [
        ("19.1 - Educação Infantil", ("365",)),
        ("19.2 - Ensino Fundamental", ("361",)),
        ("19.3 - Ensino Médio", ("362",)),
        ("19.4 - Ensino Superior", ("364",)),
        ("19.5 - Ensino Profissional", ("363",)),
        ("19.6 - Educação de Jovens e Adultos", ("366",)),
        ("19.7 - Educação Especial", ("367",)),
        ("19.8 - Administração Geral", ("122",)),
        ("19.9 - Transporte (Escolar)", ("781", "782", "783", "784", "785")),
    ]
    d19_sub = []
    sfs_cobertos = set()
    for rot_s, sfs_s in SUB_19:
        sfs_cobertos.update(sfs_s)
        d19_sub.append((rot_s, _desp(lambda r, ss=sfs_s: _imp_mde_ok(r) and (r.subfuncao or "").zfill(3) in ss)))
    d19_sub.append(("19.10 - Outras", _desp(lambda r: _imp_mde_ok(r) and (r.subfuncao or "").zfill(3) not in sfs_cobertos)))
    d19 = {k: sum(x[1][k] for x in d19_sub) for k in d11}

    # Limite constitucional 25% (no B5 usa liquidada)
    aplicado_mde = d19["liq"] + r5[1]
    exigido_mde = r4[1] * 0.25
    pct_mde = (aplicado_mde / r4[1]) if r4[1] else 0.0

    # Indicadores FUNDEB 70% e VAAT 15%
    base_70 = r7[1] - r74[1]
    pct_70 = (d13_1["liq"] / base_70) if base_70 else 0.0
    pct_vaat_cap = (d14["liq"] / r73[1]) if r73[1] else 0.0

    return {
        "receitas_impostos": [
            (0, "1 - RECEITA DE IMPOSTOS", r1),
            (1, "  1.1 - ICMS", r11),
            (2, "    1.1.1 - ICMS - Principal e Encargos", r111),
            (2, "    1.1.2 - Adicional ICMS FCP", r112),
            (1, "  1.2 - ITCD", r12),
            (1, "  1.3 - IPVA", r13),
            (1, "  1.4 - IRRF", r14),
            (0, "2 - RECEITA DE TRANSFERÊNCIAS CONSTITUCIONAIS E LEGAIS", r2),
            (1, "  2.1 - Cota-Parte FPE", r21),
            (1, "  2.2 - Cota-Parte IPI-Exportação", r22),
            (1, "  2.3 - Cota-Parte IOF-Ouro", r23),
            (1, "  2.4 - Outras Transferências Constitucionais", r24),
            (0, "3 - DEDUÇÕES DE TRANSFERÊNCIAS CONSTITUCIONAIS AOS MUNICÍPIOS", r3),
            (1, "  3.1 - Parcela do ICMS repassada (25%)", r31),
            (1, "  3.2 - Parcela do IPVA repassada (50%)", r32),
            (1, "  3.3 - Parcela do IPI-Exp repassada (25%)", r33),
            (0, "4 - TOTAL DA RECEITA LÍQUIDA RESULTANTE DE IMPOSTOS (1 + 2 - 3)", r4),
            (0, "5 - TOTAL DESTINADO AO FUNDEB (20%)", r5),
            (0, "6 - VALOR MÍNIMO ALÉM DO FUNDEB (5%)", r6),
        ],
        "fundeb_receitas": [
            (0, "7 - RECEITAS DO FUNDEB RECEBIDAS", r7),
            (1, "  7.1 - FUNDEB - Impostos e Transferências de Impostos", r71),
            (1, "  7.2 - FUNDEB - Complementação da União - VAAF", r72),
            (1, "  7.3 - FUNDEB - Complementação da União - VAAT", r73),
            (1, "  7.4 - FUNDEB - Complementação da União - VAAR", r74),
            (0, "8 - RESULTADO LÍQUIDO DAS TRANSFERÊNCIAS DO FUNDEB (7.1.1 - 5)", r8),
        ],
        "despesas_fundeb": [("11 - TOTAL DAS DESPESAS COM RECURSOS DO FUNDEB", d11),
                            ("  11.1 - Profissionais da Educação Básica", d11_1),
                            ("  11.2 - Outras Despesas", d11_2)],
        "despesas_mde_impostos": [("19 - TOTAL DAS DESPESAS COM AÇÕES TÍPICAS DE MDE (IMPOSTOS)", d19)] + d19_sub,
        "indicadores": {
            "base_impostos": r4[1],
            "exigido_25": exigido_mde,
            "aplicado_mde": aplicado_mde,
            "pct_mde": pct_mde,
            "fundeb_70_exigido": base_70 * 0.70,
            "fundeb_70_aplicado": d13_1["liq"],
            "fundeb_70_pct": pct_70,
            "vaat_15_exigido": r73[1] * 0.15,
            "vaat_15_aplicado": d14["liq"],
            "vaat_15_pct": pct_vaat_cap,
            "eti_aplicado": d13_2["liq"],
        },
    }


# ==============================================================================
# ANEXO 09 — OPERAÇÕES DE CRÉDITO E DESPESAS DE CAPITAL (REGRA DE OURO)
# ==============================================================================
def _apurar_anexo9(ctx: ContextoMSC) -> dict:
    rec_prev = sum(-r.liquido for r in ctx.c5_ref if r.conta.startswith(("5211", "5212")) and (r.receita or "").startswith(("21", "81")))
    rec_real = sum(r.liquido for r in ctx.c6_ref if r.conta.startswith(("6212", "6213")) and (r.receita or "").startswith(("21", "81")))

    def _desp_cap(pref: str) -> Tuple[float, float]:
        dot = emp = 0.0
        for r in ctx.c5_ref:
            if r.conta.startswith(("52211", "52212", "52219")) and (r.nd or "").startswith(pref):
                dot -= r.liquido
        for r in ctx.c6_ref:
            if r.conta.startswith("62213") and (r.nd or "").startswith(pref):
                emp += r.liquido
        return dot, emp

    inv = _desp_cap("44")
    invs = _desp_cap("45")
    amort = _desp_cap("46")
    desp_cap = (inv[0] + invs[0] + amort[0], inv[1] + invs[1] + amort[1])

    return {
        "receita_op_cred_prev": rec_prev,
        "receita_op_cred_real": rec_real,
        "receita_saldo": rec_prev - rec_real,
        "investimentos": inv,
        "inversoes": invs,
        "amortizacao": amort,
        "despesa_capital_liq": desp_cap,
        "despesa_saldo": desp_cap[0] - desp_cap[1],
        "regra_ouro_prev": desp_cap[0] - rec_prev,
        "regra_ouro_exec": desp_cap[1] - rec_real,
    }


# ==============================================================================
# ANEXO 11 — ALIENAÇÃO DE ATIVOS E APLICAÇÃO DOS RECURSOS
# ==============================================================================
def _apurar_anexo11(ctx: ContextoMSC) -> dict:
    FR_ALIEN = ("755", "756", "762")

    def _rec(pred) -> Tuple[float, float]:
        prev = real = 0.0
        for r in ctx.c5_ref:
            if r.conta.startswith(("5211", "5212")) and r.receita and pred(r):
                prev -= r.liquido
        for r in ctx.c6_ref:
            if r.conta.startswith(("6212", "6213")) and r.receita and pred(r):
                real += r.liquido
        return prev, real

    def _desp(pred) -> Dict[str, float]:
        dot = emp = liq = pag = 0.0
        for r in ctx.c5_ref:
            if r.conta.startswith(("52211", "52212", "52219")) and r.nd and pred(r):
                dot -= r.liquido
        for r in ctx.c6_ref:
            if not r.nd or not pred(r):
                continue
            if r.conta.startswith("62213"):
                emp += r.liquido
            if r.conta in LIQ_CONTAS:
                liq += r.liquido
            if r.conta == CONTA_PAGA:
                pag += r.liquido
        return {"dot": dot, "emp": emp, "liq": liq, "pag": pag}

    no_rpps = lambda r: _fr3(r) not in FR_RPPS_4
    r_mov = _rec(lambda r: r.receita.startswith(("221", "821")) and no_rpps(r))
    r_imo = _rec(lambda r: r.receita.startswith(("222", "822")) and no_rpps(r))
    r_int = _rec(lambda r: r.receita.startswith(("223", "823")) and no_rpps(r))
    r_ren = _rec(lambda r: _fr3(r) in ("755", "756") and r.receita.startswith(("132101", "132102", "132103", "132105", "132999")))
    r_tot = (r_mov[0] + r_imo[0] + r_int[0] + r_ren[0], r_mov[1] + r_imo[1] + r_int[1] + r_ren[1])

    d_inv = _desp(lambda r: _fr3(r) in FR_ALIEN and r.nd.startswith("44"))
    d_invs = _desp(lambda r: _fr3(r) in FR_ALIEN and r.nd.startswith("45"))
    d_amort = _desp(lambda r: _fr3(r) in FR_ALIEN and r.nd.startswith("46"))
    d_cap = {k: d_inv[k] + d_invs[k] + d_amort[k] for k in d_inv}
    d_rpps = _desp(lambda r: _fr3(r) in ("755", "756") and r.nd.startswith("3190") and (r.subfuncao or "").zfill(3) == "272")
    d_tot = {k: d_cap[k] + d_rpps[k] for k in d_cap}

    return {
        "receitas": [
            ("RECEITAS DE ALIENAÇÃO DE ATIVOS (I)", r_tot),
            ("  Receita de Alienação de Bens Móveis", r_mov),
            ("  Receita de Alienação de Bens Imóveis", r_imo),
            ("  Receita de Alienação de Bens Intangíveis", r_int),
            ("  Receita de Rendimentos de Aplicações Financeiras", r_ren),
        ],
        "despesas": [
            ("APLICAÇÃO DOS RECURSOS DA ALIENAÇÃO DE ATIVOS (II)", d_tot),
            ("  Despesas de Capital", d_cap),
            ("    Investimentos", d_inv),
            ("    Inversões Financeiras", d_invs),
            ("    Amortização da Dívida", d_amort),
            ("  Despesas Correntes dos Regimes de Previdência (RPPS)", d_rpps),
        ],
        "saldo_a_aplicar": r_tot[1] - (d_tot["liq"] + 0.0),
    }


# ==============================================================================
# ANEXO 12 — ASPS (AÇÕES E SERVIÇOS PÚBLICOS DE SAÚDE)
# ==============================================================================
def _apurar_anexo12(ctx: ContextoMSC, a8: dict) -> dict:
    # Base de impostos e transferências do Anexo 12 exclui deduções de FUNDEB e repasses constitucionais (L015 MDF)
    def _rec(pred) -> Tuple[float, float, float]:
        ini = atu = real = 0.0
        for r in ctx.c5_ref:
            if r.receita and pred(r):
                if r.conta.startswith("5211") and not r.conta.startswith("5211201"):
                    ini -= r.liquido
                if r.conta.startswith(("5211", "5212")) and not r.conta.startswith(("5211201", "5212103")):
                    atu -= r.liquido
        for r in ctx.c6_ref:
            if r.conta.startswith(("6212", "6213")) and not r.conta.startswith("62131") and r.receita and pred(r):
                real += r.liquido
        return ini, atu, real

    def _desp(pred) -> Dict[str, float]:
        di = da = emp = liq = pag = rpnp = 0.0
        for r in ctx.c5_ref:
            if r.nd and pred(r):
                if r.conta.startswith("52211"):
                    di -= r.liquido
                if r.conta.startswith(("52211", "52212", "52219")):
                    da -= r.liquido
        for r in ctx.c6_ref:
            if not r.nd or not pred(r):
                continue
            if r.conta.startswith("62213"):
                emp += r.liquido
            if r.conta in LIQ_CONTAS:
                liq += r.liquido
            if r.conta == CONTA_PAGA:
                pag += r.liquido
            if r.conta in RPNP_INSC_CONTAS:
                rpnp += r.liquido
        return {"dot_ini": di, "dot_atu": da, "emp": emp, "liq": liq, "pag": pag, "rpnp": rpnp}

    no_5001 = lambda r: (r.compl or "") != "5001"
    icms_p = _rec(lambda r: r.receita.startswith(("1114501", "7114501")) and no_5001(r))
    icms_f = _rec(lambda r: r.receita.startswith(("1114502", "7114502")) and no_5001(r))
    icms = tuple(icms_p[k] + icms_f[k] for k in range(3))
    itcd = _rec(lambda r: r.receita.startswith(("111252", "711252")) and no_5001(r))
    ipva = _rec(lambda r: r.receita.startswith(("111251", "711251")) and no_5001(r))
    irrf = _rec(lambda r: r.receita.startswith(("111303", "711303")))
    r_i = tuple(icms[k] + itcd[k] + ipva[k] + irrf[k] for k in range(3))

    fpe = _rec(lambda r: r.receita.startswith("171150"))
    ipi = _rec(lambda r: r.receita.startswith("171153"))
    out_tr = _rec(lambda r: r.receita.startswith(("171962", "171963")))
    r_ii = tuple(fpe[k] + ipi[k] + out_tr[k] for k in range(3))

    ded_icms = tuple((icms_p[k] + out_tr[k]) * 0.25 for k in range(3))
    ded_ipva = tuple(ipva[k] * 0.50 for k in range(3))
    ded_ipi = tuple(ipi[k] * 0.25 for k in range(3))
    r_iii = tuple(ded_icms[k] + ded_ipva[k] + ded_ipi[k] for k in range(3))
    r_iv = tuple(r_i[k] + r_ii[k] - r_iii[k] for k in range(3))

    def _asps_ok(r: Registro) -> bool:
        if _fr3(r) not in ("500", "502") or (r.compl or "") != "1002":
            return False
        if len(r.nd) >= 4 and r.nd[2:4] in ("71", "73", "74"):
            return False
        if r.nd.startswith("3"):
            return not _eh_inativo_mde_asps(r.nd)
        return r.nd.startswith("4")

    SUB_12 = [
        ("ATENÇÃO BÁSICA (V)", "301"),
        ("ASSISTÊNCIA HOSPITALAR E AMBULATORIAL (VI)", "302"),
        ("SUPORTE PROFILÁTICO E TERAPÊUTICO (VII)", "303"),
        ("VIGILÂNCIA SANITÁRIA (VIII)", "304"),
        ("VIGILÂNCIA EPIDEMIOLÓGICA (IX)", "305"),
        ("ALIMENTAÇÃO E NUTRIÇÃO (X)", "306"),
    ]
    sub_linhas = []
    for rot, sf in SUB_12:
        dc = _desp(lambda r, s=sf: _asps_ok(r) and (r.funcao or "").zfill(2) == "10" and (r.subfuncao or "").zfill(3) == s and r.nd.startswith("3"))
        dk = _desp(lambda r, s=sf: _asps_ok(r) and (r.funcao or "").zfill(2) == "10" and (r.subfuncao or "").zfill(3) == s and r.nd.startswith("4"))
        dt = {k: dc[k] + dk[k] for k in dc}
        sub_linhas.append((rot, dt, dc, dk))

    tip_10 = ("301", "302", "303", "304", "305", "306")
    dc_out = _desp(lambda r: _asps_ok(r) and r.nd.startswith("3") and (((r.funcao or "").zfill(2) == "10" and (r.subfuncao or "").zfill(3) not in tip_10) or (_fs(r) in ("28843", "28844") and r.nd.startswith("32"))))
    dk_out = _desp(lambda r: _asps_ok(r) and r.nd.startswith("4") and (((r.funcao or "").zfill(2) == "10" and (r.subfuncao or "").zfill(3) not in tip_10) or (_fs(r) in ("28843", "28844") and r.nd.startswith("46"))))
    dt_out = {k: dc_out[k] + dk_out[k] for k in dc_out}
    sub_linhas.append(("OUTRAS SUBFUNÇÕES (XI)", dt_out, dc_out, dk_out))

    tot_xii = {k: sum(x[1][k] for x in sub_linhas) for k in dt_out}

    # Deduções XV e XVI (modalidades 35,36,45,46,75,76,95,96 na Função 10, FR 500/502, CO 1002)
    d_xv = _desp(lambda r: _asps_ok(r) and (((r.funcao or "").zfill(2) == "10") or (_fs(r) in ("28843", "28844") and r.nd.startswith(("32", "46")))) and len(r.nd) >= 4 and r.nd[2:4] in ("36", "46", "76", "96"))
    d_xvi = _desp(lambda r: _asps_ok(r) and (((r.funcao or "").zfill(2) == "10") or (_fs(r) in ("28843", "28844") and r.nd.startswith(("32", "46")))) and len(r.nd) >= 4 and r.nd[2:4] in ("35", "45", "75", "95"))

    aplicado_liq = tot_xii["liq"] - d_xv["liq"] - d_xvi["liq"]
    exigido_12 = r_iv[2] * 0.12
    pct_aplicado = (aplicado_liq / r_iv[2]) if r_iv[2] else 0.0

    return {
        "receitas": [
            (0, "RECEITA DE IMPOSTOS (I)", r_i),
            (1, "  ICMS", icms),
            (1, "  ITCD", itcd),
            (1, "  IPVA", ipva),
            (1, "  IRRF", irrf),
            (0, "RECEITA DE TRANSFERÊNCIAS CONSTITUCIONAIS E LEGAIS (II)", r_ii),
            (1, "  Cota-Parte FPE", fpe),
            (1, "  Cota-Parte IPI-Exportação", ipi),
            (1, "  Outras Transferências Constitucionais", out_tr),
            (0, "DEDUÇÕES DE TRANSFERÊNCIAS CONSTITUCIONAIS AOS MUNICÍPIOS (III)", r_iii),
            (0, "TOTAL DAS RECEITAS RESULTANTES DE IMPOSTOS E TRANSF. (IV) = (I + II - III)", r_iv),
        ],
        "subfuncoes": sub_linhas,
        "total_xii": tot_xii,
        "ded_xv": d_xv,
        "ded_xvi": d_xvi,
        "aplicado_liq": aplicado_liq,
        "exigido_12": exigido_12,
        "diferenca": aplicado_liq - exigido_12,
        "pct_aplicado": pct_aplicado,
    }


# ==============================================================================
# ANEXO 13 — PARCERIAS PÚBLICO-PRIVADAS (PPP)
# ==============================================================================
def _apurar_anexo13(ctx: ContextoMSC, rcl_prev: float, rcl_exec: float) -> dict:
    # Quadro I: saldos em Out/2026 (MDF 15ª ed. Anexo 13)
    SPECS_Q1 = [
        ("Ativos Constituídos pela SPE", 8, ("89122",), 1),
        ("Obrigações decorrentes de Ativos Constituídos pela SPE", 2, ("2186101", "2286101"), 1),
        ("Provisões de PPP", 2, ("2176", "2276"), 1),
        ("Outros Passivos", 2, ("2186102", "2286102", "2186103", "2286103", "2186199", "2286199"), 1),
        ("Obrigações Contratuais", 8, ("812310801",), 1),
        ("Riscos não Provisionados", 8, ("812310803",), 1),
        ("Garantias Concedidas", 8, ("812110122",), 1),
        ("Outros Passivos Contingentes", 8, ("812310805",), 1),
    ]

    def _saldo(regs: List[Registro], prefs: Tuple[str, ...], sinal: int) -> float:
        return sum(r.liquido * sinal for r in regs if r.conta.startswith(prefs))

    q1_vals = {}
    for rot, cl, prefs, sin in SPECS_Q1:
        regs_ant = ctx.c2_ant if cl == 2 else ctx.c8_ant
        regs_atu = ctx.c2_ref if cl == 2 else ctx.c8_ref
        q1_vals[rot] = {
            "ant": _saldo(regs_ant, prefs, sin),
            "atu": _saldo(regs_atu, prefs, sin),
        }

    q1_linhas = [
        {"nivel": 0, "rotulo": "TOTAL DE ATIVOS", **q1_vals["Ativos Constituídos pela SPE"]},
        {"nivel": 1, "rotulo": "  Ativos Constituídos pela SPE", **q1_vals["Ativos Constituídos pela SPE"]},
        {"nivel": 0, "rotulo": "TOTAL DE PASSIVOS",
         "ant": sum(q1_vals[k]["ant"] for k in ("Obrigações decorrentes de Ativos Constituídos pela SPE", "Provisões de PPP", "Outros Passivos")),
         "atu": sum(q1_vals[k]["atu"] for k in ("Obrigações decorrentes de Ativos Constituídos pela SPE", "Provisões de PPP", "Outros Passivos"))},
        {"nivel": 1, "rotulo": "  Obrigações decorrentes de Ativos Constituídos pela SPE", **q1_vals["Obrigações decorrentes de Ativos Constituídos pela SPE"]},
        {"nivel": 1, "rotulo": "  Provisões de PPP", **q1_vals["Provisões de PPP"]},
        {"nivel": 1, "rotulo": "  Outros Passivos", **q1_vals["Outros Passivos"]},
        {"nivel": 0, "rotulo": "ATOS POTENCIAIS PASSIVOS",
         "ant": sum(q1_vals[k]["ant"] for k in ("Obrigações Contratuais", "Riscos não Provisionados", "Garantias Concedidas", "Outros Passivos Contingentes")),
         "atu": sum(q1_vals[k]["atu"] for k in ("Obrigações Contratuais", "Riscos não Provisionados", "Garantias Concedidas", "Outros Passivos Contingentes"))},
        {"nivel": 1, "rotulo": "  Obrigações Contratuais", **q1_vals["Obrigações Contratuais"]},
        {"nivel": 1, "rotulo": "  Riscos não Provisionados", **q1_vals["Riscos não Provisionados"]},
        {"nivel": 1, "rotulo": "  Garantias Concedidas", **q1_vals["Garantias Concedidas"]},
        {"nivel": 1, "rotulo": "  Outros Passivos Contingentes", **q1_vals["Outros Passivos Contingentes"]},
    ]

    # Quadro II: Despesa corrente de PPP (modalidade 67, contas 62211+6221202+62213 no 1º ao 5º bim.)
    # + Projeções EC+1..EC+9 registradas nas contas 812311002..812311010 (I.1) e 812311101..812311110 (II.1)
    desp_ppp_cor = sum(
        r.liquido for r in ctx.c6_ref
        if r.conta.startswith(("62211", "6221202", "62213"))
        and (r.nd or "").startswith(("3367", "4467", "4567"))
    )
    proj_i1 = [sum(r.liquido for r in ctx.c8_ref if r.conta.startswith(f"8123110{k:02d}")) for k in range(2, 11)]
    desp_ii1_cor = sum(r.liquido for r in ctx.c8_ref if r.conta.startswith("812311101"))
    proj_ii1 = [sum(r.liquido for r in ctx.c8_ref if r.conta.startswith(f"8123111{k:02d}")) for k in range(2, 11)]

    # Nos 5 primeiros bimestres, MDF L044 usa Previsão Atualizada da RCL do Anexo 03 (com fallback para RCL 12m se prev==0)
    rcl_base = rcl_prev if rcl_prev > 0 else rcl_exec
    FATOR_RCL = 1.02031208231
    rcl_proj = [round(rcl_base * (FATOR_RCL ** k), 2) for k in range(1, 10)]
    pct_limite = (desp_ppp_cor / rcl_base) if rcl_base else 0.0

    return {
        "quadro1": q1_linhas,
        "desp_i1_cor": desp_ppp_cor,
        "proj_i1": proj_i1,
        "desp_ii1_cor": desp_ii1_cor,
        "proj_ii1": proj_ii1,
        "total_ppp_cor": desp_ppp_cor + desp_ii1_cor,
        "rcl_base": rcl_base,
        "rcl_proj": rcl_proj,
        "pct_limite": pct_limite,
    }


# ==============================================================================
# ANEXO 14 — DEMONSTRATIVO SIMPLIFICADO DO RREO
# ==============================================================================
def _apurar_anexo14(a1: dict, a3: dict, a4: dict, a6: dict, a7: dict,
                    a8: dict, a9: dict, a12: dict, a13: dict) -> dict:
    r1 = a1["resumo"]
    ab6 = a6["abaixo"]
    ac6 = a6["resultados_acima"]
    ind8 = a8["indicadores"]

    return {
        "balanco_orcamentario": [
            ("RECEITAS", None),
            ("  Previsão Inicial", r1["prev_ini_total"]),
            ("  Previsão Atualizada", r1["prev_atu_total"]),
            ("  Receitas Realizadas", r1["rec_total_v"]),
            ("  Déficit Orçamentário", r1["deficit"]),
            ("DESPESAS", None),
            ("  Dotação Inicial", r1["dot_ini_total"]),
            ("  Dotação Atualizada", r1["dot_atu_total"]),
            ("  Despesas Empenhadas", r1["emp_ate_total"]),
            ("  Despesas Liquidadas", r1["liq_ate_total"]),
            ("  Despesas Pagas", r1["pago_ate_total"]),
            ("  Superávit Orçamentário", r1["superavit"]),
        ],
        "rcl": [
            ("Receita Corrente Líquida (RCL)", a3["rcl"]),
            ("Receita Corrente Líquida Ajustada para Cálculo dos Limites de Endividamento", a3["rcl_endividamento"]),
            ("Receita Corrente Líquida Ajustada para Cálculo dos Limites da Despesa com Pessoal", a3["rcl_pessoal"]),
        ],
        "rpps": [
            ("Regime Próprio de Previdência dos Servidores - RPPS (Capitalização + Repartição)", None),
            ("  Receitas Previdenciárias Realizadas", a4["totais_simples"]["rpps_receitas"]),
            ("  Despesas Previdenciárias Liquidadas", a4["totais_simples"]["rpps_despesas"]),
            ("Sistema de Proteção Social dos Militares", None),
            ("  Receitas Realizadas", a4["totais_simples"]["mil_receitas"]),
            ("  Despesas Liquidadas", a4["totais_simples"]["mil_despesas"]),
        ],
        "resultados_nominal_primario": [
            ("Resultado Nominal - Acima da Linha (Sem RPPS)", ac6["res_nom_acima"]),
            ("Resultado Nominal - Abaixo da Linha (Sem RPPS)", ab6["res_nom_abaixo"]),
            ("Resultado Primário - Acima da Linha (Sem RPPS)", ac6["rp_sem_rpps"]),
            ("Resultado Primário - Com RPPS", ac6["rp_com_rpps"]),
            ("Resultado Primário - Abaixo da Linha (Sem RPPS)", ab6["res_prim_abaixo"]),
        ],
        "restos_a_pagar": a7["por_poder_total"] + [{"rotulo": "TOTAL", **a7["total_iii"]}],
        "mde": [
            ("Mínimo Anual de 25% das Receitas de Impostos em MDE", ind8["exigido_25"]),
            ("Valor Aplicado em MDE até o Bimestre", ind8["aplicado_mde"]),
            ("Percentual Aplicado em MDE (%)", ind8["pct_mde"]),
            ("Mínimo de 70% do FUNDEB na Remuneração dos Profissionais da Educação Básica", ind8["fundeb_70_aplicado"]),
            ("Percentual Aplicado no FUNDEB 70% (%)", ind8["fundeb_70_pct"]),
            ("Mínimo de 15% da Complementação VAAT em Despesas de Capital", ind8["vaat_15_aplicado"]),
            ("Percentual Aplicado em VAAT Capital (%)", ind8["vaat_15_pct"]),
        ],
        "asps": [
            ("Despesa Mínima a ser Aplicada em ASPS (12%)", a12["exigido_12"]),
            ("Valor Aplicado em ASPS até o Bimestre", a12["aplicado_liq"]),
            ("Percentual Aplicado em ASPS (%)", a12["pct_aplicado"]),
        ],
        "op_credito_capital": [
            ("Receita de Operações de Crédito", a9["receita_op_cred_real"]),
            ("Despesa de Capital Líquida", a9["despesa_capital_liq"][1]),
        ],
        "ppp": [
            ("Total das Despesas de PPP Consideradas para o Limite", a13["desp_i1_cor"]),
            ("% das Despesas de PPP sobre a RCL", a13["pct_limite"]),
        ],
    }


# ==============================================================================
# VERIFICAÇÕES CONTÁBEIS INTERNAS (SEM GABARITO)
# ==============================================================================
def _verificar(ctx: ContextoMSC, res: dict) -> List[dict]:
    checks = []

    def chk(nome: str, ok: bool, valor: float, obs: str = ""):
        checks.append({"nome": nome, "ok": bool(ok), "valor": valor, "obs": obs})

    a1r = res["A1"]["resumo"]
    a2t = res["A2"]["total"]
    a3 = res["A3"]
    a7 = res["A7"]["total_iii"]

    chk("Anexo 01: Despesa Liquidada (XII) <= Empenhada (XII)",
        a1r["liq_ate_total"] <= a1r["emp_ate_total"] + 1.0,
        a1r["liq_ate_total"] - a1r["emp_ate_total"])
    chk("Anexo 01: Despesa Paga (XII) <= Liquidada (XII)",
        a1r["pago_ate_total"] <= a1r["liq_ate_total"] + 1.0,
        a1r["pago_ate_total"] - a1r["liq_ate_total"])
    chk("Anexo 01 (XII) vs Anexo 02 (III): Empenhada bate ao centavo",
        abs(a1r["emp_ate_total"] - a2t["emp_ate"]) < 1.0,
        a1r["emp_ate_total"] - a2t["emp_ate"],
        "Ambos incluem Exceto Intra + Intra + Refinanciamento")
    chk("Anexo 01 (XII) vs Anexo 02 (III): Liquidada bate ao centavo",
        abs(a1r["liq_ate_total"] - a2t["liq_ate"]) < 1.0,
        a1r["liq_ate_total"] - a2t["liq_ate"],
        "Ambos incluem Exceto Intra + Intra + Refinanciamento")
    chk("Anexo 03: RCL (12 meses) positiva",
        a3["rcl"] > 0, a3["rcl"])
    chk("Anexo 03: RCL Ajustada Pessoal <= RCL (III)",
        a3["rcl_pessoal"] <= a3["rcl"] + 1.0,
        a3["rcl_pessoal"] - a3["rcl"])
    chk("Anexo 07: Identidade RPP e = (a + b) - (c + d)",
        abs(a7["e"] - ((a7["a"] + a7["b"]) - (a7["c"] + a7["d"]))) < 0.01,
        a7["e"] - ((a7["a"] + a7["b"]) - (a7["c"] + a7["d"])))
    chk("Anexo 07: Identidade RPNP k = (f + g) - (i + j)",
        abs(a7["k"] - ((a7["f"] + a7["g"]) - (a7["i"] + a7["j"]))) < 0.01,
        a7["k"] - ((a7["f"] + a7["g"]) - (a7["i"] + a7["j"])))
    chk("Anexo 01 (V) = (I) + (II) + (IV)",
        abs(a1r["rec_total_v"] - (a1r["rec_exceto_intra"] + a1r["rec_intra"] + a1r["rec_refin_iv"])) < 0.01,
        a1r["rec_total_v"] - (a1r["rec_exceto_intra"] + a1r["rec_intra"] + a1r["rec_refin_iv"]))
    return checks


def apurar_uf(raiz_uf: str, uf: str, ano: int = 2026, bimestre: int = 5) -> dict:
    ctx = carregar_contexto(raiz_uf, uf, ano, bimestre)
    a1 = _apurar_anexo1(ctx)
    a2 = _apurar_anexo2(ctx)
    a3 = _apurar_anexo3(ctx)
    a4 = _apurar_anexo4(ctx)
    a6 = _apurar_anexo6(ctx)
    a7 = _apurar_anexo7(ctx)
    a8 = _apurar_anexo8(ctx)
    a9 = _apurar_anexo9(ctx)
    a11 = _apurar_anexo11(ctx)
    a12 = _apurar_anexo12(ctx, a8)
    a13 = _apurar_anexo13(ctx, a3["rcl_previsao"], a3["rcl"])
    a14 = _apurar_anexo14(a1, a3, a4, a6, a7, a8, a9, a12, a13)

    res = {
        "meta": {
            "uf": ctx.uf,
            "ibge": ctx.ibge,
            "nome_ente": ctx.nome_ente,
            "ano": ctx.ano,
            "bimestre": ctx.bimestre,
            "mes_ref": ctx.mes_ref,
            "arquivos_msc": ctx.arquivos_count,
            "janela_rcl": f"{ctx.janela_rcl[0][0]}-{ctx.janela_rcl[0][1]:02d} a {ctx.janela_rcl[-1][0]}-{ctx.janela_rcl[-1][1]:02d}",
        },
        "A1": a1, "A2": a2, "A3": a3, "A4": a4, "A6": a6, "A7": a7,
        "A8": a8, "A9": a9, "A11": a11, "A12": a12, "A13": a13, "A14": a14,
    }
    res["verificacoes"] = _verificar(ctx, res)
    return res
