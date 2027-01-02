"""Práctica 18B.3. Interrumpir a Serena con otra pregunta y, solo si se confirma en pantalla, responderla.

La escucha durante la lectura es la de la 18B.2. Aquí se añade lo que viene después: el texto espera una decisión y una
compuerta deja pasar hacia el proveedor el que se aprobó, una sola vez. Un ensayo tiene una pregunta y una redirección.
"""
from collections import Counter
from dataclasses import dataclass, replace
from functools import partial
from threading import Event, Lock
from time import monotonic, perf_counter

import numpy as np

from alfred.assistant import memory_request
from alfred.interface import YES
from alfred.model import Message, ModelError, Reply, TransientError
from . import cortes, frase, observacion as obs, parada
from .capture import CaptureCancelled, CaptureError
from .continua import Continua
from .conversacion import ON_SCREEN, UNREAD, Paced
from .cortes import TrialError
from .intervencion import CALIBRATION, REFERENCE
from .lectura import numero
from .respuesta import spoken
from .serena import motor, reproducir
from .sesion import LazyModel, Sesion, TextoInvalido, validated

QUESTION = "¿Por qué oscila un motor controlado con un PID?"
CONFIRM, DISCARD, CONTROL, REAL = "Interrumpir y confirmar", "Interrumpir y descartar", "Sin hablar", "Ensayo real"
STEPS = (CALIBRATION, REFERENCE, CONFIRM, DISCARD, CONTROL)
REAL_STEPS = (CALIBRATION, REFERENCE, REAL)

THINK = 60  # Segundos de reloj por consulta.
DECIDE = 120  # Segundos para decidir en pantalla. Después no se envía.
SHORTEST, LONGEST = 5., 30.  # Segundos de una respuesta que se puede interrumpir. Los filtros de la 17 ya la limitan.
LIMIT = 2 * THINK + 2 * DECIDE + 4 * LONGEST  # Un ensayo entero. Cada etapa tiene además su propio límite.
SENDS = 2  # Consultas de un ensayo: la pregunta y la redirección. En modo real, también las de toda la ventana.

ANSWERED, DISCARDED, EXPIRED = "confirmada y respondida", "descartada sin enviar", "caducó sin decidir y no se envió"
REFUSED, SILENT = "sin texto que confirmar", "nadie interrumpió y Serena terminó"
DEAF, UNSPOKEN = "Serena terminó, pero no se pudo escuchar", "la respuesta inicial no se leyó y el micrófono no se abrió"
CUTS, UNCUT, HEARD, SENT = "cortes", "sin corte", "textos", "confirmaciones"
DROPPED, LATE, ALONE = "descartes", "caducadas", "sin hablar"

NO_MEMORY = "En esta práctica no guardo recuerdos. Cambia la frase o descártala."
SPENT = "No quedan consultas para otro ensayo en esta ventana. Copia el resumen y, para otra prueba, vuelve a abrir la práctica."
CHANGED = "Una pregunta nueva necesita dos consultas y queda una. Con la pregunta anterior sí puedes repetir el ensayo."


# La decisión en pantalla

def checked(text):
    """El texto que se puede enviar, o TextoInvalido. No interpreta órdenes: «cancela» o «no» son texto como cualquiera."""
    value = validated(text)
    if memory_request(value):
        raise TextoInvalido(NO_MEMORY)
    return value


class Review:
    """Un texto a la espera de una decisión. Vale una vez. Callar, tardar o cancelar es no enviar."""
    def __init__(self, text, question=False, cut=True):
        self.text, self.question = text, question  # question distingue la pregunta inicial de una interrupción.
        self.cut = cut  # Si la voz dejó algo de la lectura sin entregar.
        self.end = monotonic() + DECIDE
        self.lock, self.done = Lock(), Event()
        self.approved = self.why = None

    @property
    def left(self):
        return max(0., self.end - monotonic())

    def confirm(self, text):
        """Aprueba exactamente este texto. Devuelve si aún se podía."""
        return self._settle(checked(text), None)

    def discard(self, alone=False):
        """alone: la persona dice que no había hablado."""
        return self._settle(None, ALONE if alone else DISCARDED)

    def _settle(self, approved, why):
        with self.lock:
            if self.done.is_set():
                return False
            if not self.left:
                approved, why = None, EXPIRED
            self.approved, self.why = approved, why
            self.done.set()
            return why != EXPIRED

    def wait(self, cancel):
        """El texto aprobado, o None. Tras volver, nada cambia la decisión."""
        while not self.done.wait(.05):
            if cancel.is_set() or not self.left:
                self._settle(None, EXPIRED)
        self.text = None
        if cancel.is_set():
            raise InterruptedError
        return self.approved


