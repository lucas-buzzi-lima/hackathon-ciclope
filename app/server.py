"""Servidor da aplicação. O navegador chama /api/...; só o servidor fala com o Gemini (via app/ia.py).

uv run uvicorn app.server:app --reload --port 8000
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import analisador, extrator, ia, ilustrador
from app.gerador_pptx import gerar_pptx_bytes
from app.relatorio import gerar_relatorio_html, gerar_relatorio_markdown
from app.schemas import (
    AnaliseResponse,
    ExportarRequest,
    IlustrarRequest,
    IlustrarResponse,
    RelatorioRequest,
    SlideExportacao,
    SolicitacaoAquisicaoRequest,
    SolicitacaoAquisicaoResponse,
)
from app.temas import TEMA_PADRAO, listar_temas

BASE_DIR = Path(__file__).resolve().parent.parent
PUBLIC = BASE_DIR / "public"
SAIDA_DIR = BASE_DIR / "saida"
EXEMPLO_JSON = BASE_DIR / "exemplos" / "resposta_exemplo.json"
SAIDA_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="AtualizaAula — Hackathon IA PUCPR")


# --------------------------------------------------------------------------- adaptadores de contrato


def _slide_exportacao_para_pptx_dict(slide: SlideExportacao) -> dict:
    referencias: list[dict] = []
    verificacao_manual = False
    motivos: list[str] = []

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

    return {
        "id": slide.id,
        "decisao": slide.decisao,
        "titulo": slide.titulo,
        "topicos": slide.topicos,
        "notas": slide.notas,
        "motivo": " | ".join(motivos),
        "verificacao_manual": verificacao_manual,
        "referencias": referencias,
        "imagem_path": str(imagem_local) if imagem_local else None,
        "alt_text": slide.ilustracao_alt or "",
    }


def _relatorio_request_para_dados(req: RelatorioRequest) -> dict:
    slides_rel: list[dict] = []
    for s in req.slides:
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
                "referencias": refs,
            }
        )

    return {
        "titulo": f"Relatório de Curadoria — {req.nome_arquivo}",
        "tema": "academico_pucpr",
        "matriz_cobertura": req.cobertura_plano.model_dump() if req.cobertura_plano else {},
        "slides": slides_rel,
        "alertas_acessibilidade": [
            f"Score de acessibilidade antes da atualização: {req.score_acessibilidade_antes}/100"
        ],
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


# --------------------------------------------------------------------------- análise (Fatia 1)


@app.post("/api/analisar", response_model=AnaliseResponse)
async def analisar(
    decks: list[UploadFile] = File(...),
    plano_arquivo: UploadFile | None = File(default=None),
    plano_texto: str | None = Form(default=None),
):
    """Recebe Plano de Ensino (opcional) + 1 ou mais decks (PPTX/PDF) e executa curadoria completa."""
    if not decks:
        raise HTTPException(400, "Envie pelo menos 1 arquivo PPTX ou PDF.")

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        plano_str: str | None = None

        if plano_arquivo and plano_arquivo.filename:
            plano_path = tmp_dir / f"plano_{Path(plano_arquivo.filename).name}"
            plano_path.write_bytes(await plano_arquivo.read())
            try:
                plano_str = extrator.extrair_plano_ensino(
                    caminho=plano_path, texto_colado=plano_texto
                )
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
        elif plano_texto and plano_texto.strip():
            plano_str = extrator.extrair_plano_ensino(texto_colado=plano_texto)

        decks_entrada: list[tuple[str, str, list[extrator.SlideExtraido]]] = []
        for idx, upload in enumerate(decks, start=1):
            nome = Path(upload.filename or f"deck_{idx}.pptx").name
            destino = tmp_dir / f"deck_{idx}_{nome}"
            destino.write_bytes(await upload.read())
            try:
                slides_extraidos = extrator.extrair_slides(destino)
            except ValueError as exc:
                raise HTTPException(400, f"Erro ao ler '{nome}': {exc}") from exc
            decks_entrada.append((f"deck-{idx}", nome, slides_extraidos))

        try:
            return analisador.analisar_materiais(
                decks_entrada=decks_entrada,
                plano_ensino=plano_str,
            )
        except Exception as exc:
            raise HTTPException(500, f"Falha durante a análise: {exc}") from exc


# --------------------------------------------------------------------------- temas & exportação (Fatia 3)


@app.get("/api/temas")
def obter_temas():
    """Lista os 3 temas acessíveis disponíveis para exportação PPTX."""
    return {"temas": listar_temas()}


@app.post("/api/exportar")
def exportar_pptx_contrato(req: ExportarRequest):
    """Exporta PPTX usando o contrato compartilhado ExportarRequest (frontend)."""
    try:
        slides_dicts = [_slide_exportacao_para_pptx_dict(s) for s in req.slides]
        titulo_capa = Path(req.nome_arquivo).stem.replace("_", " ")
        conteudo = gerar_pptx_bytes(
            slides=slides_dicts,
            tema_id=req.tema,
            titulo_apresentacao=titulo_capa or "Apresentação Atualizada",
            subtitulo_apresentacao="Atualizada com AtualizaAula · PUCPR",
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    nome_saida = f"{Path(req.nome_arquivo).stem}_atualizado.pptx"
    return Response(
        content=conteudo,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": f'attachment; filename="{nome_saida}"'},
    )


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


# --------------------------------------------------------------------------- ilustrações sob demanda (Fatia 4)


@app.post("/api/ilustrar", response_model=IlustrarResponse)
def ilustrar_slide(req: IlustrarRequest):
    """Gera uma ilustração didática sob demanda para 1 slide usando Nano Banana 2 (app/ia.py)."""
    try:
        return ilustrador.gerar_ilustracao_slide(req)
    except Exception as exc:
        raise HTTPException(500, f"Falha ao gerar ilustração: {exc}") from exc


# --------------------------------------------------------------------------- biblioteca PUCPR


@app.post("/api/biblioteca/solicitar-aquisicao", response_model=SolicitacaoAquisicaoResponse)
def solicitar_aquisicao_biblioteca(req: SolicitacaoAquisicaoRequest):
    """Gera uma solicitação de aquisição para a biblioteca da PUCPR."""
    return analisador.gerar_solicitacao_aquisicao(req)


# --------------------------------------------------------------------------- frontend estático


@app.get("/")
def inicio():
    return FileResponse(PUBLIC / "index.html")


app.mount("/saida", StaticFiles(directory=SAIDA_DIR), name="saida")
app.mount("/", StaticFiles(directory=PUBLIC), name="public")
