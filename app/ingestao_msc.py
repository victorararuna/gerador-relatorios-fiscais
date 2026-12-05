# -*- coding: utf-8 -*-
"""Ingestão unificada de Matrizes de Saldos Contábeis (MSC) — MSC-first.

Aceita:
1. Diretório local já contendo arquivos no padrão ``leitor_msc.PADRAO``
   (``MSC_<ibge>_<ano>_m<mm>_<tipo>_msc_<grupo>_classe<c>_<tv>.csv``) ou CSVs 16 colunas.
2. Bytes de um arquivo ``.zip`` contendo CSVs (16 colunas ou formato longo Siconfi).
3. Bytes de um ``.csv`` 16 colunas SIAFIC (ex.: ``24EX-2026-03.csv``) ou ``.csv`` longo API Siconfi.

Normaliza o formato 16 colunas (quebra CR ``\\r``, ``FS`` -> ``funcao[:2]`` / ``subfuncao[2:]``,
``FR`` -> ``ano_fonte_recursos = fr[0]`` + ``fonte_recursos = fr`` 4 dígitos) gravando no padrão
``MSC_<ibge>_<ano>_m<mm>_MSCC_msc_<grupo>_classe<c>_<tv>.csv`` aceito por ``leitor_msc.Acervo``.
"""
from __future__ import annotations

import csv
import io
import os
import re
import tempfile
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

from app.leitor_msc import Acervo, PADRAO

__all__ = ["ingerir_msc", "normalizar_csv_16_colunas"]

_GRUPO_POR_CLASSE = {
    1: "patrimonial",
    2: "patrimonial",
    3: "patrimonial",
    4: "patrimonial",
    5: "orcamentaria",
    6: "orcamentaria",
    7: "controle",
    8: "controle",
}

_COLUNAS_LONGO = [
    "mes_referencia",
    "tipo_matriz",
    "classe_conta",
    "conta_contabil",
    "poder_orgao",
    "financeiro_permanente",
    "ano_inscricao",
    "divida_consolidada",
    "ind_superavit_financeiro",
    "fonte_recursos",
    "ano_fonte_recursos",
    "complemento_fonte",
    "funcao",
    "subfuncao",
    "natureza_receita",
    "natureza_despesa",
    "educacao_saude",
    "valor",
    "tipo_valor",
    "natureza_conta",
]


def _grupo_classe(classe: int) -> str:
    return _GRUPO_POR_CLASSE.get(classe, "orcamentaria")


def _inferir_ibge_ano_mes(nome_arquivo: str, texto: str) -> Tuple[str, int, int]:
    """Extrai (ibge, ano, mes) do nome do arquivo ou do cabeçalho da MSC 16 colunas."""
    m = PADRAO.match(os.path.basename(nome_arquivo))
    if m:
        return m.group(1), int(m.group(2)), int(m.group(3))

    m16 = re.search(r"(\d{2})EX[-_](\d{4})[-_](\d{2})", os.path.basename(nome_arquivo), re.I)
    ibge = m16.group(1) if m16 else "24"
    ano = int(m16.group(2)) if m16 else 0
    mes = int(m16.group(3)) if m16 else 0

    primeira_linha = texto.lstrip().splitlines()[0] if texto.strip() else ""
    if ";" in primeira_linha:
        partes = [p.strip() for p in primeira_linha.split(";")]
        if len(partes) >= 2:
            if not ibge or ibge == "24":
                dig = re.sub(r"\D", "", partes[0])
                if dig:
                    ibge = dig[:2] if len(dig) >= 2 else dig
            m_per = re.match(r"(\d{4})-(\d{2})", partes[1])
            if m_per:
                ano = int(m_per.group(1))
                mes = int(m_per.group(2))
    return ibge or "24", ano or 2026, mes or 1