# El proveedor

class Gate:
    """El único paso hacia el proveedor. Una aprobación deja salir un texto exacto, sin herramientas ni reintentos."""
    def __init__(self, inner, budget):
        self.inner, self.left = inner, budget
        self.sent = self.answered = 0
        self.lock, self.approved = Lock(), None

    @property
    def provider(self):
        return self.inner.provider

    def approve(self, text):
        """Con None ya no puede salir nada pendiente, tampoco de una consulta abandonada que aún no hubiera empezado."""
        with self.lock:
            self.approved = text

    def complete(self, instructions, items, tools, timeout, allow_tools=True):
        with self.lock:
            text, self.approved = self.approved, None
            if text is None or not self.left or items[-1] != Message("user", text):
                raise ModelError("Este texto no tiene una confirmación vigente. No se envió.")
            self.left -= 1
            self.sent += 1  # Desde aquí hay que darlo por enviado, aunque se cancele o falle.
        try:
            reply = self.inner.complete(instructions, items, [], min(timeout, THINK))
        except TransientError as exc:
            raise ModelError(str(exc)) from None  # El núcleo repetiría un TransientError.
        self.answered += 1  # También la que se rechace o llegue tarde. Se cobra igual.
        if reply.calls:  # El núcleo contestaría a la llamada con otra consulta.
            raise ModelError("La IA pidió una herramienta y en esta práctica no hay ninguna. No se ejecutó nada.")
        if not reply.complete:  # Leída en voz alta parecería entera.
            raise ModelError("La respuesta llegó cortada por el límite de salida y no se usa.")
        return reply

    def close(self):
        self.inner.close()


class Double:
    """Proveedor de prueba, sin red. No entiende nada: la primera respuesta es fija y la segunda cuenta lo que recibió."""
    provider = "el proveedor simulado"
    FIXED = ("Respuesta de prueba, siempre la misma. Un motor con control PID oscila cuando el control corrige de más. Suele "
             "ocurrir por una ganancia proporcional alta, que empuja con fuerza y se pasa de la posición. También influyen el "
             "retardo del sensor, la holgura de los engranajes y una acción integral que acumula mucho error.")

    def __init__(self, delay=.8):
        self.delay, self.closed, self.received = delay, Event(), ()

    def complete(self, instructions, items, tools, timeout, allow_tools=True):
        self.closed.wait(self.delay)
        self.received = tuple((item.role, item.text) for item in items)
        mine = [text for role, text in self.received if role == "user"]
        if len(mine) < 2:
            return Reply(self.FIXED)
        before = any(role == "assistant" for role, _ in self.received)
        told = any(role == "app" and INTERRUPTED in text for role, text in self.received)
        return Reply(f"Respuesta de prueba. No sé qué me dijiste, solo cuento lo que recibí. Llegaron {numero(len(mine))} mensajes "
                     f"tuyos, {'mi' if before else 'ninguna'} respuesta anterior y {'el' if told else 'ningún'} aviso de que la "
                     f"interrumpiste. Tu último mensaje tiene {numero(min(999, len(mine[-1].split())))} palabras.")

    def close(self):
        self.closed.set()


class SesionDirigida(Sesion):
    """El núcleo de siempre, sin herramientas ni recuerdos, detrás de la compuerta."""
    tools, offers = (), False
    guidance = (
        "Tus respuestas se leen en voz alta. Contesta con dos o tres frases, cada una de menos de 20 palabras, y entre 180 y "
        "280 caracteres en total. Escribe en prosa, sin listas, negritas, código, enlaces ni símbolos. Escribe con palabras las "
        "unidades y los signos. Los mensajes pueden venir de un dictado y tener errores: si algo no cuadra, pregunta. La persona "
        "puede interrumpir la lectura para pedir otra cosa. Entonces responde solo a lo último que pide, entiende sus "
        "referencias por el contexto y no retomes la explicación anterior. Aquí no tienes ninguna herramienta: no puedes "
        "consultar el equipo, abrir nada ni guardar recuerdos. El contexto se pierde al terminar."
    )

    def __init__(self, model=None, budget=SENDS):
        self.source = LazyModel() if model is None else model
        self.gate = Gate(self.source, budget)
        super().__init__(self.gate)

    def ask(self, question):
        """El permiso ya se dio en pantalla para este texto. Cualquier otra pregunta del núcleo es un no."""
        return YES if self.gate.approved is not None and not question.strong else ""

    def _chat(self, value, cancel):
        if isinstance(self.source, LazyModel):
            self.source.prepare(self.assistant.agent)  # Lee la clave. No consulta.
        return super()._chat(value, cancel)

    def send(self, text, cancel, emit):
        """Una consulta con un texto ya aprobado. Devuelve el turno, o ModelError. El permiso termina con ella."""
        before = len(self.assistant.agent.turns)
        self.gate.approve(text)
        try:
            said = self._exclusive(lambda: self._chat(text, cancel), cancel, emit)
        finally:
            self.gate.approve(None)
            self.assistant.revoke()
        turns = self.assistant.agent.turns
        if len(turns) == before or not turns[-1].answer:
            raise ModelError(said or "La IA respondió sin texto.")
        return turns[-1]


