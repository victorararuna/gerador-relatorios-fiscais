# -*- coding: utf-8 -*-
"""MAPA do RGF Anexo 1 — construção a partir dos relatórios do SIGEF/RN.

Aplica a especificação de `docs/MANUAL_MAPA_ANEXO1.md` aos arquivos de
`Arquivos etonjones`:

* **Comparativo** — valor liquidado no mês por natureza de despesa (linha sem
  fonte = soma das modalidades, que é o que a MAPA usa nas linhas "31.XX.");
* **IEO 162233 / 162011** — deduções dos demais Poderes.

Trava do manual: a soma das naturezas do grupo 31 deve bater com a linha
`31.00.00.00` do Comparativo.
"""
from __future__ import annotations

import os
import re
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "app"))

#: a pasta dos PDFs do SIGEF ja mudou de lugar duas vezes; procura em ordem
CANDIDATOS_BASE = (
    r"C:\Users\victo\Downloads\Arquivos etonjones",
    os.path.join(AQUI, "..", "Arquivos etonjones"),
    os.path.join(AQUI, "..", "Antigravity", "Arquivos etonjones"),
    os.path.join(AQUI, "Arquivos etonjones"),
)
BASE = next((p for p in CANDIDATOS_BASE if os.path.exists(p)), CANDIDATOS_BASE[0])

#: Diferenca pontual em Abril/2026, celula G244 do Siconfi Q2: subacao 408801 do
#: TJRN, ND 31.90.92.03, fonte 0.5.00 — empenhado 86.852,54 contra liquidado
#: 92.094,19. O arquivo publicado somou o empenhado de uma fonte com o liquidado
#: de outra; 5.241,65 e o empenho de marco liquidado em abril.
#:
#: O modo Siconfi reproduz o erro para que o numero bata com o publicado. Fica
#: **desligado por padrao**: publicar numero errado e decisao do gestor, nao do
#: motor. Veio da versao do Antigravity.
DIFERENCA_EMPENHADO_LIQUIDADO_ABRIL_2026 = 5_241.65
NUM = r"-?\d{1,3}(?:\.\d{3})*,\d{2}"
RE_PAR = re.compile(
    r"(\d\d\.\d\d\.\d\d\.\d\d)\s+(\d\.\d\.\d\d\.\d{6})\s+[A-Za-zÀ-ÿ]"
    r".*?\s+(" + NUM + r") (?:" + NUM + r" ){6}")
RE_LINHA = re.compile(
    r"(\d\d\.\d\d\.\d\d\.\d\d)\s+([A-Za-zÀ-ÿ].*?)\s+(" + NUM + r") (?:" + NUM + r" ){6}")

#: aposentadorias — naturezas da parte bruta (MAPA linhas 183 a 202)
APOSENTADORIAS = [
    # usa-se o agregado 31.90.01.00 no lugar dos subelementos: em janeiro/2026
    # ele traz R$ 52.409.610,36 que a abertura por subelemento não evidencia
    "31.90.01.00", "31.90.86.00",
    "31.90.91.03", "31.90.91.09", "31.90.91.12", "31.90.91.15",
    "31.90.91.18", "31.90.91.23", "31.90.91.24", "31.90.91.28",
    "31.90.91.29", "31.90.92.01", "31.90.92.02", "31.90.92.50",
    "31.90.92.86", "31.90.94.03", "31.90.94.04", "31.91.86.00",
]

#: expurgo das obrigações patronais dos demais Poderes (MAPA linhas 164 a 180)
EXPURGO_PATRONAL = [
    "31.91.13.22", "31.91.13.43", "31.91.13.49", "31.91.13.71",   # ALRN
    "31.91.13.46",                                                # DPRN
    "31.91.13.25", "31.91.13.48", "31.91.13.53", "31.91.13.75",   # MPRN
    "31.91.13.23", "31.91.13.44", "31.91.13.50", "31.91.13.72",   # TCE
    "31.91.13.24", "31.91.13.45", "31.91.13.51", "31.91.13.73",   # TJRN
]

