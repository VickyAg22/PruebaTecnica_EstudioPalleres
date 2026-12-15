import csv
import re
from datetime import date, datetime
from decimal import Decimal

import openpyxl

from nucleo import config, utiles
from nucleo.modelos import Movimiento, Pendiente, RegistroLibro, Retencion
from nucleo.orquestador import Resultado

CERO = Decimal("0")
CENTAVO = Decimal("0.01")


def _importe(v) -> Decimal:
    if v is None or v == "":
        return CERO
    if isinstance(v, str):
        return utiles.importe(v)
    return Decimal(str(v)).quantize(CENTAVO)


def _numero(texto: str) -> str:
    pv, nro = texto.strip().split("-")
    return f"{int(pv):04d}-{int(nro):08d}"


def _tipo(texto: str) -> str:
    t = texto.strip()
    return "F" + t[-1] if t.lower().startswith("factura") else t


def _fecha_libro(v, avisos) -> date:
    if isinstance(v, datetime):
        return v.date()
    f = utiles.fecha(v)
    m = re.fullmatch(r"(\d\d)/(\d\d)/(\d{4})", v.strip())
    if m and not config.PERIODO_DESDE <= f <= config.FECHA_CORTE and int(m[2]) <= 31:
        # dd/mm cae fuera del mes: probablemente se cargó como mm/dd.
        if int(m[1]) <= 12:
            otra = date(int(m[3]), int(m[1]), int(m[2]))
            if config.PERIODO_DESDE <= otra <= config.FECHA_CORTE:
                avisos.append(f"Fecha '{v}' cargada como mes/día: se tomó {otra:%d/%m/%Y}")
                return otra
    return f


def leer_libro(hoja):
    registros, total_impreso = [], None
    for n, r in enumerate(hoja.iter_rows(min_row=6, values_only=True), 6):
        if not r[2]:
            if str(r[4] or "").startswith("TOTAL"):
                total_impreso = _importe(r[9])
            continue
        avisos = []
        try:
            cuit = utiles.cuit(r[3])
        except ValueError:
            cuit = ""
        registros.append(RegistroLibro(
            n, _fecha_libro(r[0], avisos), _tipo(r[1]), _numero(r[2]), cuit, r[4].strip(),
            *(_importe(x) for x in r[5:10]), r[11] or "", avisos))
    return registros, total_impreso


def leer_pendientes(hoja):
    # La columna Saldo es una fórmula sin valor guardado: se recalcula.
    return [Pendiente(n, r[0].date(), _tipo(r[1]), _numero(r[2]), utiles.cuit(r[3]),
                      r[4].strip(), _importe(r[5]), _importe(r[6]))
            for n, r in enumerate(hoja.iter_rows(min_row=4, values_only=True), 4) if r[2]]


def leer_banco_ars(hoja, errores):
    movimientos, saldo = [], None
    for n, r in enumerate(hoja.iter_rows(values_only=True), 1):
        fecha, _, concepto, referencia, operacion, debito, credito, impreso = r
        if isinstance(fecha, datetime):
            m = Movimiento("ARS", n, fecha.date(), concepto, referencia or "",
                           str(operacion), _importe(credito) - _importe(debito))
            movimientos.append(m)
            saldo += m.importe
            if saldo != _importe(impreso):
                errores.append(f"el saldo del banco no cierra en la fila {n}")
                break
        elif concepto == "SALDO ANTERIOR":
            saldo = _importe(impreso)
        elif fecha is None and concepto and concepto != "SALDO TRANSPORTADO":
            movimientos[-1].concepto += concepto      # concepto cortado en dos filas
    return movimientos


def leer_banco_usd(hoja, errores):
    movimientos, saldo = [], None
    for n, (fecha, concepto, importe, impreso) in enumerate(
            hoja.iter_rows(values_only=True), 1):
        if concepto == "Saldo inicial":
            saldo = _importe(impreso)
        elif re.fullmatch(r"\d\d/\d\d/\d\d", str(fecha)):
            f = datetime.strptime(fecha, "%d/%m/%y").date()
            movimientos.append(Movimiento("USD", n, f, concepto, "", "", _importe(importe)))
            saldo += movimientos[-1].importe
            if saldo != _importe(impreso):
                errores.append(f"el saldo de la cuenta en USD no cierra en la fila {n}")
                break
    return movimientos


def leer_retenciones(ruta):
    with open(ruta, encoding="cp1252", newline="") as f:
        return [Retencion(utiles.fecha(r["Fecha"]), r["Nro Certificado"],
                          utiles.cuit(r["CUIT Retenido"]), r["Impuesto"],
                          utiles.importe(r["Base Imponible"]),
                          utiles.importe(r["Importe Retenido"]),
                          r["Comprobantes"].replace("FA ", "").strip())
                for r in csv.DictReader(f, delimiter=";")]


def ejecutar(contexto) -> Resultado:
    carpeta, errores = contexto["carpeta_datos"], []
    wb = openpyxl.load_workbook(carpeta / "libro_compras.xlsx")
    libro, total = leer_libro(wb["Noviembre"])
    suma = sum((r.total for r in libro), CERO)
    if suma != total:
        errores.append(f"las filas del libro suman {suma} y el total impreso es {total}")
    cotizaciones = {r[0].date(): Decimal(str(r[2])) for r in
                    wb["Cotizaciones"].iter_rows(min_row=4, values_only=True) if r[0]}
    proveedores = {utiles.cuit(r[0]): {"nombre": r[1], "moneda": r[3], "alias": r[4] or ""}
                   for r in wb["Proveedores"].iter_rows(min_row=2, values_only=True) if r[0]}
    banco = openpyxl.load_workbook(carpeta / "banco" / "extracto_bancario.xlsx")
    movimientos = (leer_banco_ars(banco["Cuenta Corriente ARS"], errores)
                   + leer_banco_usd(banco["Caja de Ahorro USD"], errores))
    datos = {
        "libro": libro, "pendientes": leer_pendientes(wb["Pendientes Octubre"]),
        "cotizaciones": cotizaciones, "proveedores": proveedores, "movimientos": movimientos,
        "retenciones": leer_retenciones(carpeta / "retenciones_practicadas.csv")}
    return Resultado(
        datos, f"{len(libro)} registros del libro, {len(datos['pendientes'])} pendientes de "
        f"octubre, {len(movimientos)} movimientos bancarios, "
        f"{len(datos['retenciones'])} retenciones",
        [f"Libro fila {r.fila}: {a}" for r in libro for a in r.avisos], errores)
