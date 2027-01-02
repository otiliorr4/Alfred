"""Práctica 18B.4. Una conversación que conserva el hilo antes, durante y después de una interrupción.

Aquí no hay captura nueva. La llamada, el saludo, la pregunta y el seguimiento son los de la 17. La escucha durante la
lectura es la de la 18B.2. La decisión en pantalla y la compuerta hacia el proveedor son las de la 18B.3. Este módulo solo
decide a quién le toca y qué turnos forman el contexto. Un único hilo abre cada flujo, y nunca hay dos abiertos.
"""
from dataclasses import dataclass, replace
from time import monotonic, perf_counter

from alfred.model import Reply
from . import cortes, frase, observacion as obs, parada, redireccion as lab, silero
from .capture import CaptureCancelled, CaptureError, FPS
from .continua import FAREWELLS, FOLLOW, FOLLOW_LISTEN, FOLLOWUPS, Continua
from .conversacion import IDLE, ON_SCREEN, PHRASE, QUESTION, SESSION, TAIL, UNCLEAR, UNREAD, Paced
from .cortes import TrialError
from .dialogo import GREETING, Intent, _plain, intent, render
from .escucha import CloseError, check, listen
from .intervencion import CALIBRATION, REFERENCE
from .lectura import numero
from .llamada import Decision, classify
from .reconocer import NoTranscript
from .redireccion import (ALONE, CUTS, DECIDE, DISCARDED, DROPPED, EXPIRED, HEARD, INTERRUPTED, LATE, LONGEST, REFUSED, SENT,
                          SHORTEST, THINK, UNCUT, WHO, WHOLE, Said, checked, interrupted, speaker)
from .respuesta import spoken
from .serena import motor
from .sesion import TextoInvalido

CHAT, CONTROL = "Conversación de tres turnos", "Control"
STEPS = (CALIBRATION, REFERENCE, CHAT, CONTROL)
REAL_STEPS = (CALIBRATION, REFERENCE, CHAT)

SENDS = 1 + FOLLOWUPS  # Consultas de una conversación. En modo real, también las de toda la ventana.
EDGE = .3  # Una voz que empieza antes de estos segundos de escucha pudo empezar sin que se oyera.
# Una conversación entera. Cada etapa tiene además su propio límite y el micrófono no se abre pasada SESSION.
LIMIT = SESSION + FOLLOW_LISTEN + DECIDE + THINK + 2 * LONGEST

# De dónde sale cada intervención.
CALLED, BUTTON, CUT_IN, FOLLOWED = "«Alfred»", "botón F9", "interrupción", "seguimiento"
# Cómo acaba cada una. Las demás formas son de la 18B.3.
ANSWERED, FAREWELL, STOPPED = "respondida", "despedida", "cancelación verbal"
NAMED, KEPT, FAILED = "solo el nombre", "recuerdo no guardado", "falló"
# Por qué termina la conversación, si no es por la última intervención.
SPENT, DRY = "límite de continuaciones", "límite de consultas"
SILENCE, UNFOLLOWED = "nadie siguió", "seguimiento desactivado"
SCREEN, TIME, UNSURE, EARLY = "respuesta solo en pantalla", "límite de la sesión", "continuación dudosa", "voz antes de la señal"
UNFINISHED = "continuación incompleta"  # Sonó algo que no acabó a tiempo. No es silencio ni una frase.
CLOSED, UNCLOSED = "cierres", "cierres sin confirmar"
DENIED = "textos rechazados con «Yo no hablé»"

LOCAL = "Esa frase no se envía: termina la conversación o es solo el nombre. Corrígela o descártala."
NO_MEMORY = "En esta práctica no guardo recuerdos. No envié nada."
NOT_CLEAR = "No entendí bien lo que dijiste. No envié nada."
TOO_SOON = "Empezaste a hablar antes de la señal y pudo faltar el principio. No envié nada."
JUST_NAME = "Solo oí el nombre. La pregunta va después del saludo."
NOBODY = "Pasó un minuto sin que me llamaras. Pulsa F8 para volver a empezar."
TIME_UP = "Se acabó el tiempo de esta conversación. Pulsa F8 para volver a empezar."
BROKEN = "El audio falló. Revisa el micrófono y las bocinas."
RECEIVED = "Esto recibió el proveedor simulado en la última petición"
NO_MORE = "No quedan consultas en esta ventana. Copia el resumen y, para otra prueba, vuelve a abrir la práctica."


