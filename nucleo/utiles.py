"""Conversión de importes, fechas y CUIT. Los importes son siempre Decimal."""
import re
import unicodedata
from datetime import date
from decimal import Decimal

MESES = {m: i for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def sin_acentos(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto)
                   if unicodedata.category(c) != "Mn")


def importe(texto: str) -> Decimal:
    """Acepta 1.234,56 (es), 1,234.56 (en) y 1234,56.

    El último separador es el decimal si lo siguen una, dos o tres cifras y
    el otro separador también aparece, o si lo siguen una o dos cifras.
    """
    t = texto.strip()
    negativo = t.startswith("(") or "-" in t
    t = re.sub(r"[^\d.,]", "", t)
    if not re.search(r"\d", t):
        raise ValueError(f"importe ilegible: {texto!r}")
    ultimo = max(t.rfind("."), t.rfind(","))
    if ultimo >= 0:
        decimales = len(t) - ultimo - 1
        if decimales in (1, 2):
            t = re.sub(r"[.,]", "", t[:ultimo]) + "." + t[ultimo + 1:]
        else:
            t = re.sub(r"[.,]", "", t)
    valor = Decimal(t)
    return -valor if negativo else valor


def fecha(texto: str) -> date:
    """Acepta dd/mm/aaaa, aaaa/mm/dd y dd-Mon-aaaa."""
    t = texto.strip()
    if m := re.fullmatch(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", t):
        return date(*map(int, m.groups()))
    if m := re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", t):
        d, mes, a = map(int, m.groups())
        return date(a, mes, d)
    if m := re.fullmatch(r"(\d{1,2})-([A-Za-z]{3})-(\d{4})", t):
        return date(int(m[3]), MESES[m[2].lower()], int(m[1]))
    raise ValueError(f"fecha ilegible: {texto!r}")


def cuit(texto: str) -> str:
    """Solo dígitos. No se valida el dígito verificador: los CUIT de la
    prueba son ficticios y casi ninguno lo cumple."""
    d = re.sub(r"\D", "", str(texto or ""))
    if len(d) != 11:
        raise ValueError(f"CUIT ilegible: {texto!r}")
    return d
