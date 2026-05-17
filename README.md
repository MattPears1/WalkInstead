# WalkInstead

A Steam doppelganger for Windows 11 that locks you out of your computer when you click it.

It looks like Steam. It opens like Steam. But the moment you double-click it, every monitor goes black, your keyboard and mouse stop responding, and the only thing on the screen is a countdown telling you to go for a walk.

## Why

If you take work breaks by opening Steam and playing CS:GO (or Dota, or LoL, or whatever), you've probably noticed that "I'll just play one match" turns into "where did my afternoon go." The problem isn't motivation — it's that the friction of *not* clicking Steam is too low.

WalkInstead replaces your Steam shortcut with an identical-looking one that doesn't launch Steam. It launches a fullscreen lockout instead. Once it's running you genuinely can't use the computer until the timer ends — Ctrl+Alt+Del, Alt+Tab, unplugging your mouse, switching users, none of it works. The only escape is to restart the PC, lose your unsaved work, and *then* have your computer back — at which point you might as well have just gone for the walk.

So your habit of "I'll just click Steam" becomes "I'll just go outside for twenty minutes." The mechanism is identical. The dopamine source is replaced.

## Requirements

- Windows 11 (likely works on 10, untested)
- Python 3.11+
- Administrator rights (needed to disable input devices and call `BlockInput`; you'll see one UAC prompt per launch)

## Build

```powershell
git clone https://github.com/<your-user>/WalkInstead.git
cd WalkInstead

# Steam's logo is a Valve trademark — fetch it yourself, we don't redistribute.
Invoke-WebRequest "https://store.steampowered.com/favicon.ico" -OutFile steam.ico

pip install pyinstaller
python -m PyInstaller --clean --noconfirm Steam.spec
```

The built executable is at `dist\Steam.exe`.

## Install

```powershell
# Create the install directory and copy the exe
New-Item -ItemType Directory -Force "$env:LOCALAPPDATA\WalkInstead" | Out-Null
Copy-Item .\dist\Steam.exe "$env:LOCALAPPDATA\WalkInstead\Steam.exe"

# Create a desktop shortcut called "Steam" pointing at it
$sh = New-Object -ComObject WScript.Shell
$lnk = $sh.CreateShortcut("$env:USERPROFILE\Desktop\Steam.lnk")
$lnk.TargetPath = "$env:LOCALAPPDATA\WalkInstead\Steam.exe"
$lnk.IconLocation = "$env:LOCALAPPDATA\WalkInstead\Steam.exe,0"
$lnk.Save()
```

For full effect, delete your real Steam desktop shortcut (or uninstall Steam) so the disguised one is your only option when you reach for it.

## Use

1. Double-click "Steam" on your desktop.
2. UAC prompt → Yes.
3. Every monitor blacks out with a countdown. You have 30 seconds to type a different duration (10–240 minutes, default 20) and press Enter, or just wait for grace to expire and the default to kick in.
4. Your keyboard and mouse stop working.
5. Go outside. Make tea. Talk to someone. Hang washing. The afternoon light won't wait.
6. When the timer ends, the overlay closes and your input comes back.

## How it works

Three layers stacked from kernel-deep to user-shallow:

1. **PnP device disable** — `Disable-PnpDevice -Class Keyboard,Mouse` on every present keyboard and mouse. With the keyboard removed from the kernel HID stack, Ctrl+Alt+Del doesn't produce scancodes for the Secure Attention Sequence handler to see.
2. **`BlockInput()` with 100 ms re-engagement** — Win32 API that flips a flag in `win32k.sys` causing the input dispatcher to drop keyboard and mouse messages. SAS auto-unblocks it; a background thread re-engages every 100 ms.
3. **Low-level keyboard and mouse hooks** — `SetWindowsHookExW(WH_KEYBOARD_LL / WH_MOUSE_LL)` as a backup layer.

Plus:

- **Lockfile** persisted to `%LOCALAPPDATA%\WalkInstead\lock_until.txt` so restarting doesn't escape — on the next sign-in WalkInstead resumes the remaining duration.
- **HKCU autorun entry** (`--resume` flag) re-launches WalkInstead at sign-in. If the lockfile has expired by then, it cleans up state and exits silently.
- **`DisableTaskMgr` policy** set during the lockout, cleared after, so even if SAS does fire Task Manager is grayed out.
- **`SetWindowPos(HWND_TOPMOST, …)`** re-asserted every 100 ms keeps the overlay above other always-on-top windows (e.g. Electron pills).
- **Device-state recovery** — disabled InstanceIds are persisted to disk before the disable call, so a process killed mid-lockout doesn't leave the user keyboardless. On the next launch with no active lockout, the file is read and devices are re-enabled before any UI shows.

## What's not touched

- **USB storage** — external drives stay mounted and accessible.
- **Bluetooth audio** — headphones keep playing music.
- **Wi-Fi / network** — downloads keep running, cloud sync continues.
- **Anything else** — only `Class=Keyboard` and `Class=Mouse` PnP devices are disabled.

## Recovery if something goes wrong

If WalkInstead crashes mid-lockout and somehow leaves your keyboard disabled:

1. Hold the power button to force-shutdown.
2. Boot the PC. WalkInstead's autorun fires with `--resume`. If the lockfile has expired (most common case), it re-enables devices and exits silently — you'll be back to a working keyboard within a few seconds of sign-in.
3. If that doesn't work: power off; do it again; do it once more. Three forced shutdowns trigger Windows Recovery Environment automatically. From there: Troubleshoot → Advanced options → Command Prompt:
   ```
   del "C:\Users\<YOU>\AppData\Local\WalkInstead\lock_until.txt"
   del "C:\Users\<YOU>\AppData\Local\WalkInstead\disabled_devices.txt"
   ```
   Then reboot normally — your devices come up enabled on next sign-in.

## Trademark

"Steam" and the Steam logo are trademarks of Valve Corporation. This project is not affiliated with, endorsed by, or sponsored by Valve. We do not redistribute Valve's icon — the build instructions fetch it directly from `store.steampowered.com`. The doppelganger functionality is intended for the builder's own private use as a self-imposed productivity tool.

## License

MIT — see [LICENSE](LICENSE).