# Lo que se dice

def local(text):
    """Por qué una frase completa se queda aquí, o None. «No termines la conversación» no es una despedida."""
    if _plain(text) in FAREWELLS:
        return FAREWELL
    if intent(text) is Intent.STOP:
        return STOPPED
    return NAMED if classify(text) in (Decision.CALL, Decision.SIMILAR) else None


class Review(lab.Review):
    """La decisión de la 18B.3. Además sabe de dónde sale el texto y qué viajaría con él."""
    def __init__(self, text, origin, turns=(), cut=False):
        super().__init__(text, question=origin != CUT_IN, cut=cut)
        self.origin, self.before = origin, len(turns)
        # Avisos que acompañan al contexto, contando el de esta interrupción.
        self.cuts, self.lates = (sum(note in t.record for t in turns) + (origin == CUT_IN and cut == own)
                                 for note, own in ((INTERRUPTED, True), (WHOLE, False)))

    def confirm(self, text):
        if local(text):
            raise TextoInvalido(LOCAL)
        return super().confirm(text)


@dataclass(frozen=True)
class Cue:
    """Un aviso de una escucha breve para la ventana. kind es la escucha que ya oye, o «level», «window» o «rejected»."""
    kind: str
    value: object = None


# El proveedor

class Double(lab.Double):
    """Proveedor de prueba, sin red. No entiende nada. Cuenta lo que recibió, para comprobar el orden y el contexto."""
    FIXED = ("Respuesta de prueba uno, siempre la misma. Un encoder incremental produce pulsos mientras gira y el control los "
             "cuenta para saber cuánto avanzó el motor. Dos señales desfasadas indican el sentido. Al encender no conoce la "
             "posición, así que primero busca una marca de referencia.")

    def __init__(self, delay=.8):
        super().__init__(delay)
        self.received = []

    def forget(self):
        """Entrega lo recibido y lo suelta. Una consulta abandonada que siga en marcha anota en la lista anterior."""
        seen, self.received = self.received, []
        return seen

    def complete(self, instructions, items, tools, timeout, allow_tools=True):
        received = self.received  # La de esta conversación, aunque acabe durante la espera.
        self.closed.wait(self.delay)
        received[:] = [(item.role, item.text) for item in items]
        mine = [text for role, text in received if role == "user"]
        if len(mine) < 2:
            return Reply(self.FIXED)
        told = [sum(role == "app" and note in text for role, text in received) for note in (INTERRUPTED, WHOLE)]
        n, answers = numero(len(mine)), sum(role == "assistant" for role, _ in received)
        notes = (f"{'un aviso' if told[0] == 1 else numero(told[0]) + ' avisos'} de que me cortaste" if told[0] else
                 "ningún aviso de que me cortaste") + (" y otro de que hablaste al final" if told[1] else "")
        return Reply(f"Respuesta de prueba {n}. No sé qué me dijiste, solo cuento lo que recibí. Llegaron {n} mensajes tuyos, "
                     f"{'una respuesta mía' if answers == 1 else numero(answers) + ' respuestas mías'} y {notes}. Tu último "
                     f"mensaje tiene {numero(min(999, len(mine[-1].split())))} palabras.")


class SesionHilo(lab.SesionDirigida):
    guidance = lab.SesionDirigida.guidance + (
        " La persona puede seguir hablando sin repetir tu nombre y referirse a cualquiera de los turnos anteriores. Si te falta "
        "un dato imprescindible, como el modelo de una pieza para conectarla, no inventes pines ni valores: pregunta solo por "
        "ese dato, aunque la respuesta quede más corta."
    )

    def __init__(self, model=None, budget=SENDS):
        super().__init__(model, budget)


# La voz

