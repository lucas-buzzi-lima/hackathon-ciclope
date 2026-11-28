"""Servidor da aplicação. O navegador chama /api/...; só o servidor fala com o Gemini (via app/ia.py).

uv run uvicorn app.server:app --reload --port 8000
"""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import ia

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


@app.get("/")
def inicio():
    return FileResponse(PUBLIC / "index.html")


app.mount("/", StaticFiles(directory=PUBLIC), name="public")
