"""Único comando: python main.py

La primera vez crea un entorno virtual en .venv e instala las dependencias.
"""
import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent


def preparar_entorno():
    venv = RAIZ / ".venv"
    py = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if Path(sys.prefix).resolve() == venv.resolve():
        return
    marca = venv / "instalado.txt"
    requisitos = (RAIZ / "requirements.txt").read_text()
    if not marca.exists() or marca.read_text() != requisitos:
        print("Preparando el entorno (solo la primera vez)...", flush=True)
        if not py.exists():
            subprocess.check_call([sys.executable, "-m", "venv", str(venv)])
        subprocess.check_call([str(py), "-m", "pip", "install", "-q",
                               "--disable-pip-version-check",
                               "-r", str(RAIZ / "requirements.txt")])
        marca.write_text(requisitos)
    sys.exit(subprocess.call([str(py), str(RAIZ / "main.py"), *sys.argv[1:]]))


def main():
    from nucleo import config
    from nucleo.orquestador import Orquestador

    config.SALIDA.mkdir(exist_ok=True)
    try:
        Orquestador(RAIZ / "skills", config.SALIDA).correr(
            {"carpeta_datos": config.DATOS, "carpeta_facturas": config.DATOS / "facturas"})
    except RuntimeError as e:
        sys.exit(f"\nNo se pudo terminar: {e}")


if __name__ == "__main__":
    if sys.version_info < (3, 10):
        sys.exit("Se necesita Python 3.10 o superior.")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    preparar_entorno()
    main()
