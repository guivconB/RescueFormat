"""Proteções da API local: token de acesso, origem, host e caminhos permitidos."""
import os
import secrets
import sys

from starlette.responses import JSONResponse

FROZEN = getattr(sys, "frozen", False)
# Quando empacotado (PyInstaller), _MEIPASS guarda recursos somente leitura (scripts, frontend/dist)
# e PROJECT_ROOT aponta para a pasta do executável (onde ficam os backups e o token).
BUNDLE_ROOT = sys._MEIPASS if FROZEN else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(os.path.abspath(sys.executable)) if FROZEN else BUNDLE_ROOT
TOKEN_FILE = os.path.join(PROJECT_ROOT, ".rescueformat_token")
TOKEN_HEADER = "x-rescueformat-token"

ALLOWED_HOSTS = {"localhost", "127.0.0.1"}
# Porta do frontend (Vite). Mude com RESCUEFORMAT_UI_PORT se a 5173 estiver ocupada.
UI_PORT = os.environ.get("RESCUEFORMAT_UI_PORT", "5173")
SERVER_PORT = os.environ.get("RESCUEFORMAT_PORT", "8000")
ALLOWED_ORIGINS = {
    f"http://localhost:{UI_PORT}",
    f"http://127.0.0.1:{UI_PORT}",
    f"http://localhost:{SERVER_PORT}",
    f"http://127.0.0.1:{SERVER_PORT}",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
}


def load_or_create_token() -> str:
    """Usa o token de RESCUEFORMAT_TOKEN ou gera um novo, e grava no arquivo
    que o proxy do Vite lê para assinar as requisições do frontend."""
    token = os.environ.get("RESCUEFORMAT_TOKEN") or secrets.token_urlsafe(32)
    with open(TOKEN_FILE, "w", encoding="utf-8") as f:
        f.write(token)
    return token


def _host_without_port(host: str) -> str:
    if host.startswith("["):  # IPv6, ex.: [::1]:8000
        return host.split("]")[0] + "]"
    return host.rsplit(":", 1)[0] if ":" in host else host


class LocalOnlyMiddleware:
    """Recusa requisições que não venham do próprio frontend local.

    - Host precisa ser localhost/127.0.0.1 (bloqueia DNS rebinding).
    - Origin, quando enviado, precisa ser o frontend ou a própria origem do servidor (bloqueia sites de terceiros).
    - Sec-Fetch-Site "cross-site" é recusado (bloqueia GETs simples de outros sites).
    - Rotas /api/* exigem o token no header X-RescueFormat-Token.
    """

    def __init__(self, app, token: str, allowed_hosts=None):
        self.app = app
        self.token = token
        self.allowed_hosts = set(allowed_hosts or ALLOWED_HOSTS)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}

        def deny(status, message):
            return JSONResponse({"detail": message}, status_code=status)(scope, receive, send)

        raw_host = headers.get("host", "")
        if _host_without_port(raw_host) not in self.allowed_hosts:
            return await deny(400, "Host não permitido.")

        origin = headers.get("origin")
        same_origin = f"http://{raw_host}" if raw_host else None
        if origin is not None and origin not in ALLOWED_ORIGINS and origin != same_origin:
            return await deny(403, "Origem não permitida.")

        if headers.get("sec-fetch-site") == "cross-site":
            return await deny(403, "Requisição de outro site recusada.")

        if scope["path"].startswith("/api/"):
            sent = headers.get(TOKEN_HEADER, "")
            if not secrets.compare_digest(sent.encode(), self.token.encode()):
                return await deny(401, "Token de acesso ausente ou inválido.")

        return await self.app(scope, receive, send)


def resolve_scan_path(path: str | None) -> str:
    """Devolve o caminho real a escanear, garantindo que fica dentro do perfil do usuário."""
    home = os.path.realpath(os.path.expanduser("~"))
    target = os.path.realpath(path) if path else home
    try:
        inside = os.path.commonpath([os.path.normcase(home), os.path.normcase(target)]) == os.path.normcase(home)
    except ValueError:  # unidades diferentes no Windows
        inside = False
    if not inside:
        raise ValueError("Só é permitido escanear pastas dentro do seu perfil de usuário.")
    if not os.path.isdir(target):
        raise ValueError("A pasta informada não existe.")
    return target
