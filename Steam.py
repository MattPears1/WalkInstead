"""WalkInstead — fake Steam icon. Setup screen, then multi-monitor lock with input blocked."""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import random
import tkinter as tk
from ctypes import wintypes
from datetime import datetime, timedelta
from pathlib import Path

DEFAULT_MINUTES = 20
MIN_MINUTES = 10
SETUP_SECONDS = 30

APP_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local"))) / "WalkInstead"
LOCK_FILE = APP_DIR / "lock_until.txt"

QUOTES = [
    "A short walk now buys clarity for the next hour.",
    "Your future self will thank you for stepping away.",
    "Motion is the antidote to overwhelm.",
    "Look up. Look out. Move your body.",
    "Boredom is the soil where ideas grow — bore yourself outside.",
    "You don't need the next dopamine hit. You need the next mile.",
    "The best games are played outside the screen.",
    "Walk it off — literally.",
    "Discomfort now, momentum later.",
    "Five minutes outside changes the whole day.",
    "The screen will still be here. The afternoon light won't.",
    "Sitting is the new smoking. Stand up.",
    "Your back, knees, and brain are all asking the same thing.",
]


# ---------- Lock state ----------

def load_lock_end() -> datetime | None:
    if not LOCK_FILE.exists():
        return None
    try:
        end = datetime.fromisoformat(json.loads(LOCK_FILE.read_text())["end"])
    except Exception:
        return None
    return end if end > datetime.now() else None


def write_lock_end(minutes: int) -> datetime:
    end = datetime.now() + timedelta(minutes=minutes)
    APP_DIR.mkdir(parents=True, exist_ok=True)
    LOCK_FILE.write_text(json.dumps({"end": end.isoformat(), "minutes": minutes}))
    return end


def clear_lock() -> None:
    try:
        LOCK_FILE.unlink(missing_ok=True)
    except Exception:
        pass


# ---------- Monitor enumeration ----------

class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


_MonProc = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC,
                              ctypes.POINTER(_RECT), wintypes.LPARAM)


def enumerate_monitors() -> list[tuple[int, int, int, int]]:
    mons: list[tuple[int, int, int, int]] = []

    def _cb(hmon, hdc, lprect, data):
        r = lprect.contents
        mons.append((r.left, r.top, r.right - r.left, r.bottom - r.top))
        return 1

    ctypes.windll.user32.EnumDisplayMonitors(0, 0, _MonProc(_cb), 0)
    return mons


# ---------- Input blocking via low-level hooks ----------

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14
HC_ACTION = 0

_HookProc = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

_user32.SetWindowsHookExW.argtypes = [ctypes.c_int, _HookProc, wintypes.HINSTANCE, wintypes.DWORD]
_user32.SetWindowsHookExW.restype = wintypes.HANDLE
_user32.UnhookWindowsHookEx.argtypes = [wintypes.HANDLE]
_user32.UnhookWindowsHookEx.restype = wintypes.BOOL
_user32.CallNextHookEx.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
_user32.CallNextHookEx.restype = wintypes.LPARAM
_kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
_kernel32.GetModuleHandleW.restype = wintypes.HMODULE


class InputBlocker:
    """Swallows every keyboard and mouse event globally until stop() is called.

    Ctrl+Alt+Del still works (kernel-reserved) — that's the only escape hatch.
    """

    def __init__(self) -> None:
        self._kb_handle = None
        self._ms_handle = None
        self._kb_cb = _HookProc(self._proc)
        self._ms_cb = _HookProc(self._proc)

    @staticmethod
    def _proc(nCode, wParam, lParam):
        if nCode == HC_ACTION:
            return 1
        return _user32.CallNextHookEx(None, nCode, wParam, lParam)

    def start(self) -> None:
        hmod = _kernel32.GetModuleHandleW(None)
        self._kb_handle = _user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kb_cb, hmod, 0)
        self._ms_handle = _user32.SetWindowsHookExW(WH_MOUSE_LL, self._ms_cb, hmod, 0)

    def stop(self) -> None:
        if self._kb_handle:
            _user32.UnhookWindowsHookEx(self._kb_handle)
            self._kb_handle = None
        if self._ms_handle:
            _user32.UnhookWindowsHookEx(self._ms_handle)
            self._ms_handle = None


# ---------- Setup window ----------