#: pensões — naturezas da parte bruta (MAPA linhas 210 a 227)
PENSOES = [
    # usa-se o agregado 31.90.03.00 no lugar dos subelementos: em janeiro/2026
    # ele traz R$ 20.427.820,81 que a abertura por subelemento não evidencia
    "31.90.03.00",
    "31.90.91.10", "31.90.91.13", "31.90.91.16",
    "31.90.91.19", "31.90.91.30", "31.90.91.31", "31.90.91.36",
    "31.90.91.37", "31.90.92.03", "31.90.92.06", "31.90.94.05",
    "31.90.94.06", "31.90.94.13",
]


def _num(t: str) -> float:
    return float(t.replace(".", "").replace(",", "."))


def ler_comparativo(mes: str, ano: int = 2026) -> dict:
    """natureza (formato 31.90.11.00) -> liquidada no mês.

    Valida o exercício e o mês no cabeçalho antes de somar: uma extração de
    outro período levantaria `ErroFonte` em vez de contaminar a apuração.
    """
    import leitor_pdf as LP
    from fonte_sigef import ErroFonte, ler_cabecalho, validar

    arquivo = os.path.join(
        BASE, f"Comparativo Despesa Autorizada Empenhada Liquidada e Paga_{mes}.pdf")
    paginas = LP.ler_pdf(arquivo)
    cabecalho = re.sub(r"\s+", " ", paginas[0].texto())
    validar(*ler_cabecalho(cabecalho), ano, mes, os.path.basename(arquivo))
    valores = {}
    pares = {}
    for pagina in paginas:
        texto = re.sub(r"\s+", " ", pagina.texto())
        for m in RE_LINHA.finditer(texto):
            nums = re.findall(NUM, m.group(0))
            if len(nums) >= 3:
                valores[m.group(1)] = _num(nums[2])
        for m in RE_PAR.finditer(texto):
            nums = re.findall(NUM, m.group(0))
            if len(nums) >= 3:
                pares[(m.group(1), m.group(2))] = _num(nums[2])
    valores["__pares__"] = pares
    return valores


_NE_MSC: dict | None = None


