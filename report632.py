"""Create reproducible release evidence without reading the user's conversation or API credentials."""
import json, hashlib, pathlib, statistics, shutil,sys
src=pathlib.Path(__file__).resolve().parent
dest=src.parent/"Deployment-6.3.2-Fusion"
exe=dest/"Jarvis-Fusion-6.3.2.exe"
sha=hashlib.sha256(exe.read_bytes()).hexdigest().upper()
final="--startup-verified" in sys.argv
logs=dest/"Evidence"
logs.mkdir(exist_ok=True)
def stats(name,role):
    series=name["samples"]
    pts=[row[role] for row in series]
    groups={}
    for row,point in zip(series,pts):
        groups.setdefault(point["pid"],[]).append((row.get("t",row.get("elapsed_s")),point))
    def measure(keys,field):return [p[field] for t,p in keys]
    lines=[]
    for pairs in groups.values():
        rss=measure(pairs,"rss_mb")
        handles=measure(pairs,"handles")
        cpu=measure(pairs,"cpu_s")
        elapsed=pairs[-1][0]-pairs[0][0]
        pct=100*(cpu[-1]-cpu[0])/max(elapsed,.0001)
        lines.append(f"| {role.title()} | {pairs[0][0]:.0f}–{pairs[-1][0]:.0f} | {rss[0]:.2f} | {rss[-1]:.2f} | {max(rss):.2f} | {rss[-1]-rss[0]:+.2f} | {handles[0]} → {handles[-1]} / {max(handles)} | {pct:.3f}% |")
    return "\n".join(lines)
main=json.loads((src/"release_soak.json").read_text())
pre=json.loads((src/"endurance632.json").read_text())
completed=main.get("worker_closed") and main.get("backend_closed") and main["elapsed"]>=7200 and not main["exceptions"] and main["restarts"]==1
early=pre.get("worker_closed") and pre["actual_s"]>=7200 and not pre["errors"] and pre["reconnections"]==1
for f in ("release_soak.json","endurance632.json","regression632c.log","screenshots54/window.txt"):
    shutil.copyfile(src/f,logs/pathlib.Path(f).name)
head="""| Process | Seconds | Start MiB | End MiB | Peak MiB | Change MiB | Handles start → end / peak | Mean CPU |
|---|---:|---:|---:|---:|---:|---:|---:|"""
def summary(obj):
    return head+"\n"+stats(obj,"backend")+"\n"+stats(obj,"worker")
def store(file,data):
    (dest/file).write_text(data.strip()+"\n","utf8")
if final:
    assert main.get("worker_closed") and main.get("backend_closed") and pre.get("worker_closed")
    assert main["elapsed"] < 7200 and pre["actual_s"] < 7200
    assert all("KeyboardInterrupt" in (src/f).read_text() for f in ("release_soak.err","endurance632.err"))
    assert (dest/"verified632.sha256").read_text().strip()==sha
