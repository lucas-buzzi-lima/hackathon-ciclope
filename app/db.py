"""Persistência local em SQLite para Professores, Turmas, Planos de Ensino e Revisões.

O banco fica em `saida/atualizaaula.db` (fora do versionamento Git).
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "saida" / "atualizaaula.db"


def _agora_iso() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")


def hash_senha(senha: str, salt: str | None = None) -> str:
    salt_hex = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), bytes.fromhex(salt_hex), 100_000)
    return f"{salt_hex}${dk.hex()}"


def verificar_senha(senha: str, senha_hash: str) -> bool:
    try:
        salt_hex, _ = senha_hash.split("$", 1)
    except ValueError:
        return False
    return secrets.compare_digest(hash_senha(senha, salt=salt_hex), senha_hash)


def _conectar(db_path: Path | None = None) -> sqlite3.Connection:
    caminho = Path(os.getenv("ATUALIZAAULA_DB_PATH") or db_path or DEFAULT_DB_PATH)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(caminho))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def inicializar_db(db_path: Path | None = None) -> None:
    with _conectar(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS professores (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nome TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                senha_hash TEXT NOT NULL,
                criado_em TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessoes_auth (
                token TEXT PRIMARY KEY,
                professor_id INTEGER NOT NULL,
                criado_em TEXT NOT NULL,
                FOREIGN KEY (professor_id) REFERENCES professores(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS turmas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                professor_id INTEGER NOT NULL,
                materia TEXT NOT NULL,
                codigo_turma TEXT NOT NULL DEFAULT '',
                semestre TEXT NOT NULL DEFAULT '2026/1',
                plano_ensino_texto TEXT NOT NULL DEFAULT '',
                plano_ensino_nome TEXT NOT NULL DEFAULT '',
                bibliografia_json TEXT NOT NULL DEFAULT '[]',
                atualizado_em TEXT NOT NULL,
                FOREIGN KEY (professor_id) REFERENCES professores(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS revisoes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                turma_id INTEGER NOT NULL,
                sessao_id TEXT NOT NULL,
                nome_arquivo TEXT NOT NULL,
                analise_json TEXT NOT NULL,
                decisoes_json TEXT NOT NULL DEFAULT '{}',
                edicoes_json TEXT NOT NULL DEFAULT '{}',
                tema TEXT NOT NULL DEFAULT 'pucpr',
                preservar_design INTEGER NOT NULL DEFAULT 0,
                solicitacoes_aquisicao_json TEXT NOT NULL DEFAULT '{}',
                atualizado_em TEXT NOT NULL,
                FOREIGN KEY (turma_id) REFERENCES turmas(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS metricas_execucao (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tipo_arquivo TEXT NOT NULL,
                tamanho_kb REAL NOT NULL,
                total_slides INTEGER NOT NULL,
                tem_plano INTEGER NOT NULL DEFAULT 0,
                duracao_segundos REAL NOT NULL,
                criado_em TEXT NOT NULL
            );
            """
        )

        # Garante conta de demonstração PUCPR pronta para a banca
        row = conn.execute(
            "SELECT id FROM professores WHERE email = ?", ("prof.demo@pucpr.edu.br",)
        ).fetchone()
        if row is None:
            agora = _agora_iso()
            cur = conn.execute(
                "INSERT INTO professores (nome, email, senha_hash, criado_em) VALUES (?, ?, ?, ?)",
                ("Prof. Ana Paula (Demo PUCPR)", "prof.demo@pucpr.edu.br", hash_senha("pucpr2026"), agora),
            )
            prof_id = cur.lastrowid
            plano_demo = (
                "Disciplina: Engenharia de Software — Segurança e Privacidade (PUCPR)\n"
                "Unidade 1: Princípios de Privacy by Design e minimização de dados\n"
                "Unidade 2: Segurança em Aplicações Web (OWASP Top 10 atual) e LGPD/ANPD\n"
                "Unidade 3: Governança de IA, privacidade em LLMs e marcos regulatórios\n\n"
                "Bibliografia Básica:\n"
                "- SOMMERVILLE, Ian. Engenharia de Software. 10. ed. Pearson, 2019.\n"
                "- VALENTE, Marco Tulio. Engenharia de Software Moderna. 2020.\n"
                "- OWASP Foundation. OWASP Top Ten Web Application Security Risks.\n\n"
                "Bibliografia Complementar:\n"
                "- BRASIL. Lei nº 13.709/2018 (LGPD) e normativos da ANPD.\n"
                "- OWASP Top 10 for Large Language Model Applications."
            )
            bib_demo = [
                "SOMMERVILLE, Ian. Engenharia de Software. 10. ed. Pearson, 2019.",
                "VALENTE, Marco Tulio. Engenharia de Software Moderna. 2020.",
                "OWASP Foundation. OWASP Top Ten Web Application Security Risks.",
                "BRASIL. Lei nº 13.709/2018 (LGPD) e normativos da ANPD.",
                "OWASP Top 10 for Large Language Model Applications.",
            ]
            conn.execute(
                """INSERT INTO turmas
                (professor_id, materia, codigo_turma, semestre, plano_ensino_texto, plano_ensino_nome, bibliografia_json, atualizado_em)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    prof_id,
                    "Engenharia de Software",
                    "Turma A",
                    "2026/1",
                    plano_demo,
                    "Plano_Engenharia_Software_2026.pdf",
                    json.dumps(bib_demo, ensure_ascii=False),
                    agora,
                ),
            )


# --------------------------------------------------------------------------- professores & sessões


def criar_professor(nome: str, email: str, senha: str, db_path: Path | None = None) -> dict[str, Any]:
    inicializar_db(db_path)
    email_norm = email.strip().lower()
    agora = _agora_iso()
    with _conectar(db_path) as conn:
        try:
            cur = conn.execute(
                "INSERT INTO professores (nome, email, senha_hash, criado_em) VALUES (?, ?, ?, ?)",
                (nome.strip(), email_norm, hash_senha(senha), agora),
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError("Já existe um professor cadastrado com este e-mail.") from exc
        return {"id": cur.lastrowid, "nome": nome.strip(), "email": email_norm}


def autenticar_professor(email: str, senha: str, db_path: Path | None = None) -> dict[str, Any] | None:
    inicializar_db(db_path)
    with _conectar(db_path) as conn:
        row = conn.execute(
            "SELECT id, nome, email, senha_hash FROM professores WHERE email = ?",
            (email.strip().lower(),),
        ).fetchone()
        if not row or not verificar_senha(senha, row["senha_hash"]):
            return None
        return {"id": row["id"], "nome": row["nome"], "email": row["email"]}


def criar_token_sessao(professor_id: int, db_path: Path | None = None) -> str:
    inicializar_db(db_path)
    token = secrets.token_urlsafe(32)
    with _conectar(db_path) as conn:
        conn.execute(
            "INSERT INTO sessoes_auth (token, professor_id, criado_em) VALUES (?, ?, ?)",
            (token, professor_id, _agora_iso()),
        )
    return token


def obter_professor_por_token(token: str, db_path: Path | None = None) -> dict[str, Any] | None:
    if not token:
        return None
    inicializar_db(db_path)
    with _conectar(db_path) as conn:
        row = conn.execute(
            """SELECT p.id, p.nome, p.email
               FROM sessoes_auth s
               JOIN professores p ON p.id = s.professor_id
               WHERE s.token = ?""",
            (token,),
        ).fetchone()
        return dict(row) if row else None


def remover_token_sessao(token: str, db_path: Path | None = None) -> None:
    if not token:
        return
    inicializar_db(db_path)
    with _conectar(db_path) as conn:
        conn.execute("DELETE FROM sessoes_auth WHERE token = ?", (token,))


def atualizar_professor(
    professor_id: int,
    nome: str,
    email: str,
    db_path: Path | None = None,
) -> dict[str, Any]:
    inicializar_db(db_path)
    nome_limpo = nome.strip()
    email_norm = email.strip().lower()
    with _conectar(db_path) as conn:
        try:
            conn.execute(
                "UPDATE professores SET nome = ?, email = ? WHERE id = ?",
                (nome_limpo, email_norm, professor_id),
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError("Já existe um professor cadastrado com este e-mail.") from exc
        row = conn.execute(
            "SELECT id, nome, email FROM professores WHERE id = ?",
            (professor_id,),
        ).fetchone()
        if not row:
            raise ValueError("Professor não encontrado.")
        return dict(row)


def atualizar_senha_professor(
    professor_id: int,
    senha_atual: str,
    nova_senha: str,
    db_path: Path | None = None,
) -> bool:
    inicializar_db(db_path)
    with _conectar(db_path) as conn:
        row = conn.execute(
            "SELECT senha_hash FROM professores WHERE id = ?",
            (professor_id,),
        ).fetchone()
        if not row or not verificar_senha(senha_atual, row["senha_hash"]):
            return False
        conn.execute(
            "UPDATE professores SET senha_hash = ? WHERE id = ?",
            (hash_senha(nova_senha), professor_id),
        )
        return True


def remover_todas_sessoes_professor(
    professor_id: int,
    exceto_token: str | None = None,
    db_path: Path | None = None,
) -> int:
    inicializar_db(db_path)
    with _conectar(db_path) as conn:
        if exceto_token:
            cur = conn.execute(
                "DELETE FROM sessoes_auth WHERE professor_id = ? AND token <> ?",
                (professor_id, exceto_token),
            )
        else:
            cur = conn.execute(
                "DELETE FROM sessoes_auth WHERE professor_id = ?",
                (professor_id,),
            )
        return int(cur.rowcount or 0)


# --------------------------------------------------------------------------- turmas & planos de ensino


def _row_turma_dict(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    try:
        d["bibliografia"] = json.loads(d.pop("bibliografia_json", "[]") or "[]")
    except Exception:
        d["bibliografia"] = []
    return d


def listar_turmas(professor_id: int, db_path: Path | None = None) -> list[dict[str, Any]]:
    inicializar_db(db_path)
    with _conectar(db_path) as conn:
        rows = conn.execute(
            """SELECT t.*, (SELECT COUNT(*) FROM revisoes r WHERE r.turma_id = t.id) AS total_revisoes
               FROM turmas t
               WHERE t.professor_id = ?
               ORDER BY t.atualizado_em DESC, t.id DESC""",
            (professor_id,),
        ).fetchall()
        return [_row_turma_dict(r) for r in rows]


def criar_turma(
    professor_id: int,
    materia: str,
    codigo_turma: str = "",
    semestre: str = "2026/1",
    plano_ensino_texto: str = "",
    plano_ensino_nome: str = "",
    bibliografia: list[str] | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    inicializar_db(db_path)
    agora = _agora_iso()
    with _conectar(db_path) as conn:
        cur = conn.execute(
            """INSERT INTO turmas
            (professor_id, materia, codigo_turma, semestre, plano_ensino_texto, plano_ensino_nome, bibliografia_json, atualizado_em)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                professor_id,
                materia.strip(),
                codigo_turma.strip(),
                semestre.strip() or "2026/1",
                plano_ensino_texto,
                plano_ensino_nome,
                json.dumps(bibliografia or [], ensure_ascii=False),
                agora,
            ),
        )
        row = conn.execute(
            "SELECT *, 0 AS total_revisoes FROM turmas WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
        return _row_turma_dict(row)


def obter_turma(turma_id: int, professor_id: int, db_path: Path | None = None) -> dict[str, Any] | None:
    inicializar_db(db_path)
    with _conectar(db_path) as conn:
        row = conn.execute(
            """SELECT t.*, (SELECT COUNT(*) FROM revisoes r WHERE r.turma_id = t.id) AS total_revisoes
               FROM turmas t WHERE t.id = ? AND t.professor_id = ?""",
            (turma_id, professor_id),
        ).fetchone()
        return _row_turma_dict(row) if row else None


def atualizar_plano_turma(
    turma_id: int,
    professor_id: int,
    plano_texto: str,
    plano_nome: str,
    bibliografia: list[str],
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    inicializar_db(db_path)
    agora = _agora_iso()
    with _conectar(db_path) as conn:
        conn.execute(
            """UPDATE turmas
               SET plano_ensino_texto = ?, plano_ensino_nome = ?, bibliografia_json = ?, atualizado_em = ?
               WHERE id = ? AND professor_id = ?""",
            (plano_texto, plano_nome, json.dumps(bibliografia, ensure_ascii=False), agora, turma_id, professor_id),
        )
    return obter_turma(turma_id, professor_id, db_path)


# --------------------------------------------------------------------------- revisões salvas


def salvar_revisao(
    turma_id: int,
    professor_id: int,
    sessao_id: str,
    nome_arquivo: str,
    analise: dict[str, Any],
    decisoes: dict[str, Any],
    edicoes: dict[str, Any],
    tema: str = "pucpr",
    preservar_design: bool = False,
    solicitacoes_aquisicao: dict[str, Any] | None = None,
    revisao_id: int | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    inicializar_db(db_path)
    turma = obter_turma(turma_id, professor_id, db_path)
    if not turma:
        raise ValueError("Turma não encontrada para este professor.")
    agora = _agora_iso()
    with _conectar(db_path) as conn:
        if revisao_id:
            existing = conn.execute(
                "SELECT id FROM revisoes WHERE id = ? AND turma_id = ?", (revisao_id, turma_id)
            ).fetchone()
        else:
            existing = conn.execute(
                "SELECT id FROM revisoes WHERE sessao_id = ? AND turma_id = ?", (sessao_id, turma_id)
            ).fetchone()

        if existing:
            rid = existing["id"]
            conn.execute(
                """UPDATE revisoes
                   SET nome_arquivo = ?, analise_json = ?, decisoes_json = ?, edicoes_json = ?,
                       tema = ?, preservar_design = ?, solicitacoes_aquisicao_json = ?, atualizado_em = ?
                   WHERE id = ?""",
                (
                    nome_arquivo,
                    json.dumps(analise, ensure_ascii=False),
                    json.dumps(decisoes, ensure_ascii=False),
                    json.dumps(edicoes, ensure_ascii=False),
                    tema,
                    1 if preservar_design else 0,
                    json.dumps(solicitacoes_aquisicao or {}, ensure_ascii=False),
                    agora,
                    rid,
                ),
            )
        else:
            cur = conn.execute(
                """INSERT INTO revisoes
                (turma_id, sessao_id, nome_arquivo, analise_json, decisoes_json, edicoes_json,
                 tema, preservar_design, solicitacoes_aquisicao_json, atualizado_em)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    turma_id,
                    sessao_id,
                    nome_arquivo,
                    json.dumps(analise, ensure_ascii=False),
                    json.dumps(decisoes, ensure_ascii=False),
                    json.dumps(edicoes, ensure_ascii=False),
                    tema,
                    1 if preservar_design else 0,
                    json.dumps(solicitacoes_aquisicao or {}, ensure_ascii=False),
                    agora,
                ),
            )
            rid = cur.lastrowid

        return {"id": rid, "turma_id": turma_id, "sessao_id": sessao_id, "atualizado_em": agora}


def listar_revisoes_turma(turma_id: int, professor_id: int, db_path: Path | None = None) -> list[dict[str, Any]]:
    inicializar_db(db_path)
    with _conectar(db_path) as conn:
        rows = conn.execute(
            """SELECT r.id, r.turma_id, r.sessao_id, r.nome_arquivo, r.tema, r.preservar_design, r.atualizado_em
               FROM revisoes r
               JOIN turmas t ON t.id = r.turma_id
               WHERE r.turma_id = ? AND t.professor_id = ?
               ORDER BY r.atualizado_em DESC, r.id DESC""",
            (turma_id, professor_id),
        ).fetchall()
        return [dict(r) for r in rows]


def obter_revisao(revisao_id: int, professor_id: int, db_path: Path | None = None) -> dict[str, Any] | None:
    inicializar_db(db_path)
    with _conectar(db_path) as conn:
        row = conn.execute(
            """SELECT r.*
               FROM revisoes r
               JOIN turmas t ON t.id = r.turma_id
               WHERE r.id = ? AND t.professor_id = ?""",
            (revisao_id, professor_id),
        ).fetchone()
        if not row:
            return None
        return {
            "id": row["id"],
            "turma_id": row["turma_id"],
            "sessao_id": row["sessao_id"],
            "nome_arquivo": row["nome_arquivo"],
            "analise": json.loads(row["analise_json"]),
            "decisoes": json.loads(row["decisoes_json"]),
            "edicoes": json.loads(row["edicoes_json"]),
            "tema": row["tema"],
            "preservar_design": bool(row["preservar_design"]),
            "solicitacoes_aquisicao": json.loads(row["solicitacoes_aquisicao_json"]),
            "atualizado_em": row["atualizado_em"],
        }


# --------------------------------------------------------------------------- métricas de tempo de análise


def registrar_metrica_execucao(
    tipo_arquivo: str,
    tamanho_kb: float,
    total_slides: int,
    tem_plano: bool,
    duracao_segundos: float,
    db_path: Path | None = None,
) -> None:
    """Guarda o tempo real de execuções anteriores para calibrar próximas estimativas."""
    inicializar_db(db_path)
    with _conectar(db_path) as conn:
        conn.execute(
            """INSERT INTO metricas_execucao
               (tipo_arquivo, tamanho_kb, total_slides, tem_plano, duracao_segundos, criado_em)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                tipo_arquivo.lower(),
                max(1.0, float(tamanho_kb)),
                max(1, int(total_slides)),
                1 if tem_plano else 0,
                max(1.0, float(duracao_segundos)),
                _agora_iso(),
            ),
        )


def estimar_duracao_por_historico(
    tipo_arquivo: str,
    tamanho_kb: float,
    total_slides: int,
    tem_plano: bool,
    db_path: Path | None = None,
) -> float:
    """Estima a duração inicial usando histórico real do mesmo tipo + fallback analítico."""
    inicializar_db(db_path)
    slides = max(1, int(total_slides))
    eh_pdf = tipo_arquivo.lower() == "pdf"

    # Heurística base por tipo, tamanho e nº de slides
    base_por_slide = 2.6 if eh_pdf else 1.5
    overhead_tamanho = min(12.0, (tamanho_kb / 1024.0) * (2.5 if eh_pdf else 1.0))
    estimativa_base = 5.0 + (slides * base_por_slide) + overhead_tamanho + (6.0 if tem_plano else 0.0)

    with _conectar(db_path) as conn:
        rows = conn.execute(
            """SELECT total_slides, duracao_segundos
               FROM metricas_execucao
               WHERE tipo_arquivo = ?
               ORDER BY id DESC LIMIT 10""",
            (tipo_arquivo.lower(),),
        ).fetchall()

    if not rows:
        return round(estimativa_base, 1)

    # Média ponderada de segundos reais por slide das execuções anteriores
    media_seg_slide = sum(r["duracao_segundos"] / max(1, r["total_slides"]) for r in rows) / len(rows)
    estimativa_hist = 4.0 + (slides * media_seg_slide) + (4.0 if tem_plano else 0.0)
    # Combina 70% histórico real + 30% heurística de tamanho/tipo
    return round(0.7 * estimativa_hist + 0.3 * estimativa_base, 1)
