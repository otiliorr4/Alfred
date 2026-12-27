"""Práctica 18B.2. Tras callar a Serena, la misma captura sigue hasta que la persona termina la frase.

Un solo flujo reproduce y capta. Al detectar una voz, la función de audio entrega silencio en lugar de a Serena y el
micrófono no se cierra ni se reabre. El hilo del detector resta el eco de lo que de verdad se entregó, conserva un
momento anterior a la decisión y nota el final de la frase. Con el micrófono ya cerrado, Small la transcribe aquí.
"""
from dataclasses import dataclass, replace
from threading import Lock
from time import perf_counter

import numpy as np

from . import cortes, eco, incremental as inc, intervencion as lab, observacion as obs, parada
from .capture import FPS, MODEL_RATE as RATE, CaptureError
from .cortes import TrialError
from .ensayo import load_small
from .filtro_voz import WINDOW as PIECE
from .intervencion import (ALONE, CALIBRATION, CLEAN, FALSE, HIT, KEYS, MIXED, REFERENCE, SOFT, SPEAK, UNKNOWN, VOICE, WINDOW)
from .observacion import START
from .parada import ALIGN, DETECTOR, phrase, valid
from .reconocer import NoTranscript, recognize

DENIAL, SHORT = "Negación", "Intervención corta"
MAIN = ALONE, VOICE, KEYS, SOFT, DENIAL, MIXED
STEPS = (CALIBRATION, REFERENCE, *MAIN, START, SHORT)
CONTROLS = lab.CONTROLS
HITS, CLEANS = sum(s not in CONTROLS for s in MAIN), sum(s in CONTROLS for s in MAIN)

HISTORY = .8  # Segundos anteriores a la decisión que se conservan.
PAUSE = 1.  # Sin voz según Silero, la frase ha terminado. Solo con el nivel, un teclado la alargaría.
AFTER = 6.  # Máximo desde la decisión, por muestras en el detector y por reloj en quien cierra el micrófono.
WAIT = 3.  # Segundos de reloj para que el detector acabe con el micrófono cerrado. Le queda un segundo de audio como mucho.
STILL = .2  # Sin bloques durante este tiempo antes del plazo, el equipo había dejado de responder.
GAP = .3  # Un silencio mayor separa dos voces. Solo para el diagnóstico del inicio.
POST = .3  # Lo que se conserva tras la última voz, para no perder un final suave.

PAUSED, LIMIT = "pausa", "límite de seis segundos"
PARTIAL, DOUBTFUL, FAILED = "captura incompleta", "transcripción dudosa", "el reconocedor falló"
GONE = "Serena ya había terminado"
HUNG = "El detector no terminó su trabajo. La toma no cuenta."

# Lo que valora la persona. La primera respuesta de cada pregunta es la buena.
CUT, FIRST, SENSE, END, LEAK = "Corte", "Primera palabra", "Sentido", "Final", "Serena se coló"
WHOLE, DOUBT = "Siguió hasta el final", "Duda"
ASKED = {CUT: ("Limpio", "Tardío", "Con ruido", WHOLE, DOUBT), FIRST: ("Sí", "No", DOUBT), SENSE: ("Sí", "No", DOUBT),
         END: ("Sí", "No", DOUBT), LEAK: ("No", "Sí", DOUBT)}
GOOD = {question: answers[0] for question, answers in ASKED.items()}


@dataclass(frozen=True)
class Phrase:
    """La captura de una frase y su transcripción. Nunca contiene el texto."""
    seconds: float = 0.  # Audio que recibe Small.
    before: float = 0.  # De ellos, anteriores a la decisión.
    margin: float | None = None  # Lo conservado antes del último tramo que marcó Silero. Ver Listener.margin.
    ended: str | None = None
    refusal: str | None = None  # Por qué no hay texto.
    spent: float | None = None  # Segundos de reloj de la transcripción.
    open: float | None = None  # Segundos de reloj desde pedir silencio hasta empezar a cerrar el micrófono.


@dataclass(frozen=True)
class Near:
    """Lo que midió el detector al decidir. Diagnóstico sin audio: no interviene en nada."""
    db: float  # Cuánto superaba el residuo el umbral de nivel.
    voiced: int  # Ventanas que Silero marcó en el último segundo, de windows ya evaluadas.
    windows: int


