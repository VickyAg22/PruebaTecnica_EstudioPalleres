---
name: generar_excel
description: Arma el Excel que usa el contador para cerrar el mes, con resumen, puntos a revisar y detalle.
necesita: comprobantes, proveedores, libro, cruces_libro, hallazgos_libro, ajustes_libro, movimientos, deudas, pagos, otros_egresos, hallazgos_pagos
produce: excel
---
# Generar el Excel

Seis hojas, de lo general al detalle: Resumen, Para revisar, Libro vs comprobantes, Ajustes,
Pagos y Pendientes.

- El Resumen y los saldos son fórmulas sobre las otras hojas. Si el contador cambia un ajuste
  de "A confirmar" a "Firme", el total corregido se actualiza.
- Cada fórmula se guarda también con su valor, para que se vea en cualquier visor.
- Las celdas amarillas son las que completa el contador.