class SetupWindow:
    BG = "#0b1217"
    FG = "#e8eef3"
    FG_DIM = "#a8b8c4"
    ACCENT = "#66e3a8"

    def __init__(self) -> None:
        self.result: int | None = None
        self._submitted = False

        self.root = tk.Tk()
        self.root.title("Walk Instead")
        self.root.configure(bg=self.BG)
        self.root.attributes("-topmost", True)

        w, h = 720, 520
        self.root.update_idletasks()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.root.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")

        tk.Label(self.root, text="Walk Instead", fg=self.FG, bg=self.BG,
                 font=("Segoe UI", 36, "bold")).pack(pady=(40, 8))

        tk.Label(self.root, text=f"“{random.choice(QUOTES)}”",
                 fg=self.FG_DIM, bg=self.BG, wraplength=620, justify="center",
                 font=("Segoe UI", 14, "italic")).pack(pady=(0, 30))

        tk.Label(self.root,
                 text=f"How many minutes?  (min {MIN_MINUTES}, default {DEFAULT_MINUTES})",
                 fg=self.FG_DIM, bg=self.BG, font=("Segoe UI", 13)).pack()

        self.entry = tk.Entry(self.root, font=("Segoe UI", 28), justify="center", width=6,
                              bg="#162028", fg=self.FG, insertbackground=self.FG, relief="flat")
        self.entry.pack(pady=12, ipady=6)
        self.entry.insert(0, str(DEFAULT_MINUTES))
        self.entry.select_range(0, tk.END)
        self.entry.focus_force()
        self.entry.bind("<Return>", lambda e: self._submit())
        self.entry.bind("<KP_Enter>", lambda e: self._submit())

        tk.Button(self.root, text="Start now", command=self._submit,
                  bg=self.ACCENT, fg=self.BG, font=("Segoe UI", 14, "bold"),
                  relief="flat", activebackground="#88f0c0", padx=24, pady=8).pack(pady=8)

        self.countdown = tk.Label(self.root, text="", fg=self.ACCENT, bg=self.BG,
                                  font=("Segoe UI", 12))
        self.countdown.pack(pady=(18, 0))

        tk.Label(self.root, text="Close this window to cancel.",
                 fg="#54626d", bg=self.BG, font=("Segoe UI", 10)).pack(side="bottom", pady=10)

        self.root.protocol("WM_DELETE_WINDOW", self._cancel)
        self.deadline = datetime.now() + timedelta(seconds=SETUP_SECONDS)
        self._tick()

    def _tick(self) -> None:
        if self._submitted:
            return
        remaining = (self.deadline - datetime.now()).total_seconds()
        if remaining <= 0:
            self._submit()
            return
        self.countdown.configure(
            text=f"Locking in {int(remaining)}s — edit the number above or wait."
        )
        self.root.after(250, self._tick)

    def _submit(self) -> None:
        if self._submitted:
            return
        self._submitted = True
        raw = self.entry.get().strip()
        try:
            minutes = int(raw) if raw else DEFAULT_MINUTES
        except ValueError:
            minutes = DEFAULT_MINUTES
        self.result = max(MIN_MINUTES, minutes)
        self.root.destroy()

    def _cancel(self) -> None:
        self._submitted = True
        self.result = None
        self.root.destroy()

    def run(self) -> int | None:
        self.root.mainloop()
        return self.result


# ---------- Lock overlay ----------

class LockOverlay:
    BG = "#0b1217"
    FG_TITLE = "#e8eef3"
    FG_MSG = "#a8b8c4"
    FG_TIMER = "#66e3a8"

    def __init__(self, end: datetime) -> None:
        self.end = end
        self.root = tk.Tk()
        self.root.withdraw()
        self.timer_labels: list[tk.Label] = []

        mons = enumerate_monitors() or [(0, 0, self.root.winfo_screenwidth(),
                                          self.root.winfo_screenheight())]
        for x, y, w, h in mons:
            self._make_overlay(x, y, w, h)
        self._tick()

    def _make_overlay(self, x: int, y: int, w: int, h: int) -> None:
        top = tk.Toplevel(self.root)
        top.overrideredirect(True)
        top.geometry(f"{w}x{h}+{x}+{y}")
        top.configure(bg=self.BG)
        top.attributes("-topmost", True)
        top.protocol("WM_DELETE_WINDOW", lambda: None)

        container = tk.Frame(top, bg=self.BG)
        container.place(relx=0.5, rely=0.5, anchor="center")

        tk.Label(container, text="WALK INSTEAD",
                 fg=self.FG_TITLE, bg=self.BG,
                 font=("Segoe UI", 48, "bold")).pack(pady=(0, 16))
        tk.Label(container, text="Keyboard and mouse are disabled.\nGo for a walk.",
                 fg=self.FG_MSG, bg=self.BG, justify="center",
                 font=("Segoe UI", 20)).pack(pady=(0, 32))

        timer = tk.Label(container, text="--:--",
                         fg=self.FG_TIMER, bg=self.BG,
                         font=("Consolas", 72, "bold"))
        timer.pack()
        self.timer_labels.append(timer)

    def _tick(self) -> None:
        total = int((self.end - datetime.now()).total_seconds())
        if total <= 0:
            clear_lock()
            self.root.destroy()
            return
        mm, ss = divmod(total, 60)
        text = f"{mm:02d}:{ss:02d}"
        for lbl in self.timer_labels:
            lbl.configure(text=text)
        self.root.after(500, self._tick)

    def run(self) -> None:
        self.root.mainloop()


# ---------- Entry ----------

def main() -> None:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--minutes", type=int, default=None,
                        help="Skip setup screen and lock for this many minutes (still clamped to min).")
    parser.add_argument("--no-block", action="store_true",
                        help="Skip keyboard/mouse blocking (for testing).")
    args, _ = parser.parse_known_args()

    end = load_lock_end()
    if end is None:
        if args.minutes is not None:
            minutes = max(MIN_MINUTES, args.minutes)
        else:
            chosen = SetupWindow().run()
            if chosen is None:
                return
            minutes = chosen
        end = write_lock_end(minutes)

    blocker = InputBlocker() if not args.no_block else None
    if blocker:
        blocker.start()
    try:
        LockOverlay(end).run()
    finally:
        if blocker:
            blocker.stop()


if __name__ == "__main__":
    main()
