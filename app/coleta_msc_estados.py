# -*- coding: utf-8 -*-
"""Coleta das Matrizes de Saldos Contábeis (MSC) dos Estados na API aberta do Siconfi.

1. Descobre ao vivo quais dos 27 entes estaduais (26 Estados + DF) já têm a
   MSC de outubro/2026 publicada (`--descobrir`).
2. Baixa diretamente do Siconfi as matrizes dos últimos 12 meses
   (Nov/2025 a Out/2026) no formato longo compatível com `app/leitor_msc.py`:

   `dados/msc_estados/<UF>/MSC_<ibge>_<ano>_m<mes:02d>_<MATRIZ>_msc_<grupo>_classe<c>_<tv>.csv`

Uso:
    python app/coleta_msc_estados.py --descobrir
    python app/coleta_msc_estados.py --todas-outubro
    python app/coleta_msc_estados.py --ufs AL,CE
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

RAIZ = Path(__file__).resolve().parent.parent
DESTINO_PADRAO = RAIZ / "dados" / "msc_estados"
BASE_URL = "https://apidatalake.tesouro.gov.br/ords/siconfi/tt/"
LIMITE = 5000

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE

UA = {
    "Accept": "application/json",
    "User-Agent": "gerador-relatorios-fiscais-2026/1.0",
}

ESTADOS: Dict[int, str] = {
    11: "RO", 12: "AC", 13: "AM", 14: "RR", 15: "PA", 16: "AP", 17: "TO",
    21: "MA", 22: "PI", 23: "CE", 24: "RN", 25: "PB", 26: "PE", 27: "AL",
    28: "SE", 29: "BA", 31: "MG", 32: "ES", 33: "RJ", 35: "SP", 41: "PR",
    42: "SC", 43: "RS", 50: "MS", 51: "MT", 52: "GO", 53: "DF",
}
NOMES_ESTADOS: Dict[str, str] = {
    "RO": "Governo do Estado de Rondônia",
    "AC": "Governo do Estado do Acre",
    "AM": "Governo do Estado do Amazonas",
    "RR": "Governo do Estado de Roraima",
    "PA": "Governo do Estado do Pará",
    "AP": "Governo do Estado do Amapá",
    "TO": "Governo do Estado do Tocantins",
    "MA": "Governo do Estado do Maranhão",
    "PI": "Governo do Estado do Piauí",
    "CE": "Governo do Estado do Ceará",
    "RN": "Governo do Estado do Rio Grande do Norte",
    "PB": "Governo do Estado da Paraíba",
    "PE": "Governo do Estado de Pernambuco",
    "AL": "Governo do Estado de Alagoas",
    "SE": "Governo do Estado de Sergipe",
    "BA": "Governo do Estado da Bahia",
    "MG": "Governo do Estado de Minas Gerais",
    "ES": "Governo do Estado do Espírito Santo",
    "RJ": "Governo do Estado do Rio de Janeiro",
    "SP": "Governo do Estado de São Paulo",
    "PR": "Governo do Estado do Paraná",
    "SC": "Governo do Estado de Santa Catarina",
    "RS": "Governo do Estado do Rio Grande do Sul",
    "MS": "Governo do Estado de Mato Grosso do Sul",
    "MT": "Governo do Estado de Mato Grosso",
    "GO": "Governo do Estado de Goiás",
    "DF": "Governo do Distrito Federal",
}
UF2ENTE: Dict[str, int] = {uf: ibge for ibge, uf in ESTADOS.items()}

ENDPOINT = {
    1: "msc_patrimonial", 2: "msc_patrimonial", 3: "msc_patrimonial", 4: "msc_patrimonial",
    5: "msc_orcamentaria", 6: "msc_orcamentaria",
    7: "msc_controle", 8: "msc_controle",
}
GRUPO = {
    1: "patrimonial", 2: "patrimonial", 3: "patrimonial", 4: "patrimonial",
    5: "orcamentaria", 6: "orcamentaria",
    7: "controle", 8: "controle",
}

COLUNAS = (
    "tipo_matriz", "cod_ibge", "classe_conta", "conta_contabil",
    "poder_orgao", "ano_fonte_recursos", "fonte_recursos", "funcao",
    "subfuncao", "exercicio", "mes_referencia", "educacao_saude",
    "data_referencia", "entrada_msc", "natureza_despesa",
    "ano_inscricao", "natureza_receita", "valor", "natureza_conta",
    "tipo_valor", "complemento_fonte", "fonte_sigel", "fonte_programa",
    "destinacao",
)


def _get_json(endpoint: str, params: Dict, timeout: int = 120, tentativas: int = 6) -> Optional[dict]:
    url = BASE_URL + endpoint + "?" + urllib.parse.urlencode(params)
    for t in range(tentativas):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout, context=CTX) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            if err.code == 404:
                return None
            if err.code == 429 or 500 <= err.code < 600:
                espera = 8.0 * (2 ** t)
                print(
                    f"    HTTP {err.code} em {endpoint} ({params.get('id_ente')}/"
                    f"{params.get('an_referencia')}-{params.get('me_referencia'):02d}/"
                    f"c{params.get('classe_conta')}) — aguardando {espera:.0f}s",
                    flush=True,
                )
                time.sleep(espera)
                continue
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
            if t == tentativas - 1:
                raise
            time.sleep(3.0 * (t + 1))
    raise RuntimeError(f"Falha persistente em {endpoint}: {params}")


def nome_arquivo(ente: int, ano: int, mes: int, classe: int, tipo_valor: str,
                 tipo_matriz: str = "MSCC") -> str:
    return (
        f"MSC_{ente}_{ano}_m{mes:02d}_{tipo_matriz.upper()}_msc_"
        f"{GRUPO[classe]}_classe{classe}_{tipo_valor}.csv"
    )


def descobrir_outubro(ano: int = 2026, mes: int = 10,
                      destino: Path = DESTINO_PADRAO) -> Dict[str, dict]:
    """Consulta os 27 entes estaduais para saber quem já publicou `ano-mes`."""
    resultado: Dict[str, dict] = {}
    for ibge, uf in sorted(ESTADOS.items(), key=lambda kv: kv[1]):
        params = {
            "id_ente": ibge,
            "an_referencia": ano,
            "me_referencia": mes,
            "co_tipo_matriz": "MSCC",
            "classe_conta": 6,
            "id_tv": "ending_balance",
            "limit": 1,
            "offset": 0,
        }
        try:
            dados = _get_json("msc_orcamentaria", params, timeout=45, tentativas=4)
            itens = (dados or {}).get("items") or []
            disponivel = len(itens) > 0
            resultado[uf] = {"ibge": ibge, "disponivel": disponivel}
            status = "DISPONÍVEL" if disponivel else "pendente"
        except Exception as exc:  # noqa: BLE001
            resultado[uf] = {"ibge": ibge, "disponivel": False, "erro": str(exc)}
            status = f"ERRO: {exc}"
        print(f"  {uf} ({ibge}): {status}", flush=True)
        time.sleep(0.25)

    destino.mkdir(parents=True, exist_ok=True)
    arq = destino / f"_disponibilidade_{ano}_{mes:02d}.json"
    with open(arq, "w", encoding="utf-8") as fh:
        json.dump(resultado, fh, ensure_ascii=False, indent=2)
    return resultado


def baixar_fatia(ente: int, ano: int, mes: int, classe: int, tipo_valor: str,
                 tipo_matriz: str = "MSCC", pausa: float = 0.25) -> List[dict]:
    linhas: List[dict] = []
    offset = 0
    endpoint = ENDPOINT[classe]
    while True:
        params = {
            "id_ente": ente,
            "an_referencia": ano,
            "me_referencia": mes,
            "co_tipo_matriz": tipo_matriz.upper(),
            "classe_conta": classe,
            "id_tv": tipo_valor,
            "limit": LIMITE,
            "offset": offset,
        }
        dados = _get_json(endpoint, params, timeout=180, tentativas=6)
        if not dados:
            break
        itens = dados.get("items") or []
        linhas.extend(itens)
        if not dados.get("hasMore") or not itens:
            break
        offset += len(itens)
        if pausa > 0:
            time.sleep(pausa)
    return linhas


def gravar_csv(caminho: Path, linhas: Sequence[dict]) -> int:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with open(caminho, "w", encoding="utf-8", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=COLUNAS, extrasaction="ignore", delimiter=";")
        wr.writeheader()
        wr.writerows(linhas)
    return len(linhas)


def fatias_12m(ano: int = 2026, mes_ref: int = 10) -> List[Tuple[int, int, int, str, str]]:
    """Lista completa de (ano, mes, classe, tipo_valor, tipo_matriz) para os últimos 12 meses."""
    alvos: List[Tuple[int, int, int, str, str]] = []
    # Janela de 12 meses (Nov/2025 .. Out/2026): classe 6 period_change
    a, m = ano, mes_ref
    janela = []
    for _ in range(12):
        janela.append((a, m))
        m -= 1
        if m == 0:
            a, m = a - 1, 12
    for aa, mm in reversed(janela):
        alvos.append((aa, mm, 6, "period_change", "MSCC"))

    # Classes 3 e 4 (juros nominais, variações monetárias/cambiais): ending_balance no mês ref
    # + classe 1, 2, 5, 6, 8 em ending_balance no mês ref
    for classe in (1, 2, 3, 4, 5, 6, 8):
        alvos.append((ano, mes_ref, classe, "ending_balance", "MSCC"))

    # Encerramento do exercício anterior (31/12/2025): classes 1, 2, 6 (MSCE com fallback MSCC), 8
    for classe in (1, 2, 6, 8):
        alvos.append((ano - 1, 12, classe, "ending_balance", "MSCC"))

    return list(dict.fromkeys(alvos))


def _executar_tarefa(uf: str, ano: int, mes: int, classe: int, tv: str, matriz: str,
                     raiz: Path, manifesto: dict, trava: threading.Lock) -> str:
    ente = UF2ENTE[uf]
    pasta = raiz / uf
    caminho = pasta / nome_arquivo(ente, ano, mes, classe, tv, matriz)
    chave = f"{uf}|{ano}-{mes:02d}|c{classe}|{tv}|{matriz}"

    if caminho.exists() and caminho.stat().st_size > 100:
        with trava:
            manifesto[chave] = {"status": "cache", "bytes": caminho.stat().st_size}
        return f"{chave} [cache]"

    t0 = time.time()
    linhas = baixar_fatia(ente, ano, mes, classe, tv, matriz)
    # Para Dez/(ano-1) classe 6, tentar MSCE como complemento caso exista encerramento
    if not linhas and ano == 2025 and mes == 12 and classe == 6:
        linhas = baixar_fatia(ente, ano, mes, classe, tv, "MSCE")
    if not linhas:
        with trava:
            manifesto[chave] = {"status": "vazio", "bytes": 0}
        return f"{chave} [vazio]"

    n = gravar_csv(caminho, linhas)
    with trava:
        manifesto[chave] = {
            "status": "ok",
            "linhas": n,
            "bytes": caminho.stat().st_size,
            "segundos": round(time.time() - t0, 1),
        }
    return f"{chave} {n} linhas ({time.time() - t0:.1f}s)"


def baixar_estados(ufs: Sequence[str], ano: int = 2026, mes_ref: int = 10,
                   raiz: Path = DESTINO_PADRAO, paralelo: int = 3) -> dict:
    combos = fatias_12m(ano, mes_ref)
    tarefas = [(uf, aa, mm, cl, tv, mat) for uf in ufs for (aa, mm, cl, tv, mat) in combos]
    print(f"Baixando {len(ufs)} UF(s) x {len(combos)} fatias = {len(tarefas)} arquivo(s)...", flush=True)

    manifesto: dict = {}
    trava = threading.Lock()
    t0 = time.time()
    feitos = 0
    erros = 0
    with ThreadPoolExecutor(max_workers=paralelo) as pool:
        futs = {
            pool.submit(_executar_tarefa, uf, aa, mm, cl, tv, mat, raiz, manifesto, trava):
            (uf, aa, mm, cl, tv)
            for (uf, aa, mm, cl, tv, mat) in tarefas
        }
        for fut in as_completed(futs):
            feitos += 1
            try:
                msg = fut.result()
            except Exception as exc:  # noqa: BLE001
                erros += 1
                uf, aa, mm, cl, tv = futs[fut]
                msg = f"{uf}|{aa}-{mm:02d}|c{cl}|{tv} ERRO {type(exc).__name__}: {exc}"
            if feitos % 20 == 0 or "ERRO" in msg or feitos == len(tarefas):
                print(f"  [{feitos}/{len(tarefas)}] {msg}", flush=True)

    # Também garantir MSCE de Dez/(ano-1) classe 6 caso o estado tenha enviado encerramento separado
    # (usado no saldo de abertura do Anexo 07 e DCL 31/12 se o MSCC de dezembro estiver zerado)
    arq_man = raiz / "_manifesto.json"
    anterior = {}
    if arq_man.exists():
        try:
            anterior = json.loads(arq_man.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            anterior = {}
    anterior.update(manifesto)
    arq_man.write_text(json.dumps(anterior, ensure_ascii=False, indent=1), encoding="utf-8")
    mb = sum(v.get("bytes", 0) for v in manifesto.values()) / (1024 * 1024)
    print(f"Concluído em {time.time() - t0:.1f}s | {mb:.1f} MB novos | erros: {erros}", flush=True)
    return manifesto


def main() -> int:
    ap = argparse.ArgumentParser(description="Coleta MSC dos Estados na API aberta do Siconfi.")
    ap.add_argument("--descobrir", action="store_true", help="Consulta os 27 estados para Out/2026")
    ap.add_argument("--todas-outubro", action="store_true", help="Descobre e baixa todos os estados com Out/2026")
    ap.add_argument("--ufs", help="Lista de UFs separadas por vírgula (ex.: AL,CE)")
    ap.add_argument("--ano", type=int, default=2026)
    ap.add_argument("--mes", type=int, default=10)
    ap.add_argument("--paralelo", type=int, default=3)
    ap.add_argument("--raiz", default=str(DESTINO_PADRAO))
    args = ap.parse_args()

    raiz = Path(args.raiz)

    if args.descobrir and not args.todas_outubro and not args.ufs:
        disp = descobrir_outubro(args.ano, args.mes, raiz)
        prontos = [uf for uf, info in disp.items() if info.get("disponivel")]
        pendentes = [uf for uf, info in disp.items() if not info.get("disponivel")]
        print(f"\nDisponíveis ({len(prontos)}): {', '.join(prontos)}")
        print(f"Pendentes ({len(pendentes)}): {', '.join(pendentes)}")
        return 0

    if args.todas_outubro:
        arq_disp = raiz / f"_disponibilidade_{args.ano}_{args.mes:02d}.json"
        if arq_disp.exists():
            disp = json.loads(arq_disp.read_text(encoding="utf-8"))
        else:
            disp = descobrir_outubro(args.ano, args.mes, raiz)
        ufs = sorted(uf for uf, info in disp.items() if info.get("disponivel"))
    elif args.ufs:
        ufs = [u.strip().upper() for u in args.ufs.split(",") if u.strip()]
    else:
        ap.print_help()
        return 1

    baixar_estados(ufs, args.ano, args.mes, raiz, args.paralelo)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