class Reader(lab.Reader):
    """La lectura de la 18B.3 y las escuchas breves de la 17, siempre con los equipos elegidos."""
    def __init__(self, voice, small=None, greeting=None, speech=None):
        Continua.__init__(self, small, voice, greeting, None, speech=speech, source=self.hear)
        self.chosen, self.closing, self.live = None, lambda: None, 0.

    def hear(self, cancel, consume, *, seconds, **options):
        """Abre el micrófono elegido. Los números cambian al desconectar un equipo, así que se busca por su nombre cada vez."""
        import sounddevice as sd
        blocks, self.live = 0, None

        def step(block, *rest):
            nonlocal blocks
            if self.live is None and block.any():
                self.live = blocks / FPS  # Algunas entradas entregan ceros al arrancar.
            blocks += 1
            done = consume(block, *rest)
            if done is True or blocks >= seconds * FPS:
                self.closing()
            return done

        return listen(cancel, step, seconds=seconds, device=cortes._locate(sd, self.chosen)[0][0], **options)


# Una conversación

@dataclass(frozen=True)
class Step:
    """Una intervención de la persona y la lectura de su respuesta. Categorías y tiempos, nunca textos."""
    origin: str
    end: str = ""
    alone: bool = False  # La persona dice que no había hablado.
    edited: bool = False
    begin: float | None = None  # Lo que tardó en empezar a hablar en el seguimiento.
    small: float | None = None
    decided: float | None = None  # Lo que tardó en decidir. No es latencia.
    thought: float | None = None  # Desde que se pudo enviar hasta tener la respuesta.
    voiced: float | None = None  # Desde que se pudo enviar hasta la voz de Serena.
    take: frase.Take | None = None  # La lectura de la respuesta, si el micrófono estaba abierto.
    screen: str = ""  # Por qué la respuesta quedó solo en pantalla.


@dataclass(frozen=True)
class Talk:
    end: str
    steps: tuple
    follow: bool
    why: str = ""


