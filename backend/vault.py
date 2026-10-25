"""Cofre de segredos (senhas de Wi-Fi e chave do Windows), criptografado com senha.

Formato do arquivo (JSON): versão, parâmetros do scrypt, salt e o conteúdo
criptografado com Fernet (AES-128-CBC + HMAC-SHA256).
"""
import base64
import hashlib
import json
import os

from cryptography.fernet import Fernet, InvalidToken

SCRYPT_N = 2**15
SCRYPT_R = 8
SCRYPT_P = 1
MIN_PASSWORD_LENGTH = 8


class WrongPassword(Exception):
    pass


def _derive_key(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    raw = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p,
                         maxmem=256 * 1024 * 1024, dklen=32)
    return base64.urlsafe_b64encode(raw)


def save(path: str, secrets_data: dict, password: str) -> None:
    salt = os.urandom(16)
    key = _derive_key(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
    token = Fernet(key).encrypt(json.dumps(secrets_data, ensure_ascii=False).encode("utf-8"))
    payload = {
        "version": 1,
        "kdf": {"name": "scrypt", "n": SCRYPT_N, "r": SCRYPT_R, "p": SCRYPT_P,
                "salt": base64.b64encode(salt).decode()},
        "data": token.decode(),
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)


def load(path: str, password: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        payload = json.load(f)
    kdf = payload["kdf"]
    key = _derive_key(password, base64.b64decode(kdf["salt"]), kdf["n"], kdf["r"], kdf["p"])
    try:
        return json.loads(Fernet(key).decrypt(payload["data"].encode()))
    except InvalidToken:
        raise WrongPassword() from None
