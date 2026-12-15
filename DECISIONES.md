# Decisiones

> En construcción: falta generar el Excel.

## Cómo correrlo

Requisito: Python 3.10 o superior, con conexión a internet la primera vez.

```
python main.py
```

La primera ejecución crea un entorno en `.venv` e instala las dependencias. No hace falta instalar programas aparte (el OCR viene como librería) ni una API key.

Tests: `.venv/bin/python -m pytest` (en Windows, `.venv\Scripts\python -m pytest`).

## Decisiones

### Arquitectura
- **Orquestador y skills.** Cada skill declara en su `SKILL.md` qué necesita y qué produce. El orquestador arma el plan con esas dependencias, controla cada resultado y deja registro en `salida/bitacora.json`.
- **Importes y cruces con reglas en código, no con IA.** Un cierre contable tiene que dar siempre lo mismo y poder explicarse.

### Criterios contables
- **Corte al 30/11/2026.** Los pagos de diciembre no reducen la deuda de noviembre: se muestran aparte, como posteriores al cierre.
- **Telecomunicaciones Pampa 0003-00014425.** La transferencia del 30/11 fue rechazada y devuelta el 1/12. Se considera pendiente al 30/11, aunque el banco muestre el débito.

- **Mantenimiento Edilicio Sur 0005-00001719.** Es del 28/10 y está registrada en noviembre. Se acepta con observación, porque pudo llegar tarde: el período lo confirma el contador.
- **Consultora Delta 0001-00023431.** Está registrada y pagada, pero no hay comprobante. No se propone un ajuste: primero hay que pedirlo.
- **Servicios Informáticos Patagonia 0001-00008951.** El proveedor sumó mal el total, $100 de más. El ajuste queda "a confirmar".
- **Moneda extranjera.** Se usa el tipo de cambio de la factura. Si no lo trae, el BNA vendedor del último día hábil. Para euros no hay cotización en los datos: se toma la anotada en el libro y se avisa que falta verificarla.

### Cruce entre el libro y los comprobantes
- **Se busca de la coincidencia más fuerte a la más débil:** CUIT, tipo y número; después, CUIT mal cargado; después, punto de venta mal cargado. En las dos últimas el total tiene que ser igual. Si un registro tiene varios comprobantes posibles, o dos registros compiten por el mismo, no se elige: se informan los candidatos. Una pareja equivocada es peor que un pendiente, porque nadie la revisaría.
- **Diferencias de hasta $0,05** se consideran redondeo: se informan, pero no se ajustan.
- **Los ajustes dudosos van separados** de los firmes, para que no entren al cierre sin que alguien los mire.
- **Controles que detienen el proceso:** el libro tiene que sumar el total impreso y el saldo del banco tiene que cerrar en cada movimiento.

### Cruce de pagos
- **Los pagos se asignan del criterio más seguro al menos seguro:** referencia e importe; importe de una sola factura; suma de varias facturas; pago parcial con referencia; cheque por importe único. Después de cada asignación se vuelve a empezar, para que siempre gane el más seguro.
- **Si hay más de una opción, no se asigna.** Un pago parcial sin referencia tampoco.
- **Los cheques quedan marcados para verificar,** porque el banco no informa el beneficiario.
- **Retenciones y notas de crédito** reducen la deuda en la fecha en que ocurrieron. Los certificados de Climatización Integral no dicen la factura: se asignaron porque la base es igual al neto.
- **Diferencias de pago de hasta $1** se consideran redondeo.
- **La deuda usa el importe del comprobante,** no el del libro. Sin comprobante legible, usa el del libro y lo aclara.
- **Los saldos a favor no se restan del total pendiente:** se informan aparte.
- **Diferencia de cambio:** las facturas en dólares pagadas en dólares se valúan al BNA vendedor del día del pago. Es informativa y la confirma el contador.

### Lectura de comprobantes
- **El nombre del archivo no se usa como dato.** Hay archivos con el nombre de otro proveedor.
- **Un dato ilegible no se inventa.** Si se puede deducir (un total tachado), se calcula y se marca para revisión.
- **Duplicados:** se identifican por CUIT, tipo y número. Se conserva la versión con texto antes que el escaneo.
- **No se valida el dígito verificador del CUIT.** Los CUIT son ficticios y casi ninguno lo cumple.

## Uso de IA para programar

<!-- Completar al final. -->