@dataclass(frozen=True)
class Take(parada.Take):
    phrase: Phrase | None = None  # None si nadie interrumpió.
    near: Near | None = None


@dataclass(frozen=True)
class Voice(parada.Voice):
    small: object = None


def signals(scenario):
    return {SPEAK: lab.WHEN[SPEAK]} if scenario in (DENIAL, SHORT) else obs.signals(scenario)


def load(cancel):
    """Small, Serena y Silero, antes de que se pueda abrir el micrófono."""
    try:
        small = load_small()
    except CaptureError:
        raise TrialError("Falta Small, el reconocedor local, o está dañado. Sin él no se abre el micrófono. Revisa la "
                         "instalación y vuelve a cargar.") from None
    if cancel.is_set():
        raise InterruptedError
    return Voice(**vars(parada.prepare(cancel)), small=small), cortes.scan(cancel)


# La captura

class Listener(obs.Watched):
    """El detector de siempre. Además guarda la voz sin eco y, tras decidir, nota cuándo acaba la frase.

    Todo se cuenta en muestras del mismo residuo, así que no hay ningún empalme al pasar de un estado a otro.
    """
    def __init__(self, *args, **options):
        super().__init__(*args, **options)
        self.kept, self.count = np.zeros(round((HISTORY + AFTER) * RATE) + inc.FRAME, dtype=np.float32), 0
        self.began = self.voiced = self.decided = self.ended = self.near = None
        self.recent = []  # Si Silero marcó voz en cada ventana del último segundo.

    def _keep(self, x):
        """Antes de decidir solo queda lo último. Después, todo."""
        extra = self.count + len(x) - round(HISTORY * RATE) if self.decided is None else 0
        if extra > 0:
            self.kept[:self.count - extra] = self.kept[extra:self.count]
            self.count -= extra
        self.kept[self.count:self.count + len(x)] = x
        self.count += len(x)

    def _recover(self, stop):
        """Lo captado mientras se alineaba, ya sin eco. Una voz temprana pudo empezar ahí."""
        oldest = self.played.count - len(self.played.data) + eco.TAPS + inc.HALF + self.model.delay + int(np.ceil(self.shift)) + 1
        start = max(0, stop - round(HISTORY * RATE), self.mic.count - len(self.mic.data), oldest)
        if start < stop:
            self._keep(self.mic.get(start, stop) - self._echo(start, stop - start, self.shift))

    def _frame(self, x, block):
        if not self.frames:
            self._recover(self.cursor - inc.FRAME)
        self._keep(x)
        before = self.filled
        super()._frame(x, block)
        if self.failed:
            return
        if self.filled < before and self.decided is None:
            self.recent = [*self.recent, self.speech[1]][-(RATE // PIECE):]
        if self.filled < before and self.speech[1]:  # Una ventana completa con voz.
            end = self.cursor - self.filled
            if self.voiced is None or end - PIECE - self.voiced > GAP * RATE:
                self.began = end - PIECE
            self.voiced = end
        if self.combined is None:
            return
        if self.decided is None:
            self.decided = self.cursor
            self.near = Near(float(np.sort(self.levels)[2] - self.limit), sum(self.recent), len(self.recent))
            # El final de Serena ya no limita nada. Se pone más allá del máximo de la frase.
            self.stop = self.loss.stop = self.cursor + round((AFTER + 1) * RATE)
        if self.cursor - self.voiced >= PAUSE * RATE:
            self.ended = PAUSED
        elif self.cursor - self.decided >= AFTER * RATE:
            self.ended = LIMIT
        if self.ended:
            self.status = inc.FINISHED

    @property
    def before(self):
        """Segundos conservados de antes de decidir."""
        return (self.count - self.cursor + self.decided) / RATE

    @property
    def margin(self):
        """Segundos conservados antes del último tramo de actividad según Silero, que no sabe de quién es.

        Negativo si ese tramo venía de antes de lo conservado. None si ya lo marcaba al empezar a escuchar.
        """
        return None if self.began < self.begin + self.wait + PIECE else (self.count - self.cursor + self.began) / RATE

    def clip(self):
        """Una copia desde lo más antiguo conservado hasta poco después de la última voz."""
        return self.kept[:max(0, self.count - max(0, self.cursor - self.voiced - round(POST * RATE)))].copy()

    def close(self):
        super().close()
        self.kept.fill(0)


class Cut(parada.Cut):
    """Callar ya no cierra el flujo. Se cierra cuando el detector da la frase por acabada o cuando vence el plazo.

    El plazo corre por reloj desde la petición y nadie puede alargarlo, tampoco un detector que se atasque después.
    """
    stays = AFTER + 2

    def __init__(self):
        super().__init__()
        self.ended = self.closing = None

    def request(self):
        if self.asked is None and not self.over:
            self.asked = perf_counter()

    def complete(self):
        """El detector ya no necesita más audio."""
        self.ended = perf_counter()
        self.wake.set()

    def left(self):
        return float("inf") if self.asked is None else self.asked + AFTER - perf_counter()

    def shuts(self):
        return self.wake.is_set() or self.left() <= 0

    @property
    def expired(self):
        """Si el detector no acabó a tiempo. Que termine después con lo que tenía pendiente no lo cambia."""
        return self.asked is not None and (self.ended is None or self.ended - self.asked >= AFTER)


class Follower(parada.Cutter):
    """La ruta de la 18B.1, que tras pedir el corte sigue hasta el final de la frase.

    El audio lo borra quien acabe el último, su hilo o la toma. Así un detector atascado no se queda sin lo que usa.
    """
    def __init__(self, *args):
        super().__init__(*args)
        self.lock, self.users = Lock(), 1

    def start(self):
        self.users = 2
        self.thread.start()

    def leave(self):
        with self.lock:
            self.users -= 1
            if self.users:
                return
        self.detector.close()
        self.line.blocks.fill(0)

    def sent(self, i, size):
        """Lo que se calló nunca sonó. Restarlo metería a Serena en negativo."""
        pos = self.cut.pos
        return super().sent(i, size) if pos is None or i * size < pos else np.zeros(size, dtype=np.float32)

    def decided(self):
        super().decided()
        return self.cut.asked is None  # El flujo ya había terminado y no hay nada más que oír.

    def run(self):
        try:
            super().run()
            if self.cut.asked is not None:
                self.cut.complete()
        finally:
            self.leave()


# Una toma

def measure(voice, step, chosen, prepared, marks, cancel, notify):
    """Devuelve la toma y, aparte, el texto o None. Las dos preparaciones son las de la 18A.3."""
    if step < 2:
        with obs.unswept():
            return lab.measure(voice, step, chosen, prepared, marks, cancel, notify, confirm=True), None
    return listen(voice, voice.clips[phrase(step)], signals(STEPS[step]), chosen, prepared, marks, cancel, notify)


def listen(voice, script, cues, chosen, prepared, marks, cancel, notify):
    """Serena lee script, a la frecuencia voice.hz, y se calla si alguien habla. cues son las señales de pantalla.

    Devuelve lo mismo que measure. Lo que diga el texto de script no llega al detector ni al reconocedor.
    """
    with obs.unswept():
        take, clip = _talk(voice, script, cues, chosen, prepared, marks, cancel, notify)
    try:
        return _read(voice.small, take, clip, cancel, notify)
    finally:
        clip.fill(0)


def _talk(voice, script, cues, chosen, prepared, marks, cancel, notify):
    if cancel.is_set():
        raise InterruptedError
    import sounddevice as sd

    fitted, reference = prepared
    played, rate, channels, device = eco.located(sd, script, voice.hz, chosen)
    if rate != fitted.rate:
        raise TrialError("Cambió la configuración de audio desde la calibración. Reinicia la serie.")
    onset, last, stop = obs.timeline(played, rate, fitted.model)
    due = {cue: round((onset + at) * FPS) for cue, at in cues.items()}
    cut, line = Cut(), obs.Line(rate // FPS)
    detector = Listener(fitted.model, reference.rest, rate, inc.Silero(voice.vad), align=ALIGN, stop=stop)
    route = Follower(cut, DETECTOR, detector, line, played, cancel, notify)
    try:
        route.start()
        try:
            closed = obs.play(sd, played, rate, channels, device, line, due, marks, cancel, notify, cut)
        finally:  # El cierre ya se avisó. Un detector lento no lo retrasa.
            line.ended = True
            route.thread.join(WAIT)
            hung = route.thread.is_alive()
            if hung:
                notify("hung")
        if hung:
            raise TrialError(HUNG)  # Sin leer nada de un detector que sigue trabajando.
        if cancel.is_set():
            raise InterruptedError
        heard, done, expired = route.result(None), cut.result(rate), cut.expired
        if expired and heard.problem == obs.STOPPED:  # El flujo lo cerró el plazo. Solo falló si ya no llegaba audio.
            silent = cut.asked + AFTER - line.stamps[(line.count - 1) % len(line.stamps)] > STILL
            heard = replace(heard, problem=obs.STUCK if silent else None)
        seen = {cue: frame / FPS for cue, frame in marks.seen.items()}
        reached = (done.given if done else len(played) / rate) - lab.LATE
        late = any(at / FPS < reached if cue not in seen else seen[cue] - at / FPS > lab.LATE for cue, at in due.items())
        # Con la frase ya completa, una pérdida al cerrar no importa. La que la interrumpe está en heard.problem.
        fault = (obs.UNCLOSED if not closed else line.fault if heard.at is not None and done is None and line.fault else
                 obs.LATE_CUE if late else None)
        obs._repeatable({DETECTOR: heard}, fault)
        until = min([stop, *seen.values()] + ([heard.at - WINDOW / FPS] if heard.at is not None else []))
        level = None if heard.began is None else obs.level(detector.match, heard.began, until)
        clip, said = np.zeros(0, dtype=np.float32), None
        if heard.at is not None:
            refusal = (obs.UNCLOSED if not closed else GONE if done is None else PARTIAL if heard.problem else
                       LIMIT if expired or detector.ended == LIMIT else None)
            if refusal is None:
                clip = detector.clip()
            said = Phrase(len(clip) / RATE, detector.before, detector.margin, LIMIT if expired else detector.ended, refusal,
                          open=None if done is None else cut.closing - cut.asked)
        return Take(onset, last, seen, heard, done, level, fault, said, detector.near), clip
    finally:
        route.leave()


def _read(small, take, clip, cancel, notify):
    """La transcripción, con el micrófono ya cerrado. Sin pistas ni correcciones."""
    if take.phrase is None or take.phrase.refusal:
        return take, None
    notify("transcribing")
    start, text, refusal = perf_counter(), None, None
    try:
        text = recognize(small, clip, cancel, require_all=True, limit=HISTORY + AFTER + 1).text
    except NoTranscript:
        refusal = DOUBTFUL
    except Exception:
        refusal = FAILED  # Sin detalles, que podrían llevar texto.
    if cancel.is_set():
        raise InterruptedError
    return replace(take, phrase=replace(take.phrase, refusal=refusal, spent=perf_counter() - start)), text


# Puntuación. El escenario, las señales y lo valorado solo se usan aquí, con la toma ya terminada.

def outcome(step, take):
    return parada.outcome(step, take, STEPS)


def shown(take):
    """Si hubo una transcripción que valorar."""
    return take.phrase is not None and take.phrase.refusal is None


def asked(take):
    """Las preguntas de esta toma. Sin texto solo queda cómo sonó."""
    return tuple(ASKED) if shown(take) else (CUT,)


def stage(step, take, felt):
    """Hasta dónde llegó una frase: 1 corte útil, 2 captura cerrada por pausa, 3 transcripción, 4 completa para la persona."""
    felt = felt or {}
    steps = (outcome(step, take) == HIT, take.phrase is not None and take.phrase.ended == PAUSED and
             take.phrase.refusal not in (PARTIAL, obs.UNCLOSED, GONE), shown(take),
             valid(take) and all(felt.get(q) == GOOD[q] for q in (FIRST, SENSE, END, LEAK)))
    return next((i for i, ok in enumerate(steps) if not ok), len(steps))


def ready(takes, felt):
    """Las cuatro frases completas y ningún falso corte, sin fallos. Cómo sonó el corte se anota aparte."""
    main = takes[:len(MAIN)]
    return len(main) == len(MAIN) and all(
        valid(t) and outcome(i, t) == CLEAN if STEPS[i] in CONTROLS else stage(i, t, felt.get(i)) == 4
        for i, t in enumerate(main, 2))


# Resumen

def told(step, take):
    return parada.told(step, take, STEPS)


def _phrase(take):
    p = take.phrase
    if p is None:
        return "Sin captura ni transcripción"
    if p.refusal in (PARTIAL, obs.UNCLOSED, GONE):
        return f"Captura: no vale, {take.heard.problem or p.refusal} · Transcripción: no se hizo"
    if p.refusal == LIMIT:
        return f"Captura: llegó al {LIMIT} · Transcripción: no se hizo"
    text = f"Captura: {p.seconds:.1f} s, {p.before:.1f} de antes de decidir, cerrada por pausa · Transcripción: "
    return text + (f"rechazada, {p.refusal}" if p.refusal else "mostrada") + f", en {p.spent:.1f} s"


def _felt(take, felt):
    names = {q: q if q == LEAK else q.lower() for q in ASKED}
    return "Valoraste: " + ", ".join(f"{names[q]}: {felt.get(q, 'pendiente').lower()}" for q in asked(take))


def disagree(take, felt):
    """Lo oído contradice lo registrado sobre el corte. No dice cuál de los dos falla."""
    return felt.get(CUT) not in (None, DOUBT) and take.cut == (felt[CUT] == WHOLE)


def _head(takes, felt):
    main = list(enumerate(takes[:len(MAIN)], 2))
    spoken = [stage(i, t, felt.get(i)) for i, t in main if STEPS[i] not in CONTROLS]
    kinds = [(outcome(i, t), t) for i, t in main if STEPS[i] in CONTROLS]
    blind = sum(k == UNKNOWN for k, _ in kinds) + sum(outcome(i, t) == UNKNOWN for i, t in main if STEPS[i] not in CONTROLS)
    return [f"Principal: {spoken.count(4)}/{HITS} frases completas, {sum(k == FALSE for k, _ in kinds)}/{CLEANS} falsos cortes en "
            f"controles" + (f" · {blind} no {'evaluable' if blind == 1 else 'evaluables'}" if blind else ""),
            f"De las {HITS} frases, cuántas pasaron cada paso: corte {sum(n >= 1 for n in spoken)}, captura "
            f"{sum(n >= 2 for n in spoken)}, transcripción {sum(n >= 3 for n in spoken)}, valoración {spoken.count(4)}"]


def _times(takes):
    cuts, phrases = [t for t in takes if t.stop], [t.phrase for t in takes if shown(t)]
    lines = []
    if cuts:
        lines += [f"Tiempos de {len(cuts)} {'corte' if len(cuts) == 1 else 'cortes'}, medianas:",
                  f"· Del final del sonido que decide a pedir silencio: {obs._ms([t.heard.emitted - t.heard.at for t in cuts])}. "
                  "Suma muestras y reloj",
                  f"· De pedirlo a entregar silencio: {obs._ms([t.stop.attended for t in cuts])}. Reloj"]
        queue = [t.stop.latency for t in cuts if t.stop.latency is not None]
        if queue:
            lines.append(f"· Voz en cola que aún suena después, según el equipo: {obs._ms(queue)}")
        lines.append("  Nada de esto mide cuándo se callan las bocinas. Para eso está lo que oíste.")
    held = [(t.phrase.open, t.stop.closed) for t in cuts if t.phrase and t.phrase.open is not None]
    if held:
        slow = [shut - start for start, shut in held if shut is not None]
        lines.append(f"Micrófono tras pedir silencio: empezó a cerrarse a los {max(start for start, _ in held):.1f} s como máximo"
                     + (f". El sistema tardó {1000 * max(slow):.0f} ms como máximo en confirmarlo" if slow else "") + ". Reloj")
    if phrases:
        lines.append(f"Frases transcritas: {len(phrases)}. Audio anterior a la decisión: {min(p.before for p in phrases):.1f} s como "
                     f"mínimo. Transcripción: {max(p.spent for p in phrases):.1f} s como máximo")
        lines += _margins([p.margin for p in phrases])
    return lines


def _margins(margins):
    """Dónde empezó el último tramo que marcó Silero. Fuera del audio conservado no se sabe qué era ni si falta algo."""
    known, blind = [m for m in margins if m is not None], margins.count(None)
    inside, early = [m for m in known if m >= 0], [-m for m in known if m < 0]
    lines = []
    if inside:
        lines.append(f"· Audio conservado antes del último tramo que Silero marcó como voz: {min(inside):.2f} s como mínimo, en "
                     f"{_count(len(inside))}")
    if early:
        lines.append(f"· En {_count(len(early))}, Silero ya marcaba actividad antes del audio conservado, hasta {max(early):.2f} s "
                     "antes. Se desconoce su origen. Por sí solo no indica que falte voz tuya")
    if blind:
        lines.append(f"· En {_count(blind)}, Silero ya marcaba actividad al empezar a escuchar. No se sabe desde cuándo ni su origen")
    return lines


def _count(n):
    return f"{n} {'frase' if n == 1 else 'frases'}"


def _verdict(takes, felt, done):
    if not done:
        return "Serie incompleta. Sin decisión."
    main = takes[:len(MAIN)]
    broken = sum(not valid(t) for t in main)
    doubts = sum(DOUBT in felt.get(i, {}).values() for i in range(2, 2 + len(MAIN)))
    return (f"{'Cumple' if ready(takes, felt) else 'No cumple'} el objetivo exploratorio de {HITS}/{HITS} frases completas y "
            f"0/{CLEANS} falsos cortes." + (f" Tomas con un fallo, que no valen para cumplirlo: {broken}." if broken else "")
            + (f" Tomas con alguna duda: {doubts}." if doubts else ""))


def summary(history, felt=None, discarded=None, failures=(), redone=(), unclosed=False, pending=False, hung=False):
    """Sin audio, frases, nombres de equipos ni rutas. Con la serie o la última valoración a medias no hay resultados."""
    takes, felt, done = history[2:], felt or {}, len(history) == len(STEPS) and not pending
    lines = ["Alfred · Práctica 18B.2 · La frase completa tras interrumpir a Serena"]
    if history:
        c = history[0].calibration
        text = f"Preparación (no cuenta): Serena {c.original - c.background:.1f} dB sobre el fondo"
        lines.append(text + (f", la resta quita {history[1].drop:.1f} dB" if len(history) > 1 else ""))
    if not done:
        lines.append(f"Copia parcial, {len(history)} de {len(STEPS)} tomas" +
                     (". Los resultados aparecen al terminar." if len(history) < len(STEPS) else
                      ": falta valorar la última. Después aparecen los resultados."))
    else:
        lines += _head(takes, felt)
        for title, steps in (("Cada toma. Los tiempos cuentan desde la voz de Serena:", range(2, 2 + len(MAIN))),
                             ("Exploratorias, aparte del objetivo:", range(2 + len(MAIN), len(STEPS)))):
            lines.append(title)
            for i in steps:
                take = takes[i - 2]
                lines += [f"{i + 1} · {STEPS[i]} · {told(i, take)}", f"   {_phrase(take)}", f"   {_felt(take, felt.get(i, {}))}"]
        for title, found in (("Cortes que sonaron tarde o con ruido, en", lambda t, f: t.cut and f.get(CUT) in ASKED[CUT][1:3]),
                             ("Lo oído y lo registrado no coinciden en", disagree)):
            odd = [str(i + 1) for i, t in enumerate(takes, 2) if found(t, felt.get(i, {}))]
            if odd:
                lines.append(f"{title}: {', '.join(odd)}")
        lines += [*_times(takes), *lab._shown(takes[:len(MAIN)])]
    lines += parada._pace(takes)
    lines += [f"· Toma {i + 1}, {lab._low(STEPS[i])}, con un fallo: {t.fault or t.heard.problem}"
              for i, t in enumerate(takes, 2) if not valid(t)]
    if done:
        lines += parada._levels(takes)
    counts = discarded or {}
    lines.append(f"Tomas descartadas: {counts.get('repetidas', 0)} repetidas, {counts.get('canceladas', 0)} canceladas, "
                 f"{counts.get('fallidas', 0)} fallidas")
    lines += [f"· Repetida la {i + 1}, {lab._low(STEPS[i])}" + (f": había dado {text}" if done else "") for i, text in redone]
    lines += [f"· Fallida la {i + 1}: {text}" for i, text in failures]
    if unclosed:
        lines.append("El sistema no confirmó el cierre del micrófono en la última toma iniciada. No se abrió otra después.")
    if hung:
        lines.append("El detector no terminó en la última toma iniciada. No se abrió otra después.")
    lines.append(_verdict(takes, felt, done))
    if done:
        lines.append("El tiempo desde HABLA incluye tu reacción. Si la valoración dice que falta algo, los datos de Silero orientan, "
                     "pero no prueban si fue la captura o Small.")
    return "\n".join(lines)
