import json
import re
from collections import Counter
from dataclasses import asdict, dataclass
from decimal import Decimal

from nucleo import config
from nucleo.modelos import Ajuste, Comprobante, Estado, Hallazgo, RegistroLibro
from nucleo.orquestador import Resultado

CERO = Decimal("0")
TOLERANCIA = Decimal(config.TOLERANCIA)
CAMPOS = {"neto": "neto gravado", "no_gravado": "no gravado", "iva": "IVA",
          "percepciones": "percepciones", "total": "total"}


@dataclass
class Cruce:
    registro: RegistroLibro | None
    comprobante: Comprobante | None
    estado: str      # COINCIDE | CON_DIFERENCIAS | DUPLICADO_EN_LIBRO |
    #                  SIN_COMPROBANTE | COMPROBANTE_ILEGIBLE |
    #                  VARIOS_POSIBLES | NO_REGISTRADO
    cuit: str        # el correcto: del comprobante si lo hay
    en_pesos: dict | None = None


def numero(v: Decimal) -> str:
    return f"{v:,.2f}".translate(str.maketrans(",.", ".,"))


def pesos(v: Decimal) -> str:
    return "$" + numero(v)


def cotizacion(fecha, cotizaciones):
    """BNA vendedor de esa fecha o del último día hábil anterior."""
    dia = max(d for d in cotizaciones if d <= fecha)
    return dia, cotizaciones[dia]


def a_pesos(c: Comprobante, r: RegistroLibro | None, cotizaciones):
    """Importes en pesos y con el signo del libro. Devuelve (importes, nota, verificable)."""
    signo = -1 if c.tipo.startswith("NC") else 1
    tc, nota, verificable = Decimal(1), "", True
    if c.tipo_cambio:
        tc, nota = c.tipo_cambio, f"tipo de cambio de la factura, {numero(c.tipo_cambio)}"
    elif c.moneda == "USD":
        dia, tc = cotizacion(c.fecha, cotizaciones)
        nota = f"BNA vendedor del {dia:%d/%m/%Y}, {numero(tc)}"
    elif c.moneda != "ARS":
        m = re.search(r"TC\s*([\d.]+,\d+)", r.observaciones if r else "")
        if not m:
            return None, f"sin cotización de {c.moneda}", False
        tc = Decimal(m[1].replace(".", "").replace(",", "."))
        nota, verificable = f"tipo de cambio anotado en el libro, {numero(tc)}", False
    v = {k: (getattr(c, k) * tc * signo).quantize(Decimal("0.01"))
         for k in CAMPOS if k != "total"}
    v["total"] = (c.total * signo if tc == 1 else sum(v.values(), CERO))
    return v, nota, verificable


def _digitos_distintos(a, b):
    return sum(x != y for x, y in zip(a, b)) if len(a) == len(b) else 99


def emparejar(libro, comprobantes, cotizaciones):
    """Devuelve (pares, repetidos, dudosos, sin_par, sobrantes)."""
    libres = [c for c in comprobantes if c.estado in (Estado.VALIDO, Estado.FUERA_DE_PERIODO)]
    pares, repetidos, vistos, quedan = [], [], {}, []
    for r in libro:
        clave = (r.cuit, r.tipo, r.numero)
        if r.cuit and clave in vistos:
            repetidos.append((r, vistos[clave]))
        else:
            vistos[clave] = r
            quedan.append(r)

    def total(c, r):
        v, _, _ = a_pesos(c, r, cotizaciones)
        return v["total"] if v else None

    criterios = [
        lambda r, c: (r.cuit, r.tipo, r.numero) == c.clave,
        lambda r, c: (r.tipo, r.numero) == (c.tipo, c.numero) and total(c, r) == r.total
        and (not r.cuit or _digitos_distintos(r.cuit, c.cuit_emisor) <= 2),
        lambda r, c: (r.cuit, r.tipo, r.numero[5:]) == (c.cuit_emisor, c.tipo, c.numero[5:])
        and total(c, r) == r.total,
    ]
    for criterio in criterios:
        # Solo se empareja si no hay dudas de ningún lado: un registro con un
        # único comprobante posible, que a su vez no sirva para otro registro.
        posibles = [(r, c) for r in quedan for c in libres if criterio(r, c)]
        por_registro = Counter(r.fila for r, _ in posibles)
        por_comprobante = Counter(id(c) for _, c in posibles)
        for r, c in posibles:
            if por_registro[r.fila] == por_comprobante[id(c)] == 1:
                pares.append((r, c))
                quedan.remove(r)
                libres.remove(c)

    dudosos = []
    for r in quedan:
        candidatos = [c for c in libres if any(criterio(r, c) for criterio in criterios)]
        if candidatos:
            dudosos.append((r, candidatos))
    en_duda = {id(c) for _, cs in dudosos for c in cs}
    filas_en_duda = {r.fila for r, _ in dudosos}
    return (pares, repetidos, dudosos, [r for r in quedan if r.fila not in filas_en_duda],
            [c for c in libres if id(c) not in en_duda])


