"""Unidades onde o backup pode ser gravado (pen drive, HD externo, outro disco)."""
import ctypes
import os
import shutil

DRIVE_REMOVABLE = 2
DRIVE_FIXED = 3

BACKUP_FOLDER_NAME = "RescueFormat_Backup"


def _volume_label(root: str) -> str:
    buf = ctypes.create_unicode_buffer(261)
    ok = ctypes.windll.kernel32.GetVolumeInformationW(root, buf, len(buf), None, None, None, None, 0)
    return buf.value if ok else ""


def list_drives() -> list[dict]:
    """Unidades com espaço livre, exceto a do Windows (que será formatada)."""
    system_drive = os.environ.get("SystemDrive", "C:").upper().rstrip("\\") + "\\"
    kernel32 = ctypes.windll.kernel32
    mask = kernel32.GetLogicalDrives()
    drives = []
    for i in range(26):
        if not mask & (1 << i):
            continue
        root = f"{chr(65 + i)}:\\"
        drive_type = kernel32.GetDriveTypeW(root)
        if drive_type not in (DRIVE_REMOVABLE, DRIVE_FIXED) or root == system_drive:
            continue
        try:
            usage = shutil.disk_usage(root)
        except OSError:  # leitor de cartão vazio, unidade sem mídia
            continue
        drives.append({
            "id": root,
            "label": _volume_label(root) or ("Disco removível" if drive_type == DRIVE_REMOVABLE else "Disco local"),
            "path": os.path.join(root, BACKUP_FOLDER_NAME),
            "free": usage.free,
            "removable": drive_type == DRIVE_REMOVABLE,
        })
    return drives
