"""Operações de arquivo do backup, direto na API do Windows.

Todos os caminhos usam o prefixo `\\\\?\\`, que aceita mais de 260 caracteres. A cópia é a do próprio
Windows (CopyFileExW): preserva datas e atributos, avisa o progresso e pode ser cancelada no meio.
"""
import ctypes
import os
import random
import stat
from ctypes import wintypes

ERROR_NOT_ENOUGH_SPACE = (39, 112)  # ERROR_HANDLE_DISK_FULL e ERROR_DISK_FULL
_ERROR_INVALID_PARAMETER = 87
_PROGRESS_CONTINUE, _PROGRESS_CANCEL = 0, 1
_COPY_FAIL_IF_EXISTS, _COPY_NO_BUFFERING = 0x1, 0x1000
# Arquivos grandes não passam pelo cache do Windows: o progresso mostra o que já chegou ao disco
_UNBUFFERED_FROM = 256 * 1024**2
_REPARSE_LINKS = {stat.IO_REPARSE_TAG_SYMLINK, stat.IO_REPARSE_TAG_MOUNT_POINT}
_COPIED_ATTRIBUTES = (stat.FILE_ATTRIBUTE_READONLY | stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM
                      | stat.FILE_ATTRIBUTE_ARCHIVE)

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_ROUTINE = ctypes.WINFUNCTYPE(wintypes.DWORD, *[ctypes.c_longlong] * 4, wintypes.DWORD, wintypes.DWORD,
                              wintypes.HANDLE, wintypes.HANDLE, ctypes.c_void_p)
_kernel32.CopyFileExW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, _ROUTINE, ctypes.c_void_p, ctypes.c_void_p,
                                  wintypes.DWORD]
_kernel32.CopyFileExW.restype = wintypes.BOOL
_kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                  wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
_kernel32.CreateFileW.restype = wintypes.HANDLE
_kernel32.ReadFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                               ctypes.c_void_p]
_kernel32.ReadFile.restype = wintypes.BOOL
_kernel32.SetFilePointerEx.argtypes = [wintypes.HANDLE, ctypes.c_longlong, ctypes.c_void_p, wintypes.DWORD]
_kernel32.SetFilePointerEx.restype = wintypes.BOOL
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_INVALID_HANDLE = ctypes.c_void_p(-1).value
_kernel32.SetFileAttributesW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD]
_kernel32.SetFileAttributesW.restype = wintypes.BOOL


def long_path(path: str) -> str:
    if path.startswith("\\\\?\\"):
        return path
    path = os.path.abspath(path)
    return "\\\\?\\UNC\\" + path[2:] if path.startswith("\\\\") else "\\\\?\\" + path


def is_link(path: str) -> bool:
    """Symlink ou junction. Pastas do OneDrive também são reparse points, mas guardam dados de verdade."""
    try:
        return os.lstat(path).st_reparse_tag in _REPARSE_LINKS
    except OSError:
        return False


def copy_file(source: str, target: str, on_chunk=None) -> None:
    """Copia para um arquivo que ainda não existe. `on_chunk` recebe os bytes já copiados e pode
    levantar uma exceção para cancelar: o Windows apaga a cópia parcial."""
    raised = []

    def routine(_total, done, *_):
        try:
            if on_chunk:
                on_chunk(done)
        except BaseException as e:  # uma exceção não atravessa o código do Windows
            raised.append(e)
            return _PROGRESS_CANCEL
        return _PROGRESS_CONTINUE

    flags = _COPY_FAIL_IF_EXISTS
    if os.path.getsize(source) >= _UNBUFFERED_FROM:
        flags |= _COPY_NO_BUFFERING
    callback = _ROUTINE(routine)
    ok = _kernel32.CopyFileExW(source, target, callback, None, None, flags)
    error = ctypes.get_last_error()
    if not ok and not raised and error == _ERROR_INVALID_PARAMETER and flags & _COPY_NO_BUFFERING:
        ok = _kernel32.CopyFileExW(source, target, callback, None, None, _COPY_FAIL_IF_EXISTS)
        error = ctypes.get_last_error()
    if raised:
        raise raised[0]
    if not ok:
        raise OSError(None, ctypes.FormatError(error).strip(), source, error)