class Charla:
    """De F8 al cierre. Lleva los turnos: ni capta audio ni autoriza envíos."""
    def __init__(self, engine, step, follow, ask_now, chosen, prepared, marks, cancel, notify):
        self.engine, self.step, self.follow, self.ask_now = engine, step, follow, ask_now
        self.chosen, self.prepared, self.marks, self.cancel, self.tell = chosen, prepared, marks, cancel, notify
        self.reader, self.gate, self.agent = engine.reader, engine.gate, engine.session.assistant.agent
        self.steps, self.left, self.limit = [], FOLLOWUPS, monotonic() + SESSION
        self.threshold = None  # El fondo se mide al esperar el nombre.
        self.since = 0.

    def run(self):
        """Devuelve la conversación terminada. El hilo empieza y acaba vacío."""
        sent, source = self.gate.sent, self.engine.session.source
        self.reader.chosen, self.reader.closing = self.chosen, lambda: self.notify("closing")
        self.agent.reset()
        try:
            end, why = self._run(), ""
        except CloseError as exc:
            self.notify("unclosed")  # Importa también si se canceló.
            end, why = FAILED, str(exc)
        except (InterruptedError, CaptureCancelled):
            raise InterruptedError from None
        except (TrialError, CaptureError, TextoInvalido) as exc:
            end, why = FAILED, str(exc)
        except Exception:
            end, why = FAILED, BROKEN  # Sin detalles, que podrían llevar texto.
        finally:
            self.agent.reset()
            seen = source.forget() if isinstance(source, Double) else ()
        if self.cancel.is_set():
            raise InterruptedError
        if why:
            if not self.steps:
                raise TrialError(why)
            if not self.steps[-1].end:
                self._note(end=FAILED)
            self.say("Aviso", why)
        if self.engine.simulated and self.gate.sent > sent:
            self.say(RECEIVED, "\n".join(f"{i} · {WHO[role]}: {line}" for i, (role, line) in enumerate(seen, 1)))
        return Talk(end, tuple(self.steps), self.follow, why)

    def _run(self):
        text = self._question()
        while text is not None:
            if (approved := self._settle(text)) is None:
                return self.steps[-1].end
            text, spoke = self._read(self._send(approved))
            if not spoke:
                if why := self._closing():
                    return why
                text, why = self._follow()
                if text is None:
                    return why
            elif text is None:
                return REFUSED  # Lo que se oyó no vale. Tampoco se escucha otra vez para completarlo.
            self.left -= 1

    # Avisos

    def notify(self, value):
        if value in ("closed", "unclosed"):
            self.engine.tally[CLOSED if value == "closed" else UNCLOSED] += 1
        self.tell(value)

    def say(self, who, text):
        self.notify(Said(who, text))

    def emit(self, key, value):
        """Los avisos de la 17, para la ventana."""
        if key == "stage":
            self.notify({"hablando": "speaking", "transcribiendo": "transcribing"}.get(value) or Cue(value))
        elif key in ("opening", "closed"):
            self.notify(key)
        elif key in ("level", "window", "rejected"):
            self.notify(Cue(key, value))

    def _note(self, **changes):
        self.steps[-1] = replace(self.steps[-1], **changes)

    # A quién le toca

    def _question(self):
        """Espera «Alfred» o F9, saluda y escucha. Un intento fallido vuelve a esperar el nombre, sin enviar nada."""
        reader, cancel, idle = self.reader, self.cancel, monotonic() + IDLE
        while True:
            left = int(min(self.limit, idle) - monotonic())
            if left < 3:
                raise TrialError(NOBODY if idle < self.limit else TIME_UP)
            self.ask_now.clear()
            first = reader._listen("nombre", cancel, self.emit, seconds=left, source=reader._until(self.ask_now))
            manual = self.ask_now.is_set()
            if not manual and not reader._called(first, cancel, self.emit):
                continue
            self.threshold = first.threshold
            self._speak([reader.greeting], "greeting")
            cancel.wait(TAIL)
            if monotonic() >= self.limit:  # Reconocer el nombre y saludar también gastan. Una pregunta empezada no se acorta.
                raise TrialError(TIME_UP)
            heard = reader._listen("pregunta", cancel, self.emit, threshold=self.threshold, seconds=QUESTION, phrase=PHRASE,
                                   source=reader.source)
            idle = monotonic() + IDLE
            if heard.audio is None:
                self.say("Aviso", heard.advice)
                continue
            try:
                text, small = reader._transcribe(heard, cancel, self.emit)
            except (NoTranscript, TextoInvalido):
                self._speak([UNCLEAR])
                continue
            if local(text) == NAMED:
                self.say("Aviso", JUST_NAME)
                continue
            self.steps.append(Step(BUTTON if manual else CALLED, small=small))
            return text

    def _follow(self):
        """(texto, ""), o (None, por qué no hay). Una frase sin su principio no se envía."""
        reader, cancel = self.reader, self.cancel
        if self.steps[-1].take is None:  # La lectura con el micrófono abierto ya acaba con la cola incluida.
            cancel.wait(TAIL)
        heard = reader._listen("seguimiento", cancel, self.emit, threshold=self.threshold, seconds=FOLLOW_LISTEN, phrase=PHRASE,
                               start=FOLLOW, source=reader.source)
        if heard.audio is None:
            if heard.reason != "frase incompleta":
                return None, SILENCE
            self.say("Aviso", heard.advice)
            return None, UNFINISHED
        begin = heard.activity.start - (reader.live or 0.)
        if begin < EDGE:
            self.say("Aviso", TOO_SOON)
            return None, EARLY
        try:
            text, small = reader._transcribe(heard, cancel, self.emit)
        except (NoTranscript, TextoInvalido):
            self.say("Aviso", NOT_CLEAR)  # Pudo ser otra voz.
            return None, UNSURE
        self.steps.append(Step(FOLLOWED, begin=begin, small=small))
        return text, ""

    def _closing(self):
        """Por qué no se abre el seguimiento, o None."""
        if self.steps[-1].screen:
            return SCREEN
        if not self.left:
            return SPENT
        if not self.gate.left:
            return DRY
        if not self.follow:
            return UNFOLLOWED
        return TIME if self.limit - monotonic() < FOLLOW else None

    # La autorización

    def _settle(self, text):
        """El texto que se puede enviar, o None si la conversación acaba aquí.

        En modo real, y siempre tras una interrupción, lo decide la persona en pantalla con el micrófono cerrado.
        """
        origin, tally = self.steps[-1].origin, self.engine.tally
        if why := local(text):
            self.say("Tú", text)
            return self._note(end=why)
        if self.engine.simulated and origin != CUT_IN:
            try:
                return checked(text)
            except TextoInvalido:
                self.say("Tú", text)
                self.say("Aviso", NO_MEMORY)
                return self._note(end=KEPT)
        tally[HEARD] += 1
        cut = origin == CUT_IN and self.steps[-2].take.cut
        review, shown = Review(text, origin, self.agent.turns, cut), perf_counter()
        self.notify(review)
        approved = review.wait(self.cancel)
        self._note(decided=perf_counter() - shown, edited=approved not in (None, text))
        if approved is None:
            self._note(end=EXPIRED if review.why == EXPIRED else DISCARDED)
            if review.why == ALONE and origin == CUT_IN:
                self.steps = list(self.engine.excuse(self.step, self.steps))
                tally[DENIED] += 1
            else:
                tally[LATE if review.why == EXPIRED else DROPPED] += 1
            return None
        tally[SENT] += 1
        return approved

    def _send(self, text):
        """Una consulta con el hilo entero. Lo único que cambia en él es lo que consta de una lectura interrumpida."""
        turns = list(self.agent.turns)
        if self.steps[-1].origin == CUT_IN:
            self.agent.reset([*turns[:-1], interrupted(turns[-1], self.steps[-2].take)])
        self.since = perf_counter()
        self.say("Tú", text)
        turn = self.engine._send(text, self.cancel, self.notify)
        self._note(end=ANSWERED, thought=perf_counter() - self.since)
        self.say("Alfred", turn.answer)
        return turn

    # La lectura

    def _read(self, turn):
        """Lee la respuesta. Devuelve (texto o None, si alguien habló). Solo abre el micrófono si aún cabe una continuación."""
        engine, reader = self.engine, self.reader
        self.notify("preparing")
        parts, screen = spoken(turn.answer, codes=True)
        if not parts:
            self._note(screen=screen)
            parts = [ON_SCREEN]
        elif self.left and self.gate.left:
            script = reader.whole(parts, self.cancel)
            engine.reading = len(script) / reader.voice.hz
            if SHORTEST <= engine.reading <= min(LONGEST, self.limit - monotonic()):
                return self._listen(script)
            parts = [script]
        try:
            self._speak(parts, count=not screen)
        except Exception as exc:  # La respuesta ya está en pantalla. Fallar al leerla no la deshace.
            check(self.cancel)
            self._note(screen="fallo de la lectura")
            self.say("Aviso", str(exc) if isinstance(exc, TrialError) else UNREAD)
        return None, False

    def _listen(self, script):
        """Lee con el micrófono abierto. El flujo se cierra antes de transcribir, decidir o seguir."""
        when = {}

        def notify(value):
            if isinstance(value, str):
                when.setdefault(value, perf_counter())
            self.notify(value)

        self.notify("opening")
        try:
            take, text = frase.listen(self.engine.voice, script, {}, self.chosen, self.prepared, self.marks, self.cancel, notify)
        finally:
            self.engine.tally[CLOSED] += "closing" in when and "unclosed" not in when  # También si se canceló.
        self._note(take=take, voiced=when["playing"] + take.onset - self.since if "playing" in when else None)
        if take.phrase is None:
            return None, False
        self.engine.tally[CUTS if take.cut else UNCUT] += 1
        self.steps.append(Step(CUT_IN, small=take.phrase.spent))
        if text is None or not frase.valid(take):
            self._note(end=REFUSED)
            return None, True
        return text, True

    def _speak(self, parts, phase="speaking", count=False):
        """Con el micrófono cerrado. count anota cuándo empezó la voz de la respuesta."""
        def emit(key, value):
            if value != "hablando":
                return self.emit(key, value)
            if count and self.steps[-1].voiced is None:
                self._note(voiced=perf_counter() - self.since)
            self.notify(phase)

        self.reader.play = speaker(self.chosen)
        self.reader._speak(parts, self.cancel, emit)
        check(self.cancel)