def normalizar_csv_16_colunas(
    conteudo: Union[bytes, str],
    nome_arquivo: str,
    dir_destino: str,
) -> List[str]:
    """Converte um CSV 16 colunas SIAFIC para arquivos no padrão ``leitor_msc.PADRAO``."""
    if isinstance(conteudo, bytes):
        texto = conteudo.decode("utf-8-sig", errors="replace")
    else:
        texto = conteudo
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")

    ibge, ano, mes = _inferir_ibge_ano_mes(nome_arquivo, texto)
    linhas = [ln for ln in texto.splitlines() if ln.strip()]
    if not linhas:
        return []

    # Pula linha de metadados (ente;AAAA-MM) e cabeçalho CONTA;IC1;...
    idx_inicio = 0
    for i, ln in enumerate(linhas[:5]):
        if ln.upper().startswith("CONTA;"):
            idx_inicio = i + 1
            break
    if idx_inicio == 0 and len(linhas) > 1 and ";" in linhas[0] and len(linhas[0].split(";")) <= 4:
        idx_inicio = 1

    buckets: Dict[Tuple[int, str], List[Dict[str, Any]]] = defaultdict(list)
    reader = csv.reader(linhas[idx_inicio:], delimiter=";")

    for row in reader:
        if len(row) < 16:
            continue
        conta = row[0].strip()
        if not conta or not conta[0].isdigit():
            continue
        classe = int(conta[0])

        atributos: Dict[str, str] = {}
        for j in range(1, 13, 2):
            val = row[j].strip()
            tipo = row[j + 1].strip().upper()
            if tipo and val:
                atributos[tipo] = val

        valor_raw = row[13].strip().replace(",", ".")
        try:
            valor = float(valor_raw)
        except ValueError:
            continue
        tipo_valor = row[14].strip() or "ending_balance"
        natureza_conta = row[15].strip().upper() or "D"

        fs = atributos.get("FS", "")
        funcao = fs[:2] if len(fs) >= 2 else fs
        subfuncao = fs[2:] if len(fs) > 2 else ""

        fr_raw = atributos.get("FR", "")
        fr = fr_raw.zfill(4) if fr_raw and len(fr_raw) < 4 else fr_raw
        ano_fr = fr[0] if fr else ""

        reg = {
            "mes_referencia": mes,
            "tipo_matriz": "MSCC",
            "classe_conta": classe,
            "conta_contabil": conta,
            "poder_orgao": atributos.get("PO", ""),
            "financeiro_permanente": atributos.get("FP", ""),
            "ano_inscricao": atributos.get("AI", ""),
            "divida_consolidada": atributos.get("DC", ""),
            "ind_superavit_financeiro": atributos.get("SF", ""),
            "fonte_recursos": fr,
            "ano_fonte_recursos": ano_fr,
            "complemento_fonte": atributos.get("CO", ""),
            "funcao": funcao,
            "subfuncao": subfuncao,
            "natureza_receita": atributos.get("NR", ""),
            "natureza_despesa": atributos.get("ND", ""),
            "educacao_saude": atributos.get("ES", ""),
            "valor": f"{valor:.2f}",
            "tipo_valor": tipo_valor,
            "natureza_conta": natureza_conta,
        }
        buckets[(classe, tipo_valor)].append(reg)

    os.makedirs(dir_destino, exist_ok=True)
    gerados: List[str] = []
    for (classe, tv), registros in sorted(buckets.items()):
        grupo = _grupo_classe(classe)
        nome_out = f"MSC_{ibge}_{ano}_m{mes:02d}_MSCC_msc_{grupo}_classe{classe}_{tv}.csv"
        caminho_out = os.path.join(dir_destino, nome_out)
        with open(caminho_out, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=_COLUNAS_LONGO, delimiter=";")
            writer.writeheader()
            writer.writerows(registros)
        gerados.append(caminho_out)
    return gerados


def _eh_formato_longo(conteudo: bytes) -> bool:
    cab = conteudo[:512].decode("utf-8-sig", errors="replace").lower()
    return "conta_contabil" in cab and "tipo_valor" in cab


