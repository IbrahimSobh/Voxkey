"""Voxkey's floating window: a small always-on-top pill that shows what the app is doing.

States: loading -> idle -> recording (live sound bars) -> transcribing -> done (shows text).
Drag it with the left mouse button; right-click for the menu (Quit).
The window never takes keyboard focus, so the text box you are typing in keeps the cursor.
"""

import ctypes
import json
import math
import os
import time
import tkinter as tk
import tkinter.font as tkfont

W, H = 260, 40                 # window size in pixels
N_BARS = 44                    # sound bars shown while recording
TRANSPARENT = "#010203"        # colour Windows makes see-through (gives the round corners)
BG, BORDER, FG = "#1d1e23", "#3b3d45", "#e6e6e6"
DOT = {
    "loading": "#8a8a8a", "idle": "#4caf7a", "recording": "#ff4d55",
    "transcribing": "#f2b233", "done": "#4caf7a", "skipped": "#8a8a8a", "error": "#ff4d55",
}
BAR_COLOR = "#ff6b72"


class Overlay:
    def __init__(self, get_state, get_levels, on_quit, pos_path, hotkey_name="Right Ctrl"):
        self.get_state, self.get_levels, self.on_quit = get_state, get_levels, on_quit
        self.pos_path, self.hotkey_name = pos_path, hotkey_name

        r = self.root = tk.Tk()
        r.title("Voxkey")
        r.overrideredirect(True)                     # no title bar or border
        r.attributes("-topmost", True)               # stays above other windows
        r.config(bg=TRANSPARENT)
        r.attributes("-transparentcolor", TRANSPARENT)
        x, y = self._load_pos()
        r.geometry(f"{W}x{H}+{x}+{y}")

        c = self.canvas = tk.Canvas(r, width=W, height=H, bg=TRANSPARENT, highlightthickness=0)
        c.pack()
        self._pill(1, 1, W - 2, H - 2, fill=BG, outline=BORDER)
        cy = H / 2
        self.dot = c.create_oval(14, cy - 5, 24, cy + 5, fill=DOT["loading"], outline="")
        self.font = tkfont.Font(family="Segoe UI", size=10)
        self.text_x = 34
        self.text_w = W - self.text_x - 16
        self.label = c.create_text(self.text_x, cy, anchor="w", fill=FG, font=self.font, text="")
        self.bars = [c.create_rectangle(0, 0, 0, 0, fill=BAR_COLOR, outline="", state="hidden")
                     for _ in range(N_BARS)]

        self.menu = tk.Menu(r, tearoff=False)
        self.menu.add_command(label="Quit Voxkey", command=self.quit)
        c.bind("<ButtonPress-1>", self._drag_start)
        c.bind("<B1-Motion>", self._drag_move)
        c.bind("<ButtonRelease-1>", lambda e: self._save_pos())
        c.bind("<Button-3>", lambda e: self.menu.tk_popup(e.x_root, e.y_root))

        r.update_idletasks()
        self._no_focus()
        self._last_label = None
        r.after(33, self._tick)

    # ------------------------------------------------------------ drawing
    def _pill(self, x0, y0, x1, y1, **kw):
        """Rounded rectangle whose ends are full half-circles."""
        rad = (y1 - y0) / 2
        pts = []
        for cx, a0 in ((x1 - rad, -90), (x0 + rad, 90)):
            for i in range(19):
                a = math.radians(a0 + i * 10)
                pts += [cx + rad * math.cos(a), (y0 + rad) + rad * math.sin(a)]
        self.canvas.create_polygon(pts, **kw)

    def _set_label(self, text):
        if text == self._last_label:
            return
        self._last_label = text
        if self.font.measure(text) > self.text_w:          # cut long text with "…"
            while text and self.font.measure(text + "…") > self.text_w:
                text = text[:-1]
            text += "…"
        self.canvas.itemconfigure(self.label, text=text, state="normal")

    def _tick(self):
        mode, text = self.get_state()
        c = self.canvas
        c.itemconfigure(self.dot, fill=DOT.get(mode, DOT["idle"]))
        if mode == "recording":
            c.itemconfigure(self.label, state="hidden")
            self._last_label = None
            levels = list(self.get_levels())[-N_BARS:]
            levels = [0.0] * (N_BARS - len(levels)) + levels
            step = self.text_w / N_BARS
            cy, max_h = H / 2, H - 14
            for i, (bar, rms) in enumerate(zip(self.bars, levels)):
                db = 20 * math.log10(rms + 1e-7)
                h = max(2.0, min(1.0, (db + 55) / 45) * max_h)   # -55 dB..-10 dB -> 0..full
                x = self.text_x + i * step
                c.coords(bar, x, cy - h / 2, x + step * 0.6, cy + h / 2)
                c.itemconfigure(bar, state="normal")
        else:
            for bar in self.bars:
                c.itemconfigure(bar, state="hidden")
            if mode == "idle":
                label = f"Hold {self.hotkey_name} to dictate"
            elif mode == "transcribing":
                label = "Transcribing" + "." * (int(time.time() * 3) % 4)
            else:
                label = text
            self._set_label(label)
        self.root.after(33, self._tick)                      # ~30 updates per second

    # ------------------------------------------------------------ window behaviour
    def _no_focus(self):
        """Clicking the window must not steal focus from the text box being typed in."""
        try:
            hwnd = int(self.root.wm_frame(), 16)
            user32 = ctypes.windll.user32
            GWL_EXSTYLE, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW = -20, 0x08000000, 0x00000080
            style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
        except Exception as e:  # cosmetic only; the app still works without it
            print(f"(could not set no-focus window style: {e})")

    def _drag_start(self, e):
        self._dx, self._dy = e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y()

    def _drag_move(self, e):
        self.root.geometry(f"+{e.x_root - self._dx}+{e.y_root - self._dy}")

    def _load_pos(self):
        try:
            with open(self.pos_path) as f:
                p = json.load(f)
            x, y = int(p["x"]), int(p["y"])
            if self._on_a_screen(x + W // 2, y + H // 2):
                return x, y
        except Exception:
            pass
        # first run, or the saved spot is on no screen (monitors changed):
        # bottom centre of the main screen, above the taskbar
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        return (sw - W) // 2, sh - H - 70

    @staticmethod
    def _on_a_screen(x, y):
        """True if the point (x, y) lies on any connected monitor."""
        try:
            from ctypes import wintypes
            user32 = ctypes.windll.user32
            user32.MonitorFromPoint.restype = wintypes.HMONITOR
            user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
            return bool(user32.MonitorFromPoint(wintypes.POINT(x, y), 0))  # 0: no nearest-monitor fallback
        except Exception:
            return True  # can't check: trust the saved position

    def _save_pos(self):
        try:
            with open(self.pos_path, "w") as f:
                json.dump({"x": self.root.winfo_x(), "y": self.root.winfo_y()}, f)
        except OSError:
            pass

    def quit(self):
        self.on_quit()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    # Demo without the speech model: cycles through every state.
    import random
    demo_levels, t0 = [], time.time()

    def state():
        t = (time.time() - t0) % 12
        if t < 2: return "loading", "Loading model..."
        if t < 4: return "idle", ""
        if t < 7:
            demo_levels.append(random.uniform(0.002, 0.15) if random.random() > 0.2 else 0.001)
            return "recording", ""
        if t < 9: return "transcribing", ""
        return "done", "Please send the quarterly report to the team before Friday."

    Overlay(state, lambda: demo_levels, lambda: None,
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "window.json")).run()
