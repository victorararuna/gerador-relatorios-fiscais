# -*- coding: utf-8 -*-
"""Servidor HTTP local + API JSON para a interface gráfica Web (SEFAZ/RN).

Requer apenas a biblioteca padrão do Python (+ módulos internos em `app/`).
Orquestra:
  1. RGF Anexo 1 (Despesa com Pessoal — SIGEF/RN + MAPA + Validação MSC × SIGEF)
  2. RREO (Apuração pela MSC e placar de validação RN 2026 B5)
  3. Conferência e Geração SICONFI (.xls/.xlsx -> XLSX e HTML)
"""
from __future__ import annotations

import base64
import io
import json
import os
import sys
import tempfile
import threading
import uuid
import webbrowser
import zipfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
if AQUI not in sys.path:
    sys.path.insert(0, AQUI)
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)

import catalogo_requisitos  # noqa: E402
import classificador_arquivos  # noqa: E402
import exportador_siconfi_stn  # noqa: E402
import gerador  # noqa: E402
import ingestao_msc  # noqa: E402
import orquestrador_relatorios  # noqa: E402
import rascunho  # noqa: E402
import rgf_anexo1_motor as RGF1  # noqa: E402
import validacao  # noqa: E402

STATIC_DIR = os.path.join(AQUI, "static")


def _obter_preview_para_exportacao(
    estado: _EstadoAplicacao,
    relatorio_id: str,
    uf: str,
    exercicio: int,
    periodo: int,
) -> Dict[str, Any]:
    """Monta o preview de um relatório com sincronização de RCL/RGF-01 para exportação STN."""
    dir_acervo = (estado.msc_info or {}).get("dir_acervo") or ""
    comps_env = dict(estado.complementares_carregados)
    if relatorio_id == "RGF-01":
        estado.rgf1.config["ano_exercicio"] = exercicio
        if periodo in (1, 2, 3):
            estado.rgf1.config["periodicidade"] = f"Q{periodo}"
        _sincronizar_rcl_msc_para_rgf1(estado, exercicio=exercicio, quadrimestre=periodo)
        if len(estado.rgf1.month_store) > 0:
            comps_env["rgf1_calculado"] = estado.rgf1.calcular()
    return orquestrador_relatorios.obter_preview_relatorio(
        relatorio_id=relatorio_id,
        dir_acervo=dir_acervo,
        uf=uf,
        exercicio=exercicio,
        periodo=periodo,
        complementares=comps_env,
    )


