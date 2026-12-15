---
name: conciliar_libro
description: Cruza el libro de compras con los comprobantes, explica cada diferencia y propone el ajuste.
necesita: libro, comprobantes, proveedores, cotizaciones
produce: cruces_libro, hallazgos_libro, ajustes_libro
---
# Conciliar libro y comprobantes

1. Busca el comprobante de cada registro, de la coincidencia más fuerte a la más débil:
   - mismo CUIT, tipo y número;
   - mismo tipo, número y total, con el CUIT vacío o mal cargado;
   - mismo CUIT, tipo, total y número final, con otro punto de venta.
   Si un registro tiene varios comprobantes posibles, o dos registros compiten por el mismo,
   no elige: informa los candidatos.
2. Compara fecha e importes. Las facturas en dólares se pasan a pesos con el tipo de cambio
   de la factura o, si no lo trae, con el BNA vendedor del último día hábil.
3. Informa lo que sobra de cada lado: registros repetidos o sin comprobante, y comprobantes
   sin registrar.
4. Cada ajuste es lo que hay que sumar al libro para corregirlo. Los que dependen de una
   decisión del contador quedan marcados "a confirmar" y no se mezclan con los demás.
