"""Servidor da aplicação. O navegador chama /api/...; só o servidor fala com o Gemini (via app/ia.py).

uv run uvicorn app.server:app --reload --port 8000
"""

from __future__ import annotations

import io
import json
import re
import threading
import time
import unicodedata
import uuid
import zipfile
from dataclasses import asdict
from pathlib import Path

import pymupdf
from PIL import Image
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pptx import Presentation
from pydantic import BaseModel

from app import acessibilidade, analisador, db, extrator, ia, ilustrador, link_checker, niveis_wcag
from app.gerador_pptx import (
    atualizar_pptx_preservando_design_bytes,
    gerar_pptx_bytes,
    gerar_pptx_pdf_preservando_fundo_bytes,
    renderizar_slide_prs_png,
)
from app.relatorio import gerar_relatorio_html, gerar_relatorio_markdown
from app.schemas import (
    AnaliseResponse,
    DividirSlideRequest,
    DividirSlideResponse,
    ExportarMultiplosRequest,
    ExportarRequest,
    IlustrarResponse,
    RelatorioRequest,
    SlideExportacao,
    SolicitacaoAquisicaoRequest,
    SolicitacaoAquisicaoResponse,
    VerificarLayoutRequest,
    VerificarLayoutResponse,
    VerificarLinksRequest,
    VerificarLinksResponse,
)
from app.temas import TEMA_PADRAO, TEMAS, listar_temas
from app.verificador_layout import verificar_transbordo_slide

BASE_DIR = Path(__file__).resolve().parent.parent
PUBLIC = BASE_DIR / "public"
SAIDA_DIR = BASE_DIR / "saida"
LOGO_DIR = BASE_DIR / "logo"
EXEMPLO_JSON = BASE_DIR / "exemplos" / "resposta_exemplo.json"
EXEMPLO_PPTX = BASE_DIR / "exemplos" / "Aula04_Seguranca_e_Privacidade_2021.pptx"
SAIDA_DIR.mkdir(parents=True, exist_ok=True)
db.inicializar_db()

app = FastAPI(title="Lúmen — Hackathon IA PUCPR")


# --------------------------------------------------------------------------- auth helper


