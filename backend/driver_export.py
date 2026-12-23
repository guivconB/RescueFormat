"""Exportação dos drivers com o DISM do Windows, que exige administrador.

O app continua sem privilégio: só o DISM é aberto como administrador, com o aviso do Windows. Nenhum
script do destino é executado, porque um HD externo pode ter sido mexido em outro lugar.
"""
import ctypes
import os
import threading
from ctypes import wintypes

_ERROR_CANCELLED = 1223
_WAIT_TIMEOUT = 0x102
_SEE_MASK_NOCLOSEPROCESS, _SEE_MASK_NO_CONSOLE, _SEE_MASK_NOASYNC = 0x40, 0x8000, 0x100


class _SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]


def _dism_path() -> str:
    """Caminho informado pelo Windows, e não por uma variável de ambiente que outro programa pode trocar."""
    buffer = ctypes.create_unicode_buffer(260)
    ctypes.windll.kernel32.GetSystemDirectoryW(buffer, len(buffer))
    return os.path.join(buffer.value, "Dism.exe")


def _run_elevated(program: str, parameters: str, on_accepted, verb: str = "runas") -> int | None:
    """Código de saída do programa, ou None se a pessoa recusou o pedido do Windows."""
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(_SHELLEXECUTEINFOW)]
    shell32.ShellExecuteExW.restype = wintypes.BOOL
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    info = _SHELLEXECUTEINFOW(
        fMask=_SEE_MASK_NOCLOSEPROCESS | _SEE_MASK_NO_CONSOLE | _SEE_MASK_NOASYNC,
        lpVerb=verb, lpFile=program, lpParameters=parameters, nShow=0)
    info.cbSize = ctypes.sizeof(info)
    if not shell32.ShellExecuteExW(ctypes.byref(info)):  # espera a resposta ao aviso
        code = ctypes.get_last_error()
        if code == _ERROR_CANCELLED:
            return None
        raise ctypes.WinError(code)
    on_accepted()
    try:
        while kernel32.WaitForSingleObject(info.hProcess, 1000) == _WAIT_TIMEOUT:
            pass
        code = wintypes.DWORD()
        kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
        return code.value
    finally:
        kernel32.CloseHandle(info.hProcess)


class DriverExport:
    """Roda ao lado da cópia. `status`: asking | running | ok | failed | refused."""

    def __init__(self, folder: str):
        self.status = "asking"
        self._folder = folder
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    @property
    def finished(self) -> bool:
        return not self._thread.is_alive()

    def _run(self) -> None:
        try:
            os.makedirs(self._folder, exist_ok=True)
            code = _run_elevated(_dism_path(), f'/online /export-driver "/destination:{self._folder}"', self._accepted)
        except OSError:
            self.status = "failed"
            return
        self.status = "refused" if code is None else "ok" if code == 0 else "failed"

    def _accepted(self) -> None:
        self.status = "running"
