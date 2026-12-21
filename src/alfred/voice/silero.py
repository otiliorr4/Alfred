"""Detector local de voz para la 16A. Decide por tramas, sin guardar audio."""
import numpy as np

from .capture import CaptureError, FPS, MODEL_RATE

WINDOW, CONTEXT = 512, 64  # 32 ms a 16 kHz y las muestras previas que espera el modelo.
SPEECH, SILENCE = .5, .35  # Entrar en voz exige más que mantenerse en ella.


class Speech:
    """Una escucha. Conserva el estado del modelo y menos de una ventana de audio."""

    def __init__(self, session):
        self.session = session
        self.resampler = None
        self.h = np.zeros((1, 1, 128), dtype="float32")
        self.c = self.h.copy()
        self.context = np.zeros(CONTEXT, dtype="float32")
        self.waiting = np.zeros(0, dtype="float32")
        self.voiced = False

    def __call__(self, block):
        """Indica si la última ventana completa contiene voz. No consulta audio futuro."""
        try:
            self.waiting = np.concatenate([self.waiting, *self._convert(block)])
            while len(self.waiting) >= WINDOW:
                window, self.waiting = self.waiting[:WINDOW], self.waiting[WINDOW:]
                score, self.h, self.c = self.session.run(None, {
                    "input": np.concatenate([self.context, window])[None], "h": self.h, "c": self.c})
                self.context = window[-CONTEXT:]
                score = float(np.asarray(score).item())
                if not 0 <= score <= 1:  # También descarta NaN.
                    raise ValueError
                self.voiced = score >= (SILENCE if self.voiced else SPEECH)
        except Exception:
            raise CaptureError("Falló el detector local de voz. Vuelve a intentarlo.") from None
        return self.voiced

    def _convert(self, block):
        import av

        rate = len(block) * FPS
        if self.resampler is None:
            self.resampler = av.AudioResampler(format="flt", layout="mono", rate=MODEL_RATE)
        frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(block, dtype="float32")[None, :],
                                           format="flt", layout="mono")
        frame.sample_rate = rate
        return [part.to_ndarray()[0] for part in self.resampler.resample(frame)]


def load():
    """Usa los pesos incluidos en faster-whisper. Devuelve un detector nuevo por escucha."""
    try:
        from faster_whisper.vad import get_vad_model
        session = get_vad_model().session
    except Exception:
        raise CaptureError("No se pudo cargar el detector local de voz de faster-whisper.") from None
    return lambda: Speech(session)