def secoes(mes: str, modo_siconfi_q2: bool = False) -> dict:
    """As seções da MAPA que já têm regra fechada."""
    import expurgo_poderes as E
    import nao_executada as NE

    comp = ler_comparativo(mes)
    total_gnd31 = comp.get("31.00.00.00", 0.0)

    bruto_apos = sum(comp.get(nd, 0.0) for nd in APOSENTADORIAS)
    ieo = E.total(E.ler_periodo(mes))
    ded_apos = ieo["aposentadorias"] + ieo["apos_tesouro"]

    bruto_pens = sum(comp.get(nd, 0.0) for nd in PENSOES)
    terceirizacao = comp.get("33.90.34.00", 0.0) + comp.get("33.90.92.34", 0.0) \
        + comp.get("33.90.91.34", 0.0)
    # o bruto inclui a DEA da patronal (31.90.92.13 e .18): sao 138.865,10
    # em janeiro/2026 que o residuo jogava em vencimentos. O MAPA do auditor
    # (linhas 103 a 163) e explicito: as duas naturezas entram no patronal.
    # As naturezas intra (31.91.91 e 31.91.92) da DEA da patronal tambem entram:
    # em marco/2026 sao 34.415,46 em 31.91.92.11, que o residuo jogava em
    # vencimentos. O MAPA do auditor lista cada uma (linhas 103 a 163).
    intra_patronal = sum(
        v for k, v in comp.items()
        if isinstance(v, (int, float))
        and (k.startswith("31.91.91.") or k.startswith("31.91.92."))
        and not k.endswith(".00"))
    # 31.XX.07.00 (contribuicoes patronais a entidades fechadas) tambem entra:
    # em julho/2026 sao 222.401,14 e em agosto 468.828,47, que o residuo jogava
    # em vencimentos. Em janeiro e zero — por isso o mes fechou sem ela.
    patronal_bruto = (comp.get("31.90.13.00", 0.0)
                      + comp.get("31.90.92.13", 0.0)
                      + comp.get("31.90.92.18", 0.0)
                      + comp.get("31.90.07.00", 0.0)
                      + comp.get("31.91.13.00", 0.0)
                      + intra_patronal)
    patronal = patronal_bruto - sum(comp.get(nd, 0.0) for nd in EXPURGO_PATRONAL)
    vencimentos = (comp.get("31.00.00.00", 0.0) - sum(comp.get(nd, 0.0) for nd in APOSENTADORIAS)
                   - sum(comp.get(nd, 0.0) for nd in PENSOES) - patronal_bruto)
    # a nao executada vem da MSC (credito - debito), nao dos PDFs: os balancetes
    # `Relatorio_*.pdf` saem do ar e a linha zera. `valores_msc` foi validada
    # contra o gabarito do auditor: doze meses de 2025, desvio zero.
    global _NE_MSC
    if _NE_MSC is None:
        _NE_MSC = NE.valores_msc(2026)
    nao_exec = _NE_MSC.get(mes, 0.0)
    ded_pens = ieo["pensoes"]

    # modo Siconfi (desligado por padrao): reproduz o erro de abril/2026 para
    # que o numero bata com o publicado. Sem ele, abril fica 5.241,65 abaixo.
    pensoes = bruto_pens - ded_pens
    if modo_siconfi_q2 and mes == "Abril":
        pensoes += DIFERENCA_EMPENHADO_LIQUIDADO_ABRIL_2026

    return {
        "gnd31": total_gnd31,
        "aposentadorias_bruto": bruto_apos,
        "aposentadorias_deducao": ded_apos,
        "aposentadorias": bruto_apos - ded_apos,
        "pensoes_bruto": bruto_pens,
        "pensoes_deducao": ded_pens,
        "pensoes": pensoes,
        "terceirizacao": terceirizacao,
        "vencimentos": vencimentos,
        "patronal": patronal,
        "nao_executada": nao_exec,
        "despesa_bruta": (vencimentos + patronal + (bruto_apos - ded_apos)
                          + pensoes + terceirizacao + nao_exec),
    }


#: fontes vinculadas ao RPPS (MAPA linhas 288 a 328)
def _rpps(fonte: str) -> bool:
    return fonte[2:6] in ("8.00", "8.01", "8.02", "8.03", "8.04")


#: fontes em que a DEA NAO entra na deducao de "Despesas de Exercicios
#: Anteriores" (mapeamento STN): a parcela do RPPS vai para Inativos; a do piso
#: (605) e a dos ACS (604) tem deducao propria.
FONTES_EXCECAO_DEA = ("8.00", "8.01", "8.03", "8.04", "6.04", "6.05")
MESES_2026 = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
              "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"]

#: Percentual dedutível do Piso Salarial da Enfermagem por exercício
#: (ADCT, art. 38, § 2º — EC nº 127/2022: redução de 9 p.p. ao ano a partir de 2025).
PISO_ENFERMAGEM_EC127 = {
    2023: 1.00, 2024: 0.90, 2025: 0.81, 2026: 0.72, 2027: 0.63,
    2028: 0.54, 2029: 0.45, 2030: 0.36, 2031: 0.27, 2032: 0.18, 2033: 0.09,
}


def pct_enfermagem_ano(ano: int) -> float:
    """Retorna a fração dedutível do piso da enfermagem no exercício (EC 127/2022)."""
    if ano <= 2023:
        return 1.00
    if ano >= 2034:
        return 0.00
    return PISO_ENFERMAGEM_EC127.get(ano, 0.72)


def _dea_mensal_pares(pares: dict, abater_dea_poderes: bool = False, mes: str = "") -> float:
    """DEA dedutível em base mensal: 31.XX.92 (exceto 800..804/604/605) + 33.90.92.34 (exceto 604/605)."""
    import expurgo_poderes as E

    dea_31 = sum(
        v for (nd, f), v in pares.items()
        if nd in ("31.90.92.00", "31.91.92.00")
        and f[2:6] not in FONTES_EXCECAO_DEA
    )
    dea_33 = sum(
        v for (nd, f), v in pares.items()
        if nd == "33.90.92.34"
        and f[2:6] not in ("6.04", "6.05")
    )
    total = dea_31 + dea_33
    if abater_dea_poderes and mes:
        ieo = E.total(E.ler_periodo(mes))
        total -= ieo.get("exerc_ant", 0.0)
    return round(total, 2)


