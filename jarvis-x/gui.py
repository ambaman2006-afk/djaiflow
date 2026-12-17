#!/usr/bin/env python3
"""Jarvis-X Studio — the windowed app for the Jarvis-X voice agent.

A real desktop application (Tkinter, ships with python3-tk):
  - big mic button + live level meter + live transcript
  - chat history, spoken replies (espeak-ng), mute switch
  - same brain as jarvis-x: your uncensored 27B + qwen3-coder, all tools/skills
  - built-in microphone diagnostics with concrete fix instructions

Launch: jarvis-x-gui   (or the "Jarvis-X Studio" entry in the applications menu)
"""

import importlib.util
import json
import queue
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent

try:
    import tkinter as tk
    from tkinter import scrolledtext
except ImportError:
    print("Λείπει το GUI πακέτο. Εγκατάσταση:  sudo apt install -y python3-tk")
    sys.exit(1)

spec = importlib.util.spec_from_file_location("x", APP_DIR / "x.py")
x = importlib.util.module_from_spec(spec)
spec.loader.exec_module(x)

VOICE_MODEL_DIR = APP_DIR / "vosk-model"

PINK = "#ff4f9a"
DARK = "#14161f"
DARK2 = "#1d2130"
FG = "#e8e9f0"
GRAY = "#8a8fa3"
GREEN = "#37d67a"


def rms_from(data):
    if len(data) < 3200:
        return 0.0
    n = len(data) // 2
    samples = struct.unpack(f"<{n}h", data[:n * 2])
    return (sum(s * s for s in samples) / n) ** 0.5


