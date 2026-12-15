import json
import re
from collections import Counter, defaultdict
from dataclasses import asdict
from decimal import Decimal
from itertools import combinations

from nucleo import config
from nucleo.modelos import Cancelacion, Deuda, Estado, Hallazgo, Pago
from nucleo.orquestador import Resultado
from nucleo.utiles import sin_acentos
from skills.conciliar_libro.skill import cotizacion, numero, pesos

CERO = Decimal("0")
CENTAVO = Decimal("0.01")
REDONDEO = Decimal(config.REDONDEO_PAGO)
MAX_FACTURAS_POR_PAGO = 5

OTROS_EGRESOS = [
    ("Sueldos", r"^PAGO HABERES"),
    ("Impuestos AFIP", r"^AFIP VEP"),
    ("Percepciones IIBB SIRCREB", r"^PERCEPCION IIBB"),
    ("Impuesto a los débitos y créditos", r"^IMP\. LEY 25413"),
    ("Comisiones bancarias e IVA", r"^COMISION|^IVA 21%"),
    ("Plazo fijo", r"^PLAZO FIJO"),
    ("Servicios con débito automático", r"^DEB\. AUT"),
]


# --- deuda -----------------------------------------------------------------

def armar_deudas(ctx):
    nombre = lambda cuit, otro: ctx["proveedores"].get(cuit, {}).get("nombre", otro)
    deudas, notas_credito = [], []
    for p in ctx["pendientes"]:
        nota = f"Tenía {pesos(p.pagado)} pagados a cuenta" if p.pagado else ""
        deudas.append(Deuda("OCTUBRE", nombre(p.cuit, p.proveedor), p.cuit, p.tipo, p.numero,
                            p.fecha, "ARS", p.saldo, nota=nota))
    for x in ctx["cruces_libro"]:
        r, c = x.registro, x.comprobante
        if x.estado == "DUPLICADO_EN_LIBRO":
            continue
        if c is None:
            d = Deuda("NOVIEMBRE", nombre(r.cuit, r.proveedor), r.cuit, r.tipo, r.numero, r.fecha,
                      "ARS", r.total, neto=r.neto,
                      nota="Importe según el libro: " + x.estado.replace("_", " ").lower())
        else:
            # La deuda sale del comprobante. Si está mal sumado, de sus componentes.
            suma = c.neto + c.no_gravado + c.iva + c.percepciones
            total = suma if abs(suma - c.total) > Decimal(config.TOLERANCIA) else c.total
            d = Deuda("NOVIEMBRE", nombre(x.cuit, c.emisor), x.cuit, c.tipo, c.numero, c.fecha,
                      c.moneda, total, neto=c.neto)
            if total != c.total:
                d.nota = f"El comprobante dice {pesos(c.total)}, mal sumado"
            if x.estado == "NO_REGISTRADO":
                d.nota = "No está en el libro de compras"
            if c.moneda == "EUR":         # se registró y se paga en pesos
                d.moneda, d.total, d.nota = "ARS", x.en_pesos["total"], f"EUR {numero(c.total)}"
            elif c.moneda != "ARS":
                d.tc = x.en_pesos["total"] / c.total
        if d.tipo.startswith("NC"):
            d.total = -abs(d.total)
            notas_credito.append((d, c.asociado if c else ""))
        deudas.append(d)
    for c in ctx["comprobantes"]:
        if c.estado == Estado.FUERA_DE_PERIODO and c.fecha > config.FECHA_CORTE:
            deudas.append(Deuda("DICIEMBRE", nombre(c.cuit_emisor, c.emisor), c.cuit_emisor,
                                c.tipo, c.numero, c.fecha, c.moneda, c.total, neto=c.neto,
                                nota="Posterior al cierre"))
    return deudas, notas_credito


def aplicar_notas_credito(deudas, notas):
    sin_factura = []
    for nc, asociada in notas:
        f = [d for d in deudas if d.cuit == nc.cuit and d.numero == asociada
             and d.tipo[0] == "F"]
        if len(f) != 1:
            sin_factura.append(nc)
            continue
        f[0].cancelaciones.append(Cancelacion(
            nc.fecha, "NOTA DE CREDITO", -nc.total, f"{nc.tipo} {nc.numero}"))
        nc.cancelaciones.append(Cancelacion(
            nc.fecha, "NOTA DE CREDITO", nc.total, f"Aplicada a {f[0].tipo} {f[0].numero}"))
    return sin_factura


