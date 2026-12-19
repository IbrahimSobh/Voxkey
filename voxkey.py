"""Voxkey: hold Right Ctrl, speak, release -> the text is pasted at the cursor.

Runs fully offline on the CPU with faster-whisper. A small floating window shows the
state; right-click it and choose Quit to stop. Start without a console window with
pythonw.exe (see Voxkey.lnk); messages then go to voxkey.log.
"""

import collections
import ctypes
import os
import queue
import sys
import threading
import time
import tomllib
import winsound

HERE = os.path.dirname(os.path.abspath(__file__))

# Started with pythonw.exe there is no console: send messages to voxkey.log instead.
# To keep the log small, a log over 1 MB is renamed to voxkey.old.log at startup
# (replacing the previous one), so the two files together stay under about 2 MB.
LOG_MAX_BYTES = 1_000_000
if sys.stdout is None:
    log_path = os.path.join(HERE, "voxkey.log")
    try:
        if os.path.getsize(log_path) > LOG_MAX_BYTES:
            os.replace(log_path, os.path.join(HERE, "voxkey.old.log"))
    except OSError:
        pass  # no log yet, or another running copy has it open
    sys.stdout = sys.stderr = open(log_path, "a", buffering=1, encoding="utf-8")


def now():
    """Date and time for log lines, e.g. 2026-12-19 11:16:02."""
    return time.strftime("%Y-%m-%d %H:%M:%S")


# Hide Hugging Face's harmless "symlinks not supported" warning on Windows.
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

import numpy as np
import pyperclip
import sounddevice as sd
from faster_whisper import WhisperModel
from pynput import keyboard

# ---------------------------------------------------------------- settings
# User settings live in config.toml next to this file; these are the defaults
# used when the file or a line in it is missing.
DEFAULTS = {
    "model": "small.en",
    "cpu_threads": 0,             # 0 = automatic
    "beam_size": 5,
    "vocabulary": "",
    "min_speech_seconds": 0.3,
    "trailing_space": True,
    "restore_clipboard": False,
}
CONFIG_PATH = os.path.join(HERE, "config.toml")


def load_config():
    cfg = dict(DEFAULTS)
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "rb") as f:
            cfg.update(tomllib.load(f))
    else:
        print("No config.toml found; using defaults.")
    return cfg