INTERRUPTED = "La persona interrumpió la lectura en voz alta de la respuesta siguiente"
WHOLE = "La lectura en voz alta de la respuesta siguiente ya se había entregado entera a las bocinas"


def interrupted(turn, take):
    """El turno, con lo que consta de su lectura. Lo entregado a la salida no dice qué oyó la persona."""
    if take.cut:
        total = take.last - take.onset
        tenths = round(10 * max(take.stop.given - take.onset, 0.) / total)
        note = (f"{INTERRUPTED}. A las bocinas llegó {f'más o menos el {10 * tenths}' if tenths else 'menos del 10'} por ciento "
                "del audio. No consta hasta dónde la oyó ni si leyó el texto, que estaba en pantalla. No des por sabido el resto.")
    else:
        note = (f"{WHOLE} cuando se detectó la última petición. No consta que se acortara, hasta dónde la oyó la persona ni si "
                "leyó el texto, que estaba en pantalla. No des por sabido que la conozca.")
    return replace(turn, record=f"{turn.record} {note}".strip())


class Until:
    """La cancelación de siempre, con un plazo por reloj para una consulta."""
    def __init__(self, cancel, seconds):
        self.cancel, self.end = cancel, monotonic() + seconds

    def is_set(self):
        return self.cancel.is_set() or monotonic() >= self.end

    def set(self):
        self.cancel.set()


# Un ensayo

@dataclass(frozen=True)
class Said:
    """Una línea para la ventana. No pasa al resumen."""
    who: str
    text: str


@dataclass(frozen=True)
class Trial:
    """Un ensayo terminado. Categorías y tiempos, nunca textos."""
    end: str
    take: frase.Take | None = None
    alone: bool = False  # La persona dice que no había hablado.
    edited: bool = False
    screen: str = ""  # Por qué una respuesta quedó solo en pantalla.
    decided: float | None = None  # Lo que tardó la persona. No es latencia.
    thought: float | None = None  # Desde confirmar hasta tener la respuesta.
    voiced: float | None = None  # Desde confirmar hasta la voz de Serena.


class Reader(Continua):
    """La lectura de la 17, con sus filtros, su deletreo y su ritmo."""
    def __init__(self, voice):
        super().__init__(None, voice, None, None)

    def whole(self, parts, cancel):
        """Todos los tramos en un solo audio, para reproducirlo con el micrófono abierto y saber qué se entregó."""
        return np.concatenate([self._prepare(p, i + 1 == len(parts), cancel).samples for i, p in enumerate(parts)])


def speaker(chosen):
    """La salida elegida. Si falta, falla: no se usa otra."""
    import sounddevice as sd
    return partial(reproducir, device=cortes._locate(sd, chosen)[1][0])


