"""Banco de dictado independiente. No importa el asistente ni ejecuta herramientas."""
import argparse
from queue import Empty, SimpleQueue
from threading import Event, Thread
from time import monotonic
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText

from alfred.voice.capture import CaptureCancelled, CaptureError, NoActivity, capture
from alfred.voice.medicion import BLOCKS, MODELS_AB, compare, prepare, summary
from alfred.voice.modelo import verify

BG, INK, MUTED = "#eff4f5", "#112b40", "#426174"
GREEN, MINT, WHITE, GOLD = "#00654e", "#89ecc8", "#ffffff", "#ffdb91"


class Practica:
    number = "08"
    description = "Una toma para Base y Small. Solo transcribe, sin ejecutar las frases."
    blocks = BLOCKS
    names = tuple(MODELS_AB)
    report = staticmethod(summary)
    control = None

    def __init__(self, root, record=capture, evaluate=compare):
        self.root, self.record, self.evaluate = root, record, evaluate
        self.block = 0
        self.clips = []
        self.history = {}
        self.job = None
        self.events = SimpleQueue()
        self.closed = False
        root.title(f"Alfred   ·   Práctica {self.number}")
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<F8>", lambda e: self.grabar())
        root.bind("<Escape>", lambda e: self.cancel())
        page = tk.Frame(root, bg=BG, padx=18, pady=13)
        page.pack(fill="both", expand=True)

        def label(parent, text, color=INK, size=11, weight="normal", **kw):
            w = tk.Label(parent, text=text, fg=color, bg=parent["bg"], font=("Segoe UI", size, weight),
                         anchor="w", justify="left", **kw)
            w.pack(fill="x")
            return w

        def btn(parent, text, action, bg=WHITE, fg=GREEN):
            w = tk.Button(parent, text=text, command=action, bg=bg, fg=fg, relief="flat",
                          font=("Segoe UI", 10, "bold"), cursor="hand2", padx=12, pady=6)
            w.pack(side="left", padx=(0, 6))
            return w

        label(page, f"Alfred    /    {self.number}    ·    Prueba de dictado", GREEN, 14, "bold")
        label(page, self.description, MUTED, 10)
        panel = tk.Frame(page, bg=INK, padx=15, pady=10)
        panel.pack(fill="x", pady=9)
        self.title = label(panel, "", MINT, 10, "bold")
        self.phrase = label(panel, "", WHITE, 16, "bold", wraplength=600, height=2)
        self.state = label(panel, "", GOLD, 11, "bold", wraplength=600)
        self.bar = ttk.Progressbar(panel, maximum=6)
        self.bar.pack(fill="x", pady=(7, 2))
        actions = tk.Frame(page, bg=BG)
        actions.pack(fill="x")
        self.start = btn(actions, "Grabar · F8", self.grabar, GREEN, WHITE)
        self.undo = btn(actions, "Repetir anterior", self.repetir)
        self.run = btn(actions, "Comparar", self.comparar, INK, WHITE)
        self.stop = btn(actions, "Cancelar · Esc", self.cancel, WHITE, "#963b34")
        self.guide = label(page, "", MUTED, 10, wraplength=610, height=2)
        self.output = ScrolledText(page, width=70, height=10, bg=WHITE, fg=INK, relief="flat",
                                   padx=12, pady=9, wrap="word", font=("Segoe UI", 11), state="disabled")
        self.output.pack(fill="both", expand=True, pady=(2, 8))
        self.output.tag_configure("head", foreground=GREEN, font=("Segoe UI", 11, "bold"))
        footer = tk.Frame(page, bg=BG)
        footer.pack(fill="x")
        self.copy = btn(footer, "Copiar resumen", self.copiar)
        self.next = btn(footer, "Siguiente bloque", self.siguiente)
        self.info = label(page, "Sin archivos de audio. El resumen solo incluye métricas.", MUTED, 9)
        self.root.minsize(625, 530)
        self.refresh()
        self.root.after(40, self.poll)

    def refresh(self, status=""):
        name, refs = self.blocks[self.block]
        count = len(self.clips)
        done = self.block in self.history
        ready = count == len(refs)
        busy = self.job is not None
        self.title["text"] = f"BLOQUE {self.block+1} / {len(self.blocks)}    ·    {name.upper()}"
        if done:
            self.phrase["text"] = "Resultados del bloque"
            hint = "Copia el resumen antes de cerrar. Puedes continuar con otro bloque."
            guide = "WER mide errores por palabra. Menor es mejor. El resumen acumula los bloques terminados."
        elif ready:
            self.phrase["text"] = f"{count} tomas listas"
            hint = "Pulsa Comparar. El micrófono está cerrado."
            guide = "Se reutiliza cada toma. El cálculo puede tardar un poco."
        else:
            self.phrase["text"] = f"{count+1} / {len(refs)}    {refs[count]}"
            hint = "Pulsa F8 y espera a «Habla ahora»."
            guide = "Guarda silencio 1.5 s y luego lee la frase una vez a tu ritmo. Tienes 4.5 s para hablar."
            if self.block == self.control:
                hint = "Pulsa F8. No hables durante los seis segundos."
                guide = "Espera 1.5 s en silencio. Sigue la consigna cuando aparezca la señal."
        if done and self.block == self.control:
            hint = "Copia el resumen de todos los bloques antes de cerrar."
            guide = "Filtrada = el detector descartó la toma. Texto = Small transcribió algo sin voz."
        self.guide["text"] = guide
        self.state["text"] = status or hint
        self.bar["value"] = 0
        for b, enabled in ((self.start, not busy and not ready and not done),
                           (self.undo, not busy and count > 0),
                           (self.run, not busy and ready),
                           (self.next, done and self.block + 1 < len(self.blocks)),
                           (self.copy, bool(self.history) and not busy),
                           (self.stop, busy and not self.job.is_set())):
            b["state"] = "normal" if enabled else "disabled"
        if not busy:
            self.display()

    def display(self):
        out = self.output
        out.configure(state="normal")
        out.delete("1.0", "end")
        refs = self.blocks[self.block][1]
        if self.block in self.history:
            scores = self.history[self.block]
            lines = self.report({self.block: scores}).splitlines()
            for line in lines[2:]:
                out.insert("end", line.split(" · CPU")[0] + "\n", "head")
            for i, ref in enumerate(refs):
                out.insert("end", f"\n{i+1}. {ref}\n", "head")
                for name in self.names:
                    score = scores[name]
                    empty = "Sin texto claro"
                    if self.block == self.control:
                        empty = "Filtrada antes de Small" if score.skipped[i] else "Sin texto"
                    out.insert("end", f"{name}    {score.texts[i] or empty}\n")
        else:
            out.insert("end", "Tomas del bloque\n", "head")
            for i, ref in enumerate(refs):
                mark = "✓" if i < len(self.clips) else str(i+1)
                out.insert("end", f"{mark}    {ref}\n", "head" if i == len(self.clips) else ())
        out.configure(state="disabled")
        out.yview_moveto(0)

    def begin(self, kind):
        token = self.job = Event()
        self.deadline = monotonic() + (12 if kind == "record" else 240)
        self.refresh("Abriendo micrófono…" if kind == "record" else "Preparando modelos…")
        block, clips = self.block, tuple(self.clips)
        events, record, evaluate = self.events, self.record, self.evaluate

        control = block == self.control

        def emit(key, value):
            events.put((token, key, value))

        def work():
            try:
                if kind == "record":
                    try:
                        result = record(token, lambda sec, level: emit("progress", sec))
                    except NoActivity:
                        if not control:
                            raise
                        result = None
                else:
                    result = evaluate(block, clips, token, lambda s: emit("status", s))
            except CaptureCancelled:
                emit("error", "Operación cancelada.")
            except CaptureError as exc:
                emit("error", str(exc))
            except Exception:
                emit("error", "Revisa la entrada de Windows." if kind == "record" else
                     "No pude comparar. Revisa los modelos y la memoria libre.")
            else:
                emit(kind, result)

        Thread(target=work, daemon=True).start()

    def grabar(self):
        if (not self.job and not self.closed and self.block not in self.history
                and len(self.clips) < len(self.blocks[self.block][1])):
            self.begin("record")

    def repetir(self):
        if not self.job and self.clips:
            self.clips.pop()
            self.refresh("Repite esta toma con F8.")

    def comparar(self):
        if not self.job and len(self.clips) == len(self.blocks[self.block][1]):
            self.begin("compare")

    def siguiente(self):
        if self.block in self.history and self.block + 1 < len(self.blocks) and not self.job:
            self.block += 1
            self.refresh()

    def copiar(self):
        if self.history:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.report(self.history))
            self.info["text"] = "Resumen copiado. Puedes pegarlo en el chat con Ctrl + V."

    def cancel(self):
        if self.job:
            self.job.set()
            self.refresh("Cancelando…")

    def poll(self):
        if self.closed:
            return
        if self.job and not self.job.is_set() and monotonic() > self.deadline:
            self.cancel()
        while True:
            try:
                token, key, value = self.events.get_nowait()
            except Empty:
                break
            if token is not self.job:
                continue
            if key in ("progress", "status"):
                if not token.is_set():
                    if key == "progress":
                        self.bar["value"] = value
                        cue = "Habla ahora"
                        if self.block == self.control:
                            cue = "Sigue en silencio" if not self.clips else "Teclea ahora sin hablar"
                        self.state["text"] = ("Guarda silencio…" if value < 1.5 else
                                              f"{cue}   ·   {max(0, 6-value):.1f} s")
                    else:
                        self.state["text"] = value
                continue
            self.job = None
            if token.is_set():
                self.refresh("Operación cancelada. Puedes volver a intentarlo.")
            elif key == "error":
                self.refresh(value)
            elif key == "record":
                self.clips.append(value)
                self.refresh()
            else:
                self.clips.clear()
                self.history[self.block] = value
                self.refresh()
        self.root.after(40, self.poll)

    def close(self):
        self.closed = True
        if self.job:
            self.job.set()
        self.clips.clear()
        self.history.clear()
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--descargar", action="store_true", help="Descargar Base y Small de Hugging Face.")
    args = parser.parse_args()
    if args.descargar:
        prepare()
        return
    root = tk.Tk()
    root.withdraw()
    if not all(verify(path, files) for path, files in MODELS_AB.values()):
        from tkinter import messagebox
        messagebox.showerror("Alfred", "Faltan modelos verificados. Consulta docs/PRACTICA08.md.", parent=root)
        root.destroy()
        return
    Practica(root)
    root.deiconify()
    root.mainloop()


if __name__ == "__main__":
    main()
