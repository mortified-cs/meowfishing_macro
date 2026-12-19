"""Second stage, executed by the verified native Python from Install.cmd."""
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import sysconfig
from tempfile import TemporaryDirectory
import tkinter as tk
from tkinter import ttk

SOURCE = Path(__file__).resolve().parent


def smoke_test(directory):
    module = runpy.run_path(str(directory / "Meowfishing.pyw"))
    if not module["shore_data"]():
        raise RuntimeError("No shoreline data")

    class Preview(module["App"]):
        def listen_hotkeys(self):
            pass

    window = tk.Tk()
    window.withdraw()
    try:
        app = Preview(window, None)
        app.panel._mode(True)
        app.panel._switch_tab("Locations")
        app.panel.refresh()
        window.update_idletasks()
    finally:
        window.destroy()


def ask_desktop(icon):
    """Offer the shortcut after successful installation. Closing means No."""
    from PIL import Image, ImageTk

    window = tk.Tk()
    window.withdraw()
    window.title("Meowfishing Macro Setup")
    window.resizable(False, False)
    window.iconbitmap(str(icon))
    frame = ttk.Frame(window, padding=20)
    frame.pack()
    with Image.open(icon) as image:
        image.thumbnail((72, 72), Image.Resampling.LANCZOS)
        logo = ImageTk.PhotoImage(image, master=window)
    ttk.Label(frame, image=logo).grid(row=0, column=0, rowspan=2, padx=(0, 16))
    ttk.Label(frame, text="Add a Meowfishing Macro shortcut to your desktop?",
              font="TkHeadingFont").grid(row=0, column=1, sticky="sw")
    ttk.Label(frame, text="Existing shortcuts will stay up to date.").grid(
        row=1, column=1, sticky="nw", pady=(5, 0))
    buttons = ttk.Frame(frame)
    buttons.grid(row=2, column=0, columnspan=2, sticky="e", pady=(16, 0))
    answer = False

    def finish(value):
        nonlocal answer
        answer = value
        window.destroy()

    yes = ttk.Button(buttons, text="Yes", default="active", command=lambda: finish(True))
    yes.pack(side="left", padx=(0, 8))
    no = ttk.Button(buttons, text="No", command=lambda: finish(False))
    no.pack(side="left")
    window.bind("<Return>", lambda event: finish(window.focus_get() != no))
    window.bind("<Escape>", lambda event: finish(False))
    window.update_idletasks()
    x = max(0, (window.winfo_screenwidth() - window.winfo_reqwidth()) // 2)
    y = max(0, (window.winfo_screenheight() - window.winfo_reqheight()) // 2)
    window.geometry(f"+{x}+{y}")
    window.deiconify()
    window.lift()
    yes.focus_set()
    window.mainloop()
    return answer


def write_shortcuts(target, desktop, test_root=None):
    """Always update our previous links before retiring the old install."""
    ps = r"""
$ErrorActionPreference='Stop'
$shell = New-Object -ComObject WScript.Shell
foreach ($place in 'Programs','Desktop') {
    if ($env:MFTestRoot) {
        $folder = Join-Path $env:MFTestRoot $place
    } else {
        $folder = [Environment]::GetFolderPath($place)
    }
    if (-not $folder) {continue}
    $available = $null
    $owned = @()
    foreach ($name in 'Meowfishing Macro.lnk','Meowfishing Macro (GitHub).lnk') {
        $path = Join-Path $folder $name
        if (-not (Test-Path -LiteralPath $path)) {
            if (-not $available) {$available = $path}
            continue
        }
        $old = $shell.CreateShortcut($path)
        if ($old.TargetPath.StartsWith($env:MFBase + '\build-', [StringComparison]::OrdinalIgnoreCase) -and
            $old.TargetPath.EndsWith('\python\pythonw.exe', [StringComparison]::OrdinalIgnoreCase)) {
            $owned += $path
        }
    }
    if (-not $owned.Count) {
        if ($place -eq 'Desktop' -and $env:MFDesktop -ne 'yes') {continue}
        if (-not $available) {throw "Both shortcut names in $folder are already in use."}
        $owned += $available
    }
    foreach ($link in $owned) {
        $shortcut = $shell.CreateShortcut($link)
        $shortcut.TargetPath = $env:MFPython
        $shortcut.Arguments = '-I -B ' + [char]34 + $env:MFScript + [char]34
        $shortcut.WorkingDirectory = $env:MFTarget
        $shortcut.IconLocation = $env:MFIcon + ',0'
        $shortcut.Save()
        $saved = $shell.CreateShortcut($link)
        if ($saved.TargetPath -ne $env:MFPython -or ($saved.IconLocation -replace ',\s*0$','') -ne $env:MFIcon) {
            throw "Could not verify $link"
        }
        Write-Host "Updated $link"
    }
}
"""
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps],
                   check=True, env=dict(os.environ, MFBase=str(target.parent),
                                        MFPython=str(target / "python" / "pythonw.exe"),
                                        MFScript=str(target / "Meowfishing.pyw"),
                                        MFTarget=str(target), MFIcon=str(target / "Meowfishing.ico"),
                                        MFDesktop="yes" if desktop else "no",
                                        MFTestRoot=str(test_root) if test_root else ""))


