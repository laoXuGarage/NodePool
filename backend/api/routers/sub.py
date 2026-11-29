"""Public subscription serving (no admin auth; gated by subscription token)."""
import html
import secrets
import urllib.parse

from fastapi import APIRouter, HTTPException, Request, Response

from backend.api import auth
from backend.publish import builder

router = APIRouter()


def _deep_unescape(value: str) -> str:
    for _ in range(3):
        unescaped = html.unescape(value)
        if unescaped == value:
            break
        value = unescaped
    return urllib.parse.unquote(value)


def _clean_param(value: str | None) -> str:
    value = _deep_unescape(value or "")
    value = urllib.parse.unquote(value)
    value = value.replace("&amp;", "&")
    value = value.split("&", 1)[0]
    return value.strip().strip("/")


def _serve_sub(token: str | None, fmt: str | None, ua: str,
               raw_query: str | None = None) -> Response:
    expected = auth.sub_token()
    token = _clean_param(token)
    if not token and raw_query:
        parsed = urllib.parse.parse_qs(_deep_unescape(raw_query))
        token = _clean_param((parsed.get("token") or [""])[0])
        if not fmt:
            fmt = (parsed.get("format") or parsed.get("fmt") or [""])[0]
    if not fmt and raw_query:
        repaired = _deep_unescape(raw_query)
        parsed = urllib.parse.parse_qs(repaired)
        fmt = (parsed.get("format") or parsed.get("fmt") or [""])[0]
        if not fmt and "format=" in repaired:
            fmt = repaired.split("format=", 1)[1]
    fmt = _clean_param(fmt) if fmt else fmt
    if not expected or not secrets.compare_digest(token, expected):
        raise HTTPException(status_code=403, detail="订阅 Token 无效")
    if not fmt:
        low = ua.lower()
        if "loon" in low:
            fmt = "loon"
        elif "sing-box" in low or "singbox" in low:
            fmt = "singbox"
        elif "clash" in low or "mihomo" in low or "meta" in low:
            fmt = "clash"
        else:
            fmt = "base64"
    if fmt in ("yaml", "clash", "mihomo"):
        fmt = "clash"
    if fmt in ("json", "sing-box"):
        fmt = "singbox"
    if fmt in ("v2ray", "base64", "txt"):
        fmt = "base64"
    speed_raw = None
    if raw_query:
        repaired = _deep_unescape(raw_query)
        parsed = urllib.parse.parse_qs(repaired)
        speed_raw = (parsed.get("speed") or [None])[0]
    try:
        levels = builder.parse_speed_levels(speed_raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    try:
        fmt, content = builder.read(fmt, levels)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="订阅尚未生成")
    media = {"clash": "text/yaml; charset=utf-8", "singbox": "application/json; charset=utf-8",
             "base64": "text/plain; charset=utf-8", "loon": "text/plain; charset=utf-8"}[fmt]
    ext = {"clash": "yaml", "singbox": "json", "base64": "txt", "loon": "txt"}[fmt]
    headers = {
        "Content-Disposition": f'inline; filename="nodepool.{ext}"',
        "Profile-Update-Interval": "12",
        "Cache-Control": "no-store",
    }
    return Response(content=content, media_type=media.split(";")[0], headers=headers)


@router.get("/sub/all")
async def sub_all(request: Request, token: str | None = None, fmt: str | None = None,
                  format: str | None = None):
    return _serve_sub(token, format or fmt, request.headers.get("user-agent", ""),
                      request.url.query)


@router.get("/sub/all/", include_in_schema=False)
async def sub_all_slash(request: Request, token: str | None = None, fmt: str | None = None,
                        format: str | None = None):
    return _serve_sub(token, format or fmt, request.headers.get("user-agent", ""),
                      request.url.query)


@router.get("/sub/all/{token}")
async def sub_all_token(token: str, request: Request, fmt: str | None = None,
                        format: str | None = None):
    return _serve_sub(token, format or fmt, request.headers.get("user-agent", ""),
                      request.url.query)


@router.get("/sub/all/{token}/", include_in_schema=False)
async def sub_all_token_slash(token: str, request: Request, fmt: str | None = None,
                              format: str | None = None):
    return _serve_sub(token, format or fmt, request.headers.get("user-agent", ""),
                      request.url.query)


@router.get("/sub/all/{token}/{fmt}")
async def sub_all_token_fmt(token: str, fmt: str, request: Request, format: str | None = None):
    return _serve_sub(token, format or fmt, request.headers.get("user-agent", ""),
                      request.url.query)


@router.get("/sub/all/{token}/{fmt}/", include_in_schema=False)
async def sub_all_token_fmt_slash(token: str, fmt: str, request: Request,
                                  format: str | None = None):
    return _serve_sub(token, format or fmt, request.headers.get("user-agent", ""),
                      request.url.query)
