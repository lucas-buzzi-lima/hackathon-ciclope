"""Primeira chamada real: confere login, projeto e rótulo, e faz uma chamada mínima ao Gemini.

uv run python -m app.verificar
"""

from google.genai import types

from app import ia


def main() -> None:
    print(f"Conta:    {ia.conta()}")
    print(f"Projeto:  {ia.projeto()}")
    print(f"Rótulo:   {ia.rotulos()}")
    r = ia.cliente().models.generate_content(
        model=ia.MODELOS["texto"],
        contents="Responda só: pronto.",
        config=ia.config(thinking_config=types.ThinkingConfig(thinking_level="LOW")),
    )
    u = r.usage_metadata
    print(f"Gemini:   {(r.text or '').strip()}  ({u.total_token_count if u else '?'} tokens)")
    print("\nTudo certo. Cada chamada deste app sai com a sua conta e com o rótulo acima.")


if __name__ == "__main__":
    main()