class Engine(lab.Engine):
    """Lo que dura toda la ventana. El presupuesto de la compuerta no se renueva al empezar otra conversación."""
    def excuse(self, step, steps):
        """La persona dice que no habló. Devuelve los pasos con esa nota."""
        self.tally[ALONE] += 1
        self.odd.append((step, steps[-2].take))
        return (*steps[:-1], replace(steps[-1], alone=True))

    def mark(self, step, talk):
        return replace(talk, steps=self.excuse(step, talk.steps))

    def talk(self, step, follow, ask_now, chosen, prepared, marks, cancel, notify):
        if not self.gate.left:
            raise TrialError(NO_MORE)
        return Charla(self, step, follow, ask_now, chosen, prepared, marks, cancel, notify).run()


def measure(engine, step, follow, ask_now, chosen, prepared, marks, cancel, notify):
    """Las dos preparaciones son las de la 18A.3. El resto son conversaciones."""
    if step < 2:
        return frase.measure(engine.voice, step, chosen, prepared, marks, cancel, notify)[0]
    return engine.talk(step, follow, ask_now, chosen, prepared, marks, cancel, notify)


def load(cancel, *, simulated=True):
    """Modelos locales. No lee la clave, no consulta y no abre el micrófono."""
    voice, ports = frase.load(cancel)
    speech, paced = silero.load(), Paced(motor())
    greeting = render(paced, GREETING, cancel)
    session = SesionHilo(Double(), budget=20 * SENDS) if simulated else SesionHilo()
    if not simulated:
        import alfred.llm  # noqa: F401  Su importación tarda y contaría en la primera respuesta.
    return Engine(voice, Reader(paced, voice.small, greeting, speech), session, simulated), ports


