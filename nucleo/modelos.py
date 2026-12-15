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
