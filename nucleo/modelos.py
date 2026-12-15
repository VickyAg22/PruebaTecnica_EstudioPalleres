from dataclasses import dataclass, field, asdict
from datetime import date
from decimal import Decimal
from enum import Enum


class Estado(str, Enum):
    VALIDO = "VALIDO"                      # corresponde al período
    FUERA_DE_PERIODO = "FUERA_DE_PERIODO"  # fecha anterior o posterior al mes
    DUPLICADO = "DUPLICADO"                # mismo comprobante en otro archivo
    AJENO = "AJENO"                        # emitido a otra empresa
    NO_FISCAL = "NO_FISCAL"                # remito
    ILEGIBLE = "ILEGIBLE"                  # requiere pedir una copia


@dataclass
class Comprobante:
    archivo: str
    paginas: list[int] = field(default_factory=list)
    metodo: str = ""            # texto | ocr
    formato: str = ""
    estado: Estado = Estado.VALIDO
    tipo: str = ""              # FA, FB, FC, NC A, ND A, REMITO
    numero: str = ""            # 0001-00001234
    fecha: date | None = None
    cuit_emisor: str = ""
    emisor: str = ""
    cuit_receptor: str = ""
    moneda: str = "ARS"
    tipo_cambio: Decimal | None = None
    neto: Decimal | None = None          # cero en B y C: no discriminan IVA
    no_gravado: Decimal | None = None    # total de B y C, sin crédito fiscal
    iva: Decimal | None = None
    iva_por_alicuota: dict[str, Decimal] = field(default_factory=dict)
    percepciones: Decimal | None = None
    total: Decimal | None = None
    cae: str = ""
    asociado: str = ""
    renglones: int = 0
    avisos: list[str] = field(default_factory=list)
    revisar: bool = False

    @property
    def clave(self):
        return (self.cuit_emisor, self.tipo, self.numero)

    def a_dict(self):
        def plano(v):
            if isinstance(v, Enum):
                return v.value
            if isinstance(v, (Decimal, date)):
                return str(v)
            if isinstance(v, dict):
                return {k: plano(x) for k, x in v.items()}
            return v
        return {k: plano(v) for k, v in asdict(self).items()}


@dataclass
class RegistroLibro:
    fila: int                   # fila de la hoja Noviembre, para ubicarla
    fecha: date
    tipo: str
    numero: str
    cuit: str                   # vacío si falta en el libro
    proveedor: str
    neto: Decimal
    no_gravado: Decimal
    iva: Decimal
    percepciones: Decimal
    total: Decimal
    observaciones: str = ""
    avisos: list[str] = field(default_factory=list)   # arreglos de formato


@dataclass
class Pendiente:
    """Factura de octubre impaga al 31/10."""
    fila: int
    fecha: date
    tipo: str
    numero: str
    cuit: str
    proveedor: str
    total: Decimal
    pagado: Decimal

    @property
    def saldo(self):
        return self.total - self.pagado


@dataclass
class Movimiento:
    cuenta: str                 # ARS | USD
    fila: int
    fecha: date
    concepto: str
    referencia: str
    operacion: str
    importe: Decimal            # negativo = salida de dinero


@dataclass
class Retencion:
    fecha: date
    certificado: str
    cuit: str
    impuesto: str
    base: Decimal
    importe: Decimal
    comprobante: str            # vacío si el certificado no lo indica


@dataclass
class Hallazgo:
    severidad: str              # ALTA | MEDIA | BAJA
    categoria: str
    proveedor: str
    comprobante: str
    detalle: str
    accion: str
    fila_libro: int | None = None
    archivo: str = ""
    importe: Decimal | None = None      # monto en juego, en pesos


@dataclass
class Ajuste:
    """Lo que hay que sumar al libro para corregirlo."""
    proveedor: str
    cuit: str
    comprobante: str
    motivo: str
    neto: Decimal = Decimal("0")
    no_gravado: Decimal = Decimal("0")
    iva: Decimal = Decimal("0")
    percepciones: Decimal = Decimal("0")
    total: Decimal = Decimal("0")
    a_confirmar: bool = False
    fila_libro: int | None = None


@dataclass
class Cancelacion:
    fecha: date
    medio: str                  # PAGO | RETENCION | NOTA DE CREDITO | REDONDEO
    importe: Decimal            # en la moneda de la deuda
    detalle: str
    fila_banco: int | None = None


@dataclass
class Deuda:
    origen: str                 # OCTUBRE | NOVIEMBRE | DICIEMBRE
    proveedor: str
    cuit: str
    tipo: str
    numero: str
    fecha: date
    moneda: str
    total: Decimal              # en su moneda; en octubre, el saldo al 31/10
    tc: Decimal = Decimal("1")  # tipo de cambio con que se registró
    neto: Decimal | None = None
    nota: str = ""
    cancelaciones: list[Cancelacion] = field(default_factory=list)

    def saldo(self, hasta: date | None = None) -> Decimal:
        return self.total - sum((c.importe for c in self.cancelaciones
                                 if hasta is None or c.fecha <= hasta), Decimal("0"))

    def en_pesos(self, v: Decimal) -> Decimal:
        return (v * self.tc).quantize(Decimal("0.01"))


@dataclass
class Pago:
    """Salida de dinero que es, o podría ser, un pago a proveedor."""
    movimiento: Movimiento
    cuit: str
    proveedor: str
    estado: str = ""            # ASIGNADO | RECHAZADO | POSIBLE_DUPLICADO |
    #                             SIN_ASIGNAR | SIN_IDENTIFICAR
    criterio: str = ""
    deudas: list[Deuda] = field(default_factory=list)

    @property
    def importe(self):
        return -self.movimiento.importe
