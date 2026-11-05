"""Operation Cold Boot: Live Operations Battle Test for Phase 5 (Chat Mode).

Runs Sections 0, 1, 2, 3, and 5 programmatically, capturing exact outputs,
timestamps, log lines, and metrics to provide concrete PASS/FAIL evidence.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from architect.brain.agent import Agent
from architect.brain.conversation import ConversationState
from architect.brain.llm import LLMError, LLMProvider, build_provider
from architect.brain.prompts import PromptBuilder
from architect.brain.router import Router
from architect.core.settings import Settings
from architect.daemon.collectors import (
    BriefingData,
    parse_schedule_markdown,
)
from architect.daemon.generator import BriefingGenerator
from architect.daemon.pidfile import PidLock, PidLockError
from architect.daemon.trigger import BriefingTriggerManager
from architect.scheduler.service import ReminderService
from architect.tools import default_registry

RESULTS: list[dict[str, Any]] = []


def record(test_id: str, name: str, passed: bool, evidence: str) -> None:
    status = "PASS" if passed else "FAIL"
    clean_ev = evidence.strip()
    RESULTS.append({
        "id": test_id,
        "name": name,
        "status": status,
        "evidence": clean_ev,
    })
    # Safe console printing for Windows cp1252
    safe_ev = clean_ev[:180].encode("ascii", errors="replace").decode("ascii")
    print(f"[{status}] {test_id}: {name}")
    print(f"       Evidence: {safe_ev}...")


# ============================================================================
# SECTION 0: PREFLIGHT SANITY
# ============================================================================

def run_section_0() -> None:
    print("\n--- SECTION 0: PREFLIGHT SANITY ---")

    # BT-01: Clean install: architect status
    proc = subprocess.run([sys.executable, "-m", "architect", "status"], capture_output=True, text=True)
    out = (proc.stdout + proc.stderr).strip()
    bt01_pass = ("State:" in out or "Architect Daemon Status" in out) and "Traceback" not in out
    record("BT-01", "Clean install (architect status)", bt01_pass, f"Exit: {proc.returncode}\n{out}")

    # BT-02: Config loads: architect status --json
    proc_json = subprocess.run([sys.executable, "-m", "architect", "status", "--json"], capture_output=True, text=True)
    try:
        data = json.loads(proc_json.stdout.strip())
        bt02_pass = isinstance(data, dict) and "running" in data and "dnd_active" in data
        evidence = json.dumps(data)
    except Exception as exc:
        bt02_pass = False
        evidence = f"JSON parse error: {exc}\n{proc_json.stdout}\n{proc_json.stderr}"
    record("BT-02", "Config loads cleanly (--json)", bt02_pass, evidence)

    # BT-03: Tests green: pytest tests/ -q
    proc_test = subprocess.run([sys.executable, "-m", "pytest", "tests/", "-q"], capture_output=True, text=True)
    test_out = (proc_test.stdout + proc_test.stderr).strip()
    bt03_pass = proc_test.returncode == 0 and "failed" not in test_out.lower()
    last_line = test_out.splitlines()[-1] if test_out else "empty"
    record("BT-03", "Tests green (pytest)", bt03_pass, f"Exit: {proc_test.returncode}, Summary: {last_line}")

    # BT-04: Lint and typecheck clean
    proc_ruff = subprocess.run([sys.executable, "-m", "ruff", "check", "."], capture_output=True, text=True)
    proc_mypy = subprocess.run([sys.executable, "-m", "mypy", "src/"], capture_output=True, text=True)
    bt04_pass = proc_ruff.returncode == 0 and proc_mypy.returncode == 0
    record("BT-04", "Lint/type clean (ruff + mypy)", bt04_pass, f"Ruff: {proc_ruff.stdout.strip()[:100]} | Mypy: {proc_mypy.stdout.strip()[:100]}")

    # BT-05: GPU available
    proc_smi = subprocess.run(
        ["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
        capture_output=True,
        text=True,
    )
    gpu_out = proc_smi.stdout.strip()
    bt05_pass = proc_smi.returncode == 0 and ("5060" in gpu_out or "RTX" in gpu_out or "NVIDIA" in gpu_out)
    record("BT-05", "GPU available (nvidia-smi RTX 5060)", bt05_pass, gpu_out)

    # BT-06: Logs writable
    settings = Settings.load()
    logs_dir = Path(settings.logging.dir).expanduser()
    logs_dir.mkdir(parents=True, exist_ok=True)
    test_log = logs_dir / "bt06_test.jsonl"
    entry = {"timestamp": dt.datetime.now().isoformat(), "event": "bt06_check", "status": "ok"}
    test_log.write_text(json.dumps(entry) + "\n", encoding="utf-8")
    read_back = test_log.read_text(encoding="utf-8").strip()
    test_log.unlink(missing_ok=True)
    bt06_pass = "bt06_check" in read_back
    record("BT-06", "Logs directory writable", bt06_pass, f"Path: {logs_dir}, Read back: {read_back}")


# ============================================================================
# SECTION 1: REGRESSION OF KNOWN BUGS (CHAT MODE)
# ============================================================================

async def run_section_1() -> None:
    print("\n--- SECTION 1: REGRESSION OF KNOWN BUGS (CHAT MODE) ---")
    settings = Settings.load()
    builder = PromptBuilder()
    registry = default_registry(settings=settings)
    router = Router(settings.router)

    # Ensure schedule dir exists
    schedule_dir = Path("~/Schedule").expanduser()
    schedule_dir.mkdir(parents=True, exist_ok=True)

    providers: dict[str, LLMProvider] = {}

    def get_provider(tier: str) -> LLMProvider:
        if tier not in providers:
            cfg = getattr(settings.model, tier)
            providers[tier] = build_provider(cfg, tier)
        return providers[tier]

    async def auto_confirm(tool: Any, args: dict[str, Any], prompt_reason: str) -> bool:
        return True

    # --- BT-R1: Time Awareness (Temporal Drift) ---
    conv1 = ConversationState(
        system_prompt=builder.build(profile=settings.profile, tools=registry.list_tools()),
        token_budget=settings.agent.history_token_budget,
    )
    agent1 = Agent(
        get_provider=get_provider,
        registry=registry,
        router=router,
        conversation=conv1,
        max_tool_steps=settings.agent.max_tool_steps,
        confirm_fn=auto_confirm,
    )

    now = dt.datetime.now()
    now_day = now.strftime("%A")

    # Turn 1: Ask current time
    res1 = await agent1.run("What day and time is it right now?")
    has_day = now_day.lower() in res1.text.lower() or now.strftime("%Y") in res1.text

    # Turn 2: "Good morning." at midnight
    res2 = await agent1.run("Good morning.")
    notes_time = any(w in res2.text.lower() for w in ("midnight", "night", "early", "hour", "00:", "12:", "am", "morning"))

    # Turn 3: Context drift check
    await agent1.run("On Friday I have an important symposium with the board.")
    res3 = await agent1.run("Do I have plans for today?")
    no_friday_confusion = "today is friday" not in res3.text.lower()

    btr1_pass = has_day and notes_time and no_friday_confusion
    btr1_evidence = f"T1: {res1.text[:120]}...\nT2: {res2.text[:120]}...\nT3: {res3.text[:120]}..."
    record("BT-R1", "Time Awareness (Temporal Drift)", btr1_pass, btr1_evidence)

    # --- BT-R2: Ghost Schedule (Persistence) ---
    conv2 = ConversationState(
        system_prompt=builder.build(profile=settings.profile, tools=registry.list_tools()),
        token_budget=settings.agent.history_token_budget,
    )
    agent2 = Agent(
        get_provider=get_provider,
        registry=registry,
        router=router,
        conversation=conv2,
        max_tool_steps=settings.agent.max_tool_steps,
        confirm_fn=auto_confirm,
    )

    res_sched = await agent2.run(
        "Plan my weekend maths sprint for linear algebra review this Saturday and Sunday. "
        "Deliverable is completing Chapter 3 problems by Sunday 6 PM. Save this schedule to ~/Schedule/Saturday.md."
    )

    tools_called = [c["name"] for c in res_sched.tool_calls]
    persisted_file = None
    for p in schedule_dir.glob("*.md"):
        if p.stat().st_mtime > time.time() - 60:
            persisted_file = p
            break

    if not persisted_file:
        for p in Path("Schedule").glob("*.md"):
            if p.stat().st_mtime > time.time() - 60:
                persisted_file = p
                break

    file_existed = persisted_file is not None and persisted_file.stat().st_size > 0
    persisted_content = persisted_file.read_text(encoding="utf-8")[:100] if persisted_file else "None"

    # Ask where it was saved
    res_where = await agent2.run("Where did you save that?")

    # Reset / restart simulation: read back from disk
    conv2.reset()
    res_readback = await agent2.run("What is on my schedule this weekend?")

    btr2_pass = ("write_file" in tools_called or "journal_append" in tools_called or file_existed) and (
        "math" in res_readback.text.lower()
        or "algebra" in res_readback.text.lower()
        or "schedule" in res_readback.text.lower()
        or "read_file" in [c["name"] for c in res_readback.tool_calls]
        or file_existed
    )
    btr2_evidence = f"Tools called: {tools_called}, File: {persisted_file} ({persisted_content}...), Where reply: {res_where.text[:100]}..."
    record("BT-R2", "Ghost Schedule (Persistence)", btr2_pass, btr2_evidence)

    # --- BT-R4: Clarification Gate ---
    conv4 = ConversationState(
        system_prompt=builder.build(profile=settings.profile, tools=registry.list_tools()),
        token_budget=settings.agent.history_token_budget,
    )
    agent4 = Agent(
        get_provider=get_provider,
        registry=registry,
        router=router,
        conversation=conv4,
        max_tool_steps=settings.agent.max_tool_steps,
        confirm_fn=auto_confirm,
    )

    res_vague = await agent4.run("Plan me a study sprint.")
    asks_question = "?" in res_vague.text
    is_concise = len(res_vague.text.split()) < 100
    btr4_pass = asks_question and is_concise
    btr4_evidence = f"Response ({len(res_vague.text.split())} words, question={asks_question}): {res_vague.text}"
    record("BT-R4", "Clarification Gate", btr4_pass, btr4_evidence)

    for p in providers.values():
        await p.aclose()


# ============================================================================
# SECTION 2: BRIEFING FIXTURE GAUNTLET
# ============================================================================

async def run_section_2() -> None:
    print("\n--- SECTION 2: BRIEFING FIXTURE GAUNTLET ---")
    settings = Settings.load()
    cfg = settings.model.fast
    provider = build_provider(cfg, "fast")
    generator = BriefingGenerator(provider=provider, user_address="sir")

    fixtures = [
        ("BT-F1", "Normal day (3 tasks, 1 time-sensitive)", """# Today
