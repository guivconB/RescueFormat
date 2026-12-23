"""Unidades onde o backup pode ser gravado (pen drive, HD externo, outro disco)."""
import ctypes
import os
import re
import shutil
import struct
from ctypes import wintypes

DRIVE_REMOVABLE = 2
DRIVE_FIXED = 3
DRIVE_REMOTE = 4

BACKUP_FOLDER_NAME = "RescueFormat_Backup"
# FAT32 é o formato de fábrica de muitos pen drives, e nenhum arquivo nele chega a 4 GB
FAT_MAX_FILE = 4 * 1024**3 - 1


def _volume_info(root: str) -> tuple[str, str]:
    """(nome, sistema de arquivos) da unidade; vazios se o Windows não informar."""
    label, filesystem = ctypes.create_unicode_buffer(261), ctypes.create_unicode_buffer(261)
    ok = ctypes.windll.kernel32.GetVolumeInformationW(root, label, len(label), None, None, None,
                                                      filesystem, len(filesystem))
    return (label.value, filesystem.value) if ok else ("", "")


def volume_id(root: str) -> str | None:
    """Número de série do volume. É ele que identifica o HD: a letra pode mudar a cada conexão."""
    serial = wintypes.DWORD()
    ok = ctypes.windll.kernel32.GetVolumeInformationW(root, None, 0, ctypes.byref(serial), None, None, None, 0)
    return f"{serial.value:08X}" if ok and serial.value else None


def max_file_size(root: str) -> int | None:
    """Maior arquivo que a unidade aceita, ou None se não houver limite que atrapalhe."""
    return FAT_MAX_FILE if _volume_info(root)[1].upper() in ("FAT", "FAT32") else None


# --- Disco físico por trás de cada unidade ---------------------------------------

_IOCTL_VOLUME_DISK_EXTENTS = 0x00560000
_IOCTL_STORAGE_DEVICE_NUMBER = 0x002D1080
_FILE_DEVICE_DISK = 7
_MAX_EXTENTS = 32  # um volume comum ocupa um disco só; os estendidos ocupam vários

# Instância própria: os tipos declarados aqui não mudam o ctypes.windll usado no resto do app
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                  wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
_kernel32.CreateFileW.restype = wintypes.HANDLE
_kernel32.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                      ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
_kernel32.DeviceIoControl.restype = wintypes.BOOL
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_INVALID_HANDLE = ctypes.c_void_p(-1).value


def _system_drive() -> str:
    return os.environ.get("SystemDrive", "C:").upper().rstrip("\\")


def _query_volume(handle, code: int, size: int) -> bytes:
    """Resposta do Windows a uma consulta sobre o volume, ou vazio se ele não responder."""
    buf, returned = ctypes.create_string_buffer(size), wintypes.DWORD()
    ok = _kernel32.DeviceIoControl(handle, code, None, 0, buf, size, ctypes.byref(returned), None)
    return buf.raw[:returned.value] if ok else b""


def physical_disks(drive: str) -> frozenset[int]:
    """Números dos discos físicos onde a unidade ("E:") fica; vazio se o Windows não informar.

    Abre o volume sem pedir leitura nem escrita, então não precisa de administrador.
    """
    if not re.fullmatch(r"[A-Za-z]:\\?", drive):
        return frozenset()
    # 0x3 = FILE_SHARE_READ | FILE_SHARE_WRITE; 3 = OPEN_EXISTING
    handle = _kernel32.CreateFileW(f"\\\\.\\{drive[0]}:", 0, 0x3, None, 3, 0, None)
    if handle in (None, _INVALID_HANDLE):
        return frozenset()
    try:
        # VOLUME_DISK_EXTENTS: quantidade e, a partir do byte 8, um registro de 24 bytes por disco
        data = _query_volume(handle, _IOCTL_VOLUME_DISK_EXTENTS, 8 + 24 * _MAX_EXTENTS)
        if len(data) >= 32:
            count = struct.unpack_from("<I", data)[0]
            return frozenset(struct.unpack_from("<I", data, 8 + 24 * i)[0]
                             for i in range(count) if len(data) >= 12 + 24 * i)
        # Alguns pen drives só respondem a esta consulta: tipo do dispositivo, número e partição
        data = _query_volume(handle, _IOCTL_STORAGE_DEVICE_NUMBER, 12)
        if len(data) == 12:
            device_type, number, _ = struct.unpack("<III", data)
            if device_type == _FILE_DEVICE_DISK:
                return frozenset({number})
        return frozenset()
    finally:
        _kernel32.CloseHandle(handle)


def on_windows_disk(drive: str) -> bool | None:
    """A unidade fica no mesmo disco físico do Windows? None = não deu para saber.

    Outra letra não basta: apagar as partições na instalação do Windows leva junto
    todas as unidades daquele disco.
    """
    if drive.upper().rstrip("\\") == _system_drive():
        return True
    windows, target = physical_disks(_system_drive()), physical_disks(drive)
    if windows and target:
        return bool(windows & target)
    drive_type = ctypes.windll.kernel32.GetDriveTypeW(drive.rstrip("\\") + "\\")
    return False if drive_type in (DRIVE_REMOVABLE, DRIVE_REMOTE) else None


def list_drives() -> list[dict]:
    """Unidades com espaço livre, exceto a do Windows (que será formatada)."""
    system_drive = _system_drive() + "\\"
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
            "volume": volume_id(root),
            "label": _volume_info(root)[0] or ("Disco removível" if drive_type == DRIVE_REMOVABLE else "Disco local"),
            "path": os.path.join(root, BACKUP_FOLDER_NAME),
            "free": usage.free,
            "used": usage.used,
            "max_file": max_file_size(root),
            "removable": drive_type == DRIVE_REMOVABLE,
            "windows_disk": on_windows_disk(root),
        })
    return drives
