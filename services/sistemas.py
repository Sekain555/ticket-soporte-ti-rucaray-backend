"""Reconoce los tickets de los sistemas que atiende el asistente.

Solución temporal: mientras los sistemas no existan en el inventario, se
reconocen por lo escrito en «Dispositivo afectado».
"""

import os
import re
import unicodedata

from dotenv import load_dotenv

load_dotenv()

_POR_DEFECTO = "STR,SIR,SCR,SISTEMA CALIDAD RUCARAY"


def _normalizar(texto: str) -> str:
    """Sin tildes, en minúsculas y con un solo espacio entre palabras."""
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)
    )
    return " ".join(sin_tildes.casefold().split())


_NOMBRES = [
    _normalizar(n)
    for n in os.getenv("SISTEMAS_ASISTENTE", _POR_DEFECTO).split(",")
    if n.strip()
]
_PATRON = re.compile(r"(?<!\w)(?:%s)(?!\w)" % "|".join(map(re.escape, _NOMBRES)))


def es_de_sistemas(dispositivo) -> bool:
    if not dispositivo or not _NOMBRES:
        return False
    return bool(_PATRON.search(_normalizar(dispositivo)))