def aplicar_retenciones(deudas, retenciones):
    """Devuelve (asignadas por la base, sin asignar)."""
    deducidas, sin_asignar = [], []
    for r in retenciones:
        propias = [d for d in deudas if d.cuit == r.cuit and d.tipo[0] == "F"]
        f = [d for d in propias if d.numero == r.comprobante]
        if not r.comprobante:
            f = [d for d in propias if d.neto == r.base]
        if len(f) != 1:
            sin_asignar.append(r)
            continue
        if not r.comprobante:
            deducidas.append((r, f[0]))
        f[0].cancelaciones.append(Cancelacion(
            r.fecha, "RETENCION", r.importe, f"{r.impuesto}, cert. {r.certificado}"))
    return deducidas, sin_asignar


# --- identificación de los débitos ------------------------------------------

def _limpio(t):
    return re.sub(r"\s+", " ", sin_acentos(t).upper()).strip()


def nombres_conocidos(ctx):
    """El banco recorta el nombre corto del libro: se buscan todas las variantes."""
    n = {(_limpio(v["nombre"]), cuit) for cuit, v in ctx["proveedores"].items()}
    n |= {(_limpio(r.proveedor), r.cuit) for r in ctx["pendientes"] + ctx["libro"]
          if r.cuit in ctx["proveedores"]}
    return n


def identificar(m, proveedores, nombres):
    """(cuit, forma). El CUIT se devuelve aunque no sea de un proveedor."""
    if x := re.search(r"CUIT (\d{11})", m.concepto):
        return x[1], "CUIT"
    if x := re.match(r"PAGO PROVEEDORES (\S+)", m.concepto):
        cuits = [k for k, v in proveedores.items() if v["alias"] == x[1]]
        return (cuits[0], "alias") if len(cuits) == 1 else ("", "")
    if x := re.match(r"(?:TRANSF\. ENVIADA A|DEB\. TRANSF|TRANSF\. EXTERIOR/LOCAL USD) (.+?)"
                     r"(?: OP-\d+)?$", m.concepto):
        corto = _limpio(x[1])
        cuits = {c for n, c in nombres if n.startswith(corto)}
        if len(corto) >= 6 and len(cuits) == 1:
            return cuits.pop(), "nombre"
    return "", ""


def separar(movimientos, proveedores, nombres):
    pagos, otros, errores = [], defaultdict(list), []
    for m in movimientos:
        if m.importe >= 0:
            continue
        rubro = next((n for n, patron in OTROS_EGRESOS if re.search(patron, m.concepto)), None)
        if rubro:
            otros[rubro].append(m)
            continue
        cuit, _ = identificar(m, proveedores, nombres)
        p = Pago(m, cuit, proveedores.get(cuit, {}).get("nombre", ""))
        if cuit not in proveedores:
            p.estado = "SIN_IDENTIFICAR"
        pagos.append(p)
    por_operacion = {p.movimiento.operacion: p for p in pagos if p.movimiento.operacion}
    devoluciones = []
    for m in movimientos:
        if m.importe > 0 and m.concepto.startswith("DEVOLUCION"):
            x = re.search(r"OP (\d+)", m.concepto)
            p = por_operacion.get(x[1]) if x else None
            if p is None or p.importe != m.importe:
                errores.append(f"devolución sin su transferencia (banco, fila {m.fila})")
                continue
            p.estado, p.criterio = "RECHAZADO", f"Devuelto el {m.fecha:%d/%m/%Y}"
            devoluciones.append((p, m))
    return pagos, otros, devoluciones, errores


# --- asignación --------------------------------------------------------------

def _saldo(d, fecha):
    """Saldo que se veía ese día: sin las notas de crédito ni retenciones posteriores."""
    posteriores = sum((c.importe for c in d.cancelaciones
                       if c.medio in ("NOTA DE CREDITO", "RETENCION") and c.fecha > fecha), CERO)
    return d.saldo() + posteriores


def _abiertas(deudas, p):
    return [d for d in deudas if d.cuit == p.cuit and d.moneda == p.movimiento.cuenta
            and d.tipo[0] != "R" and abs(_saldo(d, p.movimiento.fecha)) > CENTAVO]