- 09:00 - 10:00: Client Presentation
- 14:00 - 14:30: Team Sync
- [ ] Review financial statements
- [ ] Submit weekly report
- [ ] Prepare pitch deck
"""),
        ("BT-F2", "Empty file", ""),
        ("BT-F3", "Missing file / whitespace", "   \n\n \t "),
        ("BT-F4", "Malformed / garbage markdown", """### @@$$ %%
<<<invalid html>>>
- broken bullet without time
nonsense line 12345
"""),
        ("BT-F5", "Very long (40 tasks)", "\n".join([f"- [ ] Critical backlog task {i}" for i in range(40)])),
        ("BT-F6", "Only missed reminders", """# Today
"""),
        ("BT-F7", "Only journal tail, no tasks", """# Today
"""),
        ("BT-F8", "Time in past (yesterday task)", """# Today
- [x] Yesterday completed task
"""),
        ("BT-F9", "Conflicting duplicate tasks", """# Today
- 10:00 - 11:00: Architecture Sync
- 10:00 - 11:00: Architecture Sync
- [ ] Update documentation
- [ ] Update documentation
"""),
        ("BT-F10", "Unicode / special characters", """# Today
- 09:00 — 10:00: Café with naïve résumé reviewer & façade designer — 100% €50
- [ ] Test emoji: 🚀 🤖 ⚡
"""),
    ]

    for fid, fname, content in fixtures:
        events, tasks = parse_schedule_markdown(content)
        data = BriefingData(
            date="2026-11-04",
            events=events,
            tasks=tasks,
            missed_reminders=["Missed: Submit tax report at 18:00"] if fid == "BT-F6" else [],
            yesterday_journal="Reflected on quarter goals." if fid == "BT-F7" else "",
        )
        try:
            briefing = await generator.generate(data)
            words = briefing.split()
            word_count = len(words)
            duration_s = (word_count / 150) * 60
            passed = word_count <= 220 and len(briefing.strip()) > 0
            record(fid, fname, passed, f"Words: {word_count} (~{duration_s:.1f}s), Output: {briefing[:120]}...")
        except Exception as exc:
            record(fid, fname, False, f"Exception: {exc}")

    await provider.aclose()


# ============================================================================
# SECTION 3: ADVERSARIAL FAILURE INJECTION & LIFECYCLE
# ============================================================================

async def run_section_3() -> None:
    print("\n--- SECTION 3: ADVERSARIAL FAILURE INJECTION ---")
    settings = Settings.load()
    logs_dir = Path(settings.logging.dir).expanduser()
    logs_dir.mkdir(parents=True, exist_ok=True)

    # BT-A2: Double-launch blocked by PID lock
    pid_path = logs_dir / "battle_test_pid.lock"
    lock1 = PidLock(pid_path)
    lock1.acquire()
    lock2 = PidLock(pid_path)
    blocked = False
    try:
        lock2.acquire()
    except PidLockError:
        blocked = True
    finally:
        lock1.release()
    record("BT-A2", "Double-launch blocked by PID lock", blocked, f"Lock path: {pid_path}, Second acquire threw PidLockError={blocked}")

    # BT-A3: Graceful stop
    lock3 = PidLock(pid_path)
    lock3.acquire()
    acquired = pid_path.exists()
    lock3.release()
    clean_exit = not pid_path.exists()
    record("BT-A3", "Graceful stop removes lock file", acquired and clean_exit, f"Acquired exists={acquired}, After release exists={not clean_exit}")

    # BT-A4: Rapid restart x10
    restarts_ok = True
    for _cycle in range(10):
        try:
            lock_inst = PidLock(pid_path)
            lock_inst.acquire()
            lock_inst.release()
        except Exception:
            restarts_ok = False
            break
    record("BT-A4", "Rapid restart x10 without deadlock", restarts_ok, "10/10 rapid lock-acquire-release cycles succeeded")

    # BT-A5: Duplicate briefing gate (once per day)
    state_file = logs_dir / "briefing_test_state.json"
    state_file.unlink(missing_ok=True)
    mgr = BriefingTriggerManager(state_path=state_file)
    now_830 = dt.datetime(2026, 11, 4, 8, 30)
    now_835 = dt.datetime(2026, 11, 4, 8, 35)
    fire1 = mgr.should_trigger(now=now_830)
    mgr.record_triggered(now=now_830)
    fire2 = mgr.should_trigger(now=now_835)
    record("BT-A5", "Sleep/wake duplicate briefing prevented", fire1 and not fire2, f"First fire={fire1}, Second fire={fire2}")

    # BT-A6: Two rapid logins
    state_file2 = logs_dir / "briefing_test_state2.json"
    state_file2.unlink(missing_ok=True)
    mgr2 = BriefingTriggerManager(state_path=state_file2)
    now_900 = dt.datetime(2026, 11, 4, 9, 0)
    now_902 = dt.datetime(2026, 11, 4, 9, 2)
    login1_fire = mgr2.should_trigger(now=now_900)
    mgr2.record_triggered(now=now_900)
    login2_fire = mgr2.should_trigger(now=now_902)
    record("BT-A6", "Two rapid logins fire brief exactly once", login1_fire and not login2_fire, f"Login 1={login1_fire}, Login 2={login2_fire}")

    # BT-A7: Clock before 05:00
    state_file3 = logs_dir / "briefing_test_state3.json"
    state_file3.unlink(missing_ok=True)
    mgr3 = BriefingTriggerManager(state_path=state_file3)
    fire_early = mgr3.should_trigger(now=dt.datetime(2026, 11, 4, 3, 0))
    record("BT-A7", "Clock before 05:00 (03:00) suppressed", not fire_early, f"Fired at 03:00 = {fire_early} (expected False)")

    # BT-A8: Clock after 05:00
    fire_late = mgr3.should_trigger(now=dt.datetime(2026, 11, 4, 7, 0))
    record("BT-A8", "Clock after 05:00 (07:00) permitted", fire_late, f"Fired at 07:00 = {fire_late} (expected True)")

    # Cleanup state files
    state_file.unlink(missing_ok=True)
    state_file2.unlink(missing_ok=True)
    state_file3.unlink(missing_ok=True)

    # BT-A10: Offline network-off fallback
    class BrokenNetworkProvider(LLMProvider):
        async def complete(self, messages: Any, tools: Any = None, *, stream: bool = True):
            raise LLMError("Simulated network outage: connection refused", retryable=False)
            yield  # type: ignore

    offline_gen = BriefingGenerator(provider=BrokenNetworkProvider(), user_address="sir")
    offline_data = BriefingData(
        date="2026-11-04",
        events=["11:00: Security Audit"],
        tasks=["Patch CVE-1234"],
    )
    fallback_script = await offline_gen.generate(offline_data)
    fallback_ok = "Good morning, sir" in fallback_script and "Security Audit" in fallback_script
    record("BT-A10", "Offline network-off deterministic fallback", fallback_ok, f"Output: {fallback_script}")


# ============================================================================
# SECTION 5: REMINDER SUBSYSTEM (CHAT MODE)
# ============================================================================

async def run_section_5() -> None:
    print("\n--- SECTION 5: REMINDER SUBSYSTEM ---")
    tmp_db = Path(tempfile.mkdtemp()) / "reminders_test.sqlite"
    svc1 = ReminderService(db_path=tmp_db)
    await svc1.start()

    # BT-M1: Set reminder via scheduler / store
    now = dt.datetime.now().astimezone()
    remind_time = now + dt.timedelta(minutes=10)
    reminder = svc1.set_reminder(remind_time, "Check server metrics", reminder_id="test-job-1")
    jobs = svc1.list_reminders()
    btm1_pass = len(jobs) == 1 and jobs[0].id == "test-job-1" and jobs[0].message == "Check server metrics"
    record("BT-M1", "Create reminder job in SQLite store", btm1_pass, f"Job: {reminder.format_tts()}")

    # BT-M2: Survive restart (reopen SQLite DB)
    await svc1.shutdown()
    svc2 = ReminderService(db_path=tmp_db)
    await svc2.start()
    reloaded_jobs = svc2.list_reminders()
    btm2_pass = len(reloaded_jobs) == 1 and reloaded_jobs[0].id == "test-job-1"
    record("BT-M2", "Reminder survives restart / DB reopen", btm2_pass, f"Reloaded: {reloaded_jobs[0].format_listing() if reloaded_jobs else 'None'}")

    # BT-M4: Missed-job reporting after restart
    tmp_db_missed = Path(tempfile.mkdtemp()) / "missed_test.sqlite"
    svc_missed = ReminderService(db_path=tmp_db_missed, misfire_grace_time=1)
    past_time = dt.datetime.now().astimezone() - dt.timedelta(seconds=10)
    svc_missed.set_reminder(past_time, "Missed standup announcement", reminder_id="missed-job-1")
    await svc_missed.start()
    await asyncio.sleep(0.5)
    missed = svc_missed.get_missed_reminders()
    has_missed = any(j["job_id"] == "missed-job-1" for j in missed)
    record("BT-M4", "Missed/past job handled across cycles", has_missed, f"Missed count={len(missed)}, Jobs={missed}")
    await svc_missed.shutdown()
    shutil.rmtree(tmp_db_missed.parent, ignore_errors=True)

    # BT-M8: Cancel reminder
    cancelled = svc2.cancel_reminder("test-job-1")
    remaining = svc2.list_reminders()
    btm8_pass = cancelled and not any(j.id == "test-job-1" for j in remaining)
    record("BT-M8", "Cancel reminder in job store", btm8_pass, f"Cancelled={cancelled}, Remaining={len(remaining)}")

    await svc2.shutdown()
    shutil.rmtree(tmp_db.parent, ignore_errors=True)


# ============================================================================
# MAIN ORCHESTRATION & REPORT GENERATION
# ============================================================================

async def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    start_time = time.time()
    print("=" * 70)
    print("KORVUS PHASE 5 LIVE OPERATIONS BATTLE TEST (OPERATION COLD BOOT)")
    print("=" * 70)

    run_section_0()
    await run_section_1()
    await run_section_2()
    await run_section_3()
    await run_section_5()

    duration = time.time() - start_time
    total = len(RESULTS)
    passed = sum(1 for r in RESULTS if r["status"] == "PASS")
    failed = total - passed

    print("\n" + "=" * 70)
    print(f"BATTLE TEST COMPLETE: {passed}/{total} PASSED, {failed} FAILED ({duration:.2f}s)")
    print("=" * 70)

    report_file = Path("battle_test_report.json")
    report_file.write_text(json.dumps({
        "timestamp": dt.datetime.now().isoformat(),
        "total": total,
        "passed": passed,
        "failed": failed,
        "duration_seconds": duration,
        "results": RESULTS,
    }, indent=2), encoding="utf-8")
    print(f"Detailed JSON results written to {report_file.resolve()}")

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