def check_shortcuts(target):
    """Check No, Yes, then an update without writing to the real desktop."""
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        for place in ("Programs", "Desktop"):
            (root / place).mkdir()
        desktop = root / "Desktop" / "Meowfishing Macro.lnk"
        write_shortcuts(target, False, root)
        if desktop.exists() or not (root / "Programs" / desktop.name).is_file():
            raise RuntimeError("Unexpected shortcuts after declining")
        write_shortcuts(target, True, root)
        if not desktop.is_file():
            raise RuntimeError("Missing desktop shortcut")
        write_shortcuts(target, False, root)
        if not desktop.is_file():
            raise RuntimeError("Existing shortcut disappeared")


def install():
    path, arch, option = sys.argv[1:]
    if option not in ("", "--no-launch", "--update"):
        raise SystemExit("Use Install.cmd [--no-launch|--update]")
    target = Path(path).resolve()
    base = (Path(os.environ["LOCALAPPDATA"]) / "Programs" / "MeowfishingMacro").resolve()
    if (target.parent != base or not re.fullmatch(r"build-[0-9]+-[0-9]+", target.name)
            or Path(sys.executable).resolve() != target / "python" / "python.exe"):
        raise RuntimeError("Unexpected installation folder")
    if sysconfig.get_platform() != {"ARM64": "win-arm64", "AMD64": "win-amd64"}[arch.upper()]:
        raise RuntimeError("Wrong Python architecture")
    pip = [sys.executable, "-I", "-m", "pip", "--isolated", "--disable-pip-version-check"]
    subprocess.run(pip + ["install", "--only-binary=:all:", "--require-hashes", "--no-input",
                          "--no-compile", "--no-warn-script-location", "-r", str(SOURCE / "requirements-windows.txt")], check=True)
    subprocess.run(pip + ["check"], check=True)
    for name in ("Meowfishing.pyw", "update_check.py", "shorelines.npz", "Meowfishing.ico",
                 "requirements-windows.txt", "sale_replay.html"):
        shutil.copyfile(SOURCE / name, target / name)
    smoke_test(target)
    print("Panel and shoreline data verified.")
    pythonw = target / "python" / "pythonw.exe"
    script = target / "Meowfishing.pyw"
    if not pythonw.exists():
        raise RuntimeError("Python GUI executable missing")
    if option == "--no-launch":
        check_shortcuts(target)
        print("Test install complete:", target)
        return
    # Publish shortcuts only after the new version passes its self-test.
    # False preserves and retargets any existing Desktop shortcut without creating one.
    desktop = option != "--update" and ask_desktop(target / "Meowfishing.ico")
    write_shortcuts(target, desktop)
    (target / ".installed").touch()
    if option == "--update":
        # The caller still needs its current build until it has relaunched.
        print(f"MEOWFISHING_BUILD={target.name}", flush=True)
        return
    print("Installed:", target)
    subprocess.Popen([str(pythonw), "-I", "-B", str(script)], cwd=target)
    # Only prune our own older installations. Locked files are left for a later update.
    for other in base.glob("build-*-*"):
        if (other != target and other.is_dir() and not other.is_junction()
                and not other.is_symlink() and other.resolve().parent == base
                and (other / ".installed").is_file()):
            try:
                shutil.rmtree(other)
            except OSError:
                print("Old install still in use:", other)


if __name__ == "__main__":
    install()
