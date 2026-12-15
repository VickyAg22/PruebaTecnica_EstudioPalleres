"""Convierte el texto de un comprobante en datos. Hay tres formatos:

fiscal      el modelo de ARCA (1.234,56)
comercial   encabezado "FACT. (A) N°" (1,234.56)
ticket      "FACTURA A Nº 00001-..." (1234,56)
"""
import re
from decimal import Decimal

from nucleo.modelos import Comprobante
from nucleo.utiles import cuit, fecha, importe, sin_acentos

CERO = Decimal("0")
TIPOS = {"01": "FA", "02": "ND A", "03": "NC A", "06": "FB", "11": "FC", "91": "REMITO"}
NUM = r"\(?-?\d[\d.,]*\d\)?"
N = f"({NUM})"                         # importe, como grupo
RENGLON = re.compile(                  # código, detalle, cantidad, unitario, (subtotal), [IVA, c/IVA]
    rf"^\s*1\d{{3}}\s.+?\s\d+\s+{NUM}\s+{N}(?:\s+\d+[.,]\d+\s*%\s+{NUM})?\s*$", re.M)
MON = r"(?:\$|USD|EUR|ARS)?\s*"


def _buscar(patron, texto):
    m = re.search(patron, texto, re.I | re.M)
    return m.group(1).strip() if m else None


def _numero(pv, nro):
    return f"{int(pv):04d}-{int(nro):08d}"


def _alicuota(texto):
    """'10,500' y '10.5' -> '10.5'."""
    return f"{Decimal(texto.replace(',', '.')).normalize():f}"


def identificar(texto: str):
    """(número, hoja) de una página, para agruparlas por comprobante."""
    t = sin_acentos(texto)
    m = re.search(r"Punto de Venta:?\s*(\d+)\s*Comp\.?\s*Nro:?\s*(\d+)", t, re.I)
    m = m or re.search(r"FACT\.\s*\(\w\)\s*N.{0,3}\s*\w-(\d+)-(\d+)", t, re.I)
    m = m or re.search(r"FACTURA \w\s+N\S*\s*(\d+)-(\d+)", t, re.I)
    h = re.search(r"Hoja\s*(\d+)\s*/\s*(\d+)", t, re.I)
    return (_numero(*m.groups()) if m else None,
            (int(h[1]), int(h[2])) if h else (1, 1))


def interpretar(texto: str, c: Comprobante) -> Comprobante:
    t = sin_acentos(texto)
    c.numero = identificar(texto)[0] or ""
    if not c.numero:
        raise ValueError("no se encontró el número de comprobante")
    if re.search(r"Punto de Venta", t, re.I):
        _fiscal(t, texto, c)
    elif re.search(r"FACT\.\s*\(", t, re.I):
        _comercial(t, texto, c)
    else:
        _ticket(t, texto, c)
    return c


def _cerrar(c, neto, iva, trib, total, renglones):
    """Completa importes y controla que cierren entre sí."""
    if c.tipo in ("FB", "FC"):
        c.neto, c.iva, c.no_gravado = CERO, CERO, neto
        c.avisos.append(f"Comprobante {c.tipo[-1]}: no genera crédito fiscal de IVA")
    else:
        c.neto, c.iva, c.no_gravado = neto, iva, CERO
    c.percepciones = trib
    if neto is None:
        raise ValueError("no se pudo leer el neto")
    esperado = neto + iva + trib
    if total is None:
        c.total = esperado
        c.revisar = True
        c.avisos.append("Total ilegible en el original: se calculó como neto + IVA + percepciones")
    else:
        c.total = total
        if abs(total - esperado) > Decimal("0.01"):
            c.revisar = True
            c.avisos.append(f"El comprobante no cierra: componentes {esperado}, total {total}")
    c.renglones = len(renglones)
    dif = sum(renglones, CERO) - neto
    if not renglones or abs(dif) > Decimal("0.05"):
        c.revisar = True
        c.avisos.append(f"La suma de los {len(renglones)} renglones no da el neto (diferencia {dif})")


