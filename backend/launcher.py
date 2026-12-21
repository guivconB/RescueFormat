"""Ponto de entrada do executável único (RescueFormat.exe).

Sobe o servidor FastAPI/Uvicorn localmente (127.0.0.1), servindo o frontend
compilado (frontend/dist) na mesma porta, e abre o navegador padrão.
"""
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser

# Garante que os módulos em backend/ possam ser importados tanto soltos quanto empacotados
_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if _BASE_DIR not in sys.path:
    sys.path.insert(0, _BASE_DIR)


def _pick_port(preferred: int = 8000) -> int:
    """Usa a porta preferida (8000) se estiver livre; caso contrário, pede uma ao Windows."""
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
                return sock.getsockname()[1]
            except OSError:
                continue
    return preferred


def _wait_and_open(url: str, timeout: float = 15.0) -> None:
    """Espera o /health responder antes de abrir o navegador."""
    health_url = f"{url}/health"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(health_url, timeout=1.0) as res:
                if res.status == 200:
                    webbrowser.open(url)
                    return
        except (OSError, urllib.error.URLError):
            time.sleep(0.2)
    webbrowser.open(url)


def run() -> None:
    preferred = int(os.environ.get("RESCUEFORMAT_PORT", "8000"))
    port = _pick_port(preferred)
    os.environ["RESCUEFORMAT_PORT"] = str(port)

    import uvicorn
    import main as app_module

    url = f"http://127.0.0.1:{port}"
    print("=" * 56)
    print("  RescueFormat — Assistente local para Windows")
    print("=" * 56)
    print(f"  Painel aberto em: {url}")
    print(f"  Pasta de saída:   {app_module.DEFAULT_EXPORT_DIR}")
    print("  Mantenha esta janela aberta enquanto usa o painel.")
    print("  Pressione Ctrl+C ou feche a janela para encerrar.")
    print("=" * 56)

    if os.environ.get("RESCUEFORMAT_NO_BROWSER") != "1":
        threading.Thread(target=_wait_and_open, args=(url,), daemon=True).start()

    uvicorn.run(
        app_module.app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
    )


if __name__ == "__main__":
    run()
