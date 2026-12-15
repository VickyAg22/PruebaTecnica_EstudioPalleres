---
name: leer_planillas
description: Lee y normaliza el libro de compras, los pendientes de octubre, las cotizaciones, los proveedores, el extracto bancario y las retenciones.
necesita: carpeta_datos
produce: libro, pendientes, cotizaciones, proveedores, movimientos, retenciones
---
# Leer planillas

1. Unifica fechas, importes, CUIT, tipos y números, que vienen escritos de varias formas.
   Cada arreglo que no sea evidente queda anotado en el registro.
2. Descarta subtotales y encabezados repetidos, pero antes los usa como control.
3. Une los conceptos del banco que quedaron cortados en dos filas.
4. Control: la suma del libro tiene que dar el total impreso, y el saldo del banco tiene
   que cerrar movimiento por movimiento. Si no, se detiene: faltaría leer algo.
