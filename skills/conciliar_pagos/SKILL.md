---
name: conciliar_pagos
description: Identifica los pagos a proveedores en el extracto, los asigna a sus facturas y calcula qué queda pendiente al corte y al final del extracto.
necesita: movimientos, pendientes, cruces_libro, comprobantes, proveedores, retenciones, libro, cotizaciones
produce: deudas, pagos, otros_egresos, hallazgos_pagos
---
# Conciliar pagos

1. Arma la deuda: pendientes de octubre y comprobantes de noviembre, con los importes ya
   corregidos. Las facturas de diciembre se siguen aparte.
2. Separa los débitos: proveedores, otros egresos (sueldos, impuestos, comisiones) y los que
   no se pueden identificar. Al proveedor lo reconoce por CUIT, alias o nombre recortado.
3. Anula las transferencias rechazadas junto con su devolución.
4. Descuenta retenciones y notas de crédito en la fecha en que ocurrieron.
5. Asigna cada pago, del criterio más seguro al menos seguro:
   - referencia a la factura e importe igual al saldo;
   - importe igual al saldo de una sola factura;
   - importe igual a la suma de varias facturas, si la combinación es única;
   - pago parcial, solo si la referencia nombra la factura;
   - cheque, que no dice el beneficiario, por importe único entre todos los proveedores.
6. Lo que sobra se informa: posible pago duplicado, sin asignar o sin identificar.

Control: todo débito queda clasificado una sola vez, y lo aplicado a facturas es igual a lo
que salió del banco.
