"""Cofre de segredos (senhas de Wi-Fi e chave do Windows), criptografado com senha.

Formato do arquivo (JSON): versão, parâmetros da derivação de chave, salt e o
conteúdo criptografado com Fernet (AES-128-CBC + HMAC-SHA256).

Versão 2 (atual): chave derivada com PBKDF2-HMAC-SHA256, que o PowerShell do
Windows também sabe calcular. Assim o script de restauração consegue abrir o
cofre no PC recém-formatado, sem Python. A versão 1 (scrypt) continua legível.
"""
import base64
import hashlib
import json
import os

from cryptography.fernet import Fernet, InvalidToken

VERSION = 2
PBKDF2_ITERATIONS = 600_000
MIN_PASSWORD_LENGTH = 8


class WrongPassword(Exception):
    pass


def _derive_key(password: str, kdf: dict, salt: bytes) -> bytes:
    if kdf["name"] == "pbkdf2-sha256":
        raw = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, kdf["iterations"], dklen=32)
    elif kdf["name"] == "scrypt":  # versão 1
        raw = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=kdf["n"], r=kdf["r"], p=kdf["p"],
                             maxmem=256 * 1024 * 1024, dklen=32)
    else:
        raise ValueError(f"Derivação de chave desconhecida: {kdf['name']}")
    return base64.urlsafe_b64encode(raw)


def save(path: str, secrets_data: dict, password: str) -> None:
    salt = os.urandom(16)
    kdf = {"name": "pbkdf2-sha256", "iterations": PBKDF2_ITERATIONS}
    token = Fernet(_derive_key(password, kdf, salt)).encrypt(
        json.dumps(secrets_data, ensure_ascii=False).encode("utf-8"))
    payload = {
        "version": VERSION,
        "kdf": {**kdf, "salt": base64.b64encode(salt).decode()},
        "data": token.decode(),
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)


def load(path: str, password: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        payload = json.load(f)
    kdf = payload["kdf"]
    key = _derive_key(password, kdf, base64.b64decode(kdf["salt"]))
    try:
        return json.loads(Fernet(key).decrypt(payload["data"].encode()))
    except InvalidToken:
        raise WrongPassword() from None