class Engine:
    """Lo que dura toda la ventana. Lo usa un solo hilo, el del audio."""
    def __init__(self, voice, reader, session, simulated):
        self.voice, self.reader, self.session, self.simulated = voice, reader, session, simulated
        self.gate = session.gate
        self.first = None  # El último turno inicial. En modo real se puede volver a leer sin otra consulta.
        self.reading = 0.
        self.tally = Counter()  # También cuenta los ensayos repetidos, cancelados o fallidos.
        self.odd = []  # (ensayo, toma) de cada corte sin que la persona hablara, aunque después se repita.

    def seconds(self, step):
        return self.voice.seconds(step) if step < 2 else self.reading

    def kept(self, question):
        """En modo real, repetir una lectura no gasta otra consulta. La simulación pregunta siempre."""
        return not self.simulated and self.first is not None and self.first.message == question

    def short(self, question):
        """Por qué no quedan consultas para el ensayo entero, con su posible redirección, o vacío."""
        if self.gate.left >= (1 if self.kept(question) else SENDS):
            return ""
        return CHANGED if self.gate.left and self.first is not None else SPENT

    def mark(self, step, trial):
        """La persona dice que no habló. Devuelve el ensayo con esa nota."""
        self.tally[ALONE] += 1
        self.odd.append((step, trial.take))
        return replace(trial, alone=True)

    def trial(self, step, question, chosen, prepared, marks, cancel, notify):
        try:
            return self._trial(step, question, chosen, prepared, marks, cancel, notify)
        except CaptureCancelled:
            raise InterruptedError from None
        except (CaptureError, TextoInvalido) as exc:
            raise TrialError(str(exc)) from None

    def _trial(self, step, question, chosen, prepared, marks, cancel, notify):
        turn = self._ask(checked(question), cancel, notify)
        notify(Said("Alfred", turn.answer))
        notify("preparing")
        script, screen = self._script(turn.answer, cancel)
        if script is None:
            return Trial(UNSPOKEN, screen=screen)
        self.reading = len(script) / self.voice.hz
        notify("opening")
        take, text = frase.listen(self.voice, script, {}, chosen, prepared, marks, cancel, notify)
        if take.phrase is None:
            return Trial(DEAF if take.heard.problem else SILENT, take)
        self.tally[CUTS if take.cut else UNCUT] += 1
        if text is None or not frase.valid(take):
            return Trial(REFUSED, take)
        self.tally[HEARD] += 1
        review, shown = Review(text, cut=take.cut), perf_counter()
        notify(review)
        approved = review.wait(cancel)
        decided = perf_counter() - shown
        if approved is None:
            trial = Trial(EXPIRED if review.why == EXPIRED else DISCARDED, take, decided=decided)
            if review.why == ALONE:
                return self.mark(step, trial)
            self.tally[LATE if review.why == EXPIRED else DROPPED] += 1
            return trial
        self.tally[SENT] += 1
        return self._redirect(turn, Trial(ANSWERED, take, edited=approved != text, decided=decided), approved, chosen, cancel,
                              notify)

    def _ask(self, question, cancel, notify):
        """La respuesta inicial. En modo real, también esta consulta espera su propia confirmación."""
        if why := self.short(question):
            raise TrialError(why)
        if self.kept(question):
            notify(Said("Tú", question))
            return self.first
        if not self.simulated:
            review = Review(question, question=True)
            notify(review)
            if review.wait(cancel) is None:
                raise TrialError("Pasó el tiempo para decidir. No envié nada.")
        self.session.assistant.agent.reset()  # Cada ensayo empieza sin contexto.
        notify(Said("Tú", question))
        self.first = self._send(question, cancel, notify)
        return self.first

    def _send(self, text, cancel, notify):
        notify("thinking")
        before, limit = self.gate.sent, Until(cancel, THINK)

        def emit(kind, value):
            if kind == "notice" and value.kind == "respuesta":  # Por ejemplo, que la IA diga haber hecho algo que no hizo.
                notify(Said("Aviso", value.text))

        try:
            return self.session.send(text, limit, emit)
        except Exception as exc:
            if cancel.is_set():
                raise InterruptedError from None
            why = ("La IA tardó demasiado y dejé de esperar." if limit.is_set() else
                   str(exc) if isinstance(exc, (ModelError, TextoInvalido)) else "La consulta falló.")
            raise TrialError(why if self.gate.sent > before else f"{why} No salió nada.") from None

    def _script(self, answer, cancel):
        """(audio de la respuesta entera, ""), o (None, motivo)."""
        parts, screen = spoken(answer, codes=True)
        if not parts:
            return None, screen
        script = self.reader.whole(parts, cancel)
        seconds = len(script) / self.voice.hz
        if not SHORTEST <= seconds <= LONGEST:
            return None, "duración insuficiente para interrumpirla" if seconds < SHORTEST else "duración excesiva"
        return script, ""

    def _redirect(self, turn, trial, text, chosen, cancel, notify):
        start = perf_counter()
        self.session.assistant.agent.reset([interrupted(turn, trial.take)])
        notify(Said("Tú", text))
        reply = self._send(text, cancel, notify)
        thought = perf_counter() - start
        if self.simulated:
            notify(Said("Esto recibió el proveedor simulado", "\n".join(
                f"{i} · {WHO[role]}: {line}" for i, (role, line) in enumerate(self.session.source.received, 1))))
        notify(Said("Alfred", reply.answer))
        notify("preparing")
        parts, screen = spoken(reply.answer, codes=True)
        began = []

        def emit(*stage):
            began.append(perf_counter())
            notify("speaking")

        try:
            self.reader.play = speaker(chosen)
            self.reader._speak(parts or [ON_SCREEN], cancel, emit)
        except Exception as exc:  # La respuesta ya está en pantalla. Fallar al leerla no la deshace.
            if cancel.is_set():
                raise InterruptedError from None
            screen = "fallo de la lectura"
            notify(Said("Aviso", str(exc) if isinstance(exc, TrialError) else UNREAD))
        return replace(trial, screen=screen, thought=thought, voiced=began[0] - start if began else None)


