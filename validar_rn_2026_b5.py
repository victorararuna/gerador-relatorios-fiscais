# -*- coding: utf-8 -*-
"""Valida todos os anexos do RREO do RN (2026 B5) gerados pela MSC contra o publicado no Siconfi."""
from __future__ import annotations

import csv
import json
import os
import sys
from collections import defaultdict

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, "app"))

MSC = os.path.join(RAIZ, "dados", "rn_msc")
PUB = os.path.join(RAIZ, "dados", "rn_rreo_pub", "2026")
MAP = os.path.join(RAIZ, "dados", "mapeamentos")


def carregar_calib(nome: str):
    p = os.path.join(MAP, nome)
    if not os.path.exists(p):
        return None
    d = json.load(open(p, encoding="utf-8"))
    return d.get("subcategorias", d) if nome.startswith("anexo1") else d


def _ler_csv(anexo: int) -> list[dict]:
    arq = os.path.join(PUB, f"RREO_24_2026_bim5_anexo{anexo:02d}.csv")
    if not os.path.exists(arq):
        return []
    with open(arq, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh, delimiter=";"))


def cmp_anexo1(cel: dict, tol: float = 0.015) -> tuple[int, int, int, list]:
    """Compara Anexo 1 por (conta, coluna, ocorrencia) contra o publicado."""
    rows = _ler_csv(1)
    ocorr = defaultdict(int)
    ok = dif = aus = 0
    piores = []
    for r in rows:
        conta, coluna = r["conta"], r["coluna"]
        occ = ocorr[(conta, coluna)]
        ocorr[(conta, coluna)] += 1
        nosso = cel.get((conta, coluna, occ))
        v = float(r["valor"])
        if nosso is None:
            aus += 1
            continue
        if abs(nosso - v) <= tol:
            ok += 1
        else:
            dif += 1
            piores.append((conta, coluna, occ, nosso, v))
    return ok, dif, aus, piores


def cmp_anexo2(cel: dict, tol: float = 0.015) -> tuple[int, int, int, list]:
    """Compara Anexo 2 por (conta, coluna, bloco)."""
    import rreo_layout_oficial as LO
    rows = _ler_csv(2)
    bloco = 0
    ok = dif = aus = 0
    piores = []
    for r in rows:
        b = LO._bloco(r["conta"])
        if b is not None:
            bloco = b
        nosso = cel.get((r["conta"], r["coluna"], bloco))
        v = float(r["valor"])
        if nosso is None:
            aus += 1
            continue
        if abs(nosso - v) <= tol:
            ok += 1
        else:
            dif += 1
            piores.append((r["conta"], r["coluna"], bloco, nosso, v))
    return ok, dif, aus, piores


def cmp_anexo3(v_rcl: dict, tol: float = 0.015) -> tuple[int, int, int, list]:
    """Compara Anexo 3 (RCL) contra o publicado na coluna TOTAL (ÚLTIMOS 12 MESES)."""
    rows = _ler_csv(3)
    col = "TOTAL (ÚLTIMOS 12 MESES)"
    mapa = {
        "RECEITAS CORRENTES (I)": v_rcl.get("receitas_correntes"),
        "DEDUÇÕES (II)": v_rcl.get("deducoes"),
        "Transferências Constitucionais e Legais": v_rcl.get("transferencias"),
        "Contrib. do Servidor para o Plano de Previdência": v_rcl.get("contrib_servidor"),
        "Compensações Financ. entre Regimes Previdência": v_rcl.get("compensacao"),
        "Rendimentos de Aplicações de Recursos Previdenciários": v_rcl.get("rend_prev"),
        "Dedução de Receita para Formação do FUNDEB": v_rcl.get("fundeb"),
        "RECEITA CORRENTE LÍQUIDA (III) = (I - II)": v_rcl.get("rcl"),
    }
    ok = dif = aus = 0
    piores = []
    for r in rows:
        if r["coluna"] != col:
            continue
        conta = r["conta"]
        if conta not in mapa:
            continue
        nosso = mapa[conta]
        v = float(r["valor"])
        if nosso is None:
            aus += 1
        elif abs(nosso - v) <= tol:
            ok += 1
        else:
            dif += 1
            piores.append((conta, col, 0, nosso, v))
    return ok, dif, aus, piores


def cmp_cod(cel: dict, anexo: int, tol: float = 0.015) -> tuple[int, int, int, list]:
    """Compara Anexos 4 e 6 por (cod_conta, coluna)."""
    rows = _ler_csv(anexo)
    pub = {}
    for r in rows:
        cod = (r.get("cod_conta") or r["conta"]).strip()
        pub.setdefault((cod, r["coluna"]), float(r["valor"]))
    achou = {(c, col): v for (c, col, _b), v in cel.items()}
    ok = dif = aus = 0
    piores = []
    for k, v in pub.items():
        if k not in achou:
            aus += 1
            continue
        nosso = achou[k]
        if abs(nosso - v) <= tol:
            ok += 1
        else:
            dif += 1
            piores.append((k[0], k[1], 0, nosso, v))
    return ok, dif, aus, piores


def cmp_anexo7(res, tol: float = 0.015) -> tuple[int, int, int, list]:
    import rreo_layout_anexos as L
    cel = L.anexo7(res)
    rows = _ler_csv(7)
    ok = dif = aus = 0
    piores = []
    for r in rows:
        if r["conta"] != "TOTAL (III) = (I + II)":
            continue
        nosso = cel.get((r["conta"], r["coluna"]))
        v = float(r["valor"])
        if nosso is None:
            aus += 1
        elif abs(nosso - v) <= tol:
            ok += 1
        else:
            dif += 1
            piores.append((r["conta"], r["coluna"], 0, nosso, v))
    return ok, dif, aus, piores