def dea_periodo_anterior(meses: list[str] | None = None,
                         abater_dea_poderes: bool = False) -> float:
    """DEA de periodo anterior ao da apuracao — entra na coluna de DEZEMBRO.

    Soma a liquidada das naturezas 31.90.92, 31.91.92 e 33.90.92.34, exceto as
    fontes de FONTES_EXCECAO_DEA. A linha so e mapeada no 3o quadrimestre e entra
    inteira em dezembro (MDF 15a ed., 04.01.02.02). Jan-Out/2026 = 61.416.717,30,
    igual ao quadro do auditor.
    """
    meses = meses if meses is not None else MESES_2026[:10]
    total = 0.0
    for mes in meses:
        pares = ler_comparativo(mes).get("__pares__", {})
        total += _dea_mensal_pares(pares, abater_dea_poderes=abater_dea_poderes, mes=mes)
    return round(total, 2)


def quadro_ii(mes: str, ano: int = 2026, modo_dea: str = "stn_dez",
              abater_dea_poderes: bool = False) -> dict:
    """Despesas Não Computadas (MAPA L252 -> QUADRO L26)."""
    import expurgo_poderes as E
    import nao_executada as NE

    c = ler_comparativo(mes, ano=ano)
    pares = c.pop("__pares__", {})

    # DUPLA DEDUCAO: o mapeamento da STN manda mapear Indenizações (31.XX.94),
    # Decisão Judicial (31.XX.91) e DEA (31.XX.92) EXCETO nas fontes
    # 800/801/803/804 (RPPS) e 604/605 (ACS e Piso da Enfermagem).
    FONTES_VINCULADAS = ("8.00", "8.01", "8.03", "8.04")
    FONTES_EMENDAS = ("6.04", "6.05")
    FONTES_EXCLUIR = FONTES_VINCULADAS + FONTES_EMENDAS

    indeniz_bruto = c.get("31.90.94.00", 0.0) + c.get("31.91.94.00", 0.0)
    indeniz_excl = sum(
        v for (nd, f), v in pares.items()
        if nd in ("31.90.94.00", "31.91.94.00")
        and f[2:6] in FONTES_EXCLUIR
    )
    indenizacoes = round(indeniz_bruto - indeniz_excl, 2)

    judicial = round(
        sum(
            v for (nd, f), v in pares.items()
            if nd in ("31.90.91.00", "31.91.91.00")
            and f[2:6] not in FONTES_EXCLUIR
        ) + sum(
            v for (nd, f), v in pares.items()
            if nd == "33.90.91.34"
            and f[2:6] not in FONTES_EMENDAS
        ),
        2,
    )

    if modo_dea == "mensal":
        dea = _dea_mensal_pares(pares, abater_dea_poderes=abater_dea_poderes, mes=mes)
    else:
        # a DEA so e deduzida em dezembro pela regra da STN; nos demais meses é zero
        dea = 0.0

    apos_rpps = sum(v for (nd, f), v in pares.items()
                    if nd == "31.90.01.00" and _rpps(f))
    pens_rpps = sum(v for (nd, f), v in pares.items()
                    if nd == "31.90.03.00" and _rpps(f))
    ieo = E.total(E.ler_periodo(mes))
    # dedução dos demais Poderes: apenas as fontes vinculadas (.8.)
    ded_apos = ieo["aposentadorias"]
    ded_pens = ieo["pensoes_rpps"]
    inativos = (apos_rpps - ded_apos) + (pens_rpps - ded_pens)
    # naturezas 86, 91, 92 e 94 nas fontes vinculadas (800, 801, 803, 804; sem 802)
    inativos += sum(
        v for (nd, f), v in pares.items()
        if nd in (
            "31.90.86.00", "31.91.86.00",
            "31.90.91.00", "31.91.91.00",
            "31.90.92.00", "31.91.92.00",
            "31.90.94.00", "31.91.94.00",
        )
        and f[2:6] in FONTES_VINCULADAS
    )
    inativos = round(inativos, 2)

    # usa-se a linha agregada do grupo 31 em cada fonte (as linhas filhas
    # repetem o mesmo valor e somá-las duplicaria)
    acs = round(
        sum(v for (nd, f), v in pares.items()
            if f[2:6] == "6.04" and nd in ("31.00.00.00", "33.90.34.00",
                                           "33.90.91.34", "33.90.92.34")),
        2,
    )
    enfermagem_base = round(
        sum(v for (nd, f), v in pares.items()
            if f[2:6] == "6.05" and nd in ("31.00.00.00", "33.90.34.00",
                                           "33.90.91.34", "33.90.92.34")),
        2,
    )
    enfermagem = round(enfermagem_base * pct_enfermagem_ano(ano), 2)

    return {
        "indenizacoes": indenizacoes,
        "judicial": judicial,
        "dea": dea,
        "inativos": inativos,
        "apos_rpps": apos_rpps,
        "pens_rpps": pens_rpps,
        "ded_apos": ded_apos,
        "ded_pens": ded_pens,
        "acs": acs,
        "enfermagem_base": enfermagem_base,
        "enfermagem": enfermagem,
        "total": round(indenizacoes + judicial + dea + inativos + acs + enfermagem, 2),
        "nao_executada": NE.valores().get(mes, 0.0),
    }


