import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(scope="session")
def ctx(tmp_path_factory):
    """Proceso completo con los datos de la prueba, sin tocar la carpeta salida."""
    from nucleo import config
    from nucleo.orquestador import Orquestador
    salida, config.SALIDA = config.SALIDA, tmp_path_factory.mktemp("salida")
    try:
        yield Orquestador(config.RAIZ / "skills", config.SALIDA).correr(
            {"carpeta_datos": config.DATOS, "carpeta_facturas": config.DATOS / "facturas"})
    finally:
        config.SALIDA = salida