CONFIG = load_config()
MODEL_NAME = CONFIG["model"]
CPU_THREADS = int(CONFIG["cpu_threads"])
if CPU_THREADS <= 0:
    # Automatic: about one thread per physical core (most CPUs run 2 threads per core).
    CPU_THREADS = max(1, min(8, (os.cpu_count() or 2) // 2))
BEAM_SIZE = int(CONFIG["beam_size"])
VOCABULARY = CONFIG["vocabulary"].strip() or None
MIN_SPEECH_SECONDS = float(CONFIG["min_speech_seconds"])
TRAILING_SPACE = bool(CONFIG["trailing_space"])
RESTORE_CLIPBOARD = bool(CONFIG["restore_clipboard"])

# Internal settings (not meant to be changed day to day).
SAMPLE_RATE = 16000          # Whisper's native format: 16 kHz mono
BLOCK_SECONDS = 0.1          # audio arrives in 0.1 s blocks
PREROLL_SECONDS = 0.3        # audio kept from just before the key went down
RESTORE_DELAY = 0.25         # wait before restoring the old clipboard (restore_clipboard = true)
HOTKEY_VK = 0xA3             # Windows virtual-key code of Right Ctrl (VK_RCONTROL)

WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105

BLOCK_SIZE = int(SAMPLE_RATE * BLOCK_SECONDS)
PREROLL_BLOCKS = max(1, round(PREROLL_SECONDS / BLOCK_SECONDS))

# ---------------------------------------------------------------- shared state
events = queue.Queue()          # "start" / "stop" from the hotkey hook to the worker
preroll = collections.deque(maxlen=PREROLL_BLOCKS)
chunks = []                     # blocks recorded while the key is held
recording = False
state_lock = threading.Lock()
key_held = False                # used to ignore key auto-repeat
listener = None

# What the floating window shows. Read by the window ~30 times a second.
ui_mode, ui_text, ui_until = "loading", "Loading model...", 0.0
levels = collections.deque(maxlen=200)   # loudness of each 20 ms of the recording


def set_ui(mode, text="", hold=None):
    """Show a state in the window; with hold, fall back to idle after that many seconds."""
    global ui_mode, ui_text, ui_until
    ui_mode, ui_text = mode, text
    ui_until = time.time() + hold if hold else 0.0


def get_ui():
    if ui_until and time.time() > ui_until:
        return "idle", ""
    return ui_mode, ui_text


def get_levels():
    with state_lock:  # copy under the lock: the audio thread adds to it meanwhile
        return list(levels)


def audio_callback(indata, frames, time_info, status):
    """Runs on the audio thread for every 0.1 s block; must stay fast."""
    block = indata[:, 0].copy()
    with state_lock:
        if recording:
            chunks.append(block)
            # Loudness (RMS) of each 20 ms slice, for the sound bars in the window.
            levels.extend(np.sqrt((block.reshape(5, -1) ** 2).mean(axis=1)))
        else:
            preroll.append(block)


def win32_filter(msg, data):
    """Low-level keyboard hook. Must return quickly or Windows drops the hook."""
    global key_held
    if data.vkCode != HOTKEY_VK:
        return True  # every other key passes through untouched
    if msg in (WM_KEYDOWN, WM_SYSKEYDOWN):
        if not key_held:  # ignore auto-repeat while the key is held
            key_held = True
            events.put("start")
    elif msg in (WM_KEYUP, WM_SYSKEYUP):
        key_held = False
        events.put("stop")
    listener.suppress_event()  # Right Ctrl never reaches the active window


def paste_text(text, kb):
    """Paste text at the cursor. By default the text stays on the clipboard, so a
    paste that found no text box can be repeated by hand with Ctrl+V."""
    old = pyperclip.paste() if RESTORE_CLIPBOARD else ""  # "" for non-text (image, files)
    pyperclip.copy(text)
    time.sleep(0.05)
    with kb.pressed(keyboard.Key.ctrl):
        kb.press("v")
        kb.release("v")
    if old:
        time.sleep(RESTORE_DELAY)  # let the target app read the clipboard first
        pyperclip.copy(old)  # non-text content can't be restored by pyperclip


def transcribe(model, audio):
    segments, _ = model.transcribe(
        audio,
        language="en",
        beam_size=BEAM_SIZE,
        initial_prompt=VOCABULARY,
        vad_filter=True,
        condition_on_previous_text=False,
        without_timestamps=True,
    )
    return " ".join(s.text.strip() for s in segments).strip()


def worker(model):
    global recording, chunks
    kb = keyboard.Controller()
    while True:
        event = events.get()
        if event == "start":
            with state_lock:
                chunks = list(preroll)
                levels.clear()
                recording = True
            set_ui("recording")
            winsound.Beep(880, 60)
        elif event == "stop":
            with state_lock:
                recording = False
                taken, chunks = chunks, []
            winsound.Beep(440, 60)
            if not taken:
                set_ui("idle")
                continue
            audio = np.concatenate(taken)
            seconds = len(audio) / SAMPLE_RATE
            if seconds - PREROLL_SECONDS < MIN_SPEECH_SECONDS:
                print(f"{now()}  (too short, skipped)", flush=True)
                set_ui("skipped", "Too short - hold the key while speaking", hold=2)
                continue
            set_ui("transcribing")
            t0 = time.perf_counter()
            try:
                text = transcribe(model, audio)
            except Exception as e:
                print(f"{now()}  (transcription failed: {e})", flush=True)
                set_ui("error", "Transcription failed - see voxkey.log", hold=4)
                continue
            took = time.perf_counter() - t0
            if not text:
                print(f"{now()}  (no speech found, {took:.2f} s)", flush=True)
                set_ui("skipped", "No speech heard", hold=2)
                continue
            print(f"{now()}  {seconds:.1f} s audio -> {took:.2f} s: {text}", flush=True)
            paste_text(text + (" " if TRAILING_SPACE else ""), kb)
            set_ui("done", text, hold=3)


def load_model():
    print(f"{now()}  Settings: model={MODEL_NAME}, cpu_threads={CPU_THREADS}, beam_size={BEAM_SIZE}, "
          f"vocabulary={'on' if VOCABULARY else 'off'}")
    print(f"Loading {MODEL_NAME} on CPU (int8)...")
    t0 = time.perf_counter()
    try:
        # Use the copy already on disk: no internet contact at all.
        model = WhisperModel(MODEL_NAME, device="cpu", compute_type="int8",
                             cpu_threads=CPU_THREADS, local_files_only=True)
    except Exception:
        # Model not downloaded yet (first run, or MODEL_NAME changed): download it once.
        print("Model not found on disk; downloading it once...")
        set_ui("loading", f"Downloading {MODEL_NAME} (once)...")
        model = WhisperModel(MODEL_NAME, device="cpu", compute_type="int8",
                             cpu_threads=CPU_THREADS)
    # Warm-up: the first transcription is always slow, so do it now.
    # Call 1 warms the decoder; call 2 loads the VAD (silence filter) model,
    # which otherwise adds ~1.5 s to the first real dictation.
    silence = np.zeros(SAMPLE_RATE, dtype=np.float32)
    list(model.transcribe(silence, beam_size=1)[0])
    transcribe(model, silence)
    print(f"Model ready in {time.perf_counter() - t0:.1f} s.")
    return model


def startup(stop_event):
    """Runs in the background so the window appears at once while the model loads."""
    global listener
    try:
        model = load_model()
        threading.Thread(target=worker, args=(model,), daemon=True).start()
        stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                                blocksize=BLOCK_SIZE, callback=audio_callback)
        listener = keyboard.Listener(win32_event_filter=win32_filter)
        with stream, listener:
            set_ui("idle")
            print("Ready: hold Right Ctrl and speak; release to paste.", flush=True)
            stop_event.wait()
    except Exception as e:
        print(f"Startup failed: {e!r}", flush=True)
        set_ui("error", "Startup failed - see voxkey.log")


def already_running():
    """Two copies would both paste every dictation, so allow only one."""
    ctypes.windll.kernel32.CreateMutexW(None, False, "Voxkey-single-instance")
    return ctypes.windll.kernel32.GetLastError() == 183  # ERROR_ALREADY_EXISTS


def main():
    if already_running():
        print("Voxkey is already running.")
        ctypes.windll.user32.MessageBoxW(None, "Voxkey is already running.", "Voxkey", 0x40)
        return
    from overlay import Overlay
    stop_event = threading.Event()
    threading.Thread(target=startup, args=(stop_event,), daemon=True).start()
    ui = Overlay(get_ui, get_levels, stop_event.set,
                 os.path.join(HERE, "window.json"))
    try:
        ui.run()
    except KeyboardInterrupt:
        pass
    stop_event.set()
    print("Bye.", flush=True)


if __name__ == "__main__":
    main()
