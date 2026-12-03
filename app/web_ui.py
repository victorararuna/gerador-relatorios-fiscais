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
import json
import os
import sys
import tempfile
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlparse

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
if AQUI not in sys.path:
    sys.path.insert(0, AQUI)
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)

import gerador  # noqa: E402
import rascunho  # noqa: E402
import rgf_anexo1_motor as RGF1  # noqa: E402
import validacao  # noqa: E402

STATIC_DIR = os.path.join(AQUI, "static")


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