def _combinaciones(p, abiertas):
    """Combinaciones más chicas que dan el importe. Más de una: hay ambigüedad."""
    f = p.movimiento.fecha
    for n in range(2, min(len(abiertas), MAX_FACTURAS_POR_PAGO) + 1):
        for margen in (CENTAVO, REDONDEO):
            hay = [c for c in combinations(abiertas, n)
                   if abs(sum(_saldo(d, f) for d in c) - p.importe) <= margen]
            if hay:
                return hay
    return []


def asignar(pagos, deudas):
    ambiguos = {}

    def libres():
        return [p for p in pagos if not p.estado]

    def referida(p, abiertas):
        x = re.search(r"FC (\d{4}-\d{8})", p.movimiento.referencia)
        return [d for d in abiertas if x and d.numero == x[1] and d.tipo[0] == "F"]

    def exacta(p, opciones):
        f = p.movimiento.fecha
        for margen in (CENTAVO, REDONDEO):
            hay = [d for d in opciones if abs(_saldo(d, f) - p.importe) <= margen]
            if hay:
                return hay
        return []

    def vuelta():
        """Un intento por criterio. Corta en la primera asignación y se empieza de
        nuevo, para que el criterio más seguro siempre tenga prioridad."""
        for p in libres():
            hay = exacta(p, referida(p, _abiertas(deudas, p)))
            if len(hay) == 1:
                return _aplicar(p, hay, "Referencia e importe")
        for p in libres():
            hay = exacta(p, _abiertas(deudas, p))
            if len(hay) == 1:
                return _aplicar(p, hay, "Proveedor e importe")
            if hay:
                ambiguos[p.movimiento.fila] = (p, [[d] for d in hay])
        for p in libres():
            hay = _combinaciones(p, _abiertas(deudas, p))
            if len(hay) == 1:
                return _aplicar(p, hay[0], "Suma de varias facturas")
            if hay:
                ambiguos[p.movimiento.fila] = (p, hay)
        for p in libres():
            hay = [d for d in referida(p, _abiertas(deudas, p))
                   if _saldo(d, p.movimiento.fecha) > p.importe]
            if len(hay) == 1:
                return _aplicar(p, hay, "Pago parcial, por referencia", True)
        return False

    while vuelta():
        pass
    for p in [p for p in pagos if p.movimiento.concepto.startswith("CHEQUE")]:
        hay = [d for d in deudas if d.moneda == "ARS"
               and abs(_saldo(d, p.movimiento.fecha) - p.importe) <= CENTAVO]
        if len(hay) == 1:
            p.cuit, p.proveedor = hay[0].cuit, hay[0].proveedor
            _aplicar(p, hay, "Cheque: solo por importe")
    for p in libres():
        gemelo = next((q for q in pagos if q is not p and q.estado == "ASIGNADO"
                       and (q.cuit, q.importe) == (p.cuit, p.importe)), None)
        if gemelo:
            p.estado, p.deudas = "POSIBLE_DUPLICADO", list(gemelo.deudas)
            p.criterio = f"Igual al pago del {gemelo.movimiento.fecha:%d/%m/%Y}"
        else:
            p.estado = "SIN_ASIGNAR"
    return [v for f, v in ambiguos.items() if v[0].estado == "SIN_ASIGNAR"]


def _aplicar(p, deudas, criterio, parcial=False):
    fecha = p.movimiento.fecha
    resto = p.importe
    for i, d in enumerate(deudas):
        ultimo = i == len(deudas) - 1
        usado = resto if ultimo else _saldo(d, fecha)
        sobra = _saldo(d, fecha) - usado
        d.cancelaciones.append(Cancelacion(fecha, "PAGO", usado, p.movimiento.concepto,
                                           p.movimiento.fila))
        if ultimo and sobra and not parcial:
            d.cancelaciones.append(Cancelacion(fecha, "REDONDEO", sobra,
                                               "Diferencia de redondeo en el pago"))
        resto -= usado
    p.estado, p.criterio, p.deudas = "ASIGNADO", criterio, list(deudas)
    return True


# --- resultado ----------------------------------------------------------------