def _fiscal(t, original, c):
    c.formato = "fiscal"
    cod = _buscar(r"COD\.?\s*(\d{2})", t)
    if cod not in TIPOS:
        raise ValueError(f"tipo de comprobante desconocido: {cod}")
    c.tipo = TIPOS[cod]
    c.fecha = fecha(_buscar(r"Fecha de Emision:?\s*([\d/]+)", t))
    cuits = re.findall(r"CUIT:?\s*(\d{2}-?\d{8}-?\d)", t)
    if len(cuits) < 2:
        raise ValueError("faltan CUIT")
    c.cuit_emisor, c.cuit_receptor = cuit(cuits[0]), cuit(cuits[1])
    # El CUIT aparece repetido como Ingresos Brutos: sirve para controlar el OCR.
    iibb = _buscar(r"Ingresos Brutos:?\s*(\d+)", t)
    if iibb and iibb != c.cuit_emisor:
        c.revisar = True
        c.avisos.append(f"El CUIT {c.cuit_emisor} no coincide con Ingresos Brutos {iibb}")
    for linea in original.splitlines():
        m = re.match(r"\s*(.+?(?:S\.?\s?A\.?|S\.?\s?R\.?\s?L\.?))(?=\s|$)", linea)
        if m and "CUIT" not in linea:
            c.emisor = m[1]
            break
    else:
        c.emisor = re.sub(r"\s+[ABC]\s+FACTURA.*", "", original.splitlines()[0]).strip()
    c.cae = _buscar(r"CAE N\S*\s*(\d{14})", t) or ""
    c.asociado = _buscar(r"Comprobante asociado:?\s*Factura \w\s*(\d+-\d+)", t) or ""
    if c.tipo == "REMITO":
        return
    c.moneda = _buscar(r"Moneda:?\s*(USD|EUR)", t) or "ARS"
    tc = _buscar(rf"Tipo de cambio:?\s*{N}", t)
    c.tipo_cambio = importe(tc) if tc else None
    neto = _buscar(rf"(?:Importe Neto Gravado|^\s*Subtotal):?\s*{MON}{N}", t)
    trib = _buscar(rf"Importe Otros Tributos:?\s*{MON}{N}", t)
    total = _buscar(rf"Importe Total:?\s*{MON}{N}", t)
    for ali, monto in re.findall(rf"IVA\s*(\d+[.,]\d+)\s*%:\s*{MON}{N}", t):
        c.iva_por_alicuota[_alicuota(ali)] = importe(monto)
    renglones = [importe(m) for m in RENGLON.findall(t)]
    _cerrar(c, importe(neto) if neto else None,
            sum(c.iva_por_alicuota.values(), CERO),
            importe(trib) if trib else CERO,
            importe(total) if total else None, renglones)


def _renglones_simples(t):
    r = []
    for l in t.splitlines():
        m = re.search(r"\s\d+\s+[\d.,]+\s+(\d[\d.,]*)$", l.strip())
        if m and not re.search(r"CUIT|C\.U\.I\.T|CAE", l):
            r.append(importe(m[1]))
    return r


def _comercial(t, original, c):
    c.formato = "comercial"
    c.tipo = "F" + _buscar(r"FACT\.\s*\((\w)\)", t).upper()
    c.emisor = original.splitlines()[0].strip()
    c.fecha = fecha(_buscar(r"Fecha:\s*(\S+)", t))
    c.cuit_emisor = cuit(_buscar(r"C\.U\.I\.T\.?\s*(\d{11})", t))
    c.cuit_receptor = cuit(_buscar(r"CUIT\s*(\d{11})", t))
    c.cae = _buscar(r"C\.A\.E\.:?\s*(\d{14})", t) or ""
    c.moneda = _buscar(r"TOTAL A PAGAR\s+(ARS|USD|EUR)", t) or "ARS"
    ali, iva = re.search(rf"I\.V\.A\.\s*\(([\d.]+)\s*%\)\s*{MON}{N}", t).groups()
    c.iva_por_alicuota[_alicuota(ali)] = importe(iva)
    _cerrar(c, importe(_buscar(rf"Base imponible\s+{MON}{N}", t)), importe(iva), CERO,
            importe(_buscar(rf"TOTAL A PAGAR\s+{MON}{N}", t)), _renglones_simples(t))


def _ticket(t, original, c):
    c.formato = "ticket"
    c.tipo = "F" + _buscar(r"FACTURA (\w)\s+N", t).upper()
    c.fecha = fecha(_buscar(r"^\s*Fecha\s+(\S+)", t))
    c.cuit_receptor = cuit(_buscar(r"C\.U\.I\.T\.:\s*([\d-]+)", t))
    c.cuit_emisor = cuit(_buscar(r"^\s*CUIT\s+([\d-]{11,13})", t))
    c.emisor = _buscar(r"^(.+?) - .+\n\s*CUIT", original) or ""
    c.cae = _buscar(r"CAE\s+(\d{14})", t) or ""
    ali, iva = re.search(rf"^\s*IVA\s+([\d,]+)%:\s*{N}", t, re.M).groups()
    c.iva_por_alicuota[_alicuota(ali)] = importe(iva)
    _cerrar(c, importe(_buscar(rf"^\s*Neto:\s*{N}", t)), importe(iva), CERO,
            importe(_buscar(rf"^\s*Total:\s*{N}", t)), _renglones_simples(t))
