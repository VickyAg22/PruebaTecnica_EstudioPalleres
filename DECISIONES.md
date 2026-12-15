# Decisiones

> En construcción: está lista la lectura de comprobantes.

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

### Lectura de comprobantes
- **El nombre del archivo no se usa como dato.** Hay archivos con el nombre de otro proveedor.
- **Un dato ilegible no se inventa.** Si se puede deducir (un total tachado), se calcula y se marca para revisión.
- **Duplicados:** se identifican por CUIT, tipo y número. Se conserva la versión con texto antes que el escaneo.
- **No se valida el dígito verificador del CUIT.** Los CUIT son ficticios y casi ninguno lo cumple.

## Uso de IA para programar

<!-- Completar al final. -->
