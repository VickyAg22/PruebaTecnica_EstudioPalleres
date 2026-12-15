from collections import Counter
from datetime import date, datetime
from decimal import Decimal

import xlsxwriter
from xlsxwriter.utility import xl_col_to_name, xl_rowcol_to_cell

from nucleo import config
from nucleo.modelos import Estado
from nucleo.orquestador import Resultado
from skills.conciliar_libro.skill import numero

CERO = Decimal("0")
CORTE = config.FECHA_CORTE
MESES = ("enero febrero marzo abril mayo junio julio agosto septiembre octubre "
         "noviembre diciembre").split()
IMPORTES = ("neto", "no_gravado", "iva", "percepciones", "total")
AZUL, GRIS, AMARILLO = "#1F3864", "#F2F2F2", "#FFF9DB"
PESOS = '#,##0.00;[Red]-#,##0.00;"-"'

RESULTADOS = {
    "COINCIDE": "Coincide", "CON_DIFERENCIAS": "Con observaciones",
    "DUPLICADO_EN_LIBRO": "Registrado dos veces", "SIN_COMPROBANTE": "Sin comprobante",
    "COMPROBANTE_ILEGIBLE": "Comprobante ilegible", "VARIOS_POSIBLES": "Varios posibles",
    "NO_REGISTRADO": "No está en el libro"}
ESTADOS_PAGO = {
    "ASIGNADO": "Asignado", "RECHAZADO": "Rechazado y devuelto",
    "POSIBLE_DUPLICADO": "Posible duplicado", "SIN_ASIGNAR": "Sin asignar",
    "SIN_IDENTIFICAR": "Sin identificar"}
FUERA_DEL_LIBRO = {
    Estado.AJENO: "De otra empresa", Estado.NO_FISCAL: "Remito", Estado.DUPLICADO: "Copia repetida",
    Estado.ILEGIBLE: "Ilegible", Estado.FUERA_DE_PERIODO: "De otro mes"}


def f_cuit(c):
    return f"{c[:2]}-{c[2:10]}-{c[10]}" if len(c) == 11 else c


class Libro:
    """Ayudas de escritura. Cada fórmula se guarda con su valor ya calculado."""

    def __init__(self, ruta):
        self.wb = xlsxwriter.Workbook(str(ruta))
        self.wb.set_calc_mode("auto")
        self._formatos = {}

    def f(self, **k):
        clave = tuple(sorted(k.items()))
        if clave not in self._formatos:
            self._formatos[clave] = self.wb.add_format(
                {"font_name": "Arial", "font_size": 10, "valign": "top", **k})
        return self._formatos[clave]

    def hoja(self, nombre, titulo, ayuda, anchos):
        h = self.wb.add_worksheet(nombre)
        h.hide_gridlines(2)
        for i, a in enumerate(anchos):
            h.set_column(i, i, a, self.f())
        h.write(0, 0, titulo, self.f(bold=True, font_size=14, font_color=AZUL))
        h.write(1, 0, ayuda, self.f(font_color="#595959"))
        h.set_landscape()
        h.set_paper(9)
        h.fit_to_pages(1, 0)
        return h

    def encabezado(self, h, fila, titulos, col=0):
        h.set_row(fila, 30)
        for i, t in enumerate(titulos):
            h.write(fila, col + i, t, self.f(bold=True, font_color="white", bg_color=AZUL,
                                             text_wrap=True, valign="vcenter", border=1, indent=1,
                                             border_color="#BFBFBF"))

    def celda(self, h, fila, col, v, **k):
        k = {"bottom": 1, "bottom_color": "#D9D9D9", **k}
        if isinstance(v, tuple):                         # (fórmula, valor)
            h.write_formula(fila, col, v[0], self.f(num_format=PESOS, **k), float(v[1]))
        elif isinstance(v, Decimal):
            h.write_number(fila, col, float(v), self.f(num_format=PESOS, **k))
        elif isinstance(v, date):
            h.write_datetime(fila, col, datetime(v.year, v.month, v.day),
                             self.f(num_format="dd/mm/yyyy", align="left", **k))
        elif v is None or v == "":
            h.write_blank(fila, col, None, self.f(**k))
        elif isinstance(v, int):
            h.write_number(fila, col, v, self.f(align="left", **k))
        else:
            h.write_string(fila, col, str(v), self.f(indent=1, **k))