def _obter_professor_atual(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Faça login para acessar suas turmas e revisões salvas.")
    token = authorization.split(" ", 1)[1].strip()
    prof = db.obter_professor_por_token(token)
    if not prof:
        raise HTTPException(401, "Sessão expirada. Faça login novamente.")
    return prof


# --------------------------------------------------------------------------- adaptadores de contrato


def _slide_exportacao_para_pptx_dict(slide: SlideExportacao) -> dict:
    referencias: list[dict] = []
    verificacao_manual = False
    motivos: list[str] = []
    alteracoes_out: list[dict] = []

    if slide.decisao == "aprovado":
        alteracoes_out = [a.model_dump() for a in slide.alteracoes]
        for alt in slide.alteracoes:
            if alt.motivo:
                motivos.append(alt.motivo)
            if not alt.verificada:
                verificacao_manual = True
            for ref in alt.referencias:
                referencias.append(ref.model_dump())
                if ref.tipo == "verificacao_manual":
                    verificacao_manual = True

        if not referencias:
            for f in slide.fontes:
                referencias.append(f.model_dump())
                if f.tipo == "verificacao_manual":
                    verificacao_manual = True

    imagem_local = ilustrador.resolver_caminho_ilustracao(slide.ilustracao_url)
    imagem_adicionada = bool(slide.ilustracao_url and imagem_local)
    alt_final = slide.ilustracao_alt or ""
    if not imagem_local and slide.imagens_originais:
        saida_root = SAIDA_DIR.resolve()
        for img in slide.imagens_originais:
            cand = ilustrador.resolver_caminho_ilustracao(img.url)
            if not cand and img.caminho:
                try:
                    p_cand = Path(img.caminho).resolve()
                    if p_cand.is_file() and p_cand.is_relative_to(saida_root):
                        cand = p_cand
                except Exception:
                    cand = None
            if cand and cand.is_file():
                imagem_local = cand
                if not alt_final:
                    alt_final = img.alt or ""
                break

    return {
        "id": slide.id,
        "decisao": slide.decisao,
        "titulo": slide.titulo,
        "topicos": slide.topicos,
        "notas": slide.notas,
        "motivo": " | ".join(motivos),
        "verificacao_manual": verificacao_manual,
        "alteracoes": alteracoes_out,
        "referencias": referencias,
        "imagem_path": str(imagem_local) if imagem_local else None,
        "imagem_adicionada": imagem_adicionada,
        "alt_text": alt_final,
        "tamanho_titulo_pt": slide.tamanho_titulo_pt,
        "tamanho_corpo_pt": slide.tamanho_corpo_pt,
    }


def _relatorio_request_para_dados(req: RelatorioRequest) -> dict:
    slides_rel: list[dict] = []
    alertas_lista: list[str] = [
        f"Score de acessibilidade antes da atualização: {req.score_acessibilidade_antes}/100"
    ]
    for idx_s, s in enumerate(req.slides, start=1):
        for al in s.alertas_acessibilidade:
            alertas_lista.append(f"Slide {idx_s}: {al.mensagem}")
        de_partes = [a.o_que_muda for a in s.alteracoes if a.o_que_muda]
        para_partes = [a.para_o_que_muda for a in s.alteracoes if a.para_o_que_muda]
        motivos = [a.motivo for a in s.alteracoes if a.motivo]
        refs = [r.model_dump() for a in s.alteracoes for r in a.referencias]
        if not refs:
            refs = [f.model_dump() for f in s.fontes]
        verif_manual = any((not a.verificada) for a in s.alteracoes) or any(
            r.get("tipo") == "verificacao_manual" for r in refs
        )

        slides_rel.append(
            {
                "titulo": s.titulo,
                "decisao": s.decisao,
                "de": " | ".join(de_partes) if de_partes else "-",
                "para": " | ".join(para_partes) if para_partes else " · ".join(s.topicos),
                "motivo": " | ".join(motivos) if motivos else (s.notas or "-"),
                "verificacao_manual": verif_manual,
                "alteracoes": [a.model_dump() for a in s.alteracoes],
                "referencias": refs,
            }
        )

    return {
        "titulo": f"Relatório de Curadoria — {req.nome_arquivo}",
        "tema": req.tema or "academico_pucpr",
        "nivel_wcag": req.nivel_wcag,
        "matriz_cobertura": req.cobertura_plano.model_dump() if req.cobertura_plano else {},
        "slides": slides_rel,
        "alertas_acessibilidade": alertas_lista,
        "solicitacoes_aquisicao": [s.model_dump() for s in req.solicitacoes_aquisicao],
    }


# --------------------------------------------------------------------------- rotas base / exemplo


@app.get("/api/quem-sou")
def quem_sou():
    """Mostra qual conta está fazendo as chamadas e o rótulo que vai junto."""
    return {"conta": ia.conta(), "projeto": ia.projeto(), "rotulos": ia.rotulos()}


class Pergunta(BaseModel):
    texto: str


@app.post("/api/perguntar")
def perguntar(p: Pergunta):
    """Exemplo mínimo: texto → resposta do Gemini."""
    if not p.texto.strip():
        raise HTTPException(400, "Escreva uma pergunta.")
    return {"resposta": ia.gerar_texto(p.texto[:2000])}


@app.get("/api/exemplo")
def obter_exemplo():
    """Devolve o payload de demonstração pronto para o botão 'Carregar exemplo pronto'."""
    if not EXEMPLO_JSON.is_file():
        raise HTTPException(404, "Arquivo de exemplo não encontrado.")
    return json.loads(EXEMPLO_JSON.read_text(encoding="utf-8"))


def _preencher_urls_imagens(resp: AnaliseResponse) -> None:
    """Preenche URL pública (`/saida/...`) das imagens extraídas em todos os decks/slides."""
    saida_root = SAIDA_DIR.resolve()
    for deck in resp.decks:
        for slide in deck.slides:
            for lst in (
                slide.original.imagens if slide.original else [],
                slide.sugerido.imagens,
            ):
                for img in lst:
                    if img.caminho:
                        rel = Path(img.caminho).resolve().relative_to(saida_root)
                        img.url = "/saida/" + rel.as_posix()


def _contar_slides_upload(raw: bytes, ext: str) -> int:
    """Conta rapidamente slides/páginas de um upload PPTX ou PDF para estimativa de progresso."""
    try:
        if ext == ".pptx":
            return len(Presentation(io.BytesIO(raw)).slides)
        if ext == ".pdf":
            with pymupdf.open(stream=raw, filetype="pdf") as doc:
                return min(len(doc), 40)
    except Exception:
        pass
    return 5


# --------------------------------------------------------------------------- análise (Fatia 1)


@app.get("/api/status-sistema")
def status_sistema():
    """Retorna o status operacional de todas as partes do projeto."""
    conta_ok = True
    conta_info = {}
    try:
        conta_info = {"conta": ia.conta(), "projeto": ia.projeto(), "rotulos": ia.rotulos()}
    except Exception as exc:
        conta_ok = False
        conta_info = {"erro": str(exc)}

    modulos = [
        {"nome": "Conta Google & Rótulo", "status": "ativo" if conta_ok else "pendente", "detalhe": conta_info.get("conta") or conta_info.get("erro", "")},
        {"nome": "Extrator PPTX / PDF / Plano", "status": "ativo", "detalhe": "python-pptx · PyMuPDF · python-docx"},
        {"nome": "Auditoria WCAG AA", "status": "ativo", "detalhe": "Fonte, contraste, densidade e alt-text"},
        {"nome": "Curadoria & Anti-Alucinação", "status": "ativo" if conta_ok else "pendente", "detalhe": ia.MODELOS["texto"]},
        {"nome": "Gerador PPTX & Relatório", "status": "ativo", "detalhe": "3 temas modernos + preservação de design"},
        {"nome": "Biblioteca PUCPR", "status": "ativo", "detalhe": "Conferência Pergamum + Ficha de Aquisição"},
    ]
    return {"ok": conta_ok, "conta": conta_info, "modulos": modulos}


def _validar_nivel_wcag(nivel_wcag: str) -> str:
    try:
        return niveis_wcag.obter_perfil(nivel_wcag).nivel
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/analisar", response_model=AnaliseResponse)
async def analisar(
    decks: list[UploadFile] = File(...),
    plano_arquivo: UploadFile | None = File(default=None),
    plano_texto: str | None = Form(default=None),
    escopo_analise: str = Form(default="aula_unica"),
    nivel_wcag: str = Form(default="AA"),
):
    """Recebe Plano de Ensino (opcional) + 1 ou mais decks (PPTX/PDF) e executa curadoria completa."""
    nivel_validado = _validar_nivel_wcag(nivel_wcag)
    if not decks:
        raise HTTPException(400, "Envie pelo menos 1 arquivo PPTX ou PDF.")

    sessao_id = str(uuid.uuid4())[:8]
    sessao_dir = SAIDA_DIR / "sessoes" / sessao_id
    sessao_dir.mkdir(parents=True, exist_ok=True)
    plano_str: str | None = None

    if plano_arquivo and plano_arquivo.filename:
        plano_path = sessao_dir / f"plano_{Path(plano_arquivo.filename).name}"
        plano_path.write_bytes(await plano_arquivo.read())
        try:
            plano_str = extrator.extrair_plano_ensino(
                caminho=plano_path, texto_colado=plano_texto
            )
        except Exception as exc:
            raise HTTPException(400, f"Erro ao ler Plano de Ensino: {exc}") from exc
    elif plano_texto and plano_texto.strip():
        plano_str = extrator.extrair_plano_ensino(texto_colado=plano_texto)

    decks_entrada: list[tuple[str, str, list[extrator.SlideExtraido]]] = []
    for idx, upload in enumerate(decks, start=1):
        deck_id = f"deck-{idx}"
        nome = Path(upload.filename or f"deck_{idx}.pptx").name
        ext = Path(nome).suffix.lower()
        if ext not in {".pptx", ".pdf"}:
            raise HTTPException(400, f"Formato não suportado para '{nome}'. Envie .pptx ou .pdf.")
        raw = await upload.read()
        if not raw:
            raise HTTPException(400, f"Arquivo '{nome}' está vazio.")
        destino = sessao_dir / f"original_{deck_id}{ext}"
        destino.write_bytes(raw)
        pasta_imgs = sessao_dir / f"imgs_{deck_id}"
        try:
            slides_extraidos = extrator.extrair_slides(destino, pasta_imagens=pasta_imgs)
        except Exception as exc:
            raise HTTPException(400, f"Erro ao ler '{nome}': {exc}") from exc
        decks_entrada.append((deck_id, nome, slides_extraidos))

    try:
        resp = analisador.analisar_materiais(
            decks_entrada=decks_entrada,
            plano_ensino=plano_str,
            sessao_id=sessao_id,
            escopo_analise=escopo_analise,
            nivel_wcag=nivel_validado,
        )
        _preencher_urls_imagens(resp)
        return resp
    except Exception as exc:
        raise HTTPException(500, f"Falha durante a análise: {exc}") from exc


# --------------------------------------------------------------------------- temas & exportação (Fatia 3)


# Cores replicadas de app/gerador_pptx.py (_cor_card L56-59 e rodapé L644) para leitura sem editar arquivos do Dev A.
_COR_CARD_PADRAO: tuple[int, int, int] = (255, 255, 255)
_COR_CARD_ALTO_CONTRASTE: tuple[int, int, int] = (18, 22, 32)
_COR_RODAPE_PADRAO: tuple[int, int, int] = (110, 110, 120)


@app.get("/api/niveis-wcag")
def obter_niveis_wcag():
    """Retorna perfis WCAG 2.2 (A/AA/AAA), catálogo de critérios e contrastes dos temas."""
    perfis_out = {k: asdict(v) for k, v in niveis_wcag.PERFIS.items()}
    criterios_out = [asdict(c) for c in niveis_wcag.CRITERIOS_WCAG.values()]
    temas_out: dict[str, dict] = {}

    for tema_id, tema in TEMAS.items():
        cor_card = _COR_CARD_ALTO_CONTRASTE if tema.id == "alto_contraste" else _COR_CARD_PADRAO
        cor_rodape = tema.cor_texto if tema.id == "alto_contraste" else _COR_RODAPE_PADRAO
        definicoes = {
            "texto_card": (tema.cor_texto, cor_card, False),
            "titulo_fundo": (tema.cor_titulo, tema.cor_fundo, True),
            "destaque_card": (tema.cor_destaque, cor_card, False),
            "rodape_fundo": (cor_rodape, tema.cor_fundo, False),
        }
        pares: dict[str, dict] = {}
        for nome_par, (fg, bg, eh_grande) in definicoes.items():
            razao = round(acessibilidade.razao_contraste(fg, bg), 2)
            passa = {}
            for nv in niveis_wcag.NIVEIS:
                perfil = niveis_wcag.PERFIS[nv]
                minimo = perfil.contraste_grande if eh_grande else perfil.contraste_normal
                passa[nv] = True if minimo is None else razao >= minimo
            pares[nome_par] = {
                "razao": razao,
                "texto_grande": eh_grande,
                "passa": passa,
            }

        pior_contraste = min(p["razao"] for p in pares.values())
        passa_por_nivel = {
            nv: all(p["passa"][nv] for p in pares.values()) for nv in niveis_wcag.NIVEIS
        }
        temas_out[tema_id] = {
            "id": tema.id,
            "nome": tema.nome,
            "descricao": tema.descricao,
            "pior_contraste": pior_contraste,
            "passa_por_nivel": passa_por_nivel,
            "pares": pares,
        }

    return {
        "niveis": list(niveis_wcag.NIVEIS),
        "nivel_padrao": niveis_wcag.NIVEL_PADRAO,
        "perfis": perfis_out,
        "criterios": criterios_out,
        "temas": temas_out,
    }


@app.get("/api/temas")
def obter_temas():
    """Lista os 3 temas acessíveis disponíveis para exportação PPTX."""
    return {"temas": listar_temas()}


def _gerar_bytes_deck(
    *,
    sessao_id: str,
    deck_id: str,
    nome_arquivo: str,
    slides: list[SlideExportacao],
    tema: str,
    preservar_design: bool,
    nome_materia: str,
    nome_professor: str,
    turma_codigo: str,
    incluir_slide_referencias: bool,
    nivel_wcag: str = "AA",
) -> bytes:
    """Gera os bytes de um PPTX respeitando preservar_design ou tema acessível."""
    slides_dicts = [_slide_exportacao_para_pptx_dict(s) for s in slides]
    titulo_capa = Path(nome_arquivo).stem.replace("_", " ")
    sessao_dir = SAIDA_DIR / "sessoes" / sessao_id
    orig_pptx = sessao_dir / f"original_{deck_id}.pptx"
    orig_pdf = sessao_dir / f"original_{deck_id}.pdf"
    if not orig_pptx.is_file() and sessao_id == "demo-pucpr-2026" and deck_id == "deck-1" and EXEMPLO_PPTX.is_file():
        orig_pptx = EXEMPLO_PPTX

    if preservar_design and orig_pptx.is_file():
        return atualizar_pptx_preservando_design_bytes(orig_pptx, slides_dicts, nivel_wcag=nivel_wcag)
    if preservar_design and orig_pdf.is_file():
        return gerar_pptx_pdf_preservando_fundo_bytes(
            orig_pdf,
            slides_dicts,
            tema_id=tema,
            nome_materia=nome_materia,
            nome_professor=nome_professor,
            turma_codigo=turma_codigo,
            nivel_wcag=nivel_wcag,
        )
    return gerar_pptx_bytes(
        slides=slides_dicts,
        tema_id=tema,
        titulo_apresentacao=titulo_capa or "Apresentação Atualizada",
        subtitulo_apresentacao="Atualizada com Lúmen · PUCPR",
        nome_materia=nome_materia,
        nome_professor=nome_professor,
        turma_codigo=turma_codigo,
        incluir_slide_referencias=incluir_slide_referencias,
        nivel_wcag=nivel_wcag,
    )


@app.post("/api/apresentar/preview")
def gerar_preview_apresentar(req: ExportarRequest):
    """Gera o PPTX em memória e retorna as dimensões reais do slide + PNGs de cada slide para o Modo Apresentar."""
    import base64
    from io import BytesIO as _BytesIO

    try:
        conteudo = _gerar_bytes_deck(
            sessao_id=req.sessao_id,
            deck_id=req.deck_id,
            nome_arquivo=req.nome_arquivo,
            slides=req.slides,
            tema=req.tema,
            preservar_design=req.preservar_design,
            nome_materia=req.nome_materia,
            nome_professor=req.nome_professor,
            turma_codigo=req.turma_codigo,
            incluir_slide_referencias=req.incluir_slide_referencias,
            nivel_wcag=req.nivel_wcag,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    prs = Presentation(_BytesIO(conteudo))
    w_in = round(prs.slide_width / 914400.0, 3)
    h_in = round(prs.slide_height / 914400.0, 3)
    slides_b64: list[str] = []
    for i in range(len(prs.slides)):
        png = renderizar_slide_prs_png(prs, i, largura_px=1280)
        slides_b64.append("data:image/png;base64," + base64.b64encode(png).decode("ascii"))
    return {
        "slide_width_in": w_in,
        "slide_height_in": h_in,
        "total_slides": len(slides_b64),
        "slides": slides_b64,
    }


@app.post("/api/exportar")
def exportar_pptx_contrato(req: ExportarRequest):
    """Exporta PPTX usando o contrato compartilhado ExportarRequest (frontend)."""
    try:
        conteudo = _gerar_bytes_deck(
            sessao_id=req.sessao_id,
            deck_id=req.deck_id,
            nome_arquivo=req.nome_arquivo,
            slides=req.slides,
            tema=req.tema,
            preservar_design=req.preservar_design,
            nome_materia=req.nome_materia,
            nome_professor=req.nome_professor,
            turma_codigo=req.turma_codigo,
            incluir_slide_referencias=req.incluir_slide_referencias,
            nivel_wcag=req.nivel_wcag,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    stem_bruto = Path(req.nome_arquivo or "apresentacao").stem
    stem_ascii = unicodedata.normalize("NFKD", stem_bruto).encode("ascii", "ignore").decode("ascii")
    stem_seguro = re.sub(r"[^A-Za-z0-9._-]+", "_", stem_ascii).strip("._-") or "apresentacao"
    nome_saida = f"{stem_seguro[:80]}_atualizado.pptx"
    return Response(
        content=conteudo,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": f'attachment; filename="{nome_saida}"'},
    )


@app.post("/api/exportar/multiplos")
def exportar_multiplos_decks(req: ExportarMultiplosRequest):
    """Exporta múltiplos decks como 1 PPTX consolidado (com divisores) ou em .zip separado."""
    if not req.decks:
        raise HTTPException(400, "Nenhum deck informado para exportação.")

    try:
        if req.modo == "consolidado":
            slides_consolidados: list[dict] = []
            for idx, d in enumerate(req.decks, start=1):
                ativos = [s for s in d.slides if s.decisao != "descartado"]
                nome_modulo = Path(d.nome_arquivo).stem.replace("_", " ")
                slides_consolidados.append(
                    {
                        "id": f"divisor-{d.deck_id}",
                        "decisao": "aprovado",
                        "titulo": f"Aula {idx}: {nome_modulo}",
                        "topicos": [f"{len(ativos)} slides neste módulo ({d.nome_arquivo})"],
                        "notas": f"Divisor automático do arquivo {d.nome_arquivo}",
                        "motivo": "",
                        "verificacao_manual": False,
                        "referencias": [],
                        "imagem_path": None,
                        "alt_text": "",
                    }
                )
                for s in d.slides:
                    slides_consolidados.append(_slide_exportacao_para_pptx_dict(s))

            conteudo = gerar_pptx_bytes(
                slides=slides_consolidados,
                tema_id=req.tema,
                titulo_apresentacao=req.nome_materia or "Apresentação Consolidada",
                subtitulo_apresentacao="Atualizada com Lúmen · PUCPR",
                nome_materia=req.nome_materia,
                nome_professor=req.nome_professor,
                turma_codigo=req.turma_codigo,
                incluir_slide_referencias=req.incluir_slide_referencias,
                nivel_wcag=req.nivel_wcag,
            )
            return Response(
                content=conteudo,
                media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                headers={"Content-Disposition": 'attachment; filename="apresentacao_consolidada.pptx"'},
            )

        # Modo zip: 1 PPTX por deck original
        buf = io.BytesIO()
        nomes_usados: set[str] = set()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for idx, d in enumerate(req.decks, start=1):
                conteudo_deck = _gerar_bytes_deck(
                    sessao_id=req.sessao_id,
                    deck_id=d.deck_id,
                    nome_arquivo=d.nome_arquivo,
                    slides=d.slides,
                    tema=req.tema,
                    preservar_design=req.preservar_design,
                    nome_materia=req.nome_materia,
                    nome_professor=req.nome_professor,
                    turma_codigo=req.turma_codigo,
                    incluir_slide_referencias=req.incluir_slide_referencias,
                    nivel_wcag=req.nivel_wcag,
                )
                nome_base = f"{Path(d.nome_arquivo).stem}_atualizado.pptx"
                if nome_base in nomes_usados:
                    nome_base = f"{idx}_{nome_base}"
                nomes_usados.add(nome_base)
                zf.writestr(nome_base, conteudo_deck)

        return Response(
            content=buf.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="apresentacoes_atualizadas.zip"'},
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


class ExportarPptxRequest(BaseModel):
    slides: list[dict]
    tema_id: str = TEMA_PADRAO
    titulo_apresentacao: str = "Apresentação Atualizada"
    subtitulo_apresentacao: str = ""


@app.post("/api/exportar/pptx")
def exportar_pptx(req: ExportarPptxRequest):
    """Gera e devolve o arquivo .pptx moderno no tema acessível escolhido."""
    try:
        conteudo = gerar_pptx_bytes(
            slides=req.slides,
            tema_id=req.tema_id,
            titulo_apresentacao=req.titulo_apresentacao,
            subtitulo_apresentacao=req.subtitulo_apresentacao,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    return Response(
        content=conteudo,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": 'attachment; filename="apresentacao-atualizada.pptx"'},
    )


@app.post("/api/relatorio")
def exportar_relatorio_contrato(req: RelatorioRequest):
    """Gera o Relatório de Curadoria (HTML ou Markdown) usando RelatorioRequest (frontend)."""
    dados = _relatorio_request_para_dados(req)
    formato = req.formato.strip().lower()
    if formato == "html":
        conteudo = gerar_relatorio_html(dados)
        return Response(
            content=conteudo,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="relatorio-curadoria.html"'},
        )
    if formato in {"md", "markdown"}:
        conteudo = gerar_relatorio_markdown(dados)
        return Response(
            content=conteudo,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="relatorio-curadoria.md"'},
        )
    raise HTTPException(400, "Formato inválido. Use 'html' ou 'markdown'.")


class ExportarRelatorioRequest(BaseModel):
    dados: dict
    formato: str = "html"


@app.post("/api/exportar/relatorio")
def exportar_relatorio(req: ExportarRelatorioRequest):
    """Gera e devolve o Relatório de Curadoria em HTML ou Markdown."""
    formato = req.formato.strip().lower()
    if formato == "html":
        conteudo = gerar_relatorio_html(req.dados)
        return Response(
            content=conteudo,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="relatorio-curadoria.html"'},
        )
    if formato in {"md", "markdown"}:
        conteudo = gerar_relatorio_markdown(req.dados)
        return Response(
            content=conteudo,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="relatorio-curadoria.md"'},
        )
    raise HTTPException(400, "Formato inválido. Use 'html' ou 'md'.")


# --------------------------------------------------------------------------- upload de imagens próprias (Fatia 4)


@app.post("/api/upload-imagem", response_model=IlustrarResponse)
async def upload_imagem_slide(
    sessao_id: str = Form(...),
    slide_id: str = Form(...),
    alt_text: str = Form(default=""),
    imagem: UploadFile = File(...),
):
    """Permite ao professor enviar uma imagem própria para inserir no slide."""
    ext = Path(imagem.filename or "img.png").suffix.lower()
    if ext not in {".png", ".jpg", ".jpeg", ".webp"}:
        raise HTTPException(400, "Formato inválido. Envie PNG, JPG ou WEBP.")
    raw = await imagem.read()
    if not raw:
        raise HTTPException(400, "Arquivo de imagem vazio.")
    try:
        with Image.open(io.BytesIO(raw)) as im_check:
            im_check.verify()
    except Exception as exc:
        raise HTTPException(400, f"Arquivo de imagem inválido ou corrompido: {exc}") from exc
    sessao_segura = ilustrador._slug_seguro(sessao_id)
    slide_seguro = ilustrador._slug_seguro(slide_id)
    pasta = SAIDA_DIR / "sessoes" / sessao_segura
    pasta.mkdir(parents=True, exist_ok=True)
    nome = f"custom_{slide_seguro}_{uuid.uuid4().hex[:6]}{ext}"
    destino = pasta / nome
    destino.write_bytes(raw)
    url = f"/saida/sessoes/{sessao_segura}/{nome}"
    return IlustrarResponse(
        slide_id=slide_id,
        ilustracao_url=url,
        ilustracao_alt=alt_text.strip() or f"Imagem inserida pelo professor para o slide {slide_id}",
    )


# --------------------------------------------------------------------------- biblioteca PUCPR


@app.post("/api/biblioteca/solicitar-aquisicao", response_model=SolicitacaoAquisicaoResponse)
def solicitar_aquisicao_biblioteca(req: SolicitacaoAquisicaoRequest):
    """Gera uma solicitação de aquisição para a biblioteca da PUCPR."""
    return analisador.gerar_solicitacao_aquisicao(req)


@app.post("/api/slides/dividir", response_model=DividirSlideResponse)
def dividir_slide(req: DividirSlideRequest):
    """Divide um slide denso em 2 slides equilibrados usando a mesma função de medição na caixa."""
    from app.schemas import SlideConteudo
    from app.verificador_layout import (
        ALTURA_CORPO_IN,
        LARGURA_CORPO_COM_IMG_IN,
        LARGURA_CORPO_SEM_IMG_IN,
        dividir_topicos_equilibrado,
        formatar_titulo_parte,
    )

    itens = [t.strip() for t in req.topicos if t and t.strip()]
    largura_alvo = LARGURA_CORPO_COM_IMG_IN if req.tem_imagem else LARGURA_CORPO_SEM_IMG_IN
    blocos, _ = dividir_topicos_equilibrado(itens, largura_alvo, ALTURA_CORPO_IN, 24)
    if len(blocos) >= 2:
        p1_itens = blocos[0]
        p2_itens = [it for b in blocos[1:] for it in b]
        return DividirSlideResponse(
            parte_1=SlideConteudo(
                titulo=formatar_titulo_parte(req.titulo, 1, 2),
                topicos=p1_itens,
                notas=req.notas,
            ),
            parte_2=SlideConteudo(
                titulo=formatar_titulo_parte(req.titulo, 2, 2),
                topicos=p2_itens,
                notas="",
            ),
            usou_ia=False,
        )
    return analisador.dividir_slide_em_dois(req, nivel_wcag=req.nivel_wcag)


class DividirLoteItemIn(BaseModel):
    slide_id: str
    titulo: str
    topicos: list[str] = []
    notas: str = ""
    tem_imagem: bool = False


class DividirLoteRequest(BaseModel):
    slides: list[DividirLoteItemIn]


@app.post("/api/slides/dividir-lote")
def dividir_slides_em_lote(req: DividirLoteRequest):
    """Divide em lote todos os slides que excedem a caixa recomendada usando dividir_topicos_equilibrado."""
    from app.verificador_layout import (
        ALTURA_CORPO_IN,
        LARGURA_CORPO_COM_IMG_IN,
        LARGURA_CORPO_SEM_IMG_IN,
        dividir_topicos_equilibrado,
        formatar_titulo_parte,
    )

    resultados: dict[str, list[dict]] = {}
    divididos = 0
    for item in req.slides:
        itens = [t.strip() for t in item.topicos if t and t.strip()]
        larg = LARGURA_CORPO_COM_IMG_IN if item.tem_imagem else LARGURA_CORPO_SEM_IMG_IN
        blocos, _ = dividir_topicos_equilibrado(itens, larg, ALTURA_CORPO_IN, 24)
        if len(blocos) >= 2:
            divididos += 1
            total_p = len(blocos)
            resultados[item.slide_id] = [
                {
                    "titulo": formatar_titulo_parte(item.titulo, p_i, total_p),
                    "topicos": bloco,
                    "notas": item.notas if p_i == 1 else "",
                }
                for p_i, bloco in enumerate(blocos, start=1)
            ]
    return {"total_divididos": divididos, "resultados": resultados}


@app.post("/api/links/verificar", response_model=VerificarLinksResponse)
def verificar_links_antigos(req: VerificarLinksRequest):
    """Verifica se URLs encontradas nos slides antigos ainda respondem (HTTP 2xx/3xx)."""
    urls = list(req.urls) + link_checker.extrair_urls(req.textos)
    resultados = link_checker.verificar_urls_em_lote(urls)
    return VerificarLinksResponse(resultados=resultados)


# --------------------------------------------------------------------------- autenticação, turmas e revisões (SQLite)


DEMO_EMAIL = "prof.demo@pucpr.edu.br"


def _validar_nome_email(nome: str, email: str) -> tuple[str, str]:
    nome_limpo = (nome or "").strip()
    email_limpo = (email or "").strip().lower()
    if len(nome_limpo) < 2 or not re.fullmatch(r"[^@\s]+@[^@\s]+", email_limpo):
        raise HTTPException(400, "Informe nome válido (mín. 2 caracteres) e e-mail válido.")
    return nome_limpo, email_limpo


def _validar_senha(senha: str) -> str:
    if len((senha or "").strip()) < 4:
        raise HTTPException(400, "A senha deve ter pelo menos 4 caracteres.")
    return senha


class AuthRegisterIn(BaseModel):
    nome: str
    email: str
    senha: str


class AuthLoginIn(BaseModel):
    email: str
    senha: str


class AuthPerfilIn(BaseModel):
    nome: str
    email: str
    senha_atual: str = ""


class AuthSenhaIn(BaseModel):
    senha_atual: str
    nova_senha: str


@app.post("/api/auth/registrar")
def registrar_professor(req: AuthRegisterIn):
    nome_limpo, email_limpo = _validar_nome_email(req.nome, req.email)
    _validar_senha(req.senha)
    try:
        prof = db.criar_professor(nome_limpo, email_limpo, req.senha)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    token = db.criar_token_sessao(prof["id"])
    return {"token": token, "professor": prof}


@app.post("/api/auth/login")
def login_professor(req: AuthLoginIn):
    prof = db.autenticar_professor(req.email, req.senha)
    if not prof:
        raise HTTPException(401, "E-mail ou senha incorretos.")
    token = db.criar_token_sessao(prof["id"])
    return {"token": token, "professor": prof}


@app.post("/api/auth/demo")
def login_demo():
    prof = db.autenticar_professor(DEMO_EMAIL, "pucpr2026")
    if not prof:
        db.inicializar_db()
        prof = db.autenticar_professor(DEMO_EMAIL, "pucpr2026")
    if not prof:
        raise HTTPException(503, "Conta de demonstração indisponível no momento.")
    token = db.criar_token_sessao(prof["id"])
    return {"token": token, "professor": prof}


@app.post("/api/auth/logout")
def logout_professor(authorization: str | None = Header(default=None)):
    if authorization and authorization.lower().startswith("bearer "):
        db.remover_token_sessao(authorization.split(" ", 1)[1].strip())
    return {"ok": True}


@app.get("/api/auth/me")
def me_professor(prof: dict = Depends(_obter_professor_atual)):
    return {"professor": prof}


@app.put("/api/auth/perfil")
def atualizar_perfil_professor(req: AuthPerfilIn, prof: dict = Depends(_obter_professor_atual)):
    nome_limpo, email_limpo = _validar_nome_email(req.nome, req.email)
    email_atual = prof["email"].strip().lower()
    if email_atual == DEMO_EMAIL and email_limpo != DEMO_EMAIL:
        raise HTTPException(403, "A conta de demonstração não permite alterar o e-mail.")
    if email_limpo != email_atual:
        if not req.senha_atual or not db.autenticar_professor(email_atual, req.senha_atual):
            raise HTTPException(400, "Informe sua senha atual para trocar o e-mail.")
    try:
        atualizado = db.atualizar_professor(prof["id"], nome_limpo, email_limpo)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"professor": atualizado}


@app.put("/api/auth/senha")
def alterar_senha_professor(
    req: AuthSenhaIn,
    prof: dict = Depends(_obter_professor_atual),
    authorization: str | None = Header(default=None),
):
    if prof["email"].strip().lower() == DEMO_EMAIL:
        raise HTTPException(403, "A conta de demonstração não permite alterar a senha.")
    _validar_senha(req.nova_senha)
    if not db.atualizar_senha_professor(prof["id"], req.senha_atual, req.nova_senha):
        raise HTTPException(400, "Senha atual incorreta.")
    token_atual = (
        authorization.split(" ", 1)[1].strip()
        if authorization and authorization.lower().startswith("bearer ")
        else None
    )
    db.remover_todas_sessoes_professor(prof["id"], exceto_token=token_atual)
    return {"ok": True}


@app.post("/api/auth/sair-todas")
def sair_todas_sessoes_professor(prof: dict = Depends(_obter_professor_atual)):
    encerradas = db.remover_todas_sessoes_professor(prof["id"])
    return {"ok": True, "sessoes_encerradas": encerradas}


class TurmaCreateIn(BaseModel):
    materia: str
    codigo_turma: str = ""
    semestre: str = "2026/1"
    plano_ensino_texto: str = ""
    plano_ensino_nome: str = ""


@app.get("/api/turmas")
def listar_turmas_prof(prof: dict = Depends(_obter_professor_atual)):
    return {"turmas": db.listar_turmas(prof["id"])}


@app.post("/api/turmas")
def criar_turma_prof(req: TurmaCreateIn, prof: dict = Depends(_obter_professor_atual)):
    if not req.materia.strip():
        raise HTTPException(400, "Informe o nome da matéria.")
    biblio = extrator.extrair_bibliografia_plano(req.plano_ensino_texto)
    turma = db.criar_turma(
        professor_id=prof["id"],
        materia=req.materia,
        codigo_turma=req.codigo_turma,
        semestre=req.semestre,
        plano_ensino_texto=req.plano_ensino_texto,
        plano_ensino_nome=req.plano_ensino_nome,
        bibliografia=biblio,
    )
    return {"turma": turma}


@app.put("/api/turmas/{turma_id}/plano")
async def salvar_plano_turma(
    turma_id: int,
    plano_arquivo: UploadFile | None = File(default=None),
    plano_texto: str | None = Form(default=None),
    prof: dict = Depends(_obter_professor_atual),
):
    turma = db.obter_turma(turma_id, prof["id"])
    if not turma:
        raise HTTPException(404, "Turma não encontrada.")
    nome_plano = turma["plano_ensino_nome"]
    texto_final = ""
    if plano_arquivo and plano_arquivo.filename:
        nome_plano = Path(plano_arquivo.filename).name
        tmp = SAIDA_DIR / "sessoes" / f"plano_t{turma_id}_{uuid.uuid4().hex[:6]}_{nome_plano}"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(await plano_arquivo.read())
        try:
            texto_final = extrator.extrair_plano_ensino(caminho=tmp, texto_colado=plano_texto)
        except Exception as exc:
            raise HTTPException(400, f"Erro ao ler Plano de Ensino: {exc}") from exc
    else:
        texto_final = extrator.extrair_plano_ensino(texto_colado=plano_texto or "")
        if not nome_plano:
            nome_plano = "Plano de Ensino (texto)"

    biblio = extrator.extrair_bibliografia_plano(texto_final)
    atualizada = db.atualizar_plano_turma(turma_id, prof["id"], texto_final, nome_plano, biblio)
    return {"turma": atualizada}


class RevisaoSalvarIn(BaseModel):
    turma_id: int
    revisao_id: int | None = None
    sessao_id: str
    nome_arquivo: str
    analise: dict
    decisoes: dict
    edicoes: dict
    tema: str = "pucpr"
    preservar_design: bool = False
    solicitacoes_aquisicao: dict = {}


@app.post("/api/revisoes")
def salvar_revisao_prof(req: RevisaoSalvarIn, prof: dict = Depends(_obter_professor_atual)):
    try:
        salva = db.salvar_revisao(
            turma_id=req.turma_id,
            professor_id=prof["id"],
            sessao_id=req.sessao_id,
            nome_arquivo=req.nome_arquivo,
            analise=req.analise,
            decisoes=req.decisoes,
            edicoes=req.edicoes,
            tema=req.tema,
            preservar_design=req.preservar_design,
            solicitacoes_aquisicao=req.solicitacoes_aquisicao,
            revisao_id=req.revisao_id,
        )
        return {"revisao": salva}
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.get("/api/turmas/{turma_id}/revisoes")
def listar_revisoes_da_turma(turma_id: int, prof: dict = Depends(_obter_professor_atual)):
    return {"revisoes": db.listar_revisoes_turma(turma_id, prof["id"])}


@app.get("/api/revisoes/{revisao_id}")
def abrir_revisao_salva(revisao_id: int, prof: dict = Depends(_obter_professor_atual)):
    rev = db.obter_revisao(revisao_id, prof["id"])
    if not rev:
        raise HTTPException(404, "Revisão não encontrada.")
    return {"revisao": rev}


# --------------------------------------------------------------------------- estimativa, progresso real e layout


_JOBS_ANALISE: dict[str, dict] = {}
_JOBS_LOCK = threading.Lock()


@app.post("/api/verificar-layout", response_model=VerificarLayoutResponse)
def verificar_layout_slide(req: VerificarLayoutRequest):
    """Verifica transbordo horizontal/vertical e sugere redução de fonte ou divisão em 2 slides."""
    res = verificar_transbordo_slide(
        req.titulo,
        req.topicos,
        tamanho_titulo_pt=req.tamanho_titulo_pt,
        tamanho_corpo_pt=req.tamanho_corpo_pt,
        tem_imagem=req.tem_imagem,
    )
    return VerificarLayoutResponse(
        transborda=res.transborda,
        transborda_horizontal=res.transborda_horizontal,
        transborda_vertical=res.transborda_vertical,
        fonte_corpo_sugerida_pt=res.fonte_corpo_sugerida_pt,
        sugerir_dividir=res.sugerir_dividir,
        aviso_fonte_pequena=res.aviso_fonte_pequena,
        mensagem=res.mensagem,
    )


@app.post("/api/estimar-analise")
async def estimar_analise(
    decks: list[UploadFile] = File(...),
    tem_plano: bool = Form(default=False),
):
    """Conta slides/páginas e usa o histórico real (SQLite) + tipo/tamanho para estimar duração."""
    total_slides = 0
    tamanho_total_kb = 0.0
    tem_pdf = False
    for upload in decks:
        ext = Path(upload.filename or "").suffix.lower()
        dados = await upload.read()
        tamanho_total_kb += len(dados) / 1024.0
        if ext == ".pdf":
            tem_pdf = True
        total_slides += _contar_slides_upload(dados, ext)

    total_slides = max(1, total_slides)
    tipo_principal = "pdf" if tem_pdf else "pptx"
    estimativa = round(
        db.estimar_duracao_por_historico(tipo_principal, tamanho_total_kb, total_slides, tem_plano)
    )
    return {
        "total_slides": total_slides,
        "tipo_arquivo": tipo_principal,
        "tamanho_kb": round(tamanho_total_kb, 1),
        "estimativa_segundos": max(5, estimativa),
    }


def formatar_faixa_eta(segundos: float) -> str:
    """Formata segundos em faixas arredondadas e calmas (Item 3)."""
    s = max(0, round(segundos))
    if s < 45:
        return "menos de 1 min"
    if s < 90:
        return "cerca de 1 min"
    minutos = max(2, round(s / 60.0))
    return f"cerca de {minutos} min"


def atualizar_eta_suavizado(job: dict, agora: float) -> tuple[bool, int, str, bool]:
    """Calcula ETA com EMA por slide, histerese (+20%) e atualização a cada 3s.

    Retorna (calculando_eta, eta_restante_s, eta_texto, ultrapassou).
    """
    decorrido = max(0.0, agora - job["inicio"])
    feitos = int(job["slides_processados"])
    total = max(1, int(job["total_slides"]))

    if job["status"] == "concluido":
        return False, 0, "Concluído", False

    # Enquanto ainda não há dados suficientes de ritmo real
    if feitos == 0:
        if decorrido > job["estimativa_inicial"] * 1.25:
            return False, 0, "Está demorando mais que o previsto…", True
        return True, 0, "Calculando tempo estimado…", False

    # Ritmo médio suavizado (EMA) + custo separado da etapa final de cobertura do plano
    ritmo_medido = decorrido / max(1, feitos)
    ema_prev = job.get("ema_seg_slide")
    ema = ritmo_medido if ema_prev is None else (0.35 * ritmo_medido + 0.65 * ema_prev)
    job["ema_seg_slide"] = ema

    restantes = max(0, total - feitos)
    custo_cobertura = 6.0 if (job.get("tem_plano") and not job.get("em_cobertura")) else 0.0
    novo_eta = (restantes * ema) + custo_cobertura

    eta_exibido = job.get("eta_exibido")
    ultimo_tick = job.get("ultimo_tick_eta", 0.0)

    if eta_exibido is None:
        eta_exibido = novo_eta
        job["eta_exibido"] = eta_exibido
        job["ultimo_tick_eta"] = agora
    elif (agora - ultimo_tick) >= 3.0:
        # Só pode diminuir/manter; só sobe gradualmente se passar +20% do valor exibido
        if novo_eta <= eta_exibido:
            eta_exibido = novo_eta
        elif novo_eta > eta_exibido * 1.20:
            eta_exibido = min(novo_eta, eta_exibido * 1.15)
        job["eta_exibido"] = eta_exibido
        job["ultimo_tick_eta"] = agora

    ultrapassou = decorrido > (job["estimativa_inicial"] * 1.35) and restantes == 0
    if ultrapassou:
        return False, 0, "Está demorando mais que o previsto…", True
    return False, round(eta_exibido), formatar_faixa_eta(eta_exibido), False


@app.post("/api/gerar-apresentacao", response_model=AnaliseResponse)
async def gerar_apresentacao_nova(
    tema_aula: str = Form(...),
    plano_texto: str | None = Form(default=None),
    plano_arquivo: UploadFile | None = File(default=None),
    nome_materia: str = Form(default=""),
    nivel_wcag: str = Form(default="AA"),
):
    """Item 5: Gera um deck novo completo a partir de uma aula/tema do Plano de Ensino."""
    nivel_validado = _validar_nivel_wcag(nivel_wcag)
    if not tema_aula.strip():
        raise HTTPException(400, "Informe a aula ou tema do Plano de Ensino.")
    plano_str = ""
    if plano_arquivo and plano_arquivo.filename:
        tmp = SAIDA_DIR / "sessoes" / f"plano_novo_{uuid.uuid4().hex[:6]}_{Path(plano_arquivo.filename).name}"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(await plano_arquivo.read())
        try:
            plano_str = extrator.extrair_plano_ensino(caminho=tmp, texto_colado=plano_texto)
        except Exception as exc:
            raise HTTPException(400, f"Erro ao ler Plano de Ensino: {exc}") from exc
    else:
        plano_str = extrator.extrair_plano_ensino(texto_colado=plano_texto or "")

    if not plano_str.strip():
        raise HTTPException(400, "Envie ou selecione um Plano de Ensino antes de criar a apresentação nova.")

    try:
        return analisador.gerar_apresentacao_do_plano(
            tema_aula=tema_aula.strip(),
            plano_ensino=plano_str,
            nome_materia=nome_materia.strip(),
            nivel_wcag=nivel_validado,
        )
    except Exception as exc:
        raise HTTPException(500, f"Falha ao gerar apresentação: {exc}") from exc


@app.post("/api/gerar-apresentacao/iniciar")
async def iniciar_geracao_apresentacao_job(
    tema_aula: str = Form(...),
    plano_texto: str | None = Form(default=None),
    plano_arquivo: UploadFile | None = File(default=None),
    nome_materia: str = Form(default=""),
    nivel_wcag: str = Form(default="AA"),
):
    """Item 4: Inicia geração de apresentação nova em background reaproveitando /api/analisar/status/{job_id}."""
    nivel_validado = _validar_nivel_wcag(nivel_wcag)
    if not tema_aula.strip():
        raise HTTPException(400, "Informe a aula ou tema do Plano de Ensino.")

    job_id = uuid.uuid4().hex[:10]
    sessao_id = str(uuid.uuid4())[:8]
    plano_path: Path | None = None
    if plano_arquivo and plano_arquivo.filename:
        plano_path = SAIDA_DIR / "sessoes" / f"plano_novo_{job_id}_{Path(plano_arquivo.filename).name}"
        plano_path.parent.mkdir(parents=True, exist_ok=True)
        plano_path.write_bytes(await plano_arquivo.read())

    if not plano_path and not (plano_texto and plano_texto.strip()):
        raise HTTPException(400, "Envie ou selecione um Plano de Ensino antes de criar a apresentação nova.")

    with _JOBS_LOCK:
        _JOBS_ANALISE[job_id] = {
            "status": "rodando",
            "etapa": "Lendo Plano de Ensino",
            "slides_processados": 0,
            "total_slides": 10,
            "inicio": time.time(),
            "estimativa_inicial": 22.0,
            "tem_plano": True,
            "em_cobertura": True,
            "ema_seg_slide": None,
            "eta_exibido": None,
            "ultimo_tick_eta": 0.0,
            "resultado": None,
            "erro": None,
        }

    def _executar():
        try:
            plano_str = (
                extrator.extrair_plano_ensino(caminho=plano_path, texto_colado=plano_texto)
                if plano_path
                else extrator.extrair_plano_ensino(texto_colado=plano_texto or "")
            )
            if not plano_str.strip():
                raise ValueError(
                    "Não consegui ler o texto do Plano de Ensino (PDF escaneado?). Cole o texto ou envie em DOCX."
                )

            def _on_progress(etapa: str, feitos: int, total: int) -> None:
                with _JOBS_LOCK:
                    _JOBS_ANALISE[job_id]["etapa"] = etapa
                    _JOBS_ANALISE[job_id]["slides_processados"] = feitos
                    _JOBS_ANALISE[job_id]["total_slides"] = max(1, total)

            resp = analisador.gerar_apresentacao_do_plano(
                tema_aula=tema_aula.strip(),
                plano_ensino=plano_str,
                nome_materia=nome_materia.strip(),
                sessao_id=sessao_id,
                on_progress=_on_progress,
                nivel_wcag=nivel_validado,
            )

            with _JOBS_LOCK:
                _JOBS_ANALISE[job_id]["status"] = "concluido"
                _JOBS_ANALISE[job_id]["etapa"] = "Apresentação gerada com sucesso"
                _JOBS_ANALISE[job_id]["slides_processados"] = len(resp.decks[0].slides)
                _JOBS_ANALISE[job_id]["total_slides"] = max(1, len(resp.decks[0].slides))
                _JOBS_ANALISE[job_id]["resultado"] = resp.model_dump()
        except Exception as exc:
            with _JOBS_LOCK:
                _JOBS_ANALISE[job_id]["status"] = "erro"
                _JOBS_ANALISE[job_id]["erro"] = str(exc)

    threading.Thread(target=_executar, daemon=True).start()
    return {"job_id": job_id, "total_slides": 10, "estimativa_segundos": 22}


@app.post("/api/analisar/iniciar")
async def iniciar_analise_job(
    decks: list[UploadFile] = File(...),
    plano_arquivo: UploadFile | None = File(default=None),
    plano_texto: str | None = Form(default=None),
    escopo_analise: str = Form(default="aula_unica"),
    nivel_wcag: str = Form(default="AA"),
):
    """Inicia análise em background com progresso real por etapa/slide e ETA recalculado ao vivo."""
    nivel_validado = _validar_nivel_wcag(nivel_wcag)
    if not decks:
        raise HTTPException(400, "Envie pelo menos 1 arquivo PPTX ou PDF.")

    # 2.3: Validação prévia (mesma de /api/analisar) antes de criar o job
    plano_raw: bytes | None = None
    plano_nome: str | None = None
    if plano_arquivo and plano_arquivo.filename:
        plano_nome = Path(plano_arquivo.filename).name
        ext_plano = Path(plano_nome).suffix.lower()
        if ext_plano not in {".pdf", ".docx", ".txt", ".md"}:
            raise HTTPException(
                400, f"Formato de Plano de Ensino não suportado: '{ext_plano}'. Envie .pdf, .docx ou .txt."
            )
        plano_raw = await plano_arquivo.read()
        if not plano_raw:
            raise HTTPException(400, f"Arquivo de Plano de Ensino '{plano_nome}' está vazio.")

    decks_lidos: list[tuple[str, str, str, bytes]] = []
    for idx, upload in enumerate(decks, start=1):
        deck_id = f"deck-{idx}"
        nome = Path(upload.filename or f"deck_{idx}.pptx").name
        ext = Path(nome).suffix.lower()
        if ext not in {".pptx", ".pdf"}:
            raise HTTPException(400, f"Formato não suportado para '{nome}'. Envie .pptx ou .pdf.")
        raw = await upload.read()
        if not raw:
            raise HTTPException(400, f"Arquivo '{nome}' está vazio.")
        decks_lidos.append((deck_id, nome, ext, raw))

    job_id = uuid.uuid4().hex[:10]
    sessao_id = str(uuid.uuid4())[:8]
    sessao_dir = SAIDA_DIR / "sessoes" / sessao_id
    sessao_dir.mkdir(parents=True, exist_ok=True)

    plano_path: Path | None = None
    if plano_raw is not None and plano_nome:
        plano_path = sessao_dir / f"plano_{plano_nome}"
        plano_path.write_bytes(plano_raw)

    arquivos_salvos: list[tuple[str, str, Path, str]] = []
    tamanho_total_kb = 0.0
    total_slides_est = 0
    tem_pdf = False

    for deck_id, nome, ext, raw in decks_lidos:
        tamanho_total_kb += len(raw) / 1024.0
        destino = sessao_dir / f"original_{deck_id}{ext}"
        destino.write_bytes(raw)
        arquivos_salvos.append((deck_id, nome, destino, ext))
        if ext == ".pdf":
            tem_pdf = True
        total_slides_est += _contar_slides_upload(raw, ext)

    total_slides_est = max(1, total_slides_est)
    tipo_principal = "pdf" if tem_pdf else "pptx"
    tem_plano = bool(plano_path or (plano_texto and plano_texto.strip()))
    estimativa_inicial = max(
        5, round(db.estimar_duracao_por_historico(tipo_principal, tamanho_total_kb, total_slides_est, tem_plano))
    )

    with _JOBS_LOCK:
        _JOBS_ANALISE[job_id] = {
            "status": "rodando",
            "etapa": "Convertendo PDF e lendo arquivos" if tem_pdf else "Lendo slides e Plano de Ensino",
            "slides_processados": 0,
            "total_slides": total_slides_est,
            "inicio": time.time(),
            "estimativa_inicial": estimativa_inicial,
            "tem_plano": tem_plano,
            "em_cobertura": False,
            "ema_seg_slide": None,
            "eta_exibido": None,
            "ultimo_tick_eta": 0.0,
            "resultado": None,
            "erro": None,
        }

    def _executar():
        try:
            plano_str = None
            if plano_path or (plano_texto and plano_texto.strip()):
                plano_str = extrator.extrair_plano_ensino(caminho=plano_path, texto_colado=plano_texto)
                if not plano_str.strip():
                    raise ValueError(
                        "Não consegui ler o texto do Plano de Ensino (PDF escaneado?). Cole o texto ou envie em DOCX."
                    )

            decks_entrada: list[tuple[str, str, list[extrator.SlideExtraido]]] = []
            for deck_id, nome, destino, ext in arquivos_salvos:
                with _JOBS_LOCK:
                    _JOBS_ANALISE[job_id]["etapa"] = (
                        f"Convertendo PDF ({nome})" if ext == ".pdf" else f"Extraindo slides e acessibilidade ({nome})"
                    )
                pasta_imgs = sessao_dir / f"imgs_{deck_id}"
                slides_ext = extrator.extrair_slides(destino, pasta_imagens=pasta_imgs)
                decks_entrada.append((deck_id, nome, slides_ext))

            total_real = max(1, sum(len(s) for _, _, s in decks_entrada))
            with _JOBS_LOCK:
                _JOBS_ANALISE[job_id]["total_slides"] = total_real

            def _on_progress(etapa: str, feitos: int, total: int) -> None:
                with _JOBS_LOCK:
                    _JOBS_ANALISE[job_id]["etapa"] = etapa
                    _JOBS_ANALISE[job_id]["slides_processados"] = feitos
                    _JOBS_ANALISE[job_id]["total_slides"] = max(1, total)

            resp = analisador.analisar_materiais(
                decks_entrada=decks_entrada,
                plano_ensino=plano_str,
                sessao_id=sessao_id,
                escopo_analise=escopo_analise,
                on_progress=_on_progress,
                nivel_wcag=nivel_validado,
            )

            _preencher_urls_imagens(resp)

            duracao = max(1.0, time.time() - _JOBS_ANALISE[job_id]["inicio"])
            db.registrar_metrica_execucao(tipo_principal, tamanho_total_kb, total_real, tem_plano, duracao)

            with _JOBS_LOCK:
                _JOBS_ANALISE[job_id]["status"] = "concluido"
                _JOBS_ANALISE[job_id]["etapa"] = "Análise concluída"
                _JOBS_ANALISE[job_id]["slides_processados"] = total_real
                _JOBS_ANALISE[job_id]["resultado"] = resp.model_dump()
        except Exception as exc:
            with _JOBS_LOCK:
                _JOBS_ANALISE[job_id]["status"] = "erro"
                _JOBS_ANALISE[job_id]["erro"] = str(exc)

    threading.Thread(target=_executar, daemon=True).start()
    return {
        "job_id": job_id,
        "total_slides": total_slides_est,
        "estimativa_segundos": estimativa_inicial,
    }


@app.get("/api/analisar/status/{job_id}")
def status_analise_job(job_id: str):
    """Retorna progresso real e ETA suavizado (EMA + histerese + faixas arredondadas)."""
    agora = time.time()
    with _JOBS_LOCK:
        job = _JOBS_ANALISE.get(job_id)
        if not job:
            raise HTTPException(404, "Job de análise não encontrado.")
        calculando_eta, eta_restante, eta_texto, ultrapassou = atualizar_eta_suavizado(job, agora)
        snap = dict(job)

    decorrido = max(0.0, agora - snap["inicio"])
    feitos = snap["slides_processados"]
    total = max(1, snap["total_slides"])

    if snap["status"] == "concluido":
        progresso_pct = 100
    elif feitos > 0:
        progresso_pct = min(96, max(15, round((feitos / total) * 90)))
    else:
        progresso_pct = min(25, max(8, round((decorrido / max(1, snap["estimativa_inicial"])) * 25)))

    return {
        "job_id": job_id,
        "status": snap["status"],
        "etapa": snap["etapa"],
        "slides_processados": feitos,
        "total_slides": total,
        "progresso_pct": progresso_pct,
        "tempo_decorrido": round(decorrido, 1),
        "calculando_eta": calculando_eta,
        "eta_restante": eta_restante,
        "eta_texto": eta_texto,
        "ultrapassou_estimativa": ultrapassou,
        "resultado": snap["resultado"],
        "erro": snap["erro"],
    }


# --------------------------------------------------------------------------- frontend estático


@app.get("/")
def inicio():
    return FileResponse(PUBLIC / "index.html")


if LOGO_DIR.is_dir():
    app.mount("/logo", StaticFiles(directory=LOGO_DIR), name="logo")
(SAIDA_DIR / "sessoes").mkdir(parents=True, exist_ok=True)
(SAIDA_DIR / "ilustracoes").mkdir(parents=True, exist_ok=True)
app.mount("/saida/sessoes", StaticFiles(directory=SAIDA_DIR / "sessoes"), name="saida_sessoes")
app.mount("/saida/ilustracoes", StaticFiles(directory=SAIDA_DIR / "ilustracoes"), name="saida_ilustracoes")
app.mount("/", StaticFiles(directory=PUBLIC), name="public")