#: limites da LRF para o Poder Executivo estadual (art. 20, II)
LIMITE_MAXIMO = 0.49
LIMITE_PRUDENCIAL = 0.4655
LIMITE_ALERTA = 0.4410


def limites(rcl_ajustada: float, dtp: float) -> dict:
    """Percentual e limites em reais.

    ATENÇÃO À JANELA: numerador e denominador têm de cobrir o mesmo período.
    A DTP é de 12 meses e a RCL também. Dividir uma DTP de 10 meses por uma RCL
    de 12 produz um número plausível e errado — foi o que gerou os 44,32% do
    painel, quando o publicado é 55,17%.
    """
    if not rcl_ajustada:
        raise ValueError("RCL ajustada zerada")
    return {
        "percentual": dtp / rcl_ajustada * 100,
        "limite_maximo": round(rcl_ajustada * LIMITE_MAXIMO, 2),
        "limite_prudencial": round(rcl_ajustada * LIMITE_PRUDENCIAL, 2),
        "limite_alerta": round(rcl_ajustada * LIMITE_ALERTA, 2),
    }


def trajetoria_lc178(ano_ref: int, pct_dtp: float, rcl_ajustada: float) -> dict:
    """Trajetória de retorno ao limite da DTP (LC nº 178/2021, art. 15).

    Base de 2021 para o Poder Executivo do RN: 54,57% da RCL Ajustada
    (excedente de 5,57 p.p. sobre o limite máximo de 49,00%), com redutor
    mínimo anual de 10% do excedente (~0,56 p.p./ano) de 2023 até 2032.
    """
    base_2021 = 54.57
    limite_legal = 49.00
    excedente_2021 = round(base_2021 - limite_legal, 2)  # 5.57
    redutor_anual = round(excedente_2021 * 0.10, 2)      # 0.56

    cronograma = [
        (2021, base_2021, 0.00, "Base apurada (art. 15)"),
        (2022, base_2021, 0.00, "Marco inicial"),
        (2023, 54.01, redutor_anual, "Redução mín. 10% do excedente"),
        (2024, 53.46, redutor_anual, "Redução mín. 20% do excedente"),
        (2025, 52.90, redutor_anual, "Redução mín. 30% do excedente"),
        (2026, 52.34, redutor_anual, "Redução mín. 40% do excedente"),
        (2027, 51.79, redutor_anual, "Redução mín. 50% do excedente"),
        (2028, 51.23, redutor_anual, "Redução mín. 60% do excedente"),
        (2029, 50.67, redutor_anual, "Redução mín. 70% do excedente"),
        (2030, 50.11, redutor_anual, "Redução mín. 80% do excedente"),
        (2031, 49.56, redutor_anual, "Redução mín. 90% do excedente"),
        (2032, 49.00, redutor_anual, "Limite máximo LRF atingido"),
    ]
    teto_ano = next((t for y, t, _, _ in cronograma if y == ano_ref),
                    base_2021 if ano_ref < 2021 else limite_legal)
    excedente_atual = round(pct_dtp - teto_ano, 2)
    tabela = []
    for yr, teto_yr, red_yr, obs in cronograma:
        limite_rs = round(rcl_ajustada * (teto_yr / 100.0), 2) if rcl_ajustada else 0.0
        tabela.append({
            "ano": yr,
            "redutor_anual_pp": red_yr,
            "limite_maximo_pct": teto_yr,
            "limite_maximo_rs": limite_rs,
            "observacao": obs,
            "atual": yr == ano_ref,
        })
    return {
        "base_2021_pct": base_2021,
        "excedente_2021_pp": excedente_2021,
        "redutor_anual_pp": redutor_anual,
        "ano_ref": ano_ref,
        "limite_ano_pct": teto_ano,
        "limite_ano_rs": round(rcl_ajustada * (teto_ano / 100.0), 2) if rcl_ajustada else 0.0,
        "pct_dtp_atual": round(pct_dtp, 2),
        "diferenca_pp": excedente_atual,
        "cumprindo": pct_dtp <= teto_ano + 1e-6,
        "tabela": tabela,
    }


