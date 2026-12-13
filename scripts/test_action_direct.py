"""
Direct test of OpenAppAction — verify actual process launch before and after.
Run via: python scripts/test_action_direct.py
"""
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from actions.apps import OpenAppAction, _process_is_running
from actions.registry import ActionRegistry
from config.settings import APP_ALLOWLIST

action = OpenAppAction()
registry = ActionRegistry()
registry.register(action)


def processes_running(name):
    try:
        out = subprocess.check_output(
            ["tasklist", "/FI", f"IMAGENAME eq {name}.exe", "/NH"],
            stderr=subprocess.DEVNULL, timeout=3
        ).decode(errors="ignore")
        lines = [l for l in out.splitlines() if name.lower() in l.lower()]
        return len(lines)
    except Exception:
        return -1


print("=" * 60)
print("OPENAPPACTION DIRECT TESTS")
print("=" * 60)

tests = [
    ("notepad",    "notepad"),
    ("calculator", "Calculator"),
    ("spotify",    "Spotify"),
    ("chrome",     "msedge"),
]

for target, proc_name in tests:
    before = processes_running(proc_name)
    print(f"\n--- target='{target}' (process: {proc_name}) ---")
    print(f"  Before launch: {before} {proc_name} processes running")

    result = action.execute(target)

    after = processes_running(proc_name)
    print(f"  After  launch: {after} {proc_name} processes running")
    print(f"  success={result.success}")
    print(f"  message={repr(result.message)}")
    print(f"  error={repr(result.error)}")
    print(f"  Process count change: {after - before:+d}")

    if result.success and (after <= before):
        print("  *** WARNING: success=True but process count did not increase ***")
    elif not result.success:
        print("  *** FAILURE reported ***")
    else:
        print("  OK: success and process count increased")

print()
print("=" * 60)
print("REGISTRY DISPATCH TESTS")
print("=" * 60)

for target in ["notepad", "spotify"]:
    r = registry.dispatch("open_app", target)
    print(f"  registry.dispatch('open_app', '{target}') -> success={r.success} msg={repr(r.message)}")

print()
print("=" * 60)
print("SECURITY: verify invalid targets rejected")
print("=" * 60)
for bad in ["malware.exe", "run_shell", "", "spotify; rm -rf /"]:
    r = registry.dispatch("open_app", bad)
    assert not r.success, f"SECURITY FAILURE: '{bad}' was not rejected!"
    print(f"  REJECTED correctly: '{bad}'")

print("\nAll security checks passed.")