def _sincronizar_rcl_msc_para_rgf1(
    estado: _EstadoAplicacao,
    exercicio: Optional[int] = None,
    quadrimestre: Optional[int] = None,
) -> None:
    """Extrai RCL e deduções do Anexo 3 (MSC) para estado.rgf1.config quando rcl_bruta == 0.0."""
    if not estado.msc_info or float(estado.rgf1.config.get("rcl_bruta") or 0.0) != 0.0:
        return
    dir_acervo = estado.msc_info.get("dir_acervo") or ""
    if not dir_acervo:
        return
    try:
        anos = sorted(estado.msc_info.get("anos") or [])
        ano = int(exercicio) if exercicio else (int(anos[-1]) if anos else 2026)
        meses = (
            (estado.msc_info.get("meses_por_ano") or {}).get(str(ano))
            or (estado.msc_info.get("meses_por_ano") or {}).get(ano)
            or [10]
        )
        bim_disp = max(1, min(6, (max(int(m) for m in meses) + 1) // 2))
        if quadrimestre in (1, 2, 3):
            bimestre = min(bim_disp, int(quadrimestre) * 2)
        else:
            bimestre = bim_disp
        res_rreo = orquestrador_relatorios._apurar_rreo_cached(dir_acervo, "RN", ano, bimestre)
        a3 = (res_rreo or {}).get("A3") or {}
        rcl_bruta = float(a3.get("rcl") or 0.0)
        if rcl_bruta > 0.0:
            rcl_endiv = float(a3.get("rcl_endividamento") or rcl_bruta)
            rcl_pess = float(a3.get("rcl_pessoal") or rcl_endiv)
            estado.rgf1.config["rcl_bruta"] = rcl_bruta
            estado.rgf1.config["emendas_indiv"] = max(0.0, rcl_bruta - rcl_endiv)
            estado.rgf1.config["emendas_bancada"] = max(0.0, rcl_endiv - rcl_pess)
            estado.rgf1.config["transf_acs"] = 0.0
    except Exception:
        pass


class _EstadoAplicacao:
    """Estado em memória compartilhado pelas requisições HTTP (thread-safe)."""

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.rgf1 = RGF1.EstadoRgfAnexo1()
        self.siconfi_docs: List[Any] = []
        self.siconfi_achados: List[Any] = []
        self.siconfi_resultados: List[Dict[str, Any]] = []
        self.siconfi_pasta_saida: str = os.path.join(RAIZ, "saida")
        self.rreo_cache: Optional[Dict[str, Any]] = None
        # Estado Central MSC-First (18 Relatórios)
        self.msc_info: Optional[Dict[str, Any]] = None
        self.msc_pasta_sessao: str = tempfile.mkdtemp(prefix="msc_sessao_")
        self.saida_msc_first: str = os.path.join(RAIZ, "saida_msc_first")
        self.complementares_carregados: Dict[str, Dict[str, Any]] = {}
        self.lotes: Dict[str, Dict[str, Any]] = {}
        self.downloads: Dict[str, str] = {}
        msc_rn_dir = os.path.join(RAIZ, "dados", "msc_estados", "RN")
        if os.path.isdir(msc_rn_dir):
            try:
                self.msc_info = ingestao_msc.ingerir_msc(msc_rn_dir, ente="RN")
                _sincronizar_rcl_msc_para_rgf1(self)
            except Exception:
                pass

    def relatorios_com_prontidao(self) -> List[Dict[str, Any]]:
        prontidao = catalogo_requisitos.avaliar_prontidao(
            self.msc_info,
            self.complementares_carregados.keys(),
        )
        out: List[Dict[str, Any]] = []
        for rel in prontidao.values():
            item = dict(rel)
            spec = catalogo_requisitos.obter_demonstrativo(item.get("id", ""))
            raw_comps = item.get("complementares") or (
                [
                    {
                        "doc_id": c.doc_id,
                        "nome": c.nome,
                        "fornece": list(c.fornece),
                        "obrigatorio": c.obrigatorio,
                    }
                    for c in spec.complementares
                ]
                if spec
                else []
            )
            comps = []
            for c in raw_comps:
                c_copy = dict(c)
                doc_id = c_copy.get("doc_id", "")
                comp_loaded = self.complementares_carregados.get(doc_id)
                c_copy["enviado"] = comp_loaded is not None
                c_copy["arquivo"] = comp_loaded.get("name") if comp_loaded else None
                comps.append(c_copy)
            item["complementares"] = comps
            out.append(item)
        return out

    def siconfi_resumo(self) -> Dict[str, Any]:
        docs_out = []
        for d in self.siconfi_docs:
            docs_out.append({
                "tipo": d.tipo,
                "exercicio": d.periodo.exercicio if d.periodo else None,
                "periodo": str(d.periodo) if d.periodo else "?",
                "anexos": [f"{a.numero:02d}" for a in d.anexos],
                "layout": d.versao_layout or "-",
                "arquivo": d.arquivo_origem,
                "ente": d.ente.nome if d.ente else "",
            })
        achados_out = []
        for a in self.siconfi_achados:
            achados_out.append({
                "severidade": a.severidade,
                "anexo": a.anexo,
                "bloco": a.bloco,
                "linha": a.linha,
                "regra": a.regra,
                "mensagem": a.mensagem,
                "esperado": a.esperado,
                "encontrado": a.encontrado,
                "diferenca": a.diferenca,
            })
        res = validacao.resumo(self.siconfi_achados) if self.siconfi_achados else {"erro": 0, "alerta": 0, "info": 0}
        return {
            "docs": docs_out,
            "achados": achados_out,
            "resumo": res,
            "resultados": list(self.siconfi_resultados),
            "pasta_saida": self.siconfi_pasta_saida,
        }


def _executar_validacao_rreo() -> Dict[str, Any]:
    """Executa a validação RREO RN 2026 B5 (MSC vs Publicado) quando os dados estão presentes."""
    msc_dir = os.path.join(RAIZ, "dados", "rn_msc")
    pub_dir = os.path.join(RAIZ, "dados", "rn_rreo_pub", "2026")
    if not (os.path.isdir(msc_dir) and os.path.isdir(pub_dir)):
        return {
            "disponivel": False,
            "mensagem": "Dados locais de RREO (`dados/rn_msc` e `dados/rn_rreo_pub/2026`) não encontrados nesta pasta.",
            "anexos": [],
            "divergencias": [],
            "total": {"exatas": 0, "comparadas": 0, "pct": 0.0, "div": 0, "aus": 0},
        }

    import rcl_msc
    import rreo_anexo13 as A13
    import rreo_anexo1_completo as A1
    import rreo_anexo2_completo as A2
    import rreo_anexo4_completo as A4
    import rreo_anexo6_completo as A6
    import rreo_gerador as G
    import validar_rn_2026_b5 as V

    res = G.apurar(V.MSC, 2026, 5)
    resultados = []

    calib1 = V.carregar_calib("anexo1_subcategorias_rn.json")
    raw1_path = os.path.join(V.MAP, "anexo1_subcategorias_rn.json")
    incluir_res = False
    if os.path.exists(raw1_path):
        with open(raw1_path, encoding="utf-8") as fh:
            incluir_res = bool(json.load(fh).get("incluir_reserva_no_total", False))
    cel1 = A1.celulas(V.MSC, 2026, 5, subcategorias=calib1, incluir_reserva_no_total=incluir_res)
    resultados.append(("Anexo 01 (Balanço Orçamentário)", *V.cmp_anexo1(cel1)))

    mapa_subf = os.path.join(V.MAP, "anexo2_subfuncoes_rn.json")
    cel2 = A2.celulas(V.MSC, 2026, 5, mapa_subfuncoes=mapa_subf if os.path.exists(mapa_subf) else None)
    resultados.append(("Anexo 02 (Função/Subfunção)", *V.cmp_anexo2(cel2)))

    rcl_msc.ACERVO = V.MSC
    v_rcl = rcl_msc.apurar(2026, 10)
    resultados.append(("Anexo 03 (RCL - 12 meses)", *V.cmp_anexo3(v_rcl)))

    cel4 = A4.celulas(V.MSC, 2026, 5, calibracao=V.carregar_calib("anexo4_rn.json"))
    resultados.append(("Anexo 04 (RPPS e Militares - MSC pura)", *V.cmp_cod(cel4, 4)))

    cel6 = A6.celulas(V.MSC, 2026, 5, calibracao=V.carregar_calib("anexo6_rn.json"), chaves_cod=True)
    resultados.append(("Anexo 06 (Primário/Nominal - MSC pura)", *V.cmp_cod(cel6, 6)))

    resultados.append(("Anexo 07 (Restos a Pagar - Total)", *V.cmp_anexo7(res)))

    A13.ACERVO = V.MSC
    s13 = A13.saldos(2026, 10)
    d13 = A13.despesa_contrato(2026, 10)
    resultados.append(("Anexo 13 (PPP - Quadro I + EC)", *V.cmp_anexo13(s13, d13)))

    anexos_out = []
    divs_out = []
    tot_ok = tot_dif = tot_aus = 0
    for nome, ok, dif, aus, piores in resultados:
        comp = ok + dif
        pct = round((ok / comp * 100.0), 2) if comp else 0.0
        tot_ok += ok
        tot_dif += dif
        tot_aus += aus
        anexos_out.append({
            "nome": nome,
            "exatas": ok,
            "comparadas": comp,
            "pct": pct,
            "div": dif,
            "aus": aus,
        })
        for conta, col, occ, n, v in sorted(piores, key=lambda x: -abs(x[3] - x[4]))[:25]:
            divs_out.append({
                "anexo": nome,
                "conta": conta,
                "coluna": col,
                "occ": occ,
                "msc": round(n, 2),
                "publicado": round(v, 2),
                "diferenca": round(n - v, 2),
            })

    tot_comp = tot_ok + tot_dif
    return {
        "disponivel": True,
        "titulo": "RREO RN 2026 — 5º Bimestre (Jan–Out/2026) — MSC vs Siconfi Publicado",
        "anexos": anexos_out,
        "divergencias": divs_out,
        "total": {
            "exatas": tot_ok,
            "comparadas": tot_comp,
            "pct": round((tot_ok / tot_comp * 100.0), 2) if tot_comp else 0.0,
            "div": tot_dif,
            "aus": tot_aus,
        },
    }


def criar_handler(estado: _EstadoAplicacao):
    """Cria a classe HTTPRequestHandler ligada ao estado da aplicação."""

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            # Mantém o terminal limpo durante uso interativo
            pass

        def _send_bytes(self, status: int, content_type: str, data: bytes, filename: Optional[str] = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.end_headers()
            self.wfile.write(data)

        def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._send_bytes(status, "application/json; charset=utf-8", body)

        def _read_json_body(self) -> Dict[str, Any]:
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8"))

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)

            try:
                if path in ("/", "/index.html"):
                    index_path = os.path.join(STATIC_DIR, "index.html")
                    with open(index_path, "rb") as fh:
                        self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", fh.read())
                    return

                if path == "/api/status":
                    with estado.lock:
                        self._send_json({
                            "ok": True,
                            "raiz": RAIZ,
                            "rgf1_competencias": len(estado.rgf1.month_store),
                            "rgf1_arquivos": len(estado.rgf1.log_importacao),
                            "siconfi_docs": len(estado.siconfi_docs),
                            "rreo_dados_disponiveis": os.path.isdir(os.path.join(RAIZ, "dados", "rn_msc")),
                        })
                    return

                if path == "/api/rgf1/state":
                    with estado.lock:
                        self._send_json(estado.rgf1.calcular())
                    return

                if path == "/api/rgf1/msc/compare":
                    scope = qs.get("scope", ["total"])[0]
                    with estado.lock:
                        calc = estado.rgf1._ultimo_calculo or estado.rgf1.calcular()
                        comp = estado.rgf1.comparar_msc(calc["slots"], calc["quadro"], scope=scope)
                        self._send_json(comp)
                    return

                if path == "/api/rgf1/export/xlsx":
                    tipo = qs.get("tipo", ["completo"])[0]
                    nomes = {
                        "completo": "Quadro_e_Mapa_Despesa_Pessoal_RN.xlsx",
                        "mapa": "Mapeamento_Despesa_Pessoal_RN.xlsx",
                        "conciliacao": "Conciliacao_MSC_SIGEF_RGF_Anexo1_RN.xlsx",
                    }
                    with estado.lock:
                        data = estado.rgf1.exportar_xlsx(tipo=tipo)
                    self._send_bytes(
                        HTTPStatus.OK,
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        data,
                        filename=nomes.get(tipo, "RGF_Anexo1_RN.xlsx"),
                    )
                    return

                if path == "/api/rgf1/export/csv":
                    with estado.lock:
                        data = estado.rgf1.exportar_csv()
                    self._send_bytes(
                        HTTPStatus.OK,
                        "text/csv; charset=utf-8",
                        data,
                        filename="Demonstrativo_Despesa_Pessoal_RGF_RN.csv",
                    )
                    return

                if path == "/api/rreo/validar":
                    with estado.lock:
                        if estado.rreo_cache is None or qs.get("refresh", ["0"])[0] == "1":
                            estado.rreo_cache = _executar_validacao_rreo()
                        self._send_json(estado.rreo_cache)
                    return

                if path == "/api/siconfi/state":
                    with estado.lock:
                        self._send_json(estado.siconfi_resumo())
                    return

                if path == "/api/relatorios":
                    with estado.lock:
                        self._send_json({
                            "ok": True,
                            "msc": estado.msc_info,
                            "relatorios": estado.relatorios_com_prontidao(),
                        })
                    return

                if path.startswith("/api/relatorios/") and path.endswith("/preview"):
                    parts = [p for p in path.split("/") if p]
                    if len(parts) != 4:
                        self._send_json({"erro": f"Rota inválida: {path}"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    relatorio_id = parts[2]
                    exercicio = int((qs.get("exercicio") or ["2026"])[0])
                    periodo = int((qs.get("periodo") or ["1"])[0])
                    uf = ((qs.get("uf") or ["RN"])[0]).strip().upper()
                    with estado.lock:
                        dir_acervo = (estado.msc_info or {}).get("dir_acervo") or ""
                        comps_env = dict(estado.complementares_carregados)
                        if relatorio_id == "RGF-01":
                            estado.rgf1.config["ano_exercicio"] = exercicio
                            if periodo in (1, 2, 3):
                                estado.rgf1.config["periodicidade"] = f"Q{periodo}"
                            _sincronizar_rcl_msc_para_rgf1(estado, exercicio=exercicio, quadrimestre=periodo)
                            if len(estado.rgf1.month_store) > 0:
                                comps_env["rgf1_calculado"] = estado.rgf1.calcular()
                        res = orquestrador_relatorios.obter_preview_relatorio(
                            relatorio_id=relatorio_id,
                            dir_acervo=dir_acervo,
                            uf=uf,
                            exercicio=exercicio,
                            periodo=periodo,
                            complementares=comps_env,
                        )
                    self._send_json(res)
                    return

                if path.startswith("/api/relatorios/") and path.endswith("/csv"):
                    parts = [p for p in path.split("/") if p]
                    if len(parts) != 4:
                        self._send_json({"erro": f"Rota inválida: {path}"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    relatorio_id = parts[2]
                    exercicio = int((qs.get("exercicio") or ["2026"])[0])
                    periodo = int((qs.get("periodo") or ["1"])[0])
                    uf = ((qs.get("uf") or ["RN"])[0]).strip().upper()
                    with estado.lock:
                        dir_acervo = (estado.msc_info or {}).get("dir_acervo") or ""
                        comps_env = dict(estado.complementares_carregados)
                        if relatorio_id == "RGF-01":
                            estado.rgf1.config["ano_exercicio"] = exercicio
                            if periodo in (1, 2, 3):
                                estado.rgf1.config["periodicidade"] = f"Q{periodo}"
                            _sincronizar_rcl_msc_para_rgf1(estado, exercicio=exercicio, quadrimestre=periodo)
                            if len(estado.rgf1.month_store) > 0:
                                comps_env["rgf1_calculado"] = estado.rgf1.calcular()
                        preview = orquestrador_relatorios.obter_preview_relatorio(
                            relatorio_id=relatorio_id,
                            dir_acervo=dir_acervo,
                            uf=uf,
                            exercicio=exercicio,
                            periodo=periodo,
                            complementares=comps_env,
                        )
                    csv_txt = orquestrador_relatorios.exportar_csv_preview(preview)
                    fname = f"{relatorio_id}_{exercicio}_p{periodo}.csv"
                    self._send_bytes(HTTPStatus.OK, "text/csv; charset=utf-8", csv_txt.encode("utf-8"), filename=fname)
                    return

                if path.startswith("/api/exportar/siconfi/anexo/"):
                    parts = [p for p in path.split("/") if p]
                    if len(parts) != 5:
                        self._send_json({"erro": f"Rota inválida: {path}"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    relatorio_id = parts[4]
                    exercicio = int((qs.get("exercicio") or ["2026"])[0])
                    periodo = int((qs.get("periodo") or ["1"])[0])
                    uf = ((qs.get("uf") or ["RN"])[0]).strip().upper()
                    formato = ((qs.get("formato") or ["xlsx"])[0]).strip().lower()
                    poder = ((qs.get("poder") or ["E - Executivo"])[0]).strip()
                    instituicao = ((qs.get("instituicao") or [""])[0]).strip() or None
                    with estado.lock:
                        preview = _obter_preview_para_exportacao(estado, relatorio_id, uf, exercicio, periodo)
                    if formato == "csv":
                        dados = exportador_siconfi_stn.gerar_csv_stn(preview, uf, exercicio, periodo, poder, instituicao)
                        fname = f"SICONFI_{relatorio_id}_{uf}_{exercicio}_p{periodo}.csv"
                        self._send_bytes(HTTPStatus.OK, "text/csv; charset=utf-8", dados, filename=fname)
                    else:
                        tipo_doc = "RGF" if relatorio_id.startswith("RGF") else "RREO"
                        dados = exportador_siconfi_stn.gerar_xlsx_stn([preview], tipo_doc, uf, exercicio, periodo, poder, instituicao)
                        fname = f"SICONFI_{relatorio_id}_{uf}_{exercicio}_p{periodo}.xlsx"
                        self._send_bytes(
                            HTTPStatus.OK,
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            dados,
                            filename=fname,
                        )
                    return

                if path == "/api/download":
                    token = (qs.get("token") or [""])[0]
                    with estado.lock:
                        fpath = estado.downloads.get(token)
                    if not fpath or not os.path.isfile(fpath):
                        self._send_json({"erro": "Arquivo não encontrado ou expirado."}, status=HTTPStatus.NOT_FOUND)
                        return
                    ext = os.path.splitext(fpath)[1].lower()
                    ctype = (
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                        if ext == ".xlsx"
                        else "text/html; charset=utf-8" if ext in (".html", ".htm") else "application/octet-stream"
                    )
                    with open(fpath, "rb") as fh:
                        self._send_bytes(HTTPStatus.OK, ctype, fh.read(), filename=os.path.basename(fpath))
                    return

                if path == "/api/exportar/siconfi/pacote":
                    tipo = str(body.get("tipo") or "RREO").strip().upper()
                    uf = str(body.get("uf") or "RN").strip().upper()
                    exercicio = int(body.get("exercicio") or 2026)
                    periodo = int(body.get("periodo") or (2 if tipo == "RGF" else 5))
                    formato = str(body.get("formato") or "zip").strip().lower()
                    poder = str(body.get("poder") or "E - Executivo").strip()
                    instituicao = str(body.get("instituicao") or "").strip() or None
                    anexos_req = body.get("anexos") or []

                    with estado.lock:
                        todos_rels = [r["id"] for r in estado.relatorios_com_prontidao()]
                        if anexos_req:
                            alvos = [a for a in anexos_req if a in todos_rels]
                        elif tipo in ("RREO", "RGF"):
                            alvos = [r for r in todos_rels if r.startswith(f"{tipo}-")]
                        else:
                            alvos = todos_rels
                        if not alvos:
                            self._send_json({"erro": "Nenhum anexo selecionado para exportação."}, status=HTTPStatus.BAD_REQUEST)
                            return

                        previews = [_obter_preview_para_exportacao(estado, rid, uf, exercicio, periodo) for rid in alvos]
                        os.makedirs(estado.saida_msc_first, exist_ok=True)
                        manifesto: Optional[Dict[str, Any]] = None
                        if formato == "xlsx":
                            dados = exportador_siconfi_stn.gerar_xlsx_stn(previews, tipo, uf, exercicio, periodo, poder, instituicao)
                            fname = f"SICONFI_{tipo}_{uf}_{exercicio}_p{periodo}.xlsx"
                        else:
                            dados, manifesto = exportador_siconfi_stn.gerar_pacote_zip_stn(previews, tipo, uf, exercicio, periodo, poder, instituicao)
                            fname = f"SICONFI_{tipo}_{uf}_{exercicio}_p{periodo}.zip"
                        fpath = os.path.join(estado.saida_msc_first, fname)
                        with open(fpath, "wb") as fh:
                            fh.write(dados)
                        tok = uuid.uuid4().hex[:16]
                        estado.downloads[tok] = fpath

                    self._send_json({
                        "ok": True,
                        "arquivo": fname,
                        "download_url": f"/api/download?token={tok}",
                        "anexos_incluidos": alvos,
                        "manifesto": manifesto,
                    })
                    return

                self._send_json({"erro": f"Rota não encontrada: {path}"}, status=HTTPStatus.NOT_FOUND)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"erro": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path
            try:
                body = self._read_json_body()

                if path == "/api/rgf1/config":
                    with estado.lock:
                        res = estado.rgf1.atualizar_config(body)
                    self._send_json(res)
                    return

                if path.startswith("/api/relatorios/") and path.endswith("/csv"):
                    parts = [p for p in path.split("/") if p]
                    if len(parts) != 4:
                        self._send_json({"erro": f"Rota inválida: {path}"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    relatorio_id = parts[2]
                    exercicio = int((qs.get("exercicio") or ["2026"])[0])
                    periodo = int((qs.get("periodo") or ["1"])[0])
                    uf = ((qs.get("uf") or ["RN"])[0]).strip().upper()
                    with estado.lock:
                        dir_acervo = (estado.msc_info or {}).get("dir_acervo") or ""
                        comps_env = dict(estado.complementares_carregados)
                        if relatorio_id == "RGF-01":
                            estado.rgf1.config["ano_exercicio"] = exercicio
                            if periodo in (1, 2, 3):
                                estado.rgf1.config["periodicidade"] = f"Q{periodo}"
                            _sincronizar_rcl_msc_para_rgf1(estado, exercicio=exercicio, quadrimestre=periodo)
                            if len(estado.rgf1.month_store) > 0:
                                comps_env["rgf1_calculado"] = estado.rgf1.calcular()
                        preview = orquestrador_relatorios.obter_preview_relatorio(
                            relatorio_id=relatorio_id,
                            dir_acervo=dir_acervo,
                            uf=uf,
                            exercicio=exercicio,
                            periodo=periodo,
                            complementares=comps_env,
                        )
                    csv_txt = orquestrador_relatorios.exportar_csv_preview(preview)
                    fname = f"{relatorio_id}_{exercicio}_p{periodo}.csv"
                    self._send_bytes(HTTPStatus.OK, "text/csv; charset=utf-8", csv_txt.encode("utf-8"), filename=fname)
                    return

                if path == "/api/rgf1/upload":
                    arquivos = body.get("files") or []
                    logs = []
                    with estado.lock:
                        for item in arquivos:
                            nome = item.get("name") or "arquivo.pdf"
                            raw = base64.b64decode(item.get("content_b64") or "")
                            logs.append(estado.rgf1.importar_arquivo(nome, raw))
                        res = estado.rgf1.calcular()
                    self._send_json({"logs": logs, "state": res})
                    return

                if path == "/api/rgf1/import-dir":
                    pasta = (body.get("dir") or "").strip()
                    with estado.lock:
                        logs = estado.rgf1.importar_pasta(pasta)
                        res = estado.rgf1.calcular()
                    self._send_json({"logs": logs, "state": res})
                    return

                if path == "/api/rgf1/clear":
                    with estado.lock:
                        estado.rgf1.limpar()
                        res = estado.rgf1.calcular()
                    self._send_json(res)
                    return

                if path.startswith("/api/relatorios/") and path.endswith("/csv"):
                    parts = [p for p in path.split("/") if p]
                    if len(parts) != 4:
                        self._send_json({"erro": f"Rota inválida: {path}"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    relatorio_id = parts[2]
                    exercicio = int((qs.get("exercicio") or ["2026"])[0])
                    periodo = int((qs.get("periodo") or ["1"])[0])
                    uf = ((qs.get("uf") or ["RN"])[0]).strip().upper()
                    with estado.lock:
                        dir_acervo = (estado.msc_info or {}).get("dir_acervo") or ""
                        comps_env = dict(estado.complementares_carregados)
                        if relatorio_id == "RGF-01":
                            estado.rgf1.config["ano_exercicio"] = exercicio
                            if periodo in (1, 2, 3):
                                estado.rgf1.config["periodicidade"] = f"Q{periodo}"
                            _sincronizar_rcl_msc_para_rgf1(estado, exercicio=exercicio, quadrimestre=periodo)
                            if len(estado.rgf1.month_store) > 0:
                                comps_env["rgf1_calculado"] = estado.rgf1.calcular()
                        preview = orquestrador_relatorios.obter_preview_relatorio(
                            relatorio_id=relatorio_id,
                            dir_acervo=dir_acervo,
                            uf=uf,
                            exercicio=exercicio,
                            periodo=periodo,
                            complementares=comps_env,
                        )
                    csv_txt = orquestrador_relatorios.exportar_csv_preview(preview)
                    fname = f"{relatorio_id}_{exercicio}_p{periodo}.csv"
                    self._send_bytes(HTTPStatus.OK, "text/csv; charset=utf-8", csv_txt.encode("utf-8"), filename=fname)
                    return

                if path == "/api/rgf1/msc/upload":
                    arquivos = body.get("files") or []
                    logs = []
                    with estado.lock:
                        for item in arquivos:
                            nome = item.get("name") or "msc.csv"
                            raw = base64.b64decode(item.get("content_b64") or "")
                            logs.append(estado.rgf1.importar_msc(nome, raw))
                        res = estado.rgf1.calcular()
                    self._send_json({"logs": logs, "state": res})
                    return

                if path == "/api/rgf1/msc/clear":
                    with estado.lock:
                        estado.rgf1.limpar_msc()
                        res = estado.rgf1.calcular()
                    self._send_json(res)
                    return

                if path.startswith("/api/relatorios/") and path.endswith("/csv"):
                    parts = [p for p in path.split("/") if p]
                    if len(parts) != 4:
                        self._send_json({"erro": f"Rota inválida: {path}"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    relatorio_id = parts[2]
                    exercicio = int((qs.get("exercicio") or ["2026"])[0])
                    periodo = int((qs.get("periodo") or ["1"])[0])
                    uf = ((qs.get("uf") or ["RN"])[0]).strip().upper()
                    with estado.lock:
                        dir_acervo = (estado.msc_info or {}).get("dir_acervo") or ""
                        comps_env = dict(estado.complementares_carregados)
                        if relatorio_id == "RGF-01":
                            estado.rgf1.config["ano_exercicio"] = exercicio
                            if periodo in (1, 2, 3):
                                estado.rgf1.config["periodicidade"] = f"Q{periodo}"
                            _sincronizar_rcl_msc_para_rgf1(estado, exercicio=exercicio, quadrimestre=periodo)
                            if len(estado.rgf1.month_store) > 0:
                                comps_env["rgf1_calculado"] = estado.rgf1.calcular()
                        preview = orquestrador_relatorios.obter_preview_relatorio(
                            relatorio_id=relatorio_id,
                            dir_acervo=dir_acervo,
                            uf=uf,
                            exercicio=exercicio,
                            periodo=periodo,
                            complementares=comps_env,
                        )
                    csv_txt = orquestrador_relatorios.exportar_csv_preview(preview)
                    fname = f"{relatorio_id}_{exercicio}_p{periodo}.csv"
                    self._send_bytes(HTTPStatus.OK, "text/csv; charset=utf-8", csv_txt.encode("utf-8"), filename=fname)
                    return

                if path == "/api/siconfi/upload":
                    arquivos = body.get("files") or []
                    erros = []
                    with estado.lock:
                        with tempfile.TemporaryDirectory() as tmp:
                            for item in arquivos:
                                nome = os.path.basename(item.get("name") or "rascunho.xls")
                                raw = base64.b64decode(item.get("content_b64") or "")
                                destino = os.path.join(tmp, nome)
                                with open(destino, "wb") as fh:
                                    fh.write(raw)
                                try:
                                    estado.siconfi_docs.append(rascunho.ler_rascunho(destino))
                                except Exception as e:  # noqa: BLE001
                                    erros.append(f"{nome}: {e}")
                        estado.siconfi_achados = []
                        for d in estado.siconfi_docs:
                            estado.siconfi_achados.extend(validacao.validar_documento(d))
                        res = estado.siconfi_resumo()
                    self._send_json({"erros": erros, "state": res})
                    return

                if path == "/api/siconfi/import-dir":
                    pasta = (body.get("dir") or "").strip()
                    if not os.path.isdir(pasta):
                        self._send_json({"erro": f"Pasta não encontrada: {pasta}"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    erros = []
                    with estado.lock:
                        for fn in sorted(os.listdir(pasta)):
                            if fn.lower().endswith((".xls", ".xlsx")):
                                try:
                                    estado.siconfi_docs.append(rascunho.ler_rascunho(os.path.join(pasta, fn)))
                                except Exception as e:  # noqa: BLE001
                                    erros.append(f"{fn}: {e}")
                        estado.siconfi_achados = []
                        for d in estado.siconfi_docs:
                            estado.siconfi_achados.extend(validacao.validar_documento(d))
                        res = estado.siconfi_resumo()
                    self._send_json({"erros": erros, "state": res})
                    return

                if path == "/api/siconfi/clear":
                    with estado.lock:
                        estado.siconfi_docs.clear()
                        estado.siconfi_achados.clear()
                        estado.siconfi_resultados.clear()
                        res = estado.siconfi_resumo()
                    self._send_json(res)
                    return

                if path.startswith("/api/relatorios/") and path.endswith("/csv"):
                    parts = [p for p in path.split("/") if p]
                    if len(parts) != 4:
                        self._send_json({"erro": f"Rota inválida: {path}"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    relatorio_id = parts[2]
                    exercicio = int((qs.get("exercicio") or ["2026"])[0])
                    periodo = int((qs.get("periodo") or ["1"])[0])
                    uf = ((qs.get("uf") or ["RN"])[0]).strip().upper()
                    with estado.lock:
                        dir_acervo = (estado.msc_info or {}).get("dir_acervo") or ""
                        comps_env = dict(estado.complementares_carregados)
                        if relatorio_id == "RGF-01":
                            estado.rgf1.config["ano_exercicio"] = exercicio
                            if periodo in (1, 2, 3):
                                estado.rgf1.config["periodicidade"] = f"Q{periodo}"
                            _sincronizar_rcl_msc_para_rgf1(estado, exercicio=exercicio, quadrimestre=periodo)
                            if len(estado.rgf1.month_store) > 0:
                                comps_env["rgf1_calculado"] = estado.rgf1.calcular()
                        preview = orquestrador_relatorios.obter_preview_relatorio(
                            relatorio_id=relatorio_id,
                            dir_acervo=dir_acervo,
                            uf=uf,
                            exercicio=exercicio,
                            periodo=periodo,
                            complementares=comps_env,
                        )
                    csv_txt = orquestrador_relatorios.exportar_csv_preview(preview)
                    fname = f"{relatorio_id}_{exercicio}_p{periodo}.csv"
                    self._send_bytes(HTTPStatus.OK, "text/csv; charset=utf-8", csv_txt.encode("utf-8"), filename=fname)
                    return

                if path == "/api/siconfi/gerar":
                    pasta_saida = (body.get("pasta_saida") or "").strip()
                    with estado.lock:
                        if pasta_saida:
                            estado.siconfi_pasta_saida = pasta_saida
                        estado.siconfi_resultados.clear()
                        for d in estado.siconfi_docs:
                            estado.siconfi_resultados.extend(gerador.gerar_documento(d, estado.siconfi_pasta_saida))
                        res = estado.siconfi_resumo()
                    self._send_json(res)
                    return

                if path.startswith("/api/relatorios/") and path.endswith("/csv"):
                    parts = [p for p in path.split("/") if p]
                    if len(parts) != 4:
                        self._send_json({"erro": f"Rota inválida: {path}"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    relatorio_id = parts[2]
                    exercicio = int((qs.get("exercicio") or ["2026"])[0])
                    periodo = int((qs.get("periodo") or ["1"])[0])
                    uf = ((qs.get("uf") or ["RN"])[0]).strip().upper()
                    with estado.lock:
                        dir_acervo = (estado.msc_info or {}).get("dir_acervo") or ""
                        comps_env = dict(estado.complementares_carregados)
                        if relatorio_id == "RGF-01":
                            estado.rgf1.config["ano_exercicio"] = exercicio
                            if periodo in (1, 2, 3):
                                estado.rgf1.config["periodicidade"] = f"Q{periodo}"
                            _sincronizar_rcl_msc_para_rgf1(estado, exercicio=exercicio, quadrimestre=periodo)
                            if len(estado.rgf1.month_store) > 0:
                                comps_env["rgf1_calculado"] = estado.rgf1.calcular()
                        preview = orquestrador_relatorios.obter_preview_relatorio(
                            relatorio_id=relatorio_id,
                            dir_acervo=dir_acervo,
                            uf=uf,
                            exercicio=exercicio,
                            periodo=periodo,
                            complementares=comps_env,
                        )
                    csv_txt = orquestrador_relatorios.exportar_csv_preview(preview)
                    fname = f"{relatorio_id}_{exercicio}_p{periodo}.csv"
                    self._send_bytes(HTTPStatus.OK, "text/csv; charset=utf-8", csv_txt.encode("utf-8"), filename=fname)
                    return

                # ---- Central MSC-First (18 Relatórios) ----
                if path == "/api/lote/classificar":
                    files_in = body.get("files") or []
                    itens: List[Dict[str, Any]] = []
                    for f in files_in:
                        nome = f.get("name") or "arquivo"
                        b64 = f.get("content_b64") or ""
                        itens.append({"name": nome, "content": base64.b64decode(b64)})
                    with estado.lock:
                        resultados = classificador_arquivos.classificar_lote(itens, contexto_msc=estado.msc_info)
                        lote_id = uuid.uuid4().hex[:12]
                        estado.lotes[lote_id] = {"itens": itens, "resultados": resultados}
                    self._send_json({"ok": True, "lote_id": lote_id, "resultados": resultados})
                    return

                if path == "/api/lote/aplicar":
                    lote_id = (body.get("lote_id") or "").strip()
                    indices = body.get("indices") or []
                    with estado.lock:
                        lote = estado.lotes.get(lote_id)
                        if not lote:
                            self._send_json({"erro": "Lote não encontrado."}, status=HTTPStatus.NOT_FOUND)
                            return
                        resultados = lote["resultados"]
                        itens_map = {it["name"]: it["content"] for it in lote["itens"]}
                        aplicados: List[Dict[str, Any]] = []
                        ignorados: List[Dict[str, Any]] = []

                        def _extrair_bytes(res_item: Dict[str, Any]) -> Optional[bytes]:
                            arq = res_item.get("arquivo", "")
                            orig_zip = res_item.get("origem_zip")
                            if orig_zip and orig_zip in itens_map:
                                with zipfile.ZipFile(io.BytesIO(itens_map[orig_zip])) as zf:
                                    # arquivo pode ter prefixo "zip::membro" ou nome direto
                                    membro = arq.split("::", 1)[1] if "::" in arq else arq
                                    if membro in zf.namelist():
                                        return zf.read(membro)
                                    for n in zf.namelist():
                                        if os.path.basename(n) == os.path.basename(membro):
                                            return zf.read(n)
                                return None
                            return itens_map.get(arq)

                        for idx in indices:
                            if not isinstance(idx, int) or idx < 0 or idx >= len(resultados):
                                continue
                            r = resultados[idx]
                            raw = _extrair_bytes(r)
                            if raw is None:
                                ignorados.append({"arquivo": r.get("arquivo"), "motivo": "Conteúdo não localizado"})
                                continue
                            cat = r.get("categoria")
                            if cat == "msc":
                                nome_arq = os.path.basename(r.get("arquivo", "msc.csv").split("::")[-1])
                                estado.msc_info = ingestao_msc.ingerir_msc(
                                    raw,
                                    nome_arquivo=nome_arq,
                                    dir_destino=estado.msc_pasta_sessao,
                                )
                                aplicados.append({"arquivo": r.get("arquivo"), "categoria": "msc"})
                            elif cat in ("complementar", "siconfi") and r.get("doc_id") and r.get("doc_id") != "desconhecido":
                                doc_id = r["doc_id"]
                                nome_arq = os.path.basename(r.get("arquivo", "complementar").split("::")[-1])
                                estado.complementares_carregados[doc_id] = {
                                    "doc_id": doc_id,
                                    "name": nome_arq,
                                    "content": raw,
                                }
                                if doc_id in (
                                    "sigef_comparativo_despesa",
                                    "sigef_ieo_162011",
                                    "sigef_ieo_162233",
                                    "sigef_balancete_86331",
                                    "comparativo_despesa_sigef",
                                    "ieo_funfirn_ipern",
                                    "razao_86331",
                                ):
                                    estado.rgf1.importar_arquivo(nome_arq, raw)
                                aplicados.append({"arquivo": r.get("arquivo"), "categoria": cat, "doc_id": doc_id})
                            else:
                                ignorados.append({"arquivo": r.get("arquivo"), "motivo": r.get("motivo") or "Tipo não aplicável"})

                        _sincronizar_rcl_msc_para_rgf1(estado)
                        rels = estado.relatorios_com_prontidao()
                        self._send_json({
                            "ok": True,
                            "msc": estado.msc_info,
                            "aplicados": aplicados,
                            "ignorados": ignorados,
                            "relatorios": rels,
                        })
                    return

                if path == "/api/msc/ingest":
                    modo = (body.get("modo") or "upload").strip()
                    with estado.lock:
                        if modo == "dir":
                            dir_path = (body.get("dir") or "").strip()
                            if not dir_path or not os.path.isdir(dir_path):
                                self._send_json({"erro": f"Diretório inválido: {dir_path}"}, status=HTTPStatus.BAD_REQUEST)
                                return
                            estado.msc_info = ingestao_msc.ingerir_msc(dir_path, dir_destino=estado.msc_pasta_sessao)
                        else:
                            files_in = body.get("files") or []
                            if not files_in:
                                self._send_json({"erro": "Nenhum arquivo enviado."}, status=HTTPStatus.BAD_REQUEST)
                                return
                            for f in files_in:
                                raw = base64.b64decode(f.get("content_b64") or "")
                                estado.msc_info = ingestao_msc.ingerir_msc(
                                    raw,
                                    nome_arquivo=f.get("name") or "msc.csv",
                                    dir_destino=estado.msc_pasta_sessao,
                                )
                        _sincronizar_rcl_msc_para_rgf1(estado)
                        rels = estado.relatorios_com_prontidao()
                        self._send_json({"ok": True, "msc": estado.msc_info, "relatorios": rels})
                    return

                if path == "/api/complementares/upload":
                    itens_in = body.get("itens")
                    if not itens_in and body.get("doc_id"):
                        itens_in = [{"doc_id": body["doc_id"], "name": body.get("name") or "complementar", "content_b64": body.get("content_b64") or ""}]
                    if not itens_in:
                        self._send_json({"erro": "Nenhum documento complementar enviado."}, status=HTTPStatus.BAD_REQUEST)
                        return
                    with estado.lock:
                        for it in itens_in:
                            doc_id = (it.get("doc_id") or "").strip()
                            if not doc_id:
                                continue
                            raw = base64.b64decode(it.get("content_b64") or "")
                            nome_arq = it.get("name") or doc_id
                            estado.complementares_carregados[doc_id] = {
                                "doc_id": doc_id,
                                "name": nome_arq,
                                "content": raw,
                            }
                            if doc_id in (
                                "sigef_comparativo_despesa",
                                "sigef_ieo_162011",
                                "sigef_ieo_162233",
                                "sigef_balancete_86331",
                                "comparativo_despesa_sigef",
                                "ieo_funfirn_ipern",
                                "razao_86331",
                            ):
                                estado.rgf1.importar_arquivo(nome_arq, raw)
                        _sincronizar_rcl_msc_para_rgf1(estado)
                        rels = estado.relatorios_com_prontidao()
                        self._send_json({"ok": True, "relatorios": rels})
                    return

                if path.startswith("/api/relatorios/") and path.endswith("/gerar"):
                    parts = [p for p in path.split("/") if p]
                    if len(parts) != 4:
                        self._send_json({"erro": f"Rota inválida: {path}"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    relatorio_id = parts[2]
                    exercicio = int(body.get("exercicio") or 2026)
                    periodo = int(body.get("periodo") or 1)
                    uf = (body.get("uf") or "RN").strip().upper()
                    formatos = tuple(body.get("formatos") or ["xlsx", "html"])
                    with estado.lock:
                        dir_acervo = (estado.msc_info or {}).get("dir_acervo") or estado.msc_pasta_sessao
                        res = orquestrador_relatorios.gerar_relatorio(
                            relatorio_id=relatorio_id,
                            dir_acervo=dir_acervo,
                            uf=uf,
                            exercicio=exercicio,
                            periodo=periodo,
                            complementares=estado.complementares_carregados,
                            pasta_saida=estado.saida_msc_first,
                            formatos=formatos,
                        )
                        downloads: Dict[str, Optional[str]] = {}
                        for fmt, fpath in (res.get("arquivos") or {}).items():
                            if fpath and os.path.isfile(fpath):
                                tok = uuid.uuid4().hex[:16]
                                estado.downloads[tok] = fpath
                                downloads[fmt] = f"/api/download?token={tok}"
                            else:
                                downloads[fmt] = None
                        self._send_json({
                            "ok": res.get("ok", False),
                            "relatorio_id": relatorio_id,
                            "modo_usado": res.get("modo_usado"),
                            "avisos": res.get("avisos", []),
                            "validacao": res.get("validacao"),
                            "downloads": downloads,
                        })
                    return

                if path == "/api/exportar/siconfi/pacote":
                    tipo = str(body.get("tipo") or "RREO").strip().upper()
                    uf = str(body.get("uf") or "RN").strip().upper()
                    exercicio = int(body.get("exercicio") or 2026)
                    periodo = int(body.get("periodo") or (2 if tipo == "RGF" else 5))
                    formato = str(body.get("formato") or "zip").strip().lower()
                    poder = str(body.get("poder") or "E - Executivo").strip()
                    instituicao = str(body.get("instituicao") or "").strip() or None
                    anexos_req = body.get("anexos") or []

                    with estado.lock:
                        todos_rels = [r["id"] for r in estado.relatorios_com_prontidao()]
                        if anexos_req:
                            alvos = [a for a in anexos_req if a in todos_rels]
                        elif tipo in ("RREO", "RGF"):
                            alvos = [r for r in todos_rels if r.startswith(f"{tipo}-")]
                        else:
                            alvos = todos_rels
                        if not alvos:
                            self._send_json({"erro": "Nenhum anexo selecionado para exportação."}, status=HTTPStatus.BAD_REQUEST)
                            return

                        previews = [_obter_preview_para_exportacao(estado, rid, uf, exercicio, periodo) for rid in alvos]
                        os.makedirs(estado.saida_msc_first, exist_ok=True)
                        manifesto: Optional[Dict[str, Any]] = None
                        if formato == "xlsx":
                            dados = exportador_siconfi_stn.gerar_xlsx_stn(previews, tipo, uf, exercicio, periodo, poder, instituicao)
                            fname = f"SICONFI_{tipo}_{uf}_{exercicio}_p{periodo}.xlsx"
                        else:
                            dados, manifesto = exportador_siconfi_stn.gerar_pacote_zip_stn(previews, tipo, uf, exercicio, periodo, poder, instituicao)
                            fname = f"SICONFI_{tipo}_{uf}_{exercicio}_p{periodo}.zip"
                        fpath = os.path.join(estado.saida_msc_first, fname)
                        with open(fpath, "wb") as fh:
                            fh.write(dados)
                        tok = uuid.uuid4().hex[:16]
                        estado.downloads[tok] = fpath

                    self._send_json({
                        "ok": True,
                        "arquivo": fname,
                        "download_url": f"/api/download?token={tok}",
                        "anexos_incluidos": alvos,
                        "manifesto": manifesto,
                    })
                    return

                self._send_json({"erro": f"Rota não encontrada: {path}"}, status=HTTPStatus.NOT_FOUND)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"erro": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

    return Handler


def iniciar_servidor(host: str = "127.0.0.1", port: int = 8765) -> Tuple[ThreadingHTTPServer, _EstadoAplicacao, int]:
    """Cria e inicia o servidor HTTP em thread ou para uso direto; devolve (srv, estado, porta)."""
    estado = _EstadoAplicacao()
    handler = criar_handler(estado)
    try:
        srv = ThreadingHTTPServer((host, port), handler)
    except OSError:
        srv = ThreadingHTTPServer((host, 0), handler)
    porta_real = int(srv.server_address[1])
    return srv, estado, porta_real


def rodar(host: str = "127.0.0.1", port: int = 8765, abrir_navegador: bool = True) -> None:
    """Inicia o servidor web local e abre o navegador padrão."""
    srv, _, porta_real = iniciar_servidor(host=host, port=port)
    url = f"http://{host}:{porta_real}/"
    print(f"Interface Web SEFAZ/RN ativa em {url}")
    print("Pressione Ctrl+C para encerrar.")
    if abrir_navegador:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando servidor.")
    finally:
        srv.server_close()


if __name__ == "__main__":
    rodar()
