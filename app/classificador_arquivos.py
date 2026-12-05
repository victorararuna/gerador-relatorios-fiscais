# -*- coding: utf-8 -*-
"""Classificador inteligente de arquivos em lote por conteúdo real.

Classifica arquivos avulsos ou pacotes .zip (descompactados em memória)
pelos seus cabeçalhos, colunas, estruturas JSON/XLS/XLSX/PDF/CSV,
retornando diagnóstico completo para ingestão e validação fiscal.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import tempfile
import zipfile
from typing import Any, Dict, List, Optional, Tuple

from app import fonte_sigef
from app import leitor_pdf
from app import leitor_xls

try:
    import openpyxl
except ImportError:  # pragma: no cover
    openpyxl = None


# ---------------------------------------------------------------------------
# Constantes e metadados dos tipos suportados
# ---------------------------------------------------------------------------

TIPOS_DOCUMENTO: Dict[str, Dict[str, Any]] = {
    "msc_16col": {
        "categoria": "msc",
        "nome_tipo": "MSC (Formato 16 Colunas / Instância)",
        "relatorios_atendidos": ["RGF-01", "RGF-02", "RGF-03", "RGF-04", "RREO-01", "RREO-03"],
    },
    "msc_longo": {
        "categoria": "msc",
        "nome_tipo": "MSC (Formato Longo Siconfi)",
        "relatorios_atendidos": ["RGF-01", "RGF-02", "RGF-03", "RGF-04", "RREO-01", "RREO-03"],
    },
    "sigef_comparativo_despesa": {
        "categoria": "complementar",
        "nome_tipo": "SIGEF - Comparativo da Despesa",
        "relatorios_atendidos": ["RREO-01", "RREO-02"],
    },
    "sigef_ieo_162233": {
        "categoria": "complementar",
        "nome_tipo": "SIGEF - IEO 162233",
        "relatorios_atendidos": ["RREO-01", "RREO-06"],
    },
    "sigef_ieo_162011": {
        "categoria": "complementar",
        "nome_tipo": "SIGEF - IEO 162011",
        "relatorios_atendidos": ["RREO-01", "RREO-06"],
    },
    "sigef_balancete_86331": {
        "categoria": "complementar",
        "nome_tipo": "SIGEF - Balancete 86331",
        "relatorios_atendidos": ["RGF-01", "RGF-02", "RREO-01"],
    },
    "sigef_balancete_encerramento": {
        "categoria": "complementar",
        "nome_tipo": "SIGEF - Balancete de Encerramento",
        "relatorios_atendidos": ["RREO-01", "RREO-09"],
    },
    "sigef_rp_por_fonte": {
        "categoria": "complementar",
        "nome_tipo": "SIGEF - Restos a Pagar por Fonte",
        "relatorios_atendidos": ["RREO-07", "RGF-05"],
    },
    "siconfi_rreo_anexo3": {
        "categoria": "siconfi",
        "nome_tipo": "Siconfi - RREO Anexo 3 (RCL)",
        "relatorios_atendidos": ["RREO-03", "RGF-01"],
    },
    "siconfi_rascunho": {
        "categoria": "siconfi",
        "nome_tipo": "Siconfi - Rascunho de Demonstrativo",
        "relatorios_atendidos": ["RREO-01", "RGF-01"],
    },
    "complementar_metas_ldo": {
        "categoria": "complementar",
        "nome_tipo": "Complementar - Metas Fiscais LDO",
        "relatorios_atendidos": ["RREO-01", "RREO-06"],
    },
    "complementar_siope": {
        "categoria": "complementar",
        "nome_tipo": "Complementar - SIOPE (Educação / MDE)",
        "relatorios_atendidos": ["RREO-08"],
    },
    "complementar_siops": {
        "categoria": "complementar",
        "nome_tipo": "Complementar - SIOPS (Saúde / ASPS)",
        "relatorios_atendidos": ["RREO-12"],
    },
    "complementar_ppp_cronograma": {
        "categoria": "complementar",
        "nome_tipo": "Complementar - PPP Cronograma",
        "relatorios_atendidos": ["RREO-13"],
    },
    "desconhecido": {
        "categoria": "desconhecido",
        "nome_tipo": "Documento Desconhecido",
        "relatorios_atendidos": [],
    },
}

_COLUNAS_MSC_LONGO = {
    "conta_contabil",
    "poder_orgao",
    "valor",
    "natureza_valor",
}

_RE_MSC_16COL_DATA = re.compile(r"^\d{4}-\d{2}$")
_RE_NOME_MSC = re.compile(
    r"MSC_(\d+)_(\d{4})_m(\d{2})_(MSCC|MSCE)_msc_(orcamentaria|patrimonial|controle)_classe(\d)_(ending_balance|period_change)",
    re.IGNORECASE,
)


def _resultado_base(
    nome: str,
    doc_id: str = "desconhecido",
    status: str = "inadequado",
    confianca: int = 0,
    motivo: str = "",
    informacoes_detectadas: Optional[Dict[str, Any]] = None,
    origem_zip: Optional[str] = None,
) -> Dict[str, Any]:
    meta = TIPOS_DOCUMENTO.get(doc_id, TIPOS_DOCUMENTO["desconhecido"])
    res: Dict[str, Any] = {
        "arquivo": nome,
        "status": status,
        "confianca": max(0, min(100, int(confianca))),
        "categoria": meta["categoria"],
        "doc_id": doc_id,
        "nome_tipo": meta["nome_tipo"],
        "relatorios_atendidos": list(meta["relatorios_atendidos"]),
        "informacoes_detectadas": informacoes_detectadas or {},
        "motivo": motivo,
    }
    if origem_zip is not None:
        res["origem_zip"] = origem_zip
    return res


def _aplicar_contexto_msc(
    resultado: Dict[str, Any],
    contexto_msc: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    if not contexto_msc or resultado["status"] == "inadequado":
        return resultado

    ano_ctx = contexto_msc.get("ano") or contexto_msc.get("exercicio")
    ano_doc = resultado["informacoes_detectadas"].get("ano")
    if ano_ctx is not None and ano_doc is not None:
        try:
            if int(ano_ctx) != int(ano_doc):
                resultado["status"] = "alerta"
                resultado["motivo"] = (
                    f"Exercício incompatível com o contexto MSC: arquivo é de {ano_doc}, "
                    f"mas o contexto espera {ano_ctx}."
                )
        except (TypeError, ValueError):
            pass
    return resultado


# ---------------------------------------------------------------------------
# Classificadores por formato
# ---------------------------------------------------------------------------

def _decodificar_texto(conteudo_bytes: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return conteudo_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    return conteudo_bytes.decode("latin-1", errors="replace")


def _classificar_csv(nome: str, conteudo_bytes: bytes, origem_zip: Optional[str]) -> Dict[str, Any]:
    texto = _decodificar_texto(conteudo_bytes)
    linhas_raw = [ln for ln in texto.splitlines() if ln.strip()]
    if not linhas_raw:
        return _resultado_base(
            nome,
            status="inadequado",
            confianca=0,
            motivo="Arquivo CSV vazio ou sem registros.",
            origem_zip=origem_zip,
        )

    # Detecta delimitador
    primeira = linhas_raw[0]
    delim = ";" if primeira.count(";") >= primeira.count(",") else ","
    reader = csv.reader(io.StringIO(texto), delimiter=delim)
    linhas = list(reader)
    if not linhas:
        return _resultado_base(
            nome,
            status="inadequado",
            confianca=0,
            motivo="Não foi possível extrair linhas do CSV.",
            origem_zip=origem_zip,
        )

    cabecalho = [c.strip().lower() for c in linhas[0]]
    cab_set = set(cabecalho)
    info: Dict[str, Any] = {"colunas": len(cabecalho), "linhas": max(0, len(linhas) - 1)}

    # 1. MSC Longo
    if _COLUNAS_MSC_LONGO.issubset(cab_set):
        m = _RE_NOME_MSC.search(os.path.basename(nome))
        if m:
            info["ente"] = m.group(1)
            info["ano"] = int(m.group(2))
            info["mes"] = int(m.group(3))
            info["tipo_msc"] = m.group(4).upper()
            info["classes"] = [int(m.group(6))]
            info["tipo_valor"] = m.group(7).lower()
        return _resultado_base(
            nome,
            doc_id="msc_longo",
            status="adequado",
            confianca=96 if m else 90,
            motivo="MSC em formato longo identificada pelas colunas obrigatórias.",
            informacoes_detectadas=info,
            origem_zip=origem_zip,
        )

    # 2. MSC 16 colunas (instancia.csv): primeira linha costuma ser ente;YYYY-MM ou cabeçalho CONTA;IC1;...
    if len(cabecalho) == 16 or (len(linhas) >= 2 and len(linhas[0]) == 2 and _RE_MSC_16COL_DATA.match(linhas[0][1].strip())):
        if len(linhas[0]) >= 2 and _RE_MSC_16COL_DATA.match(linhas[0][1].strip()):
            info["ente"] = linhas[0][0].strip()
            ano_s, mes_s = linhas[0][1].strip().split("-")
            info["ano"] = int(ano_s)
            info["mes"] = int(mes_s)
        return _resultado_base(
            nome,
            doc_id="msc_16col",
            status="adequado",
            confianca=92,
            motivo="MSC em formato 16 colunas (instância) identificada.",
            informacoes_detectadas=info,
            origem_zip=origem_zip,
        )

    # 3. Siconfi RREO Anexo 3 (RCL) em CSV
    texto_lower = texto.lower()
    if "receita corrente líquida" in texto_lower or "receita corrente liquida" in texto_lower:
        m_ano = re.search(r"\b(20\d{2})\b", texto)
        if m_ano:
            info["ano"] = int(m_ano.group(1))
        return _resultado_base(
            nome,
            doc_id="siconfi_rreo_anexo3",
            status="adequado",
            confianca=88,
            motivo="CSV identificado como RREO Anexo 3 (Receita Corrente Líquida).",
            informacoes_detectadas=info,
            origem_zip=origem_zip,
        )

    # 4. CSV com indício de MSC mas colunas ausentes
    if "conta_contabil" in cab_set or "msc" in nome.lower():
        faltantes = sorted(_COLUNAS_MSC_LONGO - cab_set)
        return _resultado_base(
            nome,
            doc_id="msc_longo",
            status="inadequado",
            confianca=35,
            motivo=f"CSV aparenta ser MSC, mas faltam colunas obrigatórias: {', '.join(faltantes)}.",
            informacoes_detectadas=info,
            origem_zip=origem_zip,
        )

    return _resultado_base(
        nome,
        doc_id="desconhecido",
        status="inadequado",
        confianca=10,
        motivo="Estrutura CSV não reconhecida para nenhum demonstrativo suportado.",
        informacoes_detectadas=info,
        origem_zip=origem_zip,
    )


def _classificar_texto_pdf_ou_planilha(
    nome: str,
    texto: str,
    origem_zip: Optional[str],
    confianca_base: int = 90,
) -> Dict[str, Any]:
    texto_norm = re.sub(r"\s+", " ", texto).strip()
    texto_lower = texto_norm.lower()
    info: Dict[str, Any] = {}

    ano_sigef, mes_sigef = fonte_sigef.ler_cabecalho(texto_norm)
    if ano_sigef is not None:
        info["ano"] = ano_sigef
    if mes_sigef is not None:
        info["mes"] = mes_sigef

    m_ug = re.search(r"(?:UG|Unidade Gestora)\s*[:\-]?\s*(\d{4,6})", texto_norm, re.IGNORECASE)
    if m_ug:
        info["ug"] = m_ug.group(1)

    regras: List[Tuple[str, Tuple[str, ...]]] = [
        ("sigef_comparativo_despesa", ("comparativo da despesa", "comparativo despesa")),
        ("sigef_ieo_162233", ("162233", "ieo 162233")),
        ("sigef_ieo_162011", ("162011", "ieo 162011")),
        ("sigef_balancete_86331", (
            "86331",
            "8.6.3.3.1",
            "balancete 86331",
            "detalhar conta consolidado",
            "despesa com pessoal não executada orçamentariamente",
            "despesa com pessoal nao executada orcamentariamente",
        )),
        ("sigef_balancete_encerramento", ("balancete de encerramento",)),
        ("sigef_rp_por_fonte", ("restos a pagar por fonte", "rp por fonte")),
        ("siconfi_rreo_anexo3", ("receita corrente líquida", "receita corrente liquida", "anexo 3")),
        ("complementar_metas_ldo", ("metas fiscais", "anexo de metas")),
        ("complementar_siope", ("siope", "manutenção e desenvolvimento do ensino")),
        ("complementar_siops", ("siops", "ações e serviços públicos de saúde")),
        ("complementar_ppp_cronograma", ("parcerias público-privadas", "parcerias publico-privadas", "cronograma ppp")),
    ]

    for doc_id, termos in regras:
        if any(t in texto_lower for t in termos):
            return _resultado_base(
                nome,
                doc_id=doc_id,
                status="adequado",
                confianca=confianca_base,
                motivo=f"Conteúdo compatível com {TIPOS_DOCUMENTO[doc_id]['nome_tipo']}.",
                informacoes_detectadas=info,
                origem_zip=origem_zip,
            )

    return _resultado_base(
        nome,
        doc_id="desconhecido",
        status="inadequado",
        confianca=15,
        motivo="Conteúdo textual não corresponde a nenhum relatório fiscal conhecido.",
        informacoes_detectadas=info,
        origem_zip=origem_zip,
    )


def _classificar_pdf(nome: str, conteudo_bytes: bytes, origem_zip: Optional[str]) -> Dict[str, Any]:
    if not conteudo_bytes.lstrip().startswith(b"%PDF"):
        return _resultado_base(
            nome,
            status="inadequado",
            confianca=0,
            motivo="Arquivo PDF corrompido ou assinatura %PDF ausente.",
            origem_zip=origem_zip,
        )

    try:
        streams = leitor_pdf._streams_de_conteudo(conteudo_bytes)
        paginas = []
        for n, stream in enumerate(streams, start=1):
            itens = leitor_pdf._itens_de_stream(stream, n)
            if itens:
                paginas.append(leitor_pdf.Pagina(n, itens))
        texto = "\n".join(p.texto() for p in paginas)
    except Exception as exc:
        return _resultado_base(
            nome,
            status="inadequado",
            confianca=0,
            motivo=f"Falha ao ler PDF: {exc}",
            origem_zip=origem_zip,
        )

    if not texto.strip():
        return _resultado_base(
            nome,
            status="inadequado",
            confianca=10,
            motivo="PDF sem texto extraível (pode estar vazio ou ser imagem).",
            origem_zip=origem_zip,
        )

    return _classificar_texto_pdf_ou_planilha(nome, texto, origem_zip, confianca_base=90)


def _classificar_xls(nome: str, conteudo_bytes: bytes, origem_zip: Optional[str]) -> Dict[str, Any]:
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".xls", delete=False) as tmp:
            tmp.write(conteudo_bytes)
            tmp_path = tmp.name
        wb = leitor_xls.ler_xls(tmp_path)
        partes: List[str] = []
        for aba in wb.abas.values():
            for linha in aba.linhas():
                partes.append(" ".join(str(c) for c in linha if c not in (None, "")))
        texto = "\n".join(partes)
    except Exception as exc:
        return _resultado_base(
            nome,
            status="inadequado",
            confianca=0,
            motivo=f"Arquivo .xls corrompido ou ilegível: {exc}",
            origem_zip=origem_zip,
        )
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    return _classificar_texto_pdf_ou_planilha(nome, texto, origem_zip, confianca_base=88)


def _classificar_xlsx(nome: str, conteudo_bytes: bytes, origem_zip: Optional[str]) -> Dict[str, Any]:
    if openpyxl is None:  # pragma: no cover
        return _resultado_base(
            nome,
            status="inadequado",
            confianca=0,
            motivo="Biblioteca openpyxl não disponível para leitura de .xlsx.",
            origem_zip=origem_zip,
        )
    try:
        wb = openpyxl.load_workbook(io.BytesIO(conteudo_bytes), data_only=True, read_only=True)
        partes: List[str] = []
        for ws in wb.worksheets:
            for row in ws.iter_rows(values_only=True):
                vals = [str(c) for c in row if c is not None and str(c).strip() != ""]
                if vals:
                    partes.append(" ".join(vals))
        wb.close()
        texto = "\n".join(partes)
    except Exception as exc:
        return _resultado_base(
            nome,
            status="inadequado",
            confianca=0,
            motivo=f"Arquivo .xlsx corrompido ou ilegível: {exc}",
            origem_zip=origem_zip,
        )

    return _classificar_texto_pdf_ou_planilha(nome, texto, origem_zip, confianca_base=88)


def _classificar_json(nome: str, conteudo_bytes: bytes, origem_zip: Optional[str]) -> Dict[str, Any]:
    try:
        dados = json.loads(_decodificar_texto(conteudo_bytes))
    except Exception as exc:
        return _resultado_base(
            nome,
            status="inadequado",
            confianca=0,
            motivo=f"Arquivo JSON corrompido ou inválido: {exc}",
            origem_zip=origem_zip,
        )

    info: Dict[str, Any] = {}
    if isinstance(dados, dict):
        if "exercicio" in dados:
            info["ano"] = dados["exercicio"]
        elif "ano" in dados:
            info["ano"] = dados["ano"]
        if "ente" in dados:
            info["ente"] = dados["ente"]

        chaves_lower = {str(k).lower() for k in dados.keys()}
        if {"anexos", "quadros", "blocos", "rascunho"} & chaves_lower or "siconfi" in json.dumps(dados).lower():
            return _resultado_base(
                nome,
                doc_id="siconfi_rascunho",
                status="adequado",
                confianca=90,
                motivo="JSON identificado como rascunho/estrutura de demonstrativo do Siconfi.",
                informacoes_detectadas=info,
                origem_zip=origem_zip,
            )

    return _resultado_base(
        nome,
        doc_id="desconhecido",
        status="inadequado",
        confianca=15,
        motivo="JSON válido, mas sem estrutura reconhecida de demonstrativo fiscal.",
        informacoes_detectadas=info,
        origem_zip=origem_zip,
    )


# ---------------------------------------------------------------------------
# API pública
# ---------------------------------------------------------------------------

def classificar_arquivo(
    nome: str,
    conteudo_bytes: bytes,
    contexto_msc: Optional[Dict[str, Any]] = None,
    origem_zip: Optional[str] = None,
) -> Dict[str, Any]:
    """Classifica um único arquivo (não-ZIP) pelo seu conteúdo real."""
    if not isinstance(conteudo_bytes, (bytes, bytearray)):
        return _resultado_base(
            nome,
            status="inadequado",
            confianca=0,
            motivo="Conteúdo do arquivo inválido (esperado bytes).",
            origem_zip=origem_zip,
        )

    ext = os.path.splitext(nome)[1].lower()
    if ext == ".csv":
        res = _classificar_csv(nome, bytes(conteudo_bytes), origem_zip)
    elif ext == ".pdf":
        res = _classificar_pdf(nome, bytes(conteudo_bytes), origem_zip)
    elif ext == ".xls":
        res = _classificar_xls(nome, bytes(conteudo_bytes), origem_zip)
    elif ext == ".xlsx":
        res = _classificar_xlsx(nome, bytes(conteudo_bytes), origem_zip)
    elif ext == ".json":
        res = _classificar_json(nome, bytes(conteudo_bytes), origem_zip)
    else:
        res = _resultado_base(
            nome,
            doc_id="desconhecido",
            status="inadequado",
            confianca=0,
            motivo=f"Extensão não suportada: {ext or '(sem extensão)'}.",
            origem_zip=origem_zip,
        )

    return _aplicar_contexto_msc(res, contexto_msc)


def classificar_lote(
    itens: List[Dict[str, Any]],
    contexto_msc: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Classifica uma lista de itens {'name': str, 'content': bytes}, expandindo .zip em memória."""
    resultados: List[Dict[str, Any]] = []
    for item in itens:
        nome = item.get("name", "")
        conteudo = item.get("content", b"")
        ext = os.path.splitext(nome)[1].lower()

        if ext == ".zip":
            try:
                with zipfile.ZipFile(io.BytesIO(conteudo), "r") as zf:
                    membros = [m for m in zf.infolist() if not m.is_dir()]
                    if not membros:
                        resultados.append(
                            _resultado_base(
                                nome,
                                status="inadequado",
                                confianca=0,
                                motivo="Arquivo ZIP vazio.",
                                origem_zip=nome,
                            )
                        )
                        continue
                    for membro in membros:
                        dados_internos = zf.read(membro.filename)
                        resultados.append(
                            classificar_arquivo(
                                membro.filename,
                                dados_internos,
                                contexto_msc=contexto_msc,
                                origem_zip=nome,
                            )
                        )
            except zipfile.BadZipFile:
                resultados.append(
                    _resultado_base(
                        nome,
                        status="inadequado",
                        confianca=0,
                        motivo="Arquivo ZIP corrompido ou inválido.",
                        origem_zip=nome,
                    )
                )
        else:
            resultados.append(
                classificar_arquivo(nome, conteudo, contexto_msc=contexto_msc)
            )

    return resultados