def rango(hoja, col, desde, hasta):
    c = xl_col_to_name(col)
    return f"'{hoja}'!${c}${desde + 1}:${c}${hasta + 1}"


# --- hojas de detalle ------------------------------------------------------------

def hoja_revisar(x, hallazgos):
    h = x.hoja("Para revisar", "Puntos para revisar",
               "Ordenados por prioridad. Completá las columnas amarillas a medida que los resuelvas.",
               [6, 11, 10, 30, 42, 21, 60, 17, 48, 36, 13, 30])
    x.encabezado(h, 3, ["N°", "Prioridad", "Área", "Tema", "Proveedor", "Comprobante", "Detalle",
                        "Importe en juego ($)", "Qué hacer", "Dónde verlo", "Estado", "Comentario"])
    color = {"ALTA": "#F8CBAD", "MEDIA": "#FFE699", "BAJA": "#E2EFDA"}
    for n, (area, i) in enumerate(hallazgos, 1):
        fila = 3 + n
        donde = "; ".join(p for p in (f"Libro, fila {i.fila_libro}" if i.fila_libro else "",
                                      i.archivo) if p) or "Hoja Pagos"
        for c, v in enumerate([n, i.severidad.capitalize(), area, i.categoria, i.proveedor,
                               i.comprobante, i.detalle, i.importe, i.accion, donde]):
            x.celda(h, fila, c, v, **({"bg_color": color[i.severidad]} if c == 1 else
                                      {"text_wrap": True} if c >= 3 and c != 7 else {}))
        x.celda(h, fila, 10, "Pendiente", bg_color=AMARILLO)
        x.celda(h, fila, 11, "", bg_color=AMARILLO, text_wrap=True)
        largo = max(len(i.detalle) / 56, len(i.accion) / 44, len(i.proveedor) / 32, len(donde) / 28)
        h.set_row(fila, 13.5 * (int(largo) + 1) + 3)
    ultima = 3 + len(hallazgos)
    h.data_validation(4, 10, ultima, 10, {"validate": "list",
                                          "source": ["Pendiente", "En curso", "Resuelto"]})
    h.autofilter(3, 0, ultima, 11)
    h.freeze_panes(4, 0)
    return 4, ultima


