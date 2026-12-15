"""Parámetros del cierre. Para cerrar otro mes se cambia este archivo."""
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DATOS = RAIZ / "data"
SALIDA = RAIZ / "salida"

EMPRESA = "DISTRIBUIDORA ANDINA S.A."
CUIT_EMPRESA = "30633806129"

PERIODO_DESDE = date(2026, 11, 1)
FECHA_CORTE = date(2026, 11, 30)

# Diferencia máxima que se atribuye a redondeo.
TOLERANCIA = "0.05"

# Diferencia máxima entre un pago y la deuda que se atribuye a redondeo.
REDONDEO_PAGO = "1.00"
