"""WalkInstead — Steam-icon lockout overlay.

Launch -> fullscreen multi-monitor overlay covering every screen.
30-second grace where you can change the lockout duration (10-240 min, default 20).
After grace OR Enter: input box disappears, BlockInput + low-level hooks engage,
Task Manager policy disables tskmgr, autorun re-launches on next sign-in.

Lockfile persists across reboots so restarting doesn't escape.
Ctrl+Alt+Del cannot be fully suppressed in user mode (kernel-reserved); the
re-engagement loop closes the gap to ~100ms and Task Manager is policy-disabled.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import random
import subprocess
import sys
import threading
import tkinter as tk
import winreg
from ctypes import wintypes
from datetime import datetime, timedelta
from pathlib import Path

DEFAULT_MINUTES = 20
MIN_MINUTES = 10
MAX_MINUTES = 240
GRACE_SECONDS = 30

APP_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local"))) / "WalkInstead"
LOCK_FILE = APP_DIR / "lock_until.txt"
PERSISTED_DEVICES = APP_DIR / "disabled_devices.txt"

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE_NAME = "WalkInstead"
TASKMGR_POLICY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Policies\System"
TASKMGR_POLICY_NAME = "DisableTaskMgr"

PS_CREATE_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)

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


# ---------- Persistence: autorun + Task Manager policy ----------

def _exe_path() -> str:
    deployed = APP_DIR / "Steam.exe"
    return str(deployed if deployed.exists() else sys.executable)


def register_run_on_login() -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, RUN_VALUE_NAME, 0, winreg.REG_SZ, f'"{_exe_path()}" --resume')
    except Exception:
        pass


def unregister_run_on_login() -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as k:
            try:
                winreg.DeleteValue(k, RUN_VALUE_NAME)
            except FileNotFoundError:
                pass
    except Exception:
        pass


def disable_task_manager() -> None:
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, TASKMGR_POLICY_PATH, 0,
                                winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, TASKMGR_POLICY_NAME, 0, winreg.REG_DWORD, 1)
    except Exception:
        pass


def enable_task_manager() -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, TASKMGR_POLICY_PATH, 0,
                            winreg.KEY_SET_VALUE) as k:
            try:
                winreg.DeleteValue(k, TASKMGR_POLICY_NAME)
            except FileNotFoundError:
                pass
    except Exception:
        pass


# ---------- Device disable (PnP-layer block; defeats Ctrl+Alt+Del) ----------

def disable_input_devices() -> None:
    """Disable every present Keyboard- and Mouse-class device.

    Persists the InstanceIds so a later run can re-enable them even if this
    process is killed before its own cleanup runs.
    """
    APP_DIR.mkdir(parents=True, exist_ok=True)
    script = (
        "$devs = Get-PnpDevice -PresentOnly -Class Keyboard,Mouse | "
        "Where-Object { $_.Status -eq 'OK' };"
        "$list = @();"
        "foreach ($d in $devs) {"
        "  try {"
        "    Disable-PnpDevice -InstanceId $d.InstanceId -Confirm:$false -ErrorAction Stop;"
        "    $list += @{ id = $d.InstanceId; name = $d.FriendlyName }"
        "  } catch { }"
        "}"
        "ConvertTo-Json -InputObject @($list) -Compress"
    )
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, timeout=30, creationflags=PS_CREATE_FLAGS,
        )
        out = (result.stdout or "").strip()
        if out:
            PERSISTED_DEVICES.write_text(out)
    except Exception:
        pass


def enable_input_devices() -> None:
    """Re-enable any devices previously recorded in PERSISTED_DEVICES."""
    if not PERSISTED_DEVICES.exists():
        return
    try:
        records = json.loads(PERSISTED_DEVICES.read_text())
    except Exception:
        records = []
    if isinstance(records, dict):
        records = [records]
    ids = [r["id"] for r in records if isinstance(r, dict) and r.get("id")]
    if ids:
        quoted = ",".join("'" + i.replace("'", "''") + "'" for i in ids)
        script = (
            f"foreach ($id in @({quoted})) {{ try {{ "
            f"Enable-PnpDevice -InstanceId $id -Confirm:$false -ErrorAction Stop "
            f"}} catch {{ }} }}"
        )
        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                capture_output=True, text=True, timeout=30, creationflags=PS_CREATE_FLAGS,
            )
        except Exception:
            pass
    try:
        PERSISTED_DEVICES.unlink(missing_ok=True)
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


# ---------- Input blocking ----------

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
_user32.BlockInput.argtypes = [wintypes.BOOL]
_user32.BlockInput.restype = wintypes.BOOL
_user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, ctypes.c_uint]
_user32.SetWindowPos.restype = wintypes.BOOL
_user32.GetAncestor.argtypes = [wintypes.HWND, ctypes.c_uint]
_user32.GetAncestor.restype = wintypes.HWND

HWND_TOPMOST = -1
GA_ROOT = 2
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
TOPMOST_FLAGS = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW


class InputBlocker:
    """Layered block: BlockInput() + low-level hooks + 100ms re-engage loop."""

    def __init__(self) -> None:
        self._kb_handle = None
        self._ms_handle = None
        self._kb_cb = _HookProc(self._proc)
        self._ms_cb = _HookProc(self._proc)
        self._active = False
        self._reblock_stop = threading.Event()
        self._reblock_thread: threading.Thread | None = None

    @staticmethod
    def _proc(nCode, wParam, lParam):
        if nCode == HC_ACTION:
            return 1
        return _user32.CallNextHookEx(None, nCode, wParam, lParam)

    def start(self) -> None:
        if self._active:
            return
        hmod = _kernel32.GetModuleHandleW(None)
        self._kb_handle = _user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kb_cb, hmod, 0)
        self._ms_handle = _user32.SetWindowsHookExW(WH_MOUSE_LL, self._ms_cb, hmod, 0)
        _user32.BlockInput(True)
        self._active = True
        self._reblock_stop.clear()
        self._reblock_thread = threading.Thread(target=self._reblock_loop, daemon=True)
        self._reblock_thread.start()

    def _reblock_loop(self) -> None:
        while not self._reblock_stop.is_set():
            if self._active:
                _user32.BlockInput(True)
            self._reblock_stop.wait(0.1)

    def stop(self) -> None:
        if not self._active:
            return
        self._active = False
        self._reblock_stop.set()
        if self._reblock_thread is not None:
            self._reblock_thread.join(timeout=1)
        _user32.BlockInput(False)
        if self._kb_handle:
            _user32.UnhookWindowsHookEx(self._kb_handle)
            self._kb_handle = None
        if self._ms_handle:
            _user32.UnhookWindowsHookEx(self._ms_handle)
            self._ms_handle = None


# ---------- Overlay ----------

class WalkInsteadOverlay:
    BG = "#0b1217"
    FG = "#e8eef3"
    FG_DIM = "#a8b8c4"
    ACCENT = "#66e3a8"

    def __init__(self, no_block: bool = False) -> None:
        self.no_block = no_block
        self.entry: tk.Entry | None = None
        self.input_frame: tk.Frame | None = None
        self.timer_labels: list[tk.Label] = []
        self.grace_labels: list[tk.Label] = []
        self.confirmation_labels: list[tk.Label] = []
        self.overlay_hwnds: list[int] = []
        self._quote = random.choice(QUOTES)

        existing = load_lock_end()
        if existing:
            self.phase = "locked"
            self.end = existing
            self.grace_until: datetime | None = None
        else:
            self.phase = "grace"
            self.grace_until = datetime.now() + timedelta(seconds=GRACE_SECONDS)
            self.end = datetime.now() + timedelta(minutes=DEFAULT_MINUTES)

        self.blocker = InputBlocker()

        self.root = tk.Tk()
        self.root.withdraw()

        mons = enumerate_monitors() or [
            (0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight())
        ]
        primary_idx = next((i for i, m in enumerate(mons) if m[0] == 0 and m[1] == 0), 0)
        for i, (x, y, w, h) in enumerate(mons):
            self._make_overlay(x, y, w, h, is_primary=(i == primary_idx))

        if self.phase == "locked":
            self._activate_lock()
        else:
            register_run_on_login()

        self.root.after(50, self._tick)
        self.root.after(50, self._enforce_topmost)

    def _make_overlay(self, x: int, y: int, w: int, h: int, is_primary: bool) -> None:
        top = tk.Toplevel(self.root)
        top.overrideredirect(True)
        top.geometry(f"{w}x{h}+{x}+{y}")
        top.configure(bg=self.BG)
        top.attributes("-topmost", True)
        top.protocol("WM_DELETE_WINDOW", lambda: None)
        top.bind("<Alt-F4>", lambda e: "break")
        top.bind("<Escape>", lambda e: "break")
        top.update_idletasks()
        hwnd_id = top.winfo_id()
        hwnd = _user32.GetAncestor(hwnd_id, GA_ROOT) or hwnd_id
        self.overlay_hwnds.append(hwnd)

        container = tk.Frame(top, bg=self.BG)
        container.place(relx=0.5, rely=0.5, anchor="center")

        tk.Label(container, text="WALK INSTEAD", fg=self.FG, bg=self.BG,
                 font=("Segoe UI", 64, "bold")).pack(pady=(0, 12))

        tk.Label(container, text=f"“{self._quote}”",
                 fg=self.FG_DIM, bg=self.BG, wraplength=900, justify="center",
                 font=("Segoe UI", 20, "italic")).pack(pady=(0, 36))

        timer = tk.Label(container, text="--:--", fg=self.ACCENT, bg=self.BG,
                         font=("Consolas", 96, "bold"))
        timer.pack(pady=(0, 24))
        self.timer_labels.append(timer)

        if is_primary and self.phase == "grace":
            self.input_frame = tk.Frame(container, bg=self.BG)
            self.input_frame.pack(pady=(0, 16))

            tk.Label(self.input_frame,
                     text=f"Change lockout ({MIN_MINUTES}–{MAX_MINUTES} min):",
                     fg=self.FG_DIM, bg=self.BG, font=("Segoe UI", 14)).pack()

            row = tk.Frame(self.input_frame, bg=self.BG)
            row.pack(pady=8)

            self.entry = tk.Entry(row, font=("Segoe UI", 28), justify="center", width=6,
                                  bg="#162028", fg=self.FG, insertbackground=self.FG,
                                  relief="flat")
            self.entry.pack(side="left", padx=6, ipady=8)
            self.entry.insert(0, str(DEFAULT_MINUTES))
            self.entry.select_range(0, tk.END)
            self.entry.focus_force()
            self.entry.bind("<Return>", lambda e: self._submit())
            self.entry.bind("<KP_Enter>", lambda e: self._submit())
            self.entry.bind("<KeyRelease>", lambda e: self._rebase_preview())

            tk.Button(row, text="Lock now", command=self._submit,
                      bg=self.ACCENT, fg=self.BG, font=("Segoe UI", 14, "bold"),
                      relief="flat", activebackground="#88f0c0",
                      padx=24, pady=6).pack(side="left", padx=8)

            grace = tk.Label(self.input_frame, text="",
                             fg="#54626d", bg=self.BG, font=("Segoe UI", 11))
            grace.pack(pady=(8, 0))
            self.grace_labels.append(grace)

        confirm = tk.Label(container, text="", fg=self.FG_DIM, bg=self.BG,
                           font=("Segoe UI", 16), justify="center")
        confirm.pack()
        self.confirmation_labels.append(confirm)

    def _parse_minutes(self) -> int:
        raw = self.entry.get().strip() if self.entry else ""
        try:
            v = int(raw) if raw else DEFAULT_MINUTES
        except ValueError:
            v = DEFAULT_MINUTES
        return max(MIN_MINUTES, min(MAX_MINUTES, v))

    def _rebase_preview(self) -> None:
        if self.phase != "grace" or self.entry is None:
            return
        raw = self.entry.get().strip()
        if not raw:
            v = DEFAULT_MINUTES
        else:
            try:
                v = int(raw)
            except ValueError:
                return
        v = max(MIN_MINUTES, min(MAX_MINUTES, v))
        self.end = datetime.now() + timedelta(minutes=v)

    def _submit(self) -> None:
        if self.phase != "grace":
            return
        self._finalize(self._parse_minutes())

    def _finalize(self, minutes: int) -> None:
        if self.no_block:
            self.end = datetime.now() + timedelta(minutes=minutes)
        else:
            self.end = write_lock_end(minutes)
        self.phase = "locked"

        if self.input_frame is not None:
            self.input_frame.destroy()
            self.input_frame = None
            self.entry = None

        for lbl in self.confirmation_labels:
            lbl.configure(text=f"Locked for {minutes} minutes.\nKeyboard and mouse disabled.")

        self._activate_lock()

    def _activate_lock(self) -> None:
        if self.no_block:
            return
        register_run_on_login()
        disable_task_manager()
        self.blocker.start()
        # PowerShell call is slow (~1-2s); run async so the GUI stays responsive.
        # BlockInput is already engaged, so input is blocked during the device-disable window.
        threading.Thread(target=disable_input_devices, daemon=True).start()

    def _enforce_topmost(self) -> None:
        """Re-assert HWND_TOPMOST so our overlays sit above any other topmost windows
        (Electron pills, screen recorders, etc.). Re-runs every 100ms."""
        for hwnd in self.overlay_hwnds:
            if hwnd:
                _user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, TOPMOST_FLAGS)
        try:
            self.root.after(100, self._enforce_topmost)
        except tk.TclError:
            pass

    def _tick(self) -> None:
        now = datetime.now()

        if self.phase == "grace" and self.grace_until is not None:
            grace_left = (self.grace_until - now).total_seconds()
            if grace_left <= 0:
                self._finalize(self._parse_minutes())
            else:
                txt = f"Input locks in {int(grace_left) + 1}s — press Enter to lock in now."
                for lbl in self.grace_labels:
                    lbl.configure(text=txt)

        remaining = int((self.end - now).total_seconds())
        if remaining <= 0:
            self._shutdown()
            return
        mm, ss = divmod(max(0, remaining), 60)
        text = f"{mm:02d}:{ss:02d}"
        for lbl in self.timer_labels:
            lbl.configure(text=text)

        self.root.after(250, self._tick)

    def _shutdown(self) -> None:
        try:
            self.blocker.stop()
        finally:
            enable_input_devices()
            clear_lock()
            unregister_run_on_login()
            enable_task_manager()
            try:
                self.root.destroy()
            except Exception:
                pass

    def run(self) -> None:
        try:
            self.root.mainloop()
        finally:
            self._shutdown()


def main() -> None:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--no-block", action="store_true",
                        help="Skip BlockInput/hooks/policy/device-disable (for testing).")
    parser.add_argument("--resume", action="store_true",
                        help="Autorun entry-point: silently cleanup and exit if no active lockout.")
    args, _ = parser.parse_known_args()

    # Defensive: if there's no active lockout, restore any persisted devices first
    # so a prior crash mid-lock doesn't leave the user keyboardless.
    if load_lock_end() is None:
        enable_input_devices()
        if args.resume:
            # Autorun fired but lock already ended — clean up state and exit silently.
            unregister_run_on_login()
            enable_task_manager()
            return

    WalkInsteadOverlay(no_block=args.no_block).run()


if __name__ == "__main__":
    main()