def _resumir_acervo(dir_acervo: str, ente: str = "") -> Dict[str, Any]:
    acervo = Acervo(dir_acervo)
    anos = list(acervo.anos)
    meses_por_ano = {a: acervo.meses(a) for a in anos}
    classes: set[int] = set()
    tipos_valor: set[str] = set()
    ibges: set[str] = set()
    total_arquivos = 0

    for nome in os.listdir(dir_acervo):
        m = PADRAO.match(nome)
        if m:
            total_arquivos += 1
            ibges.add(m.group(1))
            classes.add(int(m.group(6)))
            tipos_valor.add(m.group(7))

    ibge = sorted(ibges)[0] if ibges else ""
    return {
        "ente": ente or (f"UF-{ibge}" if ibge else ""),
        "ibge": ibge,
        "anos": anos,
        "meses_por_ano": meses_por_ano,
        "classes": sorted(classes),
        "tipos_valor": sorted(tipos_valor),
        "dir_acervo": dir_acervo,
        "total_arquivos": total_arquivos,
    }


def ingerir_msc(
    origem: Union[bytes, str, Path],
    nome_arquivo: str = "msc.csv",
    dir_destino: Optional[str] = None,
    ente: str = "",
) -> Dict[str, Any]:
    """Ingere MSC a partir de diretório local ou bytes (.zip / .csv 16 col / .csv longo).

    Retorna ``{ente, ibge, anos, meses_por_ano, classes, tipos_valor, dir_acervo, total_arquivos}``.
    """
    if isinstance(origem, (str, Path)) and os.path.isdir(str(origem)):
        dir_src = str(origem)
        tem_padrao = any(PADRAO.match(f) for f in os.listdir(dir_src))
        if tem_padrao:
            return _resumir_acervo(dir_src, ente=ente)

        dest = dir_destino or tempfile.mkdtemp(prefix="msc_acervo_")
        os.makedirs(dest, exist_ok=True)
        for root, _, files in os.walk(dir_src):
            for fn in files:
                if not fn.lower().endswith(".csv"):
                    continue
                fp = os.path.join(root, fn)
                with open(fp, "rb") as f:
                    raw = f.read()
                if PADRAO.match(fn) or _eh_formato_longo(raw):
                    out = os.path.join(dest, fn)
                    with open(out, "wb") as fw:
                        fw.write(raw)
                else:
                    normalizar_csv_16_colunas(raw, fn, dest)
        return _resumir_acervo(dest, ente=ente)

    if isinstance(origem, (str, Path)):
        with open(str(origem), "rb") as f:
            raw_bytes = f.read()
        nome_arquivo = os.path.basename(str(origem))
    else:
        raw_bytes = origem

    dest = dir_destino or tempfile.mkdtemp(prefix="msc_acervo_")
    os.makedirs(dest, exist_ok=True)

    if nome_arquivo.lower().endswith(".zip") or zipfile.is_zipfile(io.BytesIO(raw_bytes)):
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
            for info_zip in zf.infolist():
                if info_zip.is_dir() or not info_zip.filename.lower().endswith(".csv"):
                    continue
                fn = os.path.basename(info_zip.filename)
                raw = zf.read(info_zip.filename)
                if PADRAO.match(fn) or _eh_formato_longo(raw):
                    with open(os.path.join(dest, fn), "wb") as fw:
                        fw.write(raw)
                else:
                    normalizar_csv_16_colunas(raw, fn, dest)
        return _resumir_acervo(dest, ente=ente)

    if PADRAO.match(os.path.basename(nome_arquivo)) or _eh_formato_longo(raw_bytes):
        out = os.path.join(dest, os.path.basename(nome_arquivo))
        with open(out, "wb") as fw:
            fw.write(raw_bytes)
    else:
        normalizar_csv_16_colunas(raw_bytes, nome_arquivo, dest)

    return _resumir_acervo(dest, ente=ente)