def hoja_libro(x, ctx, hallazgos):
    h = x.hoja("Libro vs comprobantes", "Libro de compras contra comprobantes recibidos",
               "Importes en pesos. Las notas de crédito van en negativo. Diferencia = comprobante − libro.",
               [9, 12, 10, 17, 16, 42] + [16] * 5 + [16] * 5 + [16, 23, 34, 44])
    fila0 = 5
    h.merge_range(4, 6, 4, 10, "Según el libro", x.f(bold=True, align="center", bg_color="#D9E2F3"))
    h.merge_range(4, 11, 4, 15, "Según el comprobante",
                  x.f(bold=True, align="center", bg_color="#E2EFDA"))
    x.encabezado(h, fila0, ["Fila del libro", "Fecha", "Tipo", "Número", "CUIT", "Proveedor"]
                 + ["Neto", "No gravado", "IVA", "Percepciones", "Total"] * 2
                 + ["Diferencia en el total", "Resultado", "Observación", "Archivo"])
    cruces = sorted(ctx["cruces_libro"], key=lambda c: c.registro.fila if c.registro else 9999)
    desde, hasta = fila0 + 1, fila0 + len(cruces)
    sumas = [CERO] * 10
    for n, c in enumerate(cruces):
        fila, r, k = desde + n, c.registro, c.comprobante
        base = k or r
        obs = "; ".join(i.categoria for i in hallazgos if
                        (r and i.fila_libro == r.fila) or
                        (not r and k and i.archivo == k.archivo))
        datos = [r.fila if r else "", base.fecha, base.tipo, base.numero, f_cuit(c.cuit),
                 nombre_de(ctx, c.cuit, r.proveedor if r else k.emisor)]
        libro = [getattr(r, i) if r else None for i in IMPORTES]
        comp = [c.en_pesos[i] if c.en_pesos else None for i in IMPORTES]
        sumas = [a + (b or CERO) for a, b in zip(sumas, libro + comp)]
        pinta = {} if c.estado == "COINCIDE" else {"bg_color": "#FFF2CC"}
        dif = None
        if k:
            dif = (f"=ROUND({xl_rowcol_to_cell(fila, 15)}-{xl_rowcol_to_cell(fila, 10)},2)",
                   comp[4] - (libro[4] or CERO))
        for i, v in enumerate(datos + libro + comp + [dif, RESULTADOS[c.estado], obs,
                                                      k.archivo if k else ""]):
            x.celda(h, fila, i, v, **pinta)
    h.write(3, 5, "Suma de lo visible (cambia con el filtro)", x.f(bold=True))
    for i, s in enumerate(sumas):
        a, b = xl_rowcol_to_cell(desde, 6 + i), xl_rowcol_to_cell(hasta, 6 + i)
        h.write_formula(3, 6 + i, f"=SUBTOTAL(109,{a}:{b})",
                        x.f(bold=True, num_format=PESOS, bg_color=GRIS), float(s))
    h.autofilter(fila0, 0, hasta, 19)
    h.freeze_panes(fila0 + 1, 6)

    # Archivos recibidos que no van al libro del mes
    usados = {id(c.comprobante) for c in cruces}
    resto = [c for c in ctx["comprobantes"] if id(c) not in usados]
    fila = hasta + 3
    h.write(fila, 0, "Archivos recibidos que no van al libro de este mes",
            x.f(bold=True, font_size=12, font_color=AZUL))
    x.encabezado(h, fila + 1, ["", "Fecha", "Tipo", "Número", "CUIT", "Proveedor", "Motivo"])
    for n, c in enumerate(resto, fila + 2):
        for i, v in enumerate(["", c.fecha, c.tipo, c.numero, f_cuit(c.cuit_emisor), c.emisor,
                               FUERA_DEL_LIBRO.get(c.estado, c.estado.value)]):
            x.celda(h, n, i, v)
        x.celda(h, n, 7, f"{c.archivo}. " + "; ".join(c.avisos), bottom=0)
    return desde, hasta, sumas


def nombre_de(ctx, cuit, otro):
    return ctx["proveedores"].get(cuit, {}).get("nombre", otro)


def hoja_ajustes(x, ajustes):
    h = x.hoja("Ajustes", "Ajustes propuestos al libro de compras",
               "Importes que hay que sumar al libro. Si confirmás uno, pasalo a Firme: el Resumen "
               "se actualiza solo.",
               [42, 16, 21, 36, 18, 18, 18, 18, 18, 14, 12])
    x.encabezado(h, 3, ["Proveedor", "CUIT", "Comprobante", "Motivo", "Neto", "No gravado", "IVA",
                        "Percepciones", "Total", "Estado", "Fila del libro"])
    for n, a in enumerate(ajustes, 4):
        for i, v in enumerate([a.proveedor, f_cuit(a.cuit), a.comprobante, a.motivo]
                              + [getattr(a, k) for k in IMPORTES]):
            x.celda(h, n, i, v)
        x.celda(h, n, 9, "A confirmar" if a.a_confirmar else "Firme", bg_color=AMARILLO)
        x.celda(h, n, 10, a.fila_libro or "No está")
    ultima = 3 + max(len(ajustes), 1)
    h.data_validation(4, 9, ultima, 9, {"validate": "list", "source": ["Firme", "A confirmar"]})
    h.freeze_panes(4, 0)
    return 4, ultima