def cmp_anexo13(saldos: dict, desp_2026: float, tol: float = 0.015) -> tuple[int, int, int, list]:
    rows = _ler_csv(13)
    col_atu = "SALDO FINAL ATÉ O BIMESTRE"
    mapa = {
        ("TotalDeAtivosPPP", col_atu): saldos.get("total_ativos"),
        ("AtivosContabilizadosNaSPEPPP", col_atu): saldos.get("ativos_spe"),
        ("TotalDePassivosPPP", col_atu): saldos.get("total_passivos"),
        ("ObrigacoesNaoRelacionadasAServicosPPP", col_atu): saldos.get("obrigacoes_spe"),
        ("AtosPotenciaisPassivosPPP", col_atu): saldos.get("atos_potenciais"),
        ("GarantiasDePPP", col_atu): saldos.get("garantias"),
        ("DespesasPPPEnteFederado", "EXERCÍCIO CORRENTE (EC)"): desp_2026,
    }
    ok = dif = aus = 0
    piores = []
    for r in rows:
        k = ((r.get("cod_conta") or "").strip(), r["coluna"])
        if k not in mapa:
            continue
        nosso = mapa[k]
        v = float(r["valor"])
        if nosso is None:
            aus += 1
        elif abs(nosso - v) <= tol:
            ok += 1
        else:
            dif += 1
            piores.append((r["conta"], r["coluna"], 0, nosso, v))
    return ok, dif, aus, piores


def main() -> int:
    import rreo_gerador as G
    import rreo_anexo1_completo as A1
    import rreo_anexo2_completo as A2
    import rcl_msc
    import rreo_anexo4_completo as A4
    import rreo_anexo6_completo as A6
    import rreo_anexo13 as A13

    print("================================================================")
    print("VALIDAÇÃO RN 2026 B5 (Jan-Out/2026) — MSC vs Siconfi Publicado")
    print("================================================================\n")

    res = G.apurar(MSC, 2026, 5)
    resultados = []

    # Anexo 1
    calib1 = carregar_calib("anexo1_subcategorias_rn.json")
    raw1 = json.load(open(os.path.join(MAP, "anexo1_subcategorias_rn.json"), encoding="utf-8"))
    cel1 = A1.celulas(
        MSC, 2026, 5,
        subcategorias=calib1,
        incluir_reserva_no_total=raw1.get("incluir_reserva_no_total", False),
    )
    resultados.append(("Anexo 01 (Balanço Orçamentário)", *cmp_anexo1(cel1)))

    # Anexo 2
    cel2 = A2.celulas(
        MSC, 2026, 5,
        mapa_subfuncoes=os.path.join(MAP, "anexo2_subfuncoes_rn.json"),
    )
    resultados.append(("Anexo 02 (Função/Subfunção)", *cmp_anexo2(cel2)))

    # Anexo 3
    rcl_msc.ACERVO = MSC
    v_rcl = rcl_msc.apurar(2026, 10)
    resultados.append(("Anexo 03 (RCL - 12 meses)", *cmp_anexo3(v_rcl)))

    # Anexo 4 (sem gabarito publicado na apuração pura, mas comparando com publicado)
    cel4 = A4.celulas(MSC, 2026, 5, calibracao=carregar_calib("anexo4_rn.json"))
    resultados.append(("Anexo 04 (RPPS e Militares - MSC pura)", *cmp_cod(cel4, 4)))

    # Anexo 6 (MSC pura, chaves_cod=True)
    cel6 = A6.celulas(MSC, 2026, 5, calibracao=carregar_calib("anexo6_rn.json"), chaves_cod=True)
    resultados.append(("Anexo 06 (Primário/Nominal - MSC pura)", *cmp_cod(cel6, 6)))

    # Anexo 7
    resultados.append(("Anexo 07 (Restos a Pagar - Total)", *cmp_anexo7(res)))

    # Anexo 13
    A13.ACERVO = MSC
    s13 = A13.saldos(2026, 10)
    d13 = A13.despesa_contrato(2026, 10)
    resultados.append(("Anexo 13 (PPP - Quadro I + EC)", *cmp_anexo13(s13, d13)))

    tot_ok = tot_dif = tot_aus = 0
    for nome, ok, dif, aus, piores in resultados:
        comp = ok + dif
        pct = (ok / comp * 100) if comp else 0.0
        tot_ok += ok
        tot_dif += dif
        tot_aus += aus
        print(f"{nome:42s} | exatas {ok:4d}/{comp:<4d} ({pct:6.2f}%) | div {dif:3d} | aus {aus:3d}")
        for conta, col, occ, n, v in sorted(piores, key=lambda x: -abs(x[3] - x[4]))[:8]:
            print(f"   DIV {conta[:40]:<42} {col[:22]:<24} msc={n:>15,.2f} pub={v:>15,.2f} dif={n-v:>13,.2f}")

    tot_comp = tot_ok + tot_dif
    print("-" * 92)
    print(f"{'TOTAL APURADO (MSC pura vs Publicado)':42s} | exatas {tot_ok:4d}/{tot_comp:<4d} ({tot_ok/tot_comp*100:6.2f}%) | div {tot_dif:3d} | aus {tot_aus:3d}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
