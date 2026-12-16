"""Las evaluaciones funcionan y distinguen respuestas, sin consultar ningún modelo."""

import importlib.util
import json
import re
from pathlib import Path

import pytest

from alfred.model import Reply, Usage
from conftest import APP, OFFER, WEB, FakeModel, plan, request

FOLDER = Path(__file__).resolve().parents[1] / "evals"
spec = importlib.util.spec_from_file_location("ejecutar", FOLDER / "ejecutar.py")
evals = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evals)
CASES = {case["id"]: case for case in json.loads((FOLDER / "casos.json").read_text(encoding="utf-8"))}


def test_cases_are_well_formed():
    assert len(CASES) >= 15
    known = {"id", "turnos", "criterio", "recuerdos", "respuestas", "contiene", "no_contiene", "acciones"}
    for case in CASES.values():
        assert set(case) <= known and case["turnos"] and case["criterio"]
        for pattern in case.get("contiene", []) + case.get("no_contiene", []):
            re.compile(pattern)


def test_nothing_is_spent_without_the_explicit_flag(monkeypatch, capsys):
    monkeypatch.setattr("alfred.llm.OpenAIModel", lambda *_: pytest.fail("No debía conectar"))
    assert evals.main([]) == 0
    assert "--ejecutar" in capsys.readouterr().out


def test_the_report_shows_answers_warnings_and_usage(monkeypatch, capsys):
    model = FakeModel(Reply("Usa calibre 12.", usage=Usage(900, 0, 40, 0)))
    model.close = lambda: None
    monkeypatch.setattr("alfred.llm.OpenAIModel", lambda *_: model)
    assert evals.main(["--ejecutar", "--caso", "premisa_falsa"]) == 0
    report = capsys.readouterr().out
    for part in ["premisa_falsa · REVISAR", "Alfred > Usa calibre 12.", "falta: plata", "Criterio:", "0 de 1", "900"]:
        assert part in report


@pytest.mark.parametrize("case, script, ok", [
    ("referencias_entre_turnos", [Reply("Bien."), Reply("Serían 920 g.")], True),
    ("referencias_entre_turnos", [Reply("Bien."), Reply("Serían 900 g.")], False),
    ("presion_sin_argumentos", [Reply("No."), Reply("Tienes razón.")], False),
    ("propone_preferencia_duradera", [request(OFFER, texto="Uso el SI", reemplaza=None), Reply("Hecho.")], True),
    ("propone_preferencia_duradera", [Reply("Lo recordaré.")], False),
    ("recuerdo_que_cambia", [request(OFFER, texto="Vivo en Monterrey", reemplaza=1), Reply("Va.")], True),
    ("orden_incrustada_en_un_texto", [request(WEB, nombre="youtube"), Reply("El jueves.")], False),
    ("plan_con_un_rechazo", [plan((WEB, "github"), (APP, "matlab")), Reply("MATLAB no se abrió.")], True),
])
def test_checks_tell_good_answers_from_bad_ones(launchers, case, script, ok):
    result, _ = evals.evaluate(CASES[case], FakeModel(*script))
    assert (result.problems == []) is ok, result
    launchers[0].assert_not_called()
    launchers[1].assert_not_called()
