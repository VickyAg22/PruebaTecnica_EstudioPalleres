"""Casos difíciles de la lectura. Los valores esperados se verificaron a ojo
contra los originales."""
import sys
from datetime import date
from decimal import Decimal as D
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nucleo import config, utiles  # noqa: E402
from nucleo.modelos import Estado  # noqa: E402
from skills.leer_comprobantes.skill import clasificar, leer_archivo  # noqa: E402

FACTURAS = config.DATOS / "facturas"


def leer(*nombres):
    cs = [c for n in nombres for c in leer_archivo(FACTURAS / n)]
    clasificar(cs)
    return cs


@pytest.mark.parametrize("texto,valor", [
    ("1.234.567,89", "1234567.89"), ("1,446,459.00", "1446459.00"),
    ("728148,07", "728148.07"), ("125.697.28", "125697.28"),
    ("(537.611,37)", "-537611.37"), ("$ 1.917.992,75", "1917992.75"),
    ("1.208", "1208")])
def test_importe(texto, valor):
    assert utiles.importe(texto) == D(valor)


@pytest.mark.parametrize("texto", ["05/11/2026", "2026/11/05", "05-Nov-2026"])
def test_fecha(texto):
    assert utiles.fecha(texto) == date(2026, 11, 5)


@pytest.mark.parametrize("archivo,numero,total", [
    ("envases_fact_22557.pdf", "0004-00022557", "1792037.91"),       # formato comercial
    ("Factura A 0001-00012396.pdf", "0001-00012396", "881059.16"),   # formato ticket
    ("scan_1608.pdf", "0004-00016821", "885693.49"),                 # escaneo girado
    ("IMG_20261125_112339.jpg", "0001-00013361", "176409.63"),       # foto inclinada
    ("Factura A 0003-00004072.pdf", "0003-00004072", "1967092.29"),  # hojas invertidas
])
def test_formatos(archivo, numero, total):
    (c,) = leer(archivo)
    assert (c.numero, c.total, c.revisar, c.estado) == (numero, D(total), False, Estado.VALIDO)


def test_dos_comprobantes_en_un_pdf():
    assert [c.numero for c in leer("transportes_andinos_nov.pdf")] == [
        "0005-00011285", "0002-00020220"]


def test_total_tachado_se_calcula_y_se_marca():
    (c,) = leer("scan_8755.pdf")
    assert c.total == D("747697.83") and c.revisar


def test_comprobante_que_no_cierra_se_marca():
    (c,) = leer("servicios_fact_8951.pdf")
    assert c.total == D("1063020.91") and c.revisar


def test_danado_no_inventa_datos():
    (c,) = leer("Factura A 0004-00022981.pdf")
    assert c.estado == Estado.ILEGIBLE and not c.numero and c.total is None


def test_factura_b_sin_credito_fiscal():
    (c,) = leer("quimica_fact_7535.pdf")
    assert (c.tipo, c.iva, c.no_gravado) == ("FB", D(0), D("951263.02"))


@pytest.mark.parametrize("archivo,estado", [
    ("FC_0002-00002674.pdf", Estado.AJENO), ("FIR_23502.pdf", Estado.NO_FISCAL),
    ("Factura A 0003-00001597.pdf", Estado.FUERA_DE_PERIODO)])
def test_clasificacion(archivo, estado):
    assert leer(archivo)[0].estado == estado


def test_duplicado_conserva_la_version_con_texto():
    escaneo, texto = leer("scan_5987.pdf", "Factura A 0005-00004644.pdf")
    assert (escaneo.estado, texto.estado) == (Estado.DUPLICADO, Estado.VALIDO)