def ejecutar(contexto) -> Resultado:
    proveedores, movimientos = contexto["proveedores"], contexto["movimientos"]
    deudas, notas = armar_deudas(contexto)
    nc_sueltas = aplicar_notas_credito(deudas, notas)
    ret_deducidas, ret_sueltas = aplicar_retenciones(deudas, contexto["retenciones"])
    pagos, otros, devoluciones, errores = separar(
        movimientos, proveedores, nombres_conocidos(contexto))
    ambiguos = asignar(pagos, deudas)
    hallazgos = []

    def anotar(severidad, categoria, proveedor, comprobante, detalle, accion, importe=None):
        hallazgos.append(Hallazgo(severidad, categoria, proveedor or "Desconocido", comprobante,
                                  detalle, accion, importe=importe))

    def ids(ds):
        return ", ".join(f"{d.tipo} {d.numero}" for d in ds)

    filas_ambiguas = {p.movimiento.fila for p, _ in ambiguos}
    for p in pagos:
        m = p.movimiento
        que = f"{m.concepto}, {m.fecha:%d/%m/%Y}, {pesos(p.importe)} (banco, fila {m.fila})"
        if p.estado == "POSIBLE_DUPLICADO":
            anotar("ALTA", "Posible pago duplicado", p.proveedor, ids(p.deudas),
                   f"{que}. {p.criterio}",
                   "Confirmar con el proveedor y pedir la devolución o tomarlo a cuenta", p.importe)
        elif p.estado == "SIN_IDENTIFICAR":
            anotar("ALTA", "Pago sin identificar", "", "",
                   que + (". El CUIT no es de ningún proveedor registrado" if p.cuit else ""),
                   "Averiguar a quién se pagó y por qué concepto", p.importe)
        elif p.estado == "SIN_ASIGNAR" and m.fila not in filas_ambiguas:
            anotar("ALTA", "Pago sin asignar", p.proveedor, "", que,
                   "Averiguar qué factura cancela", p.importe)
        elif p.criterio.startswith("Cheque"):
            anotar("MEDIA", "Cheque asignado por importe", p.proveedor, ids(p.deudas), que,
                   "Verificar el beneficiario en la chequera: el banco no lo informa", p.importe)
        for d in p.deudas if p.estado == "ASIGNADO" else []:
            if d.fecha > m.fecha:
                anotar("MEDIA", "Pago anterior a la factura", p.proveedor, ids([d]),
                       f"{que}. La factura es del {d.fecha:%d/%m/%Y}",
                       "Confirmar que fue un anticipo", p.importe)
    for p, opciones in ambiguos:
        anotar("ALTA", "Varias facturas posibles", p.proveedor, "",
               f"Pago de {pesos(p.importe)} (banco, fila {p.movimiento.fila}): "
               + " o ".join(ids(o) for o in opciones), "Elegir qué facturas cancela", p.importe)
    for p, m in devoluciones:
        despues = p.movimiento.fecha <= config.FECHA_CORTE < m.fecha
        factura = [d for d in deudas if d.cuit == p.cuit and d.total == p.importe]
        anotar("ALTA" if despues else "MEDIA", "Transferencia rechazada", p.proveedor,
               ids(factura) if len(factura) == 1 else "",
               f"{pesos(p.importe)} salió el {p.movimiento.fecha:%d/%m/%Y} y volvió el "
               f"{m.fecha:%d/%m/%Y}", "La deuda seguía pendiente al corte, aunque el banco muestre "
               "el débito" if despues else "No se toma como pago", p.importe)
    for r, d in ret_deducidas:
        anotar("BAJA", "Retención sin comprobante indicado", d.proveedor, ids([d]),
               f"Certificado {r.certificado}: se asignó porque su base es igual al neto",
               "Completar el comprobante en el certificado", r.importe)
    for r in ret_sueltas:
        anotar("ALTA", "Retención sin asignar", proveedores.get(r.cuit, {}).get("nombre"), "",
               f"Certificado {r.certificado} por {pesos(r.importe)}", "Averiguar a qué factura corresponde",
               r.importe)
    for nc in nc_sueltas:
        anotar("MEDIA", "Nota de crédito sin factura", nc.proveedor, ids([nc]),
               f"{pesos(-nc.total)} sin aplicar", "Indicar a qué factura corresponde", -nc.total)
    for x in contexto["cruces_libro"]:
        if x.estado == "SIN_COMPROBANTE":
            d = next(d for d in deudas if (d.cuit, d.numero) == (x.cuit, x.registro.numero))
            if any(c.medio == "PAGO" for c in d.cancelaciones):
                anotar("ALTA", "Pagada sin comprobante", d.proveedor, ids([d]),
                       f"Se pagaron {pesos(d.total)} sin tener la factura",
                       f"Pedir el comprobante al proveedor. Si no aparece, quitar del libro el IVA "
                       f"de {pesos(x.registro.iva)}", d.total)
    for d in deudas:
        if d.tipo[0] == "F" and d.saldo() < -CENTAVO:
            anotar("ALTA", "Saldo a favor", d.proveedor, ids([d]),
                   f"Se pagó completa y después llegó una nota de crédito: quedan "
                   f"{pesos(d.en_pesos(-d.saldo()))} a favor",
                   "Pedir la devolución o descontarlo del próximo pago",
                   d.en_pesos(-d.saldo()))
        if d.moneda == "USD":
            for c in [c for c in d.cancelaciones if c.medio == "PAGO"]:
                _, tc = cotizacion(c.fecha, contexto["cotizaciones"])
                dif = (c.importe * (tc - d.tc)).quantize(CENTAVO)
                anotar("BAJA", "Diferencia de cambio", d.proveedor, ids([d]),
                       f"USD {numero(c.importe)}: registrada a {numero(d.tc)} y pagada el "
                       f"{c.fecha:%d/%m/%Y} a {numero(tc)} (BNA vendedor). "
                       f"{'Pérdida' if dif > 0 else 'Ganancia'} de {pesos(abs(dif))}",
                       "Registrar la diferencia de cambio", abs(dif))

    # Controles
    egresos = sum((m.importe for m in movimientos if m.importe < 0), CERO)
    clasificado = -sum((p.importe for p in pagos), CERO) + sum(
        (m.importe for ms in otros.values() for m in ms), CERO)
    if egresos != clasificado:
        errores.append(f"los débitos suman {egresos} y lo clasificado {clasificado}")
    aplicado = defaultdict(lambda: CERO)
    for d in deudas:
        for c in d.cancelaciones:
            if c.medio == "PAGO":
                aplicado[(d.moneda, c.fila_banco)] += c.importe
    for p in pagos:
        esperado = p.importe if p.estado == "ASIGNADO" else CERO
        if aplicado[(p.movimiento.cuenta, p.movimiento.fila)] != esperado:
            errores.append(f"el pago de la fila {p.movimiento.fila} no coincide con lo aplicado")

    orden = {"ALTA": 0, "MEDIA": 1, "BAJA": 2}
    hallazgos.sort(key=lambda h: (orden[h.severidad], h.categoria, h.proveedor))
    del_cierre = [d for d in deudas if d.origen != "DICIEMBRE"]

    def pendiente(hasta):
        return sum((max(d.en_pesos(d.saldo(hasta)), CERO) for d in del_cierre), CERO)

    corte, final = pendiente(config.FECHA_CORTE), pendiente(None)
    (config.SALIDA / "conciliacion_pagos.json").write_text(json.dumps({
        "pendiente_al_corte": corte, "pendiente_final": final,
        "deudas": [asdict(d) | {"saldo_corte": d.saldo(config.FECHA_CORTE),
                                "saldo_final": d.saldo()} for d in deudas],
        "pagos": [{"fecha": p.movimiento.fecha, "cuenta": p.movimiento.cuenta,
                   "fila": p.movimiento.fila, "concepto": p.movimiento.concepto,
                   "importe": p.importe, "proveedor": p.proveedor, "estado": p.estado,
                   "criterio": p.criterio, "facturas": ids(p.deudas)} for p in pagos],
        "otros_egresos": {k: -sum(m.importe for m in v if m.cuenta == "ARS")
                          for k, v in otros.items()},
        "hallazgos": [asdict(h) for h in hallazgos]},
        ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    conteo = Counter(p.estado for p in pagos)
    return Resultado(
        {"deudas": deudas, "pagos": pagos, "otros_egresos": dict(otros),
         "hallazgos_pagos": hallazgos},
        ", ".join(f"{n} {e}" for e, n in conteo.most_common())
        + f"; pendiente al {config.FECHA_CORTE:%d/%m}: {pesos(corte)}, al final: {pesos(final)}",
        [f"[{h.severidad}] {h.categoria} - {h.proveedor} {h.comprobante}: {h.detalle}"
         for h in hallazgos if h.severidad != "BAJA"], errores)