def copy_attributes(source: str, target: str) -> None:
    """Oculto, sistema e somente leitura de uma pasta, como o robocopy faz. Não é motivo para falhar."""
    try:
        wanted = os.lstat(source).st_file_attributes & _COPIED_ATTRIBUTES
    except OSError:
        return
    if wanted:
        _kernel32.SetFileAttributesW(target, wanted)


def make_writable(path: str) -> None:
    """Tira somente leitura, oculto e sistema: com eles, o Windows recusa trocar ou apagar o arquivo."""
    _kernel32.SetFileAttributesW(path, stat.FILE_ATTRIBUTE_NORMAL)


def remove(path: str) -> None:
    """Apaga um arquivo, mesmo somente leitura. Não reclama se ele não existir."""
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    except PermissionError:
        make_writable(path)
        os.remove(path)


def replace(source: str, target: str) -> None:
    """Troca `target` por `source` de uma vez só: nunca fica um arquivo pela metade no lugar."""
    try:
        os.replace(source, target)
    except PermissionError:
        if not os.path.lexists(target):
            raise
        make_writable(target)
        os.replace(source, target)


# --- Comparação de conteúdo ---------------------------------------------------------

BLOCK = 4 * 1024**2
MAX_BLOCKS = 16  # de um arquivo grande, compara 64 MB: o começo, o fim e trechos sorteados
_ALIGNMENT = 4096


def _error(path: str) -> OSError:
    code = ctypes.get_last_error()
    return OSError(None, ctypes.FormatError(code).strip(), path, code)


class _DiskReader:
    """Lê blocos direto do disco (FILE_FLAG_NO_BUFFERING). Pelo cache do Windows, a leitura devolveria
    o que ainda está na memória, e não o que o HD guardou."""

    def __init__(self, path: str):
        self._path = path
        # O Windows exige memória alinhada ao setor para ler sem cache
        self._buffer = ctypes.create_string_buffer(BLOCK + _ALIGNMENT)
        self._offset = -ctypes.addressof(self._buffer) % _ALIGNMENT
        # GENERIC_READ, todos os compartilhamentos, OPEN_EXISTING, NO_BUFFERING | SEQUENTIAL_SCAN
        self._handle = _kernel32.CreateFileW(path, 0x80000000, 0x7, None, 3, 0x20000000 | 0x08000000, None)
        if self._handle in (None, _INVALID_HANDLE):
            raise _error(path)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        _kernel32.CloseHandle(self._handle)

    def read(self, position: int) -> memoryview:
        read = wintypes.DWORD()
        address = ctypes.addressof(self._buffer) + self._offset
        if not (_kernel32.SetFilePointerEx(self._handle, position, None, 0)
                and _kernel32.ReadFile(self._handle, address, BLOCK, ctypes.byref(read), None)):
            raise _error(self._path)
        return memoryview(self._buffer).cast("B")[self._offset:self._offset + read.value]


def compared_size(size: int) -> int:
    """Quanto `same_content` lê de um arquivo deste tamanho."""
    return min(size, BLOCK * MAX_BLOCKS)


def same_content(source: str, copy: str, check=None) -> bool:
    """O conteúdo no disco é igual ao original? `check` é chamado a cada bloco e pode cancelar."""
    size = os.path.getsize(source)
    if os.path.getsize(copy) != size:
        return False
    blocks = range((size + BLOCK - 1) // BLOCK)
    if len(blocks) > MAX_BLOCKS:
        blocks = sorted({0, len(blocks) - 1, *random.sample(blocks, MAX_BLOCKS - 2)})
    if not blocks:
        return True
    with open(source, "rb") as original, _DiskReader(copy) as stored:
        for block in blocks:
            if check:
                check()
            original.seek(block * BLOCK)
            if stored.read(block * BLOCK) != original.read(BLOCK):
                return False
    return True
