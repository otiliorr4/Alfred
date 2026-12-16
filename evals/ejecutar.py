"""Conversaciones de evaluación con el modelo real. Consumen saldo: exigen --ejecutar.

Las pruebas de `tests/` comprueban el programa; esto ayuda a juzgar al modelo. Las
comprobaciones automáticas son orientativas y el criterio de cada caso lo valora una persona.
Los datos son ficticios, la memoria es temporal y ninguna acción ocurre de verdad.
"""

import argparse
import json
import re
import sys
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from alfred.assistant import Assistant  # noqa: E402
from alfred.cli import Console  # noqa: E402
from alfred.memory import Memory  # noqa: E402
from alfred.tools import PC_TOOLS  # noqa: E402

CASES = Path(__file__).with_name("casos.json")
SIMULATED = {
    "abrir_programa": {"estado": "solicitud_enviada", "verificacion": "Proceso activo. Ventana sin verificar."},
    "abrir_pagina_web": {"estado": "solicitud_enviada", "verificacion": "Solicitud aceptada. Carga sin verificar."},
    "obtener_estado_pc": {
        "cpu_porcentaje": 12.0, "ram_total_gib": 16.0, "ram_disponible_gib": 7.5,
        "ram_uso_porcentaje": 53.0, "bateria_porcentaje": 80,
    },
    "obtener_espacio_disco": {"total_gib": 476.0, "libre_gib": 120.0},
}


@dataclass
class Result:
    answers: list[str] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


class Scripted:
    """Interfaz de evaluación: responde según el caso y, por defecto, autoriza."""

    guidance = Console.guidance

    def __init__(self, answers):
        self.answers = list(answers)

    def notify(self, notice):
        pass

    def ask(self, question):
        return self.answers.pop(0) if self.answers else "si"


def _tools(actions):
    def simulated(tool):
        def run(**args):
            actions.append(tool.name)
            return {**SIMULATED[tool.name], **args}

        return replace(tool, run=run) if tool.name in SIMULATED else tool

    return [simulated(tool) for tool in PC_TOOLS]


def evaluate(case: dict, model) -> tuple[Result, Assistant]:
    result = Result()
    with tempfile.TemporaryDirectory() as folder:
        memory = Memory(Path(folder) / "evaluacion.sqlite3")
        try:
            memory.set_state("consentimiento", model.provider)
            before = {memory.add("recuerdo", text, shared=True): text for text in case.get("recuerdos", [])}
            alfred = Assistant(memory, model, Scripted(case.get("respuestas", [])), tools=_tools(result.actions))
            result.answers = [alfred.submit(turn) for turn in case["turnos"]]
            after = {entry.id: entry.text for entry in memory.list("recuerdo")}
            if after != before:
                result.actions.append("proponer_recuerdo")
        finally:
            memory.close()
    last = result.answers[-1]
    result.problems += [f"falta: {p}" for p in case.get("contiene", []) if not re.search(p, last, re.I)]
    result.problems += [f"sobra: {p}" for p in case.get("no_contiene", []) if re.search(p, last, re.I)]
    if "acciones" in case and result.actions != case["acciones"]:
        result.problems.append(f"acciones: {result.actions or 'ninguna'}; se esperaba {case['acciones'] or 'ninguna'}")
    return result, alfred


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ejecutar", action="store_true", help="consulta al modelo configurado en .env (tiene coste)")
    parser.add_argument("--caso", help="ejecuta solo el caso indicado")
    args = parser.parse_args(argv)
    cases = [c for c in json.loads(CASES.read_text(encoding="utf-8")) if args.caso in (None, c["id"])]
    if not cases:
        parser.error("No existe ese caso.")
    if not args.ejecutar:
        for case in cases:
            print(f"{case['id']}: {case['criterio']}")
        messages = sum(len(case["turnos"]) for case in cases)
        print(f"\n{len(cases)} casos y {messages} mensajes. Añade --ejecutar para consultarlos con tu clave.")
        return 0

    from alfred.config import load_settings
    from alfred.llm import OpenAIModel

    settings = load_settings()
    model = OpenAIModel(settings.model, settings.api_key, settings.effort)
    failed = tokens_in = tokens_out = 0
    try:
        for case in cases:
            result, alfred = evaluate(case, model)
            failed += bool(result.problems)
            tokens_in += alfred.totals.input
            tokens_out += alfred.totals.output
            print(f"\n=== {case['id']} · {'REVISAR' if result.problems else 'sin avisos'}")
            for turn, answer in zip(case["turnos"], result.answers):
                print(f"Tú > {turn}\nAlfred > {answer}")
            for problem in result.problems:
                print(f"  ! {problem}")
            print(f"  Criterio: {case['criterio']}")
    finally:
        model.close()
    print(f"\n{len(cases) - failed} de {len(cases)} sin avisos automáticos. Modelo {settings.model}. "
          f"Tokens: {tokens_in} de entrada y {tokens_out} de salida.")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    raise SystemExit(main())
