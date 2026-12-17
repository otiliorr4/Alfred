"""Inferencia en CPU con el perfil M5 del modelo local Supertonic 3."""
import json
import unicodedata

import numpy as np
import onnxruntime as ort

from .modelo import SERENA, SERENA_FILES, verify


def _read(name):
    return json.loads((SERENA / name).read_text(encoding="utf-8"))


class Spanish:
    def __init__(self):
        if not verify(SERENA, SERENA_FILES):
            raise ValueError("Revisa los archivos de Serena.")
        cfg = _read("onnx/tts.json")
        self.vocab = _read("onnx/unicode_indexer.json")
        self.hz = cfg["ae"]["sample_rate"]
        k = cfg["ttl"]["chunk_compress_factor"]
        self.features = cfg["ttl"]["latent_dim"] * k
        self.stride = cfg["ae"]["base_chunk_size"] * k
        style = _read("voice_styles/M5.json")
        self.style = {key: np.asarray(style[key]["data"], dtype=np.float32).reshape(style[key]["dims"])
                      for key in ("style_dp", "style_ttl")}
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        options.inter_op_num_threads = 1
        options.log_severity_level = 3
        self.pipeline = {}
        for name in ("duration_predictor", "text_encoder", "vector_estimator", "vocoder"):
            self.pipeline[name] = ort.InferenceSession(
                str(SERENA / "onnx" / (name + ".onnx")), sess_options=options,
                providers=["CPUExecutionProvider"],
            )

    def render(self, sentence, rng, *, cancel, steps=10, speed=1.05):
        def check():
            if cancel.is_set():
                raise InterruptedError

        check()
        sentence = unicodedata.normalize("NFKD", sentence)
        if len(sentence) > 300 or any(ord(c) >= len(self.vocab) for c in sentence):
            raise ValueError("Texto no compatible con esta voz.")
        tokens = np.array([[self.vocab[ord(c)] for c in "<es>" + sentence + "</es>"]], np.int64)
        if tokens.min() < 0:
            raise ValueError("Caracteres sin pronunciación.")
        mask = np.ones((1, 1, tokens.shape[-1]), np.float32)
        # El predictor estima segundos. El vocoder trabaja en bloques de muestras.
        duration = self.pipeline["duration_predictor"].run(None, {
            "text_ids": tokens, "style_dp": self.style["style_dp"], "text_mask": mask,
        })[0]
        frames = round(duration.item() * self.hz / speed)
        if not 0 < frames < self.hz * 20:
            raise ValueError("Duración fuera del límite de voz.")
        count = (frames + self.stride - 1) // self.stride
        style = self.style["style_ttl"]
        enc = self.pipeline["text_encoder"].run(None, {
            "text_ids": tokens, "style_ttl": style, "text_mask": mask,
        })[0]
        condition = dict(text_emb=enc, style_ttl=style, text_mask=mask,
                         latent_mask=np.ones((1, 1, count), np.float32),
                         total_step=np.array([steps], np.float32))
        latent = rng.standard_normal((1, self.features, count), dtype=np.float32)
        for step in range(steps):
            check()
            inputs = dict(condition, noisy_latent=latent, current_step=np.array([step], np.float32))
            latent = self.pipeline["vector_estimator"].run(None, inputs)[0]
        check()
        audio = self.pipeline["vocoder"].run(None, {"latent": latent})[0].ravel()[:frames]
        if not np.isfinite(audio).all():
            raise ValueError("Síntesis inválida.")
        return audio
