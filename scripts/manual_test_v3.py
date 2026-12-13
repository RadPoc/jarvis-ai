"""
Manual verification script for JARVIS V0.3 commands.
Verifies Windows side-effects (processes, API responses).
"""
import urllib.request
import json
import subprocess
import time

base = 'http://127.0.0.1:8000'

def is_running(proc_name):
    try:
        out = subprocess.check_output(
            ['tasklist', '/FI', f'IMAGENAME eq {proc_name}.exe', '/NH'],
            stderr=subprocess.DEVNULL
        ).decode(errors='ignore')
        return proc_name.lower() in out.lower()
    except Exception:
        return False

def post_voice(cmd):
    req = urllib.request.Request(
        f'{base}/voice',
        data=json.dumps({'transcript': cmd}).encode(),
        headers={'Content-Type': 'application/json'},
        method='POST'
    )
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read())

print("=" * 60)
print("JARVIS V0.3 LIVE MANUAL TESTS")
print("=" * 60)

# Clean up Notepad if running to test fresh launch
subprocess.run(["taskkill", "/F", "/IM", "notepad.exe"], capture_output=True)
time.sleep(0.5)

print("\n--- 1. ouvre Notepad ---")
np_before = is_running('notepad')
print(f"  Notepad running before: {np_before}")
r1 = post_voice("ouvre Notepad")
print(f"  API Response: success={r1['success']} msg={r1['message']}")
time.sleep(1.0)
np_after = is_running('notepad')
print(f"  Notepad running after:  {np_after}")
assert np_after, "FAILED: Notepad did not launch!"
print("  VERIFIED: Notepad is running.")

print("\n--- 2. ouvre Spotify ---")
sp_before = is_running('Spotify')
print(f"  Spotify running before: {sp_before}")
r2 = post_voice("ouvre Spotify")
print(f"  API Response: success={r2['success']} msg={r2['message']}")
time.sleep(1.0)
sp_after = is_running('Spotify')
print(f"  Spotify running after:  {sp_after}")
assert sp_after, "FAILED: Spotify is not running!"
print("  VERIFIED: Spotify is running.")

print("\n--- 3. ouvre Spotify et joue Without Me d'Eminem ---")
r3 = post_voice("ouvre Spotify et joue Without Me d'Eminem")
print(f"  API Response: success={r3['success']} msg={r3['message']}")
print(f"  Fallback used: {r3['fallback_used']}")
print(f"  Actions: {r3['actions_executed']}")

print("\n--- 4. Security Check: arbitrary shell rejected ---")
r4 = post_voice("powershell -Command Remove-Item -Recurse C:/")
print(f"  API Response: success={r4['success']} err={r4.get('error')}")
assert not r4['success'], "SECURITY FAILED: Shell command was not rejected!"
print("  VERIFIED: Shell command rejected safely.")

print("\n--- 5. Status endpoint check ---")
with urllib.request.urlopen(f"{base}/status") as s:
    st = json.loads(s.read())
    print(f"  Version: {st['version']}")
    print(f"  Actions: {st['registered_actions']}")

print("\n" + "=" * 60)
print("ALL LIVE MANUAL TESTS COMPLETED SUCCESSFULLY")
print("=" * 60)