#: RCL do Anexo 3 do RREO homologada (2026, 4o bimestre)
RREO_ANEXO3 = os.path.join(AQUI, "dados", "siconfi", "rreo",
                           "RREO_RREO-Anexo_03_24_2026_p4.csv")


def rcl_ajustada_pessoal(caminho: str | None = None,
                         coluna: str = "TOTAL (ÚLTIMOS 12 MESES)") -> float:
    """RCL ajustada para os limites da despesa com pessoal (Anexo 3)."""
    import anexo3_msc as A3

    return A3.ler_rcl(caminho or RREO_ANEXO3, coluna).ajustada_pessoal


def limites_do_rreo(dtp_12m: float, caminho: str | None = None) -> dict:
    """Fecha a cadeia: RCL do Anexo 3 -> percentual e limites em reais.

    A DTP precisa ser a de 12 meses, na mesma janela da RCL.
    """
    rcl = rcl_ajustada_pessoal(caminho)
    return {"rcl_ajustada": rcl, **limites(rcl, dtp_12m)}


def main() -> int:
    mes = sys.argv[1] if len(sys.argv) > 1 else "Setembro"
    s = secoes(mes)
    print(f"MAPA — {mes}")
    print(f"  GND 31 (trava) ............. {s['gnd31']:>18,.2f}")
    print(f"  aposentadorias bruto ....... {s['aposentadorias_bruto']:>18,.2f}")
    print(f"  (-) dedução ................ {s['aposentadorias_deducao']:>18,.2f}")
    print(f"  aposentadorias líquido ..... {s['aposentadorias']:>18,.2f}")
    print(f"  pensões bruto .............. {s['pensoes_bruto']:>18,.2f}")
    print(f"  (-) dedução ................ {s['pensoes_deducao']:>18,.2f}")
    print(f"  pensões líquido ............ {s['pensoes']:>18,.2f}")
    print(f"  terceirização (L245) ....... {s['terceirizacao']:>18,.2f}")
    print(f"  vencimentos (L8) ........... {s['vencimentos']:>18,.2f}")
    print(f"  patronal (L102 líquida) .... {s['patronal']:>18,.2f}")
    print(f"  não executada (L251) ....... {s['nao_executada']:>18,.2f}")
    print(f"  DESPESA BRUTA (I) .......... {s['despesa_bruta']:>18,.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


