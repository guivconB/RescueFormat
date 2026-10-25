import json
import os

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

import vault
from batscript import UnsafeValue, echo_text, quoted
from scanner import fast_scan
from security import PROJECT_ROOT, LocalOnlyMiddleware, load_or_create_token, resolve_scan_path

EXPORT_DIR = os.path.join(PROJECT_ROOT, "Arquivos_de_Backup_Gerados")
PLAN_FILE = os.path.join(EXPORT_DIR, "Format_Master_Plan.json")
SECRETS_FILE = os.path.join(EXPORT_DIR, "Segredos.enc")
NO_WINDOWS_KEY = "Não encontrada ou não autorizada"

# Os .bat são gravados em UTF-8; chcp 65001 faz o cmd ler assim, para que
# caminhos com acento (ex.: C:\Users\João) funcionem.
BAT_HEADER = "@echo off\nchcp 65001 >nul\n"

app = FastAPI(title="RescueFormat API", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(LocalOnlyMiddleware, token=load_or_create_token())

# Resultado da última varredura. A exportação usa SEMPRE estes dados, nunca
# dados enviados pelo navegador, para que ninguém consiga injetar comandos nos .bat.
_last_scan: dict | None = None


class ScanRequest(BaseModel):
    path: str | None = Field(None, max_length=1024)
    max_depth: int = Field(5, ge=1, le=10)


class ExportRequest(BaseModel):
    # Senha para criptografar as senhas de Wi-Fi e a chave do Windows.
    # Vazia/ausente = esses dados não são salvos.
    password: str | None = Field(None, max_length=256)


class UnlockRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=256)


@app.post("/api/scan")
def scan_directory(req: ScanRequest):
    """Rota para iniciar a varredura do disco."""
    global _last_scan
    try:
        path = resolve_scan_path(req.path)
    except ValueError as e:
        raise HTTPException(400, str(e))
    data = fast_scan(path, req.max_depth)
    _last_scan = data
    return {"status": "success", "data": data}


def _extract_secrets(scan: dict) -> dict:
    key = scan.get("windows_key")
    return {
        "windows_key": key if key and key != NO_WINDOWS_KEY else None,
        "wifi_passwords": scan.get("wifi_passwords") or [],
    }


def _write_install_script(path: str, apps: list[str]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.write(BAT_HEADER)
        f.write("echo === Iniciando Auto-Instalador RescueFormat ===\n")
        for app_name in apps:
            name = str(app_name).replace('"', "")
            f.write(f"echo Instalando: {echo_text(name)}\n")
            f.write(f'winget install --name "{quoted(name)}" --accept-package-agreements --accept-source-agreements\n')
        f.write("echo Instalacao concluida!\npause\n")


def _write_backup_script(path: str, gems: list[dict]) -> list[str]:
    skipped = []
    with open(path, "w", encoding="utf-8") as f:
        f.write(BAT_HEADER)
        f.write("echo === Iniciando Caminhao de Mudanca (Auto-Backup) ===\n")
        f.write('mkdir "BKP_RESCUEFORMAT" 2>nul\n')

        f.write("echo.\n")
        f.write("echo === Exportando Drivers do Sistema (Execute como Administrador se der erro) ===\n")
        f.write('mkdir "BKP_RESCUEFORMAT\\Meus_Drivers" 2>nul\n')
        f.write('dism /online /export-driver /destination:"%CD%\\BKP_RESCUEFORMAT\\Meus_Drivers"\n')
        f.write("echo Drivers exportados com sucesso!\n\n")

        for gem in gems:
            src = gem["path"]
            # Destino pelo gem_id (único): pastas com o mesmo nome, como as
            # "Sessions" do Chrome e do Edge, não se sobrescrevem.
            try:
                line = f'xcopy "{quoted(src)}" "BKP_RESCUEFORMAT\\{quoted(gem["gem_id"])}" /E /I /H /Y\n'
            except UnsafeValue:
                skipped.append(src)
                continue
            f.write(f"echo Copiando {echo_text(gem['gem_id'])}...\n")
            f.write(line)
        f.write("echo Backup concluido! Arraste a pasta BKP_RESCUEFORMAT para o Pen Drive.\npause\n")
    return skipped


@app.post("/api/export")
def export_plan(req: ExportRequest):
    """Salva o arquivo de 'memória' e gera os scripts de Auto-Instalação e Auto-Backup."""
    if _last_scan is None:
        raise HTTPException(409, "Nenhuma varredura nesta sessão. Clique em 'Mapear Sistema Agora' e tente de novo.")

    password = req.password or ""
    if password and len(password) < vault.MIN_PASSWORD_LENGTH:
        raise HTTPException(400, f"A senha precisa ter pelo menos {vault.MIN_PASSWORD_LENGTH} caracteres.")

    secrets_data = _extract_secrets(_last_scan)
    has_secret_content = bool(secrets_data["windows_key"] or secrets_data["wifi_passwords"])
    save_secrets = bool(password) and has_secret_content

    plan = {k: v for k, v in _last_scan.items() if k not in ("windows_key", "wifi_passwords")}
    plan["has_secrets"] = save_secrets

    os.makedirs(EXPORT_DIR, exist_ok=True)

    if save_secrets:
        vault.save(SECRETS_FILE, secrets_data, password)
    elif os.path.exists(SECRETS_FILE):
        os.remove(SECRETS_FILE)  # remove cofre de uma exportação anterior

    with open(PLAN_FILE, "w", encoding="utf-8") as f:
        json.dump(plan, f, indent=4, ensure_ascii=False)

    _write_install_script(os.path.join(EXPORT_DIR, "Instalar_Tudo.bat"), plan.get("installed_apps", []))
    skipped = _write_backup_script(os.path.join(EXPORT_DIR, "Realizar_Backup.bat"), plan.get("gems", []))

    if save_secrets:
        message = "Plano exportado! Senhas de Wi-Fi e chave do Windows salvas criptografadas."
    elif has_secret_content:
        message = "Plano exportado! Senhas de Wi-Fi e chave do Windows NÃO foram salvas (sem senha)."
    else:
        message = "Plano exportado! Scripts .bat criados com sucesso!"
    return {"status": "success", "message": message, "secrets_saved": save_secrets, "skipped_paths": skipped}


@app.get("/api/load")
def load_plan():
    """
    Chamado no 'Modo Pós-Formatação'. Lê o arquivo gerado antes da formatação
    para exibir o Guia de Sobrevivência e as instruções de restauração.
    """
    if not os.path.exists(PLAN_FILE):
        return {"status": "not_found", "mode": "scanner", "message": "Nenhum plano encontrado. Você está no Modo Pré-Formatação."}
    try:
        with open(PLAN_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise HTTPException(500, f"Erro ao ler plano: {e}")
    data["has_secrets"] = bool(data.get("has_secrets")) and os.path.exists(SECRETS_FILE)
    return {"status": "success", "mode": "recovery", "data": data}


@app.post("/api/unlock")
def unlock_secrets(req: UnlockRequest):
    """Descriptografa as senhas de Wi-Fi e a chave do Windows salvas no export."""
    if not os.path.exists(SECRETS_FILE):
        raise HTTPException(404, "Nenhum arquivo de senhas encontrado.")
    try:
        data = vault.load(SECRETS_FILE, req.password)
    except vault.WrongPassword:
        raise HTTPException(401, "Senha incorreta.")
    except (OSError, ValueError, KeyError) as e:
        raise HTTPException(500, f"Arquivo de senhas corrompido: {e}")
    return {"status": "success", "data": data}


@app.get("/")
def health_check():
    return {"status": "online", "app": "RescueFormat Motor Backend"}
