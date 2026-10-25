"""Escape de valores escritos em scripts .bat, para que nomes de programas
ou de pastas nunca sejam interpretados como comandos."""
import re

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_ECHO_SPECIALS = re.compile(r"([\^&|<>()])")


class UnsafeValue(ValueError):
    pass


def quoted(value: str) -> str:
    """Valor para usar entre aspas duplas, ex.: xcopy "<valor>".

    Entre aspas, & | < > ^ já são literais; só falta neutralizar o % (expansão
    de variáveis). Aspas no valor quebrariam o argumento, então são recusadas.
    """
    value = _CONTROL_CHARS.sub("", str(value))
    if '"' in value:
        raise UnsafeValue(f"Valor com aspas não pode ir para o script: {value!r}")
    return value.replace("%", "%%")


def echo_text(value: str) -> str:
    """Texto seguro para usar após `echo`, fora de aspas."""
    value = _CONTROL_CHARS.sub("", str(value)).replace('"', "")
    value = value.replace("%", "%%")
    return _ECHO_SPECIALS.sub(r"^\1", value)
