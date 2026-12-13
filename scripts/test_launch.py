"""
Diagnostic script: test real launch mechanisms for UWP (Spotify) and Edge.
Run via: python scripts/test_launch.py
"""
import os
import subprocess
import time
from pathlib import Path

SPOTIFY_UWP = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WindowsApps" / "Spotify.exe"
EDGE_EXE    = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")

def test(label, fn):
    print(f"\n--- {label} ---")
    try:
        result = fn()
        time.sleep(1.5)
        print(f"  OK: {result}")
    except Exception as e:
        print(f"  EXCEPTION: {type(e).__name__}: {e}")

print("=" * 60)
print("LAUNCH METHOD DIAGNOSTICS")
print("=" * 60)

# ── SPOTIFY ──────────────────────────────────────────────────────────────────

print("\n### SPOTIFY ###")

def sp_popen_noshell():
    proc = subprocess.Popen([str(SPOTIFY_UWP)], shell=False)
    time.sleep(1)
    return f"pid={proc.pid} poll={proc.poll()}"
test("Popen([exe], shell=False)", sp_popen_noshell)

def sp_startfile():
    os.startfile(str(SPOTIFY_UWP))
    return "os.startfile returned (non-blocking)"
test("os.startfile(exe)", sp_startfile)

def sp_start_shell():
    # 'start' in cmd.exe can activate UWP stubs properly
    proc = subprocess.Popen(f'start "" "{SPOTIFY_UWP}"', shell=True)
    time.sleep(1)
    return f"pid={proc.pid} poll={proc.poll()}"
test("Popen('start \"\" \"exe\"', shell=True)", sp_start_shell)

# ── EDGE ─────────────────────────────────────────────────────────────────────

print("\n### MICROSOFT EDGE ###")

def edge_popen_noshell():
    proc = subprocess.Popen([str(EDGE_EXE)], shell=False)
    time.sleep(1)
    return f"pid={proc.pid} poll={proc.poll()}"
test("Popen([exe], shell=False)", edge_popen_noshell)

def edge_startfile():
    os.startfile(str(EDGE_EXE))
    return "os.startfile returned"
test("os.startfile(exe)", edge_startfile)

def edge_popen_args():
    proc = subprocess.Popen(
        [str(EDGE_EXE), "--no-first-run", "--no-default-browser-check"],
        shell=False
    )
    time.sleep(1)
    return f"pid={proc.pid} poll={proc.poll()}"
test("Popen([exe, --no-first-run, ...], shell=False)", edge_popen_args)

print("\n" + "=" * 60)
print("DIAGNOSTICS COMPLETE")
print("=" * 60)