WHO = {"user": "Tú", "assistant": "Alfred", "app": "Aplicación"}


def gone(simulated):
    """Qué significa haber enviado. Cancelar o fallar después no lo cambia."""
    return ("El proveedor simulado ya había recibido el texto. Nada salió de este equipo." if simulated else
            "El texto ya había salido hacia OpenAI, pudo generar costes y no se puede deshacer. No lo repetí.")


def measure(engine, step, question, chosen, prepared, marks, cancel, notify):
    """Las dos preparaciones son las de la 18A.3. El resto son ensayos."""
    if step < 2:
        return frase.measure(engine.voice, step, chosen, prepared, marks, cancel, notify)[0]
    return engine.trial(step, question, chosen, prepared, marks, cancel, notify)


def load(cancel, *, simulated=True):
    """Modelos locales. No lee la clave, no consulta y no abre el micrófono."""
    voice, ports = frase.load(cancel)
    session = SesionDirigida(Double(), budget=20 * SENDS) if simulated else SesionDirigida()
    if not simulated:
        import alfred.llm  # noqa: F401  Su importación tarda y contaría en la primera respuesta.
    return Engine(voice, Reader(Paced(motor())), session, simulated), ports


# Resumen

WANTED = {CONFIRM: ANSWERED, REAL: ANSWERED, DISCARD: DISCARDED, CONTROL: SILENT}


def settled(name, trial):
    """Si acabó como pedía la consigna, sin mirar si hubo corte. La consigna solo se usa en este apartado."""
    return trial.end == WANTED[name] and not trial.alone


def cut(name, trial):
    """Si la persona acortó la lectura. Uno que ella no provocó no es un acierto, aunque el texto acabara bien."""
    return trial.take is not None and trial.take.cut and not false(name, trial)


def false(name, trial):
    """Si la detección no era de la persona. En el control no debía haber ninguna."""
    return trial.alone or name == CONTROL and trial.take is not None and trial.take.phrase is not None


def met(name, trial):
    """Una interrupción necesita las dos cosas: cortar a Serena y acabar como se pidió."""
    return settled(name, trial) and (name == CONTROL or cut(name, trial))


def told(name, trial):
    """Un ensayo en una línea. Lo que pasó con la lectura va antes que lo que pasó con el texto."""
    take, text = trial.take, trial.end
    if take is not None and take.phrase is not None:
        wrong = false(name, trial)
        where = "sin corte" if take.stop is None and take.fault else "al final"  # El equipo también pudo fallar antes.
        text = (("falso corte" if wrong else "corte") if take.cut else
                f"{'falsa ' if wrong else ''}detección {where}, no consta que se acortara la lectura") + f" · {text}"
    if take is not None and take.phrase is None and take.heard.problem:
        text += f" ({take.heard.problem})"
    if trial.end == REFUSED:
        text += f" ({take.phrase.refusal or take.fault or take.heard.problem})"
    if trial.alone:
        text += ", y dijiste que no habías hablado"
    return text + (f", solo en pantalla por {trial.screen}" if trial.screen else "")


def _detail(trial):
    take, lines = trial.take, []
    if take is None or take.heard.at is None:
        return lines
    phrase = take.phrase
    lines.append(f"   Detección a {take.heard.at - take.onset:.1f} s de una lectura de {take.last - take.onset:.1f}"
                 + (f" · captura de {phrase.seconds:.1f} s" if phrase.seconds else ""))
    times = [("Small", phrase.spent), ("tu decisión", trial.decided), ("IA", trial.thought),
             ("de confirmar a la voz de Serena", trial.voiced)]
    if any(value is not None for _, value in times):
        lines.append("   Segundos: " + " · ".join(f"{name} {value:.1f}" for name, value in times if value is not None)
                     + (" · corregiste el texto" if trial.edited else ""))
    return lines