def hoja_pagos(x, ctx):
    h = x.hoja("Pagos", "Pagos a proveedores según el banco",
               "Cada importe está en la moneda de su cuenta. La fila es la del extracto bancario.",
               [12, 9, 8, 54, 20, 18, 42, 23, 30, 60])
    x.encabezado(h, 3, ["Fecha", "Cuenta", "Fila", "Concepto del banco", "Referencia", "Importe",
                        "Proveedor", "Estado", "Cómo se asignó", "Facturas que cancela"])
    pagos = sorted(ctx["pagos"], key=lambda p: (p.movimiento.fecha, p.movimiento.fila))
    for n, p in enumerate(pagos, 4):
        m = p.movimiento
        pinta = {} if p.estado == "ASIGNADO" else {"bg_color": "#FFF2CC"}
        facturas = ", ".join(f"{d.tipo} {d.numero}" for d in p.deudas)
        for i, v in enumerate([m.fecha, m.cuenta, m.fila, m.concepto, m.referencia, p.importe,
                               p.proveedor or "Desconocido", ESTADOS_PAGO[p.estado],
                               p.criterio, facturas]):
            x.celda(h, n, i, v, **pinta)
    desde, hasta = 4, 3 + len(pagos)
    h.autofilter(3, 0, hasta, 9)
    h.freeze_panes(4, 0)

    fila = hasta + 3
    h.write(fila, 3, "Control: todos los débitos de la cuenta en pesos",
            x.f(bold=True, font_size=12, font_color=AZUL))
    x.encabezado(h, fila + 1, ["Concepto", "", "Importe"], 3)
    proveedores = sum((p.importe for p in pagos if p.movimiento.cuenta == "ARS"), CERO)
    renglones = [("Pagos a proveedores y sin identificar",
                  (f"=SUMIFS({rango('Pagos', 5, desde, hasta)},{rango('Pagos', 1, desde, hasta)},"
                   '"ARS")', proveedores))]
    otros = CERO
    for rubro, ms in sorted(ctx["otros_egresos"].items()):
        s = -sum((m.importe for m in ms if m.cuenta == "ARS"), CERO)
        otros += s
        if s:
            renglones.append((rubro, s))
    inicio = fila + 2
    for n, (t, v) in enumerate(renglones, inicio):
        x.celda(h, n, 3, t)
        x.celda(h, n, 4, "")
        x.celda(h, n, 5, v)
    fin = inicio + len(renglones)
    debitos = -sum((m.importe for m in ctx["movimientos"]
                    if m.cuenta == "ARS" and m.importe < 0), CERO)
    total = proveedores + otros
    ref = lambda f: xl_rowcol_to_cell(f, 5)
    for n, (t, v) in enumerate([
            ("Total clasificado", (f"=SUM({ref(inicio)}:{ref(fin - 1)})", total)),
            ("Total de débitos del extracto", debitos),
            ("Diferencia (tiene que ser cero)",
             (f"=ROUND({ref(fin)}-{ref(fin + 1)},2)", total - debitos))], fin):
        x.celda(h, n, 3, t, bold=True, bg_color=GRIS)
        x.celda(h, n, 4, "", bg_color=GRIS)
        x.celda(h, n, 5, v, bold=True, bg_color=GRIS)
    return desde, hasta