# Resumen

def excusable(talk):
    """Una detección de la que no salió texto también pudo ser espontánea."""
    last = talk.steps[-1] if talk.steps else None
    return last is not None and last.origin == CUT_IN and last.end == REFUSED and not last.alone


def _false(name, talk, i):
    """Si la interrupción i no era de la persona. En el control en silencio solo vale una que ella misma descarte."""
    step = talk.steps[i]
    return step.origin == CUT_IN and (step.alone or name == CONTROL and step.end != DISCARDED)


def met(name, talk):
    """La conversación necesita sus tres turnos, con una interrupción que corte y un seguimiento. El orden da igual."""
    steps, origins = talk.steps, [s.origin for s in talk.steps]
    cuts = [talk.steps[i - 1].take.cut and not _false(name, talk, i) for i, o in enumerate(origins) if o == CUT_IN]
    if name == CHAT:
        return len(steps) == SENDS and all(s.end == ANSWERED for s in steps) and FOLLOWED in origins and any(cuts) and all(cuts)
    if talk.end == SILENCE:
        return len(steps) == 1 and steps[0].take is not None and steps[0].take.heard.problem is None
    return talk.end == DISCARDED and len(steps) == 2 and cuts == [True]


def gap(name, talk):
    """Qué quedó sin probar si se completaron los tres turnos por un solo camino, o «». No cambia el veredicto."""
    origins = {s.origin for s in talk.steps}
    if name != CHAT or len(talk.steps) < SENDS or any(s.end != ANSWERED for s in talk.steps) or {CUT_IN, FOLLOWED} <= origins:
        return ""
    missing, when = ("el seguimiento", "durante la lectura") if CUT_IN in origins else ("la interrupción", "al terminar la lectura")
    return f"Se completaron los tres turnos. Quedó sin probar {missing}, porque las dos continuaciones llegaron {when}"


