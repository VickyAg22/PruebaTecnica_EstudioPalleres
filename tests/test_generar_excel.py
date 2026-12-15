import openpyxl
import pytest


@pytest.fixture(scope="module")
def excel(ctx):
    return openpyxl.load_workbook(ctx["excel"], data_only=True)


def resumen(excel, texto):
    return next(r for r in excel["Resumen"].iter_rows(values_only=True) if r[0] == texto)


def test_hojas(excel):
    assert excel.sheetnames == ["Resumen", "Para revisar", "Libro vs comprobantes", "Ajustes",
                                "Pagos", "Pendientes"]


def test_el_resumen_se_lee_sin_recalcular(excel):
    assert resumen(excel, "Según el libro")[5] == pytest.approx(146389011.45)
    assert resumen(excel, "Libro corregido")[3] == pytest.approx(24561848.44)
    assert resumen(excel, "Total pendiente")[1:3] == pytest.approx((106844848.55, 10007682.62))


def test_los_totales_son_formulas(ctx):
    h = openpyxl.load_workbook(ctx["excel"])["Resumen"]
    fila = next(r for r in h.iter_rows() if r[0].value == "Libro corregido")
    assert all(str(c.value).startswith("=") for c in fila[1:6])


def test_mismo_problema_no_aparece_dos_veces(excel):
    delta = [r for r in excel["Para revisar"].iter_rows(values_only=True)
             if r[4] == "CONSULTORA DELTA S.A."]
    assert len(delta) == 1
