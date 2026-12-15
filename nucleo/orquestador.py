"""Orquestador: descubre las skills, arma el plan y controla cada resultado.

Cada skill es una carpeta con un SKILL.md, que declara qué necesita y qué
produce, y un skill.py con la función ejecutar(contexto). El orden no está
escrito a mano: sale de esas dependencias.
"""
import importlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Resultado:
    datos: dict                                        # lo que produce la skill
    resumen: str = ""
    avisos: list[str] = field(default_factory=list)    # para revisión humana
    errores: list[str] = field(default_factory=list)   # detienen el proceso


@dataclass
class Skill:
    nombre: str
    descripcion: str
    necesita: list[str]
    produce: list[str]
    ejecutar: callable


def _cabecera(ruta: Path) -> dict:
    _, cabecera, _ = ruta.read_text(encoding="utf-8").split("---", 2)
    return {k.strip(): v.strip() for k, v in
            (l.split(":", 1) for l in cabecera.strip().splitlines())}


def _lista(valor: str) -> list[str]:
    return [x.strip() for x in valor.split(",") if x.strip()]


class Orquestador:
    def __init__(self, carpeta_skills: Path, salida: Path):
        self.salida = salida
        self.skills = [self._cargar(md) for md in sorted(carpeta_skills.glob("*/SKILL.md"))]
        self.bitacora = []

    @staticmethod
    def _cargar(md: Path) -> Skill:
        c = _cabecera(md)
        modulo = importlib.import_module(f"skills.{md.parent.name}.skill")
        return Skill(c["name"], c["description"], _lista(c.get("necesita", "")),
                     _lista(c["produce"]), modulo.ejecutar)

    def planificar(self, disponibles: set[str]) -> list[Skill]:
        plan, faltan, listos = [], list(self.skills), set(disponibles)
        while faltan:
            lista = [s for s in faltan if set(s.necesita) <= listos]
            if not lista:
                raise RuntimeError("Skills sin sus datos de entrada: " + ", ".join(
                    f"{s.nombre} ({', '.join(set(s.necesita) - listos)})" for s in faltan))
            for s in lista:
                plan.append(s)
                faltan.remove(s)
                listos |= set(s.produce)
        return plan

    def correr(self, contexto: dict) -> dict:
        plan = self.planificar(set(contexto))
        print("Plan:", " -> ".join(s.nombre for s in plan))
        try:
            for s in plan:
                inicio = time.perf_counter()
                r = s.ejecutar(contexto)
                no_entregado = set(s.produce) - set(r.datos)
                if no_entregado:
                    r.errores.append(f"no entregó: {', '.join(sorted(no_entregado))}")
                self.bitacora.append({
                    "skill": s.nombre, "segundos": round(time.perf_counter() - inicio, 1),
                    "resumen": r.resumen, "avisos": r.avisos, "errores": r.errores})
                print(f"[{s.nombre}] {r.resumen}")
                if r.errores:
                    raise RuntimeError(f"{s.nombre}: " + "; ".join(r.errores))
                contexto.update(r.datos)
        finally:
            (self.salida / "bitacora.json").write_text(
                json.dumps(self.bitacora, ensure_ascii=False, indent=2), encoding="utf-8")
        return contexto
