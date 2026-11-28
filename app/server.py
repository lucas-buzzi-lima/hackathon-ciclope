"""Servidor da aplicação. O navegador chama /api/...; só o servidor fala com o Gemini (via app/ia.py).

uv run uvicorn app.server:app --reload --port 8000
"""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import ia
from app.gerador_pptx import gerar_pptx_bytes
from app.relatorio import gerar_relatorio_html, gerar_relatorio_markdown
from app.schemas import SolicitacaoAquisicaoRequest, SolicitacaoAquisicaoResponse
from app.temas import TEMA_PADRAO, listar_temas

PUBLIC = Path(__file__).resolve().parent.parent / "public"

app = FastAPI(title="Hackathon IA PUCPR")


@app.get("/api/quem-sou")
def quem_sou():
    """Mostra qual conta está fazendo as chamadas e o rótulo que vai junto."""
    return {"conta": ia.conta(), "projeto": ia.projeto(), "rotulos": ia.rotulos()}


class Pergunta(BaseModel):
    texto: str


@app.post("/api/perguntar")
def perguntar(p: Pergunta):
    """Exemplo mínimo: texto → resposta do Gemini. Troquem pela primeira fatia de vocês."""
    if not p.texto.strip():
        raise HTTPException(400, "Escreva uma pergunta.")
    return {"resposta": ia.gerar_texto(p.texto[:2000])}


@app.get("/api/temas")
def obter_temas():
    """Lista os 3 temas acessíveis disponíveis para exportação PPTX."""
    return {"temas": listar_temas()}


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


@app.post("/api/biblioteca/solicitar-aquisicao", response_model=SolicitacaoAquisicaoResponse)
def solicitar_aquisicao_biblioteca(req: SolicitacaoAquisicaoRequest):
    """Gera uma solicitação de aquisição para a biblioteca da PUCPR."""
    try:
        from app import analisador  # type: ignore

        return analisador.gerar_solicitacao_aquisicao(req)
    except ImportError:
        autor = req.autor_ou_instituicao.strip() or "Autor não informado"
        unidade = req.unidade_plano.strip() or "Unidade do Plano de Ensino"
        motivo = req.motivo_uso_aula.strip() or "Uso didático em disciplina."
        justificativa = f"Obra '{req.titulo_obra}' ({autor}) recomendada para {unidade}: {motivo}"
        texto_copiar = (
            f"Solicitação de Aquisição — Biblioteca PUCPR\n"
            f"Obra: {req.titulo_obra}\n"
            f"Autor/Instituição: {autor}\n"
            f"Unidade/Plano: {unidade}\n"
            f"Justificativa: {motivo}"
        )
        return SolicitacaoAquisicaoResponse(
            titulo_obra=req.titulo_obra,
            onde_adquirir="verificacao_manual (módulo analisador indisponível nesta branch)",
            url_aquisicao=None,
            justificativa_pedagogica=justificativa,
            verificada=False,
            texto_pronto_copiar=texto_copiar,
        )


@app.get("/")
def inicio():
    return FileResponse(PUBLIC / "index.html")


app.mount("/", StaticFiles(directory=PUBLIC), name="public")
