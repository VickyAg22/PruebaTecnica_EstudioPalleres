"""Cruce completo con los datos de la prueba."""
import sys
from datetime import date, datetime
from decimal import Decimal as D
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nucleo.modelos import Comprobante, RegistroLibro  # noqa: E402
from skills.conciliar_libro import skill as conciliar  # noqa: E402
from skills.leer_planillas import skill as planillas  # noqa: E402


def test_hallazgos_esperados(ctx):
    encontrados = {(h.categoria, h.comprobante[-5:]) for h in ctx["hallazgos_libro"]}
    assert encontrados == {
        ("IVA mal computado", "07535"), ("Importe distinto", "23516"),
        ("No registrado", "15880"), ("Percepción omitida", "12605"),
        ("Registrado dos veces", "21242"), ("Sin comprobante", "23431"),
        ("CUIT incorrecto", "02744"), ("CUIT incorrecto", "11530"),
        ("Comprobante ilegible", "22981"), ("Comprobante mal sumado", "08951"),
        ("Fuera de período", "01719"), ("Número incorrecto", "19672"),
        ("Tipo de cambio sin verificar", "23154"), ("Redondeo", "05345"),
        ("Total ilegible", "23693"), ("Fecha mal cargada", "13643")}


def test_cada_registro_tiene_un_resultado(ctx):
    filas = [c.registro.fila for c in ctx["cruces_libro"] if c.registro]
    assert sorted(filas) == sorted(r.fila for r in ctx["libro"])


def test_ajustes(ctx):
    firmes = [a for a in ctx["ajustes_libro"] if not a.a_confirmar]
    assert sum(a.iva for a in firmes) == D("-236055.28")
    assert sum(a.total for a in firmes) == D("-747102.63")


def test_mismo_numero_de_distinto_proveedor_no_se_confunde(ctx):
    pares = {c.cuit: c.comprobante.cuit_emisor for c in ctx["cruces_libro"]
             if c.registro and c.registro.numero == "0002-00024155"}
    assert len(pares) == 2 and all(k == v for k, v in pares.items())


def test_conceptos_cortados_del_banco_se_unen(ctx):
    assert any(m.concepto == "TRANSF RECIBIDA INDUMENTARIA URBANA SA CUIT 30758014961"
               and m.referencia == "FV 0003-00072338" for m in ctx["movimientos"])


def test_domingo_usa_cotizacion_del_habil_anterior(ctx):
    assert conciliar.cotizacion(date(2026, 11, 8), ctx["cotizaciones"]) == (
        date(2026, 11, 6), D("1406.25"))


@pytest.mark.parametrize("valor,esperada,avisa", [
    ("11/05/2026", date(2026, 11, 5), True), ("10/11/2026", date(2026, 11, 10), False),
    ("2026-11-04", date(2026, 11, 4), False),
    (datetime(2026, 11, 3), date(2026, 11, 3), False)])
def test_fechas_del_libro(valor, esperada, avisa):
    avisos = []
    assert planillas._fecha_libro(valor, avisos) == esperada and bool(avisos) == avisa


# --- casos dudosos, con datos armados -------------------------------------------

def _registro(fila, cuit, numero="0001-00000009"):
    return RegistroLibro(fila, date(2026, 11, 5), "FA", numero, cuit, "X",
                         D(100), D(0), D(21), D(0), D(121))


def _comprobante(cuit, numero="0001-00000009"):
    return Comprobante("x.pdf", tipo="FA", numero=numero, fecha=date(2026, 11, 5),
                       cuit_emisor=cuit, neto=D(100), no_gravado=D(0), iva=D(21),
                       percepciones=D(0), total=D(121))


def test_un_registro_con_dos_comprobantes_posibles_no_elige():
    a, b = _comprobante("30111111111"), _comprobante("30222222222")
    pares, _, dudosos, sin_par, sobrantes = conciliar.emparejar([_registro(1, "")], [a, b], {})
    assert not pares and not sin_par and not sobrantes
    assert dudosos[0][1] == [a, b]


def test_dos_registros_que_compiten_por_un_comprobante_no_elige():
    libro = [_registro(1, "30111111112"), _registro(2, "30111111113")]
    pares, _, dudosos, sin_par, sobrantes = conciliar.emparejar(
        libro, [_comprobante("30111111111")], {})
    assert not pares and not sin_par and not sobrantes
    assert [r.fila for r, _ in dudosos] == [1, 2]


def test_la_coincidencia_exacta_tiene_prioridad():
    libro = [_registro(1, "30111111112"), _registro(2, "30111111111")]
    pares, *_ = conciliar.emparejar(libro, [_comprobante("30111111111")], {})
    assert [r.fila for r, _ in pares] == [2]