def hoja_pendientes(x, ctx):
    h = x.hoja("Pendientes", f"Deuda con proveedores al {CORTE:%d/%m/%Y} y pagos posteriores",
               "Todo en pesos. Primero, lo que sigue sin pagar. Los pagos incluyen redondeos "
               "menores a $1. Las facturas de octubre parten del saldo al 31/10.",
               [27, 13, 42, 16, 22, 12, 17, 17, 17, 17, 18, 17, 17, 18, 46])
    h.merge_range(3, 7, 3, 9, f"Hasta el {CORTE:%d/%m}",
                  x.f(bold=True, align="center", bg_color="#D9E2F3"))
    h.merge_range(3, 11, 3, 12, "Después del cierre",
                  x.f(bold=True, align="center", bg_color="#E2EFDA"))
    x.encabezado(h, 4, ["Situación", "Origen", "Proveedor", "CUIT", "Comprobante", "Fecha", "Importe",
                        "Pagado", "Retenciones", "Notas de crédito", f"SALDO AL {CORTE:%d/%m}",
                        "Pagado", "Retenciones y NC", "SALDO AL 31/12", "Observación"])

    def suma(d, medios, antes):
        return d.en_pesos(sum((c.importe for c in d.cancelaciones if c.medio in medios
                               and (c.fecha <= CORTE) == antes), CERO))

    filas = []
    for d in ctx["deudas"]:
        if d.tipo.startswith("NC") and not d.saldo():
            continue                      # ya figura restada en su factura
        corte, final = d.en_pesos(d.saldo(CORTE)), d.en_pesos(d.saldo())
        if d.origen == "DICIEMBRE":
            orden, situacion = 4, "Posterior al cierre"
        elif final > 0:
            orden, situacion = 0, "Sin pagar"
            if d.cancelaciones:
                situacion = "Pagada en parte"
        elif final < 0:
            orden, situacion = 1, "Saldo a favor"
        elif corte:
            orden, situacion = 2, "Pagada después del cierre"
        else:
            orden, situacion = 3, "Saldada al cierre"
        filas.append((orden, d.proveedor, d.fecha, d, situacion, corte, final))
    filas.sort(key=lambda f: f[:3])
    colores = {0: "#F8CBAD", 1: "#DDEBF7", 2: "#FFF2CC", 3: "white", 4: "#EDEDED"}
    desde, hasta = 5, 4 + len(filas)
    for n, (orden, _, _, d, situacion, corte, final) in enumerate(filas, desde):
        c = lambda i: xl_rowcol_to_cell(n, i)
        nota = d.nota + (f"{'. ' if d.nota else ''}USD {numero(d.total)}, tipo de cambio {numero(d.tc)}"
                         if d.moneda == "USD" else "")
        valores = [situacion, d.origen.capitalize(), d.proveedor, f_cuit(d.cuit),
                   f"{d.tipo} {d.numero}", d.fecha, d.en_pesos(d.total),
                   suma(d, ("PAGO", "REDONDEO"), True), suma(d, ("RETENCION",), True),
                   suma(d, ("NOTA DE CREDITO",), True),
                   (f"=ROUND({c(6)}-{c(7)}-{c(8)}-{c(9)},2)", corte),
                   suma(d, ("PAGO", "REDONDEO"), False),
                   suma(d, ("RETENCION", "NOTA DE CREDITO"), False),
                   (f"=ROUND({c(10)}-{c(11)}-{c(12)},2)", final), nota]
        for i, v in enumerate(valores):
            x.celda(h, n, i, v, **({"bg_color": colores[orden]} if i == 0 else
                                   {"bold": True, "bg_color": GRIS} if i in (10, 13) else {}))
    h.autofilter(4, 0, hasta, 14)
    h.freeze_panes(5, 5)
    return desde, hasta, filas


# --- resumen -----------------------------------------------------------------------

