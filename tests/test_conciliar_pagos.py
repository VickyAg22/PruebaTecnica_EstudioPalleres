from datetime import date
from decimal import Decimal as D

from nucleo import config
from nucleo.modelos import Deuda, Movimiento, Pago
from skills.conciliar_pagos.skill import asignar

CORTE = config.FECHA_CORTE


def deuda(ctx, numero, proveedor=""):
    (d,) = [d for d in ctx["deudas"] if d.numero == numero and proveedor in d.proveedor]
    return d


def pago(ctx, fila, cuenta="ARS"):
    (p,) = [p for p in ctx["pagos"] if (p.movimiento.fila, p.movimiento.cuenta) == (fila, cuenta)]
    return p


def test_hallazgos_esperados(ctx):
    encontrados = sorted((h.categoria, h.comprobante[-5:]) for h in ctx["hallazgos_pagos"])
    assert encontrados == sorted([
        ("Pagada sin comprobante", "23431"), ("Pago sin identificar", ""),
        ("Pago sin identificar", ""), ("Posible pago duplicado", "09693"),
        ("Saldo a favor", "22557"), ("Transferencia rechazada", "14425"),
        ("Cheque asignado por importe", "15563"), ("Cheque asignado por importe", "15785"),
        ("Pago anterior a la factura", "16824"),
        ("Diferencia de cambio", "09799"), ("Diferencia de cambio", "18283"),
        ("Retención sin comprobante indicado", "20644"),
        ("Retención sin comprobante indicado", "20644")])


def test_pendiente_total(ctx):
    deudas = [d for d in ctx["deudas"] if d.origen != "DICIEMBRE"]
    total = lambda hasta: sum(max(d.en_pesos(d.saldo(hasta)), D(0)) for d in deudas)
    assert total(CORTE) == D("106844848.55")
    assert total(None) == D("10007682.62")


def test_dos_pagos_parciales(ctx):
    assert deuda(ctx, "0001-00006312").saldo(CORTE) == 0


def test_pago_de_diciembre_no_baja_la_deuda_al_corte(ctx):
    d = deuda(ctx, "0002-00017671")
    assert (d.saldo(CORTE), d.saldo()) == (D("19141355.78"), 0)


def test_retencion_de_diciembre_tampoco(ctx):
    assert deuda(ctx, "0003-00010676").saldo(CORTE) == D("3013888.48")


def test_transferencia_rechazada_sigue_pendiente_al_corte(ctx):
    d = deuda(ctx, "0003-00014425")
    assert (d.saldo(CORTE), d.saldo()) == (D("2065733.67"), 0)


def test_un_pago_de_varias_facturas(ctx):
    assert len(pago(ctx, 808).deudas) == 3


def test_nota_de_credito_posterior_al_pago_deja_saldo_a_favor(ctx):
    assert deuda(ctx, "0004-00022557").saldo() == D("-537611.37")


def test_pago_en_dolares(ctx):
    assert deuda(ctx, "0005-00009799").saldo() == 0


# --- con datos armados ------------------------------------------------------------

def _deuda(numero, total):
    return Deuda("NOVIEMBRE", "X", "1", "FA", numero, date(2026, 11, 1), "ARS", D(total))


def _pago(importe, referencia=""):
    return Pago(Movimiento("ARS", 1, date(2026, 11, 9), "TRF", referencia, "1", -D(importe)),
                "1", "X")


def test_pago_ambiguo_no_se_asigna():
    p = _pago(500)
    (caso,) = asignar([p], [_deuda("0001-00000001", 500), _deuda("0001-00000002", 500)])
    assert p.estado == "SIN_ASIGNAR" and len(caso[1]) == 2


def test_la_referencia_resuelve_la_ambiguedad():
    p = _pago(500, "FC 0001-00000002")
    a, b = _deuda("0001-00000001", 500), _deuda("0001-00000002", 500)
    assert not asignar([p], [a, b]) and (a.saldo(), b.saldo()) == (500, 0)


def test_combinacion_ambigua_no_se_asigna():
    p = _pago(500)
    ds = [_deuda(f"0001-0000000{i}", t) for i, t in enumerate((100, 400, 200, 300))]
    assert asignar([p], ds) and p.estado == "SIN_ASIGNAR"


def test_parcial_sin_referencia_no_se_asigna():
    p = _pago(200)
    asignar([p], [_deuda("0001-00000001", 500)])
    assert p.estado == "SIN_ASIGNAR"