class App:
    def __init__(self, root):
        self.root = root
        root.title("JARVIS STUDIO — OpenJarvis 3.0")
        root.geometry("780x640")
        root.configure(bg=DARK)

        self.cfg = x.load_config()
        x.with_available(self.cfg)
        self.tools, self.plugin_errors = x.load_plugins()
        self.q = queue.Queue()
        self.listening = False
        self.thinking = False
        self.mic_broken = False
        self.muted = tk.BooleanVar(value=False)

        self._build_header()
        self._build_chat()
        self._build_live()
        self._build_controls()
        self._voice_check()

        root.after(120, self._poll)
        root.protocol("WM_DELETE_WINDOW", self._quit)

    # ------------------------------------------------------------ UI blocks

    def _build_header(self):
        top = tk.Frame(self.root, bg=DARK)
        top.pack(fill="x", padx=14, pady=(12, 4))
        tk.Label(top, text="JARVIS", font=("DejaVu Sans", 20, "bold"),
                 fg=PINK, bg=DARK).pack(side="left")
        self.status = tk.Label(top, text="● initializing…", font=("DejaVu Sans", 10),
                               fg=GRAY, bg=DARK)
        self.status.pack(side="right")
        models = f"chat: {self.cfg.get('chat_model','?')}   |   code: {self.cfg.get('coder_model','?')}"
        tk.Label(self.root, text=models, font=("DejaVu Sans", 8),
                 fg=GRAY, bg=DARK, anchor="w").pack(fill="x", padx=16)

    def _build_chat(self):
        self.chat = scrolledtext.ScrolledText(self.root, bg=DARK2, fg=FG,
                                              font=("DejaVu Sans", 11), wrap="word",
                                              state="disabled", relief="flat",
                                              insertbackground=FG)
        self.chat.pack(fill="both", expand=True, padx=14, pady=8)

    def _tag(self, name, color):
        self.chat.tag_configure(name, foreground=color, font=("DejaVu Sans", 11, "bold"))

    def _chat_line(self, who, color, text):
        self.chat.configure(state="normal")
        if not getattr(self, "_tags_done", False):
            self._tag("you", GREEN); self._tag("jarvis", PINK)
            self._tag("sys", GRAY); self._tag("err", "#ff6b6b")
            self._tags_done = True
        tag = {"you": "you", "jarvis": "jarvis", "sys": "sys", "err": "err"}[who]
        self.chat.insert("end", f"{who.upper()}: ", tag)
        self.chat.insert("end", text + "\n\n")
        self.chat.see("end")
        self.chat.configure(state="disabled")

    def _build_live(self):
        frame = tk.Frame(self.root, bg=DARK)
        frame.pack(fill="x", padx=14)
        self.meter = tk.Canvas(frame, width=160, height=34, bg=DARK2,
                               highlightthickness=0)
        self.meter.pack(side="left")
        self.partial = tk.Label(frame, text=" ", font=("DejaVu Sans", 10, "italic"),
                                fg=GRAY, bg=DARK, anchor="w")
        self.partial.pack(side="left", fill="x", expand=True, padx=8)

    def _build_controls(self):
        bar = tk.Frame(self.root, bg=DARK)
        bar.pack(fill="x", padx=14, pady=(4, 12))
        self.mic_btn = tk.Button(bar, text="🎙  ΜΙΛΑ", font=("DejaVu Sans", 13, "bold"),
                                 bg=PINK, fg="white", activebackground="#ff6fae",
                                 activeforeground="white", relief="flat",
                                 command=self.toggle_mic, state="disabled")
        self.mic_btn.pack(side="left")
        tk.Checkbutton(bar, text="φωνή", variable=self.muted, bg=DARK, fg=GRAY,
                       activebackground=DARK, selectcolor=DARK2).pack(side="left", padx=10)
        self.entry = tk.Entry(bar, bg=DARK2, fg=FG, relief="flat",
                              font=("DejaVu Sans", 11), insertbackground=FG)
        self.entry.pack(side="left", fill="x", expand=True, ipady=7, padx=8)
        self.entry.bind("<Return>", self.send_typed)
        tk.Button(bar, text="ΑΠΟΣΤΟΛΗ", font=("DejaVu Sans", 10, "bold"),
                  bg=DARK2, fg=FG, relief="flat",
                  command=self.send_typed).pack(side="left")

    # ------------------------------------------------------------ voice

    def _voice_check(self):
        def work():
            if not x.mic_visible():
                self.q.put(("setup",
                            "ΔΕΝ βλέπω μικρόφωνο στο Kali.\n\n"
                            "Bare metal: σύνδεσε ένα mic και ξαναάνοιξε το app.\n\n"
                            "VirtualBox: Settings → Audio → Enable Audio (WASAPI), "
                            "μετά εδώ: sudo apt install -y pulseaudio && pulseaudio --start\n\n"
                            "VMware: VM Settings → Sound Card → Connect, διάλεξε το mic σου."))
                return
            level = x.mic_level()
            if level == -1:
                self.q.put(("setup", "Το mic φαίνεται αλλά δεν ηχογραφεί.\n"
                                    "Τρέξε στο terminal: pulseaudio --start  και ξαναάνοιξε."))
            elif level < 15:
                self.q.put(("setup", f"Το mic παίζει αλλά η ένταση είναι ~0 (level={level:.0f}).\n"
                                     "Άνοιξε pavucontrol → Input Devices → unmute + volume up."))
            else:
                self.q.put(("micok", f"mic OK (level={level:.0f})"))
            if not VOICE_MODEL_DIR.is_dir():
                self.q.put(("setup", "Λείπει το voice model — τρέξε bash install-x.sh"))
        threading.Thread(target=work, daemon=True).start()

    def toggle_mic(self):
        if self.thinking or self.listening:
            self._stop_listening()
            return
        if self.mic_broken:
            self._voice_check()
            return
        self.listening = True
        self.mic_btn.config(text="⏹  ΣΤΟΠ", bg="#5b6072")
        self._set_status("listening", GREEN)
        threading.Thread(target=self._listen_thread, daemon=True).start()

    def _listen_thread(self):
        if self.cfg.get("stt_engine", "vosk") == "whisper":
            self._listen_thread_whisper()
            return
        try:
            from vosk import Model, KaldiRecognizer, SetLogLevel
            SetLogLevel(-1)
            vmodel = Model(str(VOICE_MODEL_DIR))
        except Exception as exc:  # noqa: BLE001
            self.q.put(("error", f"vosk: {exc}"))
            self.q.put(("idle", ""))
            return
        rec = KaldiRecognizer(vmodel, 16000)
        rec.SetWords(False)
        proc = subprocess.Popen(
            ["arecord", "-q", "-r", "16000", "-c", "1", "-f", "S16_LE", "-t", "raw"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        text, partial = "", ""
        last_change = time.monotonic()
        try:
            while self.listening:
                data = proc.stdout.read(2000)
                if not data:
                    break
                self.q.put(("level", rms_from(data)))
                if rec.AcceptWaveform(data):
                    piece = json.loads(rec.Result()).get("text", "")
                    if piece:
                        text = piece
                        last_change = time.monotonic()
                new_partial = json.loads(rec.PartialResult()).get("partial", "")
                if new_partial != partial:
                    partial = new_partial
                    last_change = time.monotonic()
                    self.q.put(("partial", partial))
                if (text or partial) and time.monotonic() - last_change > 1.2:
                    break
                if not (text or partial) and time.monotonic() - last_change > 25:
                    break
        except Exception as exc:  # noqa: BLE001
            self.q.put(("error", f"mic: {exc}"))
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
        final = (text or partial).strip()
        self.q.put(("partial", ""))
        if final:
            self.q.put(("submit", final))
        else:
            self.q.put(("idle", ""))

    def _listen_thread_whisper(self):
        wav = VOICE_MODEL_DIR.parent / "gui-tmp.wav"
        try:
            spoke = x.record_utterance(
                str(wav),
                on_level=lambda lvl: self.q.put(("level", lvl)))
        except OSError as exc:
            self.q.put(("error", f"mic: {exc}"))
            self.q.put(("idle", ""))
            return
        if not spoke:
            self.q.put(("partial", ""))
            self.q.put(("idle", ""))
            return
        text, err = x.stt_transcribe(str(wav), self.cfg)
        self.q.put(("partial", ""))
        if err:
            self.q.put(("error", f"whisper: {err}"))
            self.q.put(("idle", ""))
            return
        if text:
            self.q.put(("submit", text))
        else:
            self.q.put(("idle", ""))

    # ------------------------------------------------------------ agent

    def send_typed(self, event=None):
        text = self.entry.get().strip()
        if not text or self.thinking:
            return
        self.entry.delete(0, "end")
        self.q.put(("submit", text))

    def _submit(self, text):
        self._chat_line("you", GREEN, text)
        self.thinking = True
        self._set_status("thinking…", "#ffd166")
        self.mic_btn.config(state="disabled")
        threading.Thread(target=self._agent_thread, args=(text,), daemon=True).start()

    def _agent_thread(self, text):
        try:
            reply = str(x.agent_loop(self.cfg, text, self.tools, auto_yes=True))
        except Exception as exc:  # noqa: BLE001
            reply = f"error: {exc}"
        self.q.put(("reply", reply))

    def _speak(self, text):
        if self.muted.get() or not text:
            return
        lang = self.cfg.get("voice_lang", "el")
        threading.Thread(target=x.speak, args=(text, lang), daemon=True).start()

    # ------------------------------------------------------------ queue/UI

    def _set_status(self, text, color):
        self.status.config(text=f"● {text}", fg=color)

    def _draw_level(self, level):
        self.meter.delete("all")
        bars = 12
        for i in range(bars):
            h = max(2, min(30, int(level / 60 * (i + 2))))
            color = PINK if h > 6 else DARK2
            self.meter.create_rectangle(6 + i * 13, 30 - h, 14 + i * 13, 30,
                                        fill=color, width=0)

    def _poll(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "level":
                    self._draw_level(payload)
                elif kind == "partial":
                    self.partial.config(text=(payload[:90] or " "))
                elif kind == "micok":
                    self.mic_broken = False
                    self._set_status(payload, GREEN)
                    self.mic_btn.config(state="normal")
                    hello = x.greeting(self.cfg.get("voice_lang", "el"))
                    self._chat_line("sys", GRAY, "Jarvis-X Studio έτοιμο. Πάτα 🎙 και μίλα — "
                                                 "ή γράψε παρακάτω. (μόνο εξουσιοδοτημένοι στόχοι!)")
                    self._chat_line("jarvis", PINK, hello)
                    self._speak(hello)
                elif kind == "setup":
                    self.mic_broken = True
                    self._set_status("setup needed", "#ffd166")
                    self._chat_line("err", "#ff6b6b", payload)
                    self.mic_btn.config(text="🎙  RETRY", state="normal")
                elif kind == "error":
                    self._chat_line("err", "#ff6b6b", payload)
                elif kind == "submit":
                    self.listening = False
                    self.mic_btn.config(text="🎙  ΜΙΛΑ", bg=PINK, state="disabled")
                    self._submit(payload)
                elif kind == "reply":
                    self.thinking = False
                    self._set_status("online", GREEN)
                    self.mic_btn.config(state="normal")
                    self._chat_line("jarvis", PINK, payload)
                    self._speak(payload)
                elif kind == "idle":
                    self.listening = False
                    self.mic_btn.config(text="🎙  ΜΙΛΑ", bg=PINK, state="normal")
                    self._set_status("online — δεν άκουσα τίποτα", GRAY)
        except queue.Empty:
            pass
        self.root.after(120, self._poll)

    def _stop_listening(self):
        self.listening = False
        self.mic_btn.config(text="🎙  ΜΙΛΑ", bg=PINK)

    def _quit(self):
        self.listening = False
        self.root.destroy()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
