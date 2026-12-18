"""Utilitários compartilhados de integração com o Windows e PowerShell."""
import json
import os
import subprocess

FILE_ATTRIBUTE_REPARSE_POINT = 0x400


def decode_output(raw: bytes) -> str:
    """O winget escreve em UTF-8; outros comandos usam a página de código do console."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("oem", errors="replace")


def run_cmd(args, timeout: int = 60) -> tuple[int, str]:
    """Roda um comando externo sem shell e devolve (código de saída, saída como texto)."""
    result = subprocess.run(args, capture_output=True, timeout=timeout, check=False)
    return result.returncode, decode_output(result.stdout)


def powershell_json(command: str, timeout: int = 60):
    """Executa um comando PowerShell e interpreta a saída JSON."""
    code, out = run_cmd(["powershell", "-NoProfile", "-NonInteractive", "-Command", command], timeout)
    if code != 0 or not out.strip():
        raise ValueError("comando PowerShell falhou")
    return json.loads(out)


def is_reparse_dir(entry: os.DirEntry) -> bool:
    """Symlink, junction ou outro reparse point: não atravessar para evitar loops e fuga de escopo."""
    try:
        st = entry.stat(follow_symlinks=False)
    except OSError:
        return True
    return bool(getattr(st, "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT)
