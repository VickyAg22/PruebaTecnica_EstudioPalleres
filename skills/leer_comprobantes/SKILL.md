---
name: leer_comprobantes
description: Lee los comprobantes recibidos (PDF con texto, escaneos y fotos), los clasifica y controla que sus importes cierren.
necesita: carpeta_facturas
produce: comprobantes
---
# Leer comprobantes

1. Extrae el texto de cada página. Si no hay texto, endereza la imagen y usa OCR local.
2. Reconoce el formato de factura y extrae los datos. Nunca usa el nombre del archivo como dato.
3. Agrupa las páginas por comprobante: un PDF puede traer varios, o las hojas desordenadas.
4. Controla: neto + IVA + percepciones = total, suma de renglones y CUIT.
5. Clasifica: VALIDO, FUERA_DE_PERIODO, DUPLICADO, AJENO, NO_FISCAL o ILEGIBLE.

Un dato que no se puede leer no se inventa. Si se deduce de otros, queda con
aviso y marcado para revisión.

Salida: lista de `Comprobante` y `salida/comprobantes.json`.