def _lines(name, talk, i):
    """Una intervención: qué pasó con el texto, cómo se leyó la respuesta y sus tiempos."""
    step, take = talk.steps[i], talk.steps[i].take
    text = f"   {i + 1} · {step.origin} · {step.end}"
    if step.end == REFUSED:
        before = talk.steps[i - 1].take
        text += f" ({before.phrase.refusal or before.fault or before.heard.problem})"
    if step.alone:
        text += ", y dijiste que no habías hablado"
    if step.screen:
        text += f" · solo en pantalla por {step.screen}"
    elif take is None:
        text += " · leída con el micrófono cerrado" if step.end == ANSWERED and step.voiced is not None else ""
    elif take.phrase is None:
        text += " · leída entera con el micrófono abierto" + (f", sin poder oírte ({take.heard.problem})" if take.heard.problem
                                                             else "")
    else:
        wrong = _false(name, talk, i + 1)
        text += (f" · {'falso corte' if wrong else 'corte'} a los {take.stop.given - take.onset:.1f} s de una lectura de "
                 f"{take.last - take.onset:.1f}" if take.cut else
                 f" · {'falsa ' if wrong else ''}detección al final, no consta que se acortara la lectura")
    times = [("hasta que hablaste", step.begin), ("Small", step.small), ("tu decisión", step.decided), ("IA", step.thought),
             ("hasta la voz de Serena", step.voiced)]
    known = " · ".join(f"{label} {value:.1f}" for label, value in times if value is not None)
    return [text] + ([f"      Segundos: {known}" + (" · corregiste el texto" if step.edited else "")] if known else [])


def told(name, talk):
    """Cómo acabó, en una línea."""
    return f"terminó por {talk.end}" + (f". {talk.why}" if talk.why else "") if talk.end != FAILED else f"falló. {talk.why}"


def _odd(found):
    """Lo que consta de las detecciones que la persona no provocó. Cifras sueltas, sin audio ni texto."""
    lines = lab._odd(found)
    for i, (_, take) in enumerate(found, 1):
        if take.near:
            lines[i] += (f". Al decidir, el sonido superaba el umbral en {take.near.db:.1f} dB y Silero marcó voz en "
                         f"{take.near.voiced} de las últimas {take.near.windows} ventanas")
    return lines


def summary(history, engine, steps, discarded=None, failures=(), redone=(), unclosed=False, hung=False):
    """Sin audio, frases, nombres de equipos ni rutas."""
    simulated, count, rejected = CONTROL in steps, engine.tally, engine.reader.rejected
    lines = lab._opening("18B.4 · Una conversación con interrupciones", simulated, history)
    talks = list(enumerate(history[2:], 2))
    for i, talk in talks:
        lines.append(f"{i + 1} · {steps[i]} · {told(steps[i], talk)} · seguimiento {'activado' if talk.follow else 'desactivado'}")
        for j in range(len(talk.steps)):
            lines += _lines(steps[i], talk, j)
    lines += ["En toda la ventana, también en conversaciones repetidas, canceladas o fallidas:",
              f"· Interrupciones: cortes {count[CUTS]} · detecciones sin corte {count[UNCUT]} · sin que hablaras {count[ALONE]}",
              f"· Textos por confirmar {count[HEARD]} · confirmados {count[SENT]} · descartados {count[DROPPED]} · rechazados con «Yo no "
              f"hablé» {count[DENIED]} · caducados {count[LATE]}",
              lab._asked(engine.gate, simulated),
              f"· Escuchas terminadas con el micrófono cerrado {count[CLOSED]} · sin confirmar {count[UNCLOSED]}"]
    if rejected:
        lines.append("· Sin saludo: " + " · ".join(f"{k} {n}" for k, n in sorted(rejected.items())))
    lines += _odd(engine.odd)
    lines += parada._pace([s.take for _, t in talks for s in t.steps if s.take is not None])
    lines += lab._lost(discarded, failures, redone, unclosed, hung)
    if len(history) == len(steps):
        for i, talk in talks:
            verdict = f"{steps[i]}: {'salió' if met(steps[i], talk) else 'no salió'} como pedía la consigna"
            lines.append(". ".join(filter(None, (verdict, gap(steps[i], talk)))) + ".")
    else:
        lines.append(f"Prueba incompleta, {len(history)} de {len(steps)} pasos.")
    lines.append("«Tu decisión» y «hasta que hablaste» son tu tiempo, no latencia. «IA» y «hasta la voz» cuentan desde que el texto "
                 "se pudo enviar.")
    return "\n".join(lines)
