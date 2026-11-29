"""Verificador real de links antigos (Link Checker) usando apenas biblioteca padrão."""

from __future__ import annotations

import ipaddress
import re
import socket
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

_URL_RE = re.compile(r"https?://[^\s<>\"'\]\)]+", re.IGNORECASE)
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; AtualizaAula-LinkChecker/1.0; +https://pucpr.br)"
}


def extrair_urls(textos: list[str]) -> list[str]:
    """Extrai URLs http(s) únicas de uma lista de textos."""
    vistas: set[str] = set()
    urls: list[str] = []
    for texto in textos:
        if not texto:
            continue
        for match in _URL_RE.findall(texto):
            limpa = match.rstrip(".,;:!?)")
            if limpa and limpa not in vistas:
                vistas.add(limpa)
                urls.append(limpa)
    return urls


def _host_eh_interno_ou_privado(host: str) -> bool:
    h = (host or "").strip().lower().rstrip(".")
    if not h or h in {"localhost", "0.0.0.0"} or h.endswith((".local", ".internal", ".localhost")):
        return True
    try:
        ip = ipaddress.ip_address(h)
        return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(h, None)
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved:
                return True
    except Exception:
        pass
    return False


def verificar_url(url: str, timeout: float = 3.5) -> dict:
    """Verifica se uma URL responde com sucesso (2xx/3xx) via HEAD com fallback para GET."""
    if not url.lower().startswith(("http://", "https://")):
        return {"url": url, "ok": False, "status_code": None, "erro": "Esquema inválido"}

    parsed = urlparse(url)
    if not parsed.hostname or _host_eh_interno_ou_privado(parsed.hostname):
        return {"url": url, "ok": False, "status_code": None, "erro": "Host interno ou privado bloqueado"}

    for metodo in ("HEAD", "GET"):
        req = urllib.request.Request(url, headers=_HEADERS, method=metodo)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = getattr(resp, "status", None) or resp.getcode()
                return {
                    "url": url,
                    "ok": 200 <= int(status) < 400,
                    "status_code": int(status),
                    "erro": None,
                }
        except urllib.error.HTTPError as exc:
            if metodo == "HEAD" and exc.code in (403, 405, 501):
                continue
            return {
                "url": url,
                "ok": False,
                "status_code": int(exc.code),
                "erro": f"HTTP {exc.code}",
            }
        except urllib.error.URLError as exc:
            return {
                "url": url,
                "ok": False,
                "status_code": None,
                "erro": str(exc.reason) if exc.reason else "Falha de conexão",
            }
        except Exception as exc:
            return {
                "url": url,
                "ok": False,
                "status_code": None,
                "erro": str(exc),
            }

    return {"url": url, "ok": False, "status_code": None, "erro": "Não verificado"}


class _SemRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def resolver_redirecionamento(url: str, timeout: float = 3.0) -> str | None:
    """Resolve redirecionamento HTTP(S) (ex.: grounding-api-redirect do Vertex AI) em 1 requisição,
    lendo o cabeçalho Location sem precisar baixar o site de destino, com proteção SSRF."""
    u = (url or "").strip()
    if not u.lower().startswith(("http://", "https://")):
        return None
    parsed = urlparse(u)
    if not parsed.hostname or _host_eh_interno_ou_privado(parsed.hostname):
        return None

    opener = urllib.request.build_opener(_SemRedirect)
    for metodo in ("HEAD", "GET"):
        req = urllib.request.Request(u, headers=_HEADERS, method=metodo)
        try:
            with opener.open(req, timeout=timeout) as resp:
                final_url = (resp.geturl() or "").strip()
                if final_url.lower().startswith(("http://", "https://")):
                    p_final = urlparse(final_url)
                    if p_final.hostname and not _host_eh_interno_ou_privado(p_final.hostname):
                        return final_url
                return None
        except urllib.error.HTTPError as exc:
            if exc.code in (301, 302, 303, 307, 308):
                loc = (exc.headers.get("Location") or "").strip()
                if loc.lower().startswith(("http://", "https://")):
                    p_loc = urlparse(loc)
                    if p_loc.hostname and not _host_eh_interno_ou_privado(p_loc.hostname):
                        return loc
                return None
            if metodo == "HEAD" and exc.code in (403, 405, 501):
                continue
            return None
        except Exception:
            return None
    return None


def verificar_urls_em_lote(urls: list[str], max_urls: int = 15, timeout: float = 3.5) -> list[dict]:
    """Verifica uma lista de URLs em paralelo respeitando limite máximo."""
    unicas: list[str] = []
    vistas: set[str] = set()
    for u in urls:
        u_limpa = (u or "").strip()
        if u_limpa and u_limpa not in vistas:
            vistas.add(u_limpa)
            unicas.append(u_limpa)
        if len(unicas) >= max_urls:
            break

    if not unicas:
        return []

    with ThreadPoolExecutor(max_workers=min(5, len(unicas))) as pool:
        return list(pool.map(lambda u: verificar_url(u, timeout=timeout), unicas))