def hoja_resumen(x, h, ctx, hallazgos, pos):
    mes = f"{MESES[CORTE.month - 1]} de {CORTE.year}"
    h.hide_gridlines(2)
    for i, a in enumerate([44, 21, 20, 27, 19, 20]):
        h.set_column(i, i, a, x.f())
    h.write(0, 0, f"Conciliación de compras y pagos: {mes}",
            x.f(bold=True, font_size=16, font_color=AZUL))
    h.write(1, 0, f"{config.EMPRESA}, CUIT {f_cuit(config.CUIT_EMPRESA)}. Importes en pesos. "
                  f"Fecha de corte: {CORTE:%d/%m/%Y}", x.f(font_color="#595959"))
    fila = 3

    def titulo(t):
        nonlocal fila
        h.write(fila, 0, t, x.f(bold=True, font_size=12, font_color=AZUL))
        fila += 1

    # 1. Libro
    titulo("1. Libro de compras")
    x.encabezado(h, fila, ["", "Neto gravado", "No gravado", "IVA", "Percepciones", "Total"])
    ld, lh, sumas = pos["libro"]
    ad, ah = pos["ajustes"]
    ajustes = ctx["ajustes_libro"]
    valor = lambda k, confirmar: sum((getattr(a, k) for a in ajustes
                                      if a.a_confirmar == confirmar), CERO)
    for n, (t, negrita) in enumerate([("Según el libro", False), ("Ajustes firmes", False),
                                      ("Libro corregido", True), ("Ajustes a confirmar", False)], 1):
        estilo = {"bold": True, "bg_color": GRIS} if negrita else {}
        x.celda(h, fila + n, 0, t, **estilo)
        for i, k in enumerate(IMPORTES, 1):
            c = xl_col_to_name(i)
            sumifs = (f"=SUMIFS({rango('Ajustes', 3 + i, ad, ah)},{rango('Ajustes', 9, ad, ah)},"
                      '"{}")')
            v = {1: (f"=SUM({rango('Libro vs comprobantes', 5 + i, ld, lh)})", sumas[i - 1]),
                 2: (sumifs.format("Firme"), valor(k, False)),
                 3: (f"={c}{fila + 2}+{c}{fila + 3}", sumas[i - 1] + valor(k, False)),
                 4: (sumifs.format("A confirmar"), valor(k, True))}[n]
            x.celda(h, fila + n, i, v, **estilo)
    fila += 6

    # 2. Deuda
    titulo("2. Deuda con proveedores")
    x.encabezado(h, fila, ["", f"Al {CORTE:%d/%m/%Y}", "Al 31/12/2026", "Cancelado en diciembre"])
    pd, ph, deudas = pos["pendientes"]
    org = rango("Pendientes", 1, pd, ph)
    def pendiente(col, signo, origen):
        sal = rango("Pendientes", col, pd, ph)
        i = 5 if col == 10 else 6
        v = sum((f[i] for f in deudas if f[3].origen == origen.upper()
                 and (f[i] > 0) == (signo == ">") and f[i]), CERO)
        return f'=SUMIFS({sal},{sal},"{signo}0",{org},"{origen}")', v
    primera = fila + 2
    for n, origen in enumerate(["Octubre", "Noviembre"], 1):
        x.celda(h, fila + n, 0, f"Facturas de {origen.lower()}")
        a, b = pendiente(10, ">", origen), pendiente(13, ">", origen)
        x.celda(h, fila + n, 1, a)
        x.celda(h, fila + n, 2, b)
        x.celda(h, fila + n, 3, (f"=B{fila + n + 1}-C{fila + n + 1}", a[1] - b[1]))
    estilo = {"bold": True, "bg_color": GRIS}
    x.celda(h, fila + 3, 0, "Total pendiente", **estilo)
    for c, v in (("B", [pendiente(10, ">", o)[1] for o in ("Octubre", "Noviembre")]),
                 ("C", [pendiente(13, ">", o)[1] for o in ("Octubre", "Noviembre")])):
        x.celda(h, fila + 3, "ABC".index(c), (f"=SUM({c}{primera}:{c}{primera + 1})", sum(v)), **estilo)
    t = [sum(pendiente(col, ">", o)[1] for o in ("Octubre", "Noviembre")) for col in (10, 13)]
    x.celda(h, fila + 3, 3, (f"=B{fila + 4}-C{fila + 4}", t[0] - t[1]), **estilo)
    x.celda(h, fila + 4, 0, "Saldos a nuestro favor (no restados)")
    for c, col in ((1, 10), (2, 13)):
        o, v = pendiente(col, "<", "Octubre"), pendiente(col, "<", "Noviembre")
        x.celda(h, fila + 4, c, ("=-(" + o[0][1:] + "+" + v[0][1:] + ")", -(o[1] + v[1])))
    x.celda(h, fila + 4, 3, "")
    fila += 6

    # 3. Revisión
    titulo("3. Puntos para revisar")
    x.encabezado(h, fila, ["Prioridad", "Cantidad", "Sin resolver"])
    rd, rh = pos["revisar"]
    pri, est = rango("Para revisar", 1, rd, rh), rango("Para revisar", 10, rd, rh)
    cuenta = Counter(i.severidad for _, i in hallazgos)
    entero = x.f(num_format="0", align="right", bottom=1, bottom_color="#D9D9D9")
    for n, s in enumerate(["Alta", "Media", "Baja"], 1):
        x.celda(h, fila + n, 0, s)
        h.write_formula(fila + n, 1, f'=COUNTIF({pri},A{fila + n + 1})', entero, cuenta[s.upper()])
        h.write_formula(fila + n, 2, f'=COUNTIFS({pri},A{fila + n + 1},{est},"<>Resuelto")',
                        entero, cuenta[s.upper()])
    fila += 5

    # 4. Lo primero
    titulo("4. Lo primero para resolver (prioridad alta)")
    x.encabezado(h, fila, ["Proveedor", "Comprobante", "Importe ($)", "Tema"])
    for n, (_, i) in enumerate([z for z in hallazgos if z[1].severidad == "ALTA"], fila + 1):
        for c, v in enumerate([i.proveedor, i.comprobante or "Ver Pagos", i.importe, i.categoria]):
            x.celda(h, n, c, v)
        fila = n
    fila += 2

    # 5. Criterios
    titulo("5. Criterios que se usaron")
    for t in [
        f"La deuda se mide al {CORTE:%d/%m}. Los pagos y retenciones de diciembre no la reducen: van aparte.",
        "Una transferencia rechazada no es un pago, aunque el débito figure en el banco antes del corte.",
        "La deuda sale del comprobante. Si no hay uno legible, se usa el importe del libro y se aclara.",
        "Dólares: tipo de cambio de la factura o, si no lo trae, BNA vendedor del último día hábil.",
        "Euros: no hay cotización en los datos. Se usó la anotada en el libro y queda para verificar.",
        "Los ajustes a confirmar no están incluidos en el libro corregido.",
        "Las celdas amarillas son para completar. El resto se calcula o viene de los archivos originales.",
    ]:
        h.write(fila, 0, "•  " + t, x.f())
        fila += 1
    h.set_landscape()
    h.set_paper(9)
    h.fit_to_pages(1, 0)


