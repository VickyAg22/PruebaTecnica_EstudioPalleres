"""Obtiene las líneas de texto de cada página, con OCR cuando hace falta."""
import logging
import math
import re
from functools import lru_cache
from pathlib import Path
from statistics import median

import pdfplumber
import pypdfium2 as pdfium
from PIL import Image, ImageOps

from nucleo.utiles import sin_acentos

IMAGENES = {".jpg", ".jpeg", ".png"}


class ArchivoDanado(Exception):
    pass


@lru_cache(maxsize=1)
def _motor():
    from rapidocr import RapidOCR
    motor = RapidOCR()
    logging.getLogger("RapidOCR").setLevel(logging.ERROR)
    return motor


def _ocr(imagen: Image.Image) -> tuple[str, float]:
    """Devuelve el texto por renglones y la proporción de textos horizontales."""
    import numpy as np
    r = _motor()(np.array(imagen.convert("RGB"))[:, :, ::-1])
    if r.boxes is None:
        return "", 0.0
    cajas = [(b, t) for b, t in zip(r.boxes, r.txts) if t.strip()]
    horizontales = sum(max(p[0] for p in b) - min(p[0] for p in b)
                       > max(p[1] for p in b) - min(p[1] for p in b) for b, _ in cajas)
    # La inclinación se estima con los textos más largos.
    largas = sorted(cajas, key=lambda c: -math.dist(c[0][0], c[0][1]))[:15]
    ang = median(math.atan2(b[1][1] - b[0][1], b[1][0] - b[0][0]) for b, _ in largas)
    cos, sen = math.cos(-ang), math.sin(-ang)
    piezas = []
    for b, t in cajas:
        cx, cy = sum(p[0] for p in b) / 4, sum(p[1] for p in b) / 4
        piezas.append((cx * sen + cy * cos, cx * cos - cy * sen, math.dist(b[0], b[3]), t))
    piezas.sort()
    filas = []
    for y, x, alto, t in piezas:
        if filas and abs(y - filas[-1][0]) < 0.5 * alto:
            filas[-1][1].append((x, t))
        else:
            filas.append((y, [(x, t)]))
    return "\n".join(" ".join(t for _, t in sorted(f)) for _, f in filas), horizontales / len(cajas)


def _leer_imagen(imagen: Image.Image) -> str:
    """Busca la orientación correcta.

    El OCR reconoce palabras aunque la hoja esté girada, así que no alcanza con
    encontrarlas: los textos tienen que ser horizontales y el encabezado tiene
    que quedar antes que el total.
    """
    primero = ""
    for giro in (0, 270, 90, 180):
        texto, horizontales = _ocr(imagen.rotate(giro, expand=True) if giro else imagen)
        primero = primero or texto
        t = sin_acentos(texto).lower()
        if horizontales > 0.7 and -1 < t.find("factura") < t.rfind("total"):
            return texto
    return primero


def leer_paginas(ruta: Path) -> list[tuple[str, str]]:
    """Devuelve [(texto, metodo)] por página."""
    if ruta.suffix.lower() in IMAGENES:
        return [(_leer_imagen(ImageOps.exif_transpose(Image.open(ruta))), "ocr")]
    try:
        with pdfplumber.open(ruta) as pdf:
            textos = [p.extract_text() or "" for p in pdf.pages]
        if not textos:
            raise ValueError("sin páginas")
    except Exception as e:
        raise ArchivoDanado("el PDF está dañado y no se puede abrir") from e
    paginas = []
    for i, texto in enumerate(textos):
        if len(re.sub(r"\s", "", texto)) > 50:
            paginas.append((texto, "texto"))
        else:
            doc = pdfium.PdfDocument(str(ruta))
            paginas.append((_leer_imagen(doc[i].render(scale=200 / 72).to_pil()), "ocr"))
            doc.close()
    return paginas