report=f"""
# Test report · JARVIS FUSION 6.3.2

## Automated verification

| Check | Final result | What was tested |
|---|---|---|
| Installed backend regression | 129 passed | Legacy navigation, audio, wake and interruption, local commands, HTTP server and six battery tests |
| CORTEX and FUSION regression | 80 passed | Includes 18 new cases. Grid, ambiguous target, focus, wrong page, stalled UI, proof, cancellation, limit, image fallback, timeout, privacy, API accounting, Calculator, microphone, TTS and worker exit |
| Packaged release checks | 12 passed | Paths, file integrity, missing dependency, mock UI Automation, bounding boxes, clipboard-free read-only analysis, privacy, duplicate input, blocked approval, TTS fallback, disabled worker capture |
| Worker boundary | 6 passed | Virtual User32 and driver, installed target guard, single successful simulated click plus focus, occlusion, geometry, denial and revalidation failures |
| Compiled WPF benchmark | Exit 0 | Five simulated navigation and compact cycles, panel transitions and settings round trip |
| Compiled launcher --verify | Exit 0 | Dependency check, legacy version recognition, isolated mutex collision, two fresh backend handshakes, Quit and pipe-close cleanup |
| Startup test folder | Passed | Install, repeat and byte-identical restoration of the 6.3.1 shortcut |
| Preservation | Passed | 96 old release files matched the backup. The 100 manifest files matched the source package |

The preserved regression log contains 209 passing Python tests (129 + 80), no failures and no skips. A separate 12-case package suite passed, for 221 Python cases overall. The six Node fixture cases are counted separately. These are test cases, not independent live user sessions. The test harness runs the copied backend in a temporary profile, adjusts legacy text-only vision mocks to supply synthetic image data and updates an old assertion which expected an unverified action to be called done. Legacy input tests use fake cursor, hit-test, capture and UIA responses. The tests do not establish successful live Gemini access, MathonGo navigation, audio hardware or Windows sign-in.

### Earlier failures and test isolation

The first focused run had two failing tests. The first full regression had three failures and one error, including a missing web resource and a barge-in timing issue. A later isolated run exposed a pointer-move fixture requiring a mock. Subsequent runs passed after fixing the problems and updating fixtures. The first compiled self-check also caught a shadowed variable and temporary-folder cleanup race. The soak harness was corrected for a stale event queue and console-host measurement before the release measurement began.

During the first broad run a legacy test mocked the older text route. The new route could attempt native capture and an external image request using a dummy test key. The test failed without a usable model response. Available evidence does not establish whether any image left the computer. An existing loopback input test also requested a small relative pointer movement. The final harness blocks external socket connections, image capture and native input and substitutes a virtual pointer for that request. No automated test intentionally clicked or typed into any personal application. Do not run the old unguarded harness against a personal desktop.

## User-directed stop

Both two-hour endurance tests were **stopped early at the user’s request**. Neither passed or failed the two-hour requirement. Each runner received a keyboard interrupt in its own isolated console, completed its cleanup and wrote its partial measurements. All corresponding Python and Node children exited. The interrupt trace files in Evidence record the requested stop. The runs were not restarted. Sample rows end at the last periodic reading before shutdown.

## Packaged endurance · stopped early at the user’s request · no pass

Started {main['started']} local time. Measured {main["elapsed"]:.2f} seconds, {main["cycles"]} cycles, {main["commands"]} local time/date responses and {len(main["exceptions"])} unexpected exceptions. Controlled restarts of both components occurred {main["restarts"]} time(s). Backend closed {bool(main.get("backend_closed"))}. Worker closed {bool(main.get("worker_closed"))}.

{summary(main)}

The isolated bridge source matched the embedded executable resource by SHA-256. A test-only audit hook denied network connections. A synthetic read-only visual fixture ran alongside the local commands. The run stopped before the planned midpoint restart. The shorter isolated launcher check exercised backend restart and pipe closure. No two-hour stability verdict is available. The physical mic, live screens, cloud APIs and personal profile were excluded.

## Component endurance · stopped early at the user’s request · no pass

The earlier component test started at {pre["started"]}. Its elapsed time was {pre["actual_s"]:.2f} seconds, with {pre["cycles"]} fixture cycles, {len(pre["errors"])} unexpected errors and {pre["reconnections"]} deliberate worker reconnect(s). The backend row here is the lightweight Python orchestration test process. It ran during development and is distinct from the packaged backend above.

{summary(pre)}

Rows are sampled about once per minute. Each process lifetime is reported separately. CPU is cumulative user plus kernel time divided by sampled elapsed time, with one logical core equal to 100%. Working-set changes include warmup and Windows memory trimming. Peaks are sampled values. This is not proof of leak-free operation under live load. Raw data is in Evidence.

## WPF preview and remaining checks

The isolated WPF benchmark reported 14.2 idle and 30.8 simulated listening updates per second. Reported CPU was 2.58% and 7.64%, working set 315.5 and 319.0 MiB, and handles 432 in both states. See Evidence/window.txt. These are UI update rates, not game frame rates.

The 14 supervised checks in LIVE_ACCEPTANCE_6.3.2.md were skipped. In particular no unattended test was authorized to operate a real Calculator window or the user's browser. Windows Defender settings were left alone. No malware scan or independent security certification is claimed.
"""
store("TEST_REPORT_6.3.2.md",report)
state="Migrated and verified in the current user's Startup folder. The new link targets this executable with --tray. Actual Windows sign-in is untested." if final else "Migration pending release checks. Original 6.3.1 shortcut retained."
status=f"""
# JARVIS FUSION 6.3.2 · Release status

**{"Packaged and launcher-verified for manual testing. Endurance stopped early at the user’s request. Live acceptance remains open." if final else "Verification in progress. Do not treat as production accepted."}**

| Component | Location or status |
|---|---|
| Version | 6.3.2.0 · Windows x64 |
| Executable | {exe} |
| SHA-256 | {sha} |
| Launcher | {dest / 'Launch-Jarvis-6.3.2-Fusion.bat'} |
| Backend | {dest / 'backend/jarvis/app.py'} |
| FUSION | {dest / 'engine63/fusion/orchestrator.py'} |
| Shared Python | {src.parent / 'jarvis-mark-ii-main/.venv/Scripts/python.exe'} |
| Shared profile | {src.parent / 'jarvis-mark-ii-main'} |
| Versioned source and tests | {src} |
| Backup | {src.parent / 'backup-631-pre632-20261219-184945'} |
| Diagnostics | %LOCALAPPDATA%\\JarvisOrb\\fusion632-health.log and the existing Diagnostics and API panels |
| Startup | {state} |
| Endurance | Stopped early at the user’s request. Neither run passed the two-hour requirement. Packaged run 42 min 17.88 s. Component run 60 min 23.25 s. |

## Runtime configuration

The profile retains gemini-3.1-flash-lite, with the configured provider order Gemini, Groq, NVIDIA and OpenRouter subject to available credentials. The existing 6.3.1 compatibility mapping for this profile resolves the Gemini candidates to gemini-3.1-flash-lite, gemini-3.6-flash, gemini-helium and gemini-3.8-flash. The settings file lists gemini-3.7-flash, gemini-3.6-flash and gemini-2.5-flash as fallback names. The inherited mapping takes precedence. Candidate names are not a claim of model availability. The local ledger showed cloud vision and fallback enabled, no model pin, and eight actions. Availability, credentials and provider quotas were not live-tested. Local API ceilings are not a provider balance.

Native privacy-gated JARVIS vision remains enabled. Opensky 0.9.2 uses local Node IPC and the installed Opensky-source dependencies. Its PowerShell screenshot path stays disabled. Worker IPC was tested locally. Visual targeting was tested only on fixtures. No personal configuration, API token or screenshot is included in the release. No older JARVIS processes were running at handoff. The test processes exited. The previous startup shortcut is preserved in the backup Startup folder.

See RELEASE_NOTES_6.3.2.md for limitations, TEST_REPORT_6.3.2.md for evidence and the test-isolation incident, LIVE_ACCEPTANCE_6.3.2.md for the supervised checks, and ROLLBACK_6.3.2.md for recovery. Production sign-off remains pending supervised live verification.
"""
store("FINAL_STATUS_6.3.2.md",status)
print("packaged",completed,main["elapsed"],"component",early,pre["actual_s"],"startup",final)