def ejecutar(contexto) -> Resultado:
    libro, comprobantes = contexto["libro"], contexto["comprobantes"]
    proveedores, cotizaciones = contexto["proveedores"], contexto["cotizaciones"]
    pares, repetidos, dudosos, sin_par, sobrantes = emparejar(libro, comprobantes, cotizaciones)
    cruces, hallazgos, ajustes = [], [], []

    def nombre(cuit, alternativa):
        return proveedores.get(cuit, {}).get("nombre", alternativa)

    def anotar(severidad, categoria, r, c, detalle, accion, importe=None):
        cuit = c.cuit_emisor if c else r.cuit
        hallazgos.append(Hallazgo(
            severidad, categoria, nombre(cuit, r.proveedor if r else c.emisor),
            f"{(c or r).tipo} {(c or r).numero}", detalle, accion,
            r.fila if r else None, c.archivo if c else "", importe))

    def ajustar(r, c, motivo, importes, a_confirmar=False):
        cuit = c.cuit_emisor if c else r.cuit
        ajustes.append(Ajuste(
            nombre(cuit, (r and r.proveedor) or (c and c.emisor)), cuit,
            f"{(c or r).tipo} {(c or r).numero}", motivo, **importes,
            a_confirmar=a_confirmar, fila_libro=r.fila if r else None))

    for r, c in pares:
        antes = len(hallazgos)
        valores, nota, verificable = a_pesos(c, r, cotizaciones)
        dif = {k: valores[k] - getattr(r, k) for k in CAMPOS}
        if r.cuit != c.cuit_emisor:
            anotar("MEDIA", "CUIT incorrecto", r, c,
                   f"El libro tiene {r.cuit or 'el CUIT vacío'}; el comprobante, {c.cuit_emisor}",
                   "Corregir el CUIT en el libro")
        if r.numero != c.numero:
            anotar("MEDIA", "Número incorrecto", r, c,
                   f"El libro tiene {r.numero}; el comprobante, {c.numero}",
                   "Corregir el punto de venta en el libro")
        if c.estado == Estado.FUERA_DE_PERIODO:
            anotar("MEDIA", "Fuera de período", r, c,
                   f"Emitido el {c.fecha:%d/%m/%Y} y registrado en el mes de cierre",
                   "Confirmar si corresponde registrarlo en este mes (por ejemplo, si llegó tarde)",
                   valores["total"])
        if r.fecha != c.fecha:
            anotar("BAJA", "Fecha distinta", r, c,
                   f"El libro tiene {r.fecha:%d/%m/%Y}; el comprobante, {c.fecha:%d/%m/%Y}",
                   "Corregir la fecha en el libro")
        if not verificable:
            anotar("MEDIA", "Tipo de cambio sin verificar", r, c,
                   f"Factura por {c.moneda} {numero(c.total)}. Se usó el {nota}, pero la hoja "
                   f"Cotizaciones no tiene {c.moneda}",
                   "Verificar la cotización con una fuente oficial", valores["total"])
        suma_c = c.neto + c.no_gravado + c.iva + c.percepciones
        if abs(suma_c - c.total) > TOLERANCIA:
            anotar("MEDIA", "Comprobante mal sumado", r, c,
                   f"El comprobante dice {pesos(c.total)}, pero sus importes suman {pesos(suma_c)}",
                   "Pedir al proveedor que lo corrija", abs(suma_c - c.total))
            ajustar(r, c, "Total mal sumado por el proveedor", {"total": suma_c - c.total}, True)

        for aviso in r.avisos:
            anotar("BAJA", "Fecha mal cargada", r, c, aviso, "Corregir la fecha en el libro")
        if any(a.startswith("Total ilegible") for a in c.avisos):
            anotar("MEDIA", "Total ilegible", r, c,
                   f"El total está tapado en el original. Se calculó {pesos(c.total)} sumando "
                   "neto, IVA y percepciones, y coincide con el libro" if c.total == r.total else
                   f"El total está tapado en el original. Se calculó {pesos(c.total)}",
                   "Verificarlo con una copia legible", valores["total"])

        grandes = {k: d for k, d in dif.items() if abs(d) > TOLERANCIA}
        if grandes:
            if c.tipo in ("FB", "FC"):
                severidad, categoria, en_juego = "ALTA", "IVA mal computado", r.iva
                detalle = (f"Factura {c.tipo[-1]}: no discrimina IVA, pero el libro computa "
                           f"{pesos(r.iva)} como crédito fiscal")
                accion = "Pasar el importe completo a no gravado y quitar el crédito fiscal"
            elif set(grandes) == {"percepciones", "total"}:
                severidad, categoria = "ALTA", "Percepción omitida"
                en_juego = dif["percepciones"]
                detalle = (f"El comprobante tiene percepciones por {pesos(valores['percepciones'])}; "
                           f"el libro, {pesos(r.percepciones)}")
                accion = "Registrar la percepción"
            else:
                severidad, categoria, en_juego = "ALTA", "Importe distinto", dif["total"]
                detalle = "; ".join(f"{CAMPOS[k]}: libro {pesos(getattr(r, k))}, comprobante "
                                    f"{pesos(valores[k])}" for k in grandes)
                accion = "Corregir el importe en el libro"
            anotar(severidad, categoria, r, c, detalle, accion, abs(en_juego))
            ajustar(r, c, categoria, grandes)
        elif any(dif.values()):
            anotar("BAJA", "Redondeo", r, c,
                   f"Diferencia de {pesos(abs(dif['total']))} en el total", "Ninguna", abs(dif["total"]))
        cruces.append(Cruce(r, c, "CON_DIFERENCIAS" if len(hallazgos) > antes else "COINCIDE",
                            c.cuit_emisor, valores))

    for r, original in repetidos:
        anotar("ALTA", "Registrado dos veces", r, None,
               f"Repite la fila {original.fila}", "Eliminar un registro", r.total)
        ajustar(r, None, "Registro repetido", {k: -getattr(r, k) for k in CAMPOS})
        cruces.append(Cruce(r, None, "DUPLICADO_EN_LIBRO", r.cuit))

    for r, candidatos in dudosos:
        anotar("ALTA", "Varios comprobantes posibles", r, None,
               "Podría corresponder a: " + ", ".join(
                   f"{c.tipo} {c.numero} ({c.archivo})" for c in candidatos),
               "Elegir el comprobante correcto y corregir el libro", r.total)
        cruces.append(Cruce(r, None, "VARIOS_POSIBLES", r.cuit))

    # El nombre de un archivo dañado es solo una pista: no prueba su contenido.
    ilegibles = [c for c in comprobantes if c.estado == Estado.ILEGIBLE]
    for r in sin_par:
        pista = next((c for c in ilegibles if r.numero in c.archivo), None)
        if pista:
            anotar("MEDIA", "Comprobante ilegible", r, None,
                   f"Por el nombre parece ser '{pista.archivo}', pero el archivo está dañado",
                   "Pedir una copia al proveedor y verificar los importes", r.total)
            hallazgos[-1].archivo = pista.archivo
        else:
            anotar("ALTA", "Sin comprobante", r, None,
                   f"Registrado por {pesos(r.total)} sin comprobante que lo respalde",
                   "Pedir el comprobante; sin él no corresponde computar el crédito fiscal",
                   r.total)
        cruces.append(Cruce(r, None, "COMPROBANTE_ILEGIBLE" if pista else "SIN_COMPROBANTE", r.cuit))

    for c in sobrantes:
        if c.estado != Estado.VALIDO:
            continue
        valores, _, _ = a_pesos(c, None, cotizaciones)
        anotar("ALTA", "No registrado", None, c,
               f"Comprobante del {c.fecha:%d/%m/%Y} por {pesos(c.total)} que no está en el libro",
               "Registrarlo en el mes de cierre", valores["total"])
        ajustar(None, c, "Comprobante no registrado", valores)
        cruces.append(Cruce(None, c, "NO_REGISTRADO", c.cuit_emisor, valores))

    orden = {"ALTA": 0, "MEDIA": 1, "BAJA": 2}
    hallazgos.sort(key=lambda h: (orden[h.severidad], h.categoria, h.proveedor))
    errores = []
    if Counter(x.registro.fila for x in cruces if x.registro) != Counter(r.fila for r in libro):
        errores.append("hay registros del libro sin resultado o con más de uno")
    (config.SALIDA / "conciliacion_libro.json").write_text(json.dumps(
        {"hallazgos": [asdict(h) for h in hallazgos], "ajustes": [asdict(a) for a in ajustes]},
        ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    conteo = Counter(x.estado for x in cruces)
    return Resultado(
        {"cruces_libro": cruces, "hallazgos_libro": hallazgos, "ajustes_libro": ajustes},
        ", ".join(f"{n} {e}" for e, n in conteo.most_common())
        + f"; {len(hallazgos)} hallazgos",
        [f"[{h.severidad}] {h.categoria} - {h.proveedor} {h.comprobante}: {h.detalle}"
         for h in hallazgos if h.severidad != "BAJA"], errores)