def _odd(found):
    """Lo que consta de las detecciones que la persona no provocó."""
    lines = []
    for step, take in found:
        text = f"· En el {step + 1}, a {take.heard.at - take.onset:.2f} s de la voz de Serena{'' if take.cut else ', sin corte'}"
        if take.level:
            text += (f". Nivel del eco {obs._signed(take.level.db)} dB frente a la calibración (±{obs._up(take.level.error)}). El "
                     f"segundo más distinto se aparta {obs._signed(take.level.change)} (±{obs._up(take.level.change_error)})")
        lines.append(text)
    return ["Detecciones sin que hablaras. Los datos orientan, no explican la causa:", *lines] if lines else []


def _opening(title, simulated, history):
    lines = [f"Alfred · Práctica {title}",
             "Modo: SIMULACIÓN, respuestas de prueba sin red" if simulated else "Modo: REAL, con OpenAI"]
    if history:
        c = history[0].calibration
        text = f"Preparación: Serena {c.original - c.background:.1f} dB sobre el fondo"
        lines.append(text + (f", la resta quita {history[1].drop:.1f} dB" if len(history) > 1 else ""))
    return lines


def _asked(gate, simulated):
    return (f"· Peticiones {'al proveedor simulado' if simulated else 'a OpenAI'} {gate.sent}, respondidas {gate.answered}. "
            "Herramientas disponibles 0")


def _lost(discarded, failures, redone, unclosed, hung):
    """Lo que se repitió, se canceló o falló."""
    counts = discarded or {}
    lines = [f"Descartados: {counts.get('repetidas', 0)} repetidos, {counts.get('canceladas', 0)} cancelados, "
             f"{counts.get('fallidas', 0)} fallidos"]
    lines += [f"· Repetido el {i + 1}: había acabado en «{text}»" for i, text in redone]
    lines += [f"· Falló el {i + 1}: {text}" for i, text in failures]
    if unclosed:
        lines.append("El sistema no confirmó el cierre del micrófono en el último ensayo. No se abrió otra vez.")
    if hung:
        lines.append("El detector no terminó en el último ensayo. No se abrió otra vez el micrófono.")
    return lines


def summary(history, engine, steps, discarded=None, failures=(), redone=(), unclosed=False, hung=False):
    """Sin audio, frases, nombres de equipos ni rutas."""
    simulated, count = REAL not in steps, engine.tally
    lines = _opening("18B.3 · Cambiar de rumbo mientras Serena habla", simulated, history)
    trials = list(enumerate(history[2:], 2))
    for i, trial in trials:
        lines += [f"{i + 1} · {steps[i]} · {told(steps[i], trial)}", *_detail(trial)]
    lines += ["En toda la ventana, también en ensayos repetidos, cancelados o fallidos:",
              f"· Con la captura terminada: cortes {count[CUTS]} · detecciones sin corte {count[UNCUT]} · sin que hablaras "
              f"{count[ALONE]}",
              f"· Textos mostrados {count[HEARD]} · confirmados {count[SENT]} · descartados {count[DROPPED]} · caducados {count[LATE]}",
              _asked(engine.gate, simulated), *_odd(engine.odd)]
    lines += parada._pace([t.take for _, t in trials if t.take is not None])
    lines += _lost(discarded, failures, redone, unclosed, hung)
    if len(history) == len(steps):
        good = sum(met(steps[i], trial) for i, trial in trials)
        asks = [(steps[i], trial) for i, trial in trials if steps[i] != CONTROL]
        lines.append(f"Interrupciones pedidas {len(asks)}: cortaron la lectura {sum(cut(*x) for x in asks)}, el texto acabó como se "
                     f"pidió en {sum(settled(*x) for x in asks)}. Falsos cortes "
                     f"{sum(false(steps[i], t) and t.take.cut for i, t in trials)}")
        lines.append(f"{good} de {len(trials)} {'ensayo salió' if len(trials) == 1 else 'ensayos salieron'} como pedía la consigna.")
    else:
        lines.append(f"Prueba incompleta, {len(history)} de {len(steps)} pasos.")
    lines.append("«Tu decisión» es el tiempo que te tomaste, no latencia. Los tiempos no miden cuándo se callan las bocinas.")
    return "\n".join(lines)