def juntar_hallazgos(ctx):
    """Une las dos listas. 'Sin comprobante' y 'Pagada sin comprobante' son el mismo problema."""
    pagadas = {(i.proveedor, i.comprobante): i for i in ctx["hallazgos_pagos"]
               if i.categoria == "Pagada sin comprobante"}
    juntos = []
    for i in ctx["hallazgos_libro"]:
        gemelo = pagadas.get((i.proveedor, i.comprobante))
        if i.categoria == "Sin comprobante" and gemelo:
            gemelo.fila_libro = i.fila_libro
        else:
            juntos.append(("Libro", i))
    juntos += [("Pagos", i) for i in ctx["hallazgos_pagos"]]
    orden = {"ALTA": 0, "MEDIA": 1, "BAJA": 2}
    return sorted(juntos, key=lambda z: (orden[z[1].severidad], -(z[1].importe or CERO)))


def ejecutar(contexto) -> Resultado:
    ruta = config.SALIDA / f"conciliacion_{MESES[CORTE.month - 1]}_{CORTE.year}.xlsx"
    hallazgos = juntar_hallazgos(contexto)
    x = Libro(ruta)
    resumen = x.wb.add_worksheet("Resumen")        # primera hoja; se completa al final
    pos = {"revisar": hoja_revisar(x, hallazgos),
           "libro": hoja_libro(x, contexto, [i for a, i in hallazgos if a == "Libro"
                                             or i.fila_libro]),
           "ajustes": hoja_ajustes(x, contexto["ajustes_libro"]),
           "pagos": hoja_pagos(x, contexto), "pendientes": hoja_pendientes(x, contexto)}
    hoja_resumen(x, resumen, contexto, hallazgos, pos)
    resumen.activate()
    try:
        x.wb.close()
    except xlsxwriter.exceptions.FileCreateError:
        return Resultado({"excel": ruta}, "no se pudo guardar",
                         errores=[f"cerrá {ruta.name} en Excel y volvé a correr"])
    return Resultado({"excel": ruta}, f"salida/{ruta.name}, {len(hallazgos)} puntos para revisar")
