import json
from collections import Counter
from pathlib import Path

from nucleo import config
from nucleo.modelos import Comprobante, Estado
from nucleo.orquestador import Resultado

from .extraer import IMAGENES, ArchivoDanado, leer_paginas
from .interpretar import identificar, interpretar


def _agrupar(paginas):
    """Agrupa las páginas por comprobante y ordena sus hojas."""
    grupos = {}
    for n, (texto, metodo) in enumerate(paginas, 1):
        numero, (hoja, de) = identificar(texto)
        grupos.setdefault(numero, []).append((hoja, de, n, texto, metodo))
    return [sorted(g) for g in grupos.values()]


def leer_archivo(ruta: Path) -> list[Comprobante]:
    try:
        grupos = _agrupar(leer_paginas(ruta))
    except ArchivoDanado as e:
        return [Comprobante(ruta.name, estado=Estado.ILEGIBLE, revisar=True,
                            avisos=[f"{e}: pedir una copia al proveedor"])]
    salida = []
    for g in grupos:
        c = Comprobante(ruta.name, paginas=sorted(x[2] for x in g), metodo=g[0][4])
        try:
            interpretar("\n".join(x[3] for x in g), c)
        except (ValueError, AttributeError, TypeError) as e:
            c.estado, c.revisar = Estado.ILEGIBLE, True
            c.avisos.append(f"No se pudo interpretar: {e}")
        if [x[0] for x in g] != list(range(1, g[0][1] + 1)):
            c.revisar = True
            c.avisos.append("Faltan hojas o están repetidas")
        elif [x[2] for x in g] != sorted(x[2] for x in g):
            c.avisos.append("Las hojas venían desordenadas")
        if len(grupos) > 1:
            c.avisos.append(f"El archivo contiene {len(grupos)} comprobantes")
        salida.append(c)
    return salida


def clasificar(comprobantes: list[Comprobante]):
    vistos = {}
    # Ante un duplicado se conserva la versión con texto, más confiable que el OCR.
    for c in sorted(comprobantes, key=lambda c: (c.metodo == "ocr", c.archivo.lower())):
        if c.estado == Estado.ILEGIBLE:
            continue
        if c.cuit_receptor != config.CUIT_EMPRESA:
            c.estado = Estado.AJENO
            c.avisos.append(f"Emitido al CUIT {c.cuit_receptor}, que no es el de {config.EMPRESA}")
        elif c.tipo == "REMITO":
            c.estado = Estado.NO_FISCAL
            c.avisos.append("Remito: no se registra en el libro de compras")
        elif c.clave in vistos:
            c.estado = Estado.DUPLICADO
            c.avisos.append(f"Ya está en {vistos[c.clave].archivo}")
            if c.total != vistos[c.clave].total:
                c.revisar = True
                c.avisos.append("El total difiere del otro archivo")
        else:
            vistos[c.clave] = c
            if not config.PERIODO_DESDE <= c.fecha <= config.FECHA_CORTE:
                c.estado = Estado.FUERA_DE_PERIODO
                c.avisos.append(f"Fecha de emisión {c.fecha:%d/%m/%Y}, fuera del mes de cierre")


def ejecutar(contexto) -> Resultado:
    # Orden explícito: Windows y Linux no ordenan igual las mayúsculas.
    archivos = sorted((p for p in contexto["carpeta_facturas"].iterdir()
                       if p.suffix.lower() in IMAGENES | {".pdf"}), key=lambda p: p.name.lower())
    comprobantes = [c for a in archivos for c in leer_archivo(a)]
    clasificar(comprobantes)
    (config.SALIDA / "comprobantes.json").write_text(
        json.dumps([c.a_dict() for c in comprobantes], ensure_ascii=False, indent=2),
        encoding="utf-8")
    conteo = Counter(c.estado.value for c in comprobantes)
    return Resultado(
        {"comprobantes": comprobantes},
        f"{len(archivos)} archivos, {len(comprobantes)} comprobantes: "
        + ", ".join(f"{n} {e}" for e, n in conteo.most_common()),
        [f"{c.archivo}: {'; '.join(c.avisos)}" for c in comprobantes if c.revisar],
        [] if archivos else ["no hay comprobantes en la carpeta"])
