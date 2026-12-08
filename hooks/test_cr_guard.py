"""Tests for cr-guard.sh.

Run after any change to the guard:  python3 hooks/test_cr_guard.py
Every line must say ok. Shells to test can be given as arguments; the default is sh, and bash when present.
"""
import json, subprocess, sys, time, os, tempfile, shutil

GUARD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cr-guard.sh")
WIN = r"D:\_Code\IPO-Debug_OfflinePack\.worktrees\vamos-2.0"
POSIX = "/home/u/proj"
CJK = "D:\\專案 資料"
PROJ = r"D:\proj"


def hook(tool="Edit", path=None, key="file_path", agent=None, mode="default", content="x", cwd=WIN):
    # cwd is the folder the session runs in; cwd=None leaves the key out of the input.
    d = {"session_id": "s1", "transcript_path": r"C:\Users\grant\.claude\projects\p\s1.jsonl",
         "cwd": cwd, "permission_mode": mode, "hook_event_name": "PreToolUse",
         "tool_name": tool, "tool_input": {key: path, "content": content}, "tool_use_id": "t1"}
    if cwd is None:
        del d["cwd"]
    if agent is not None:
        d["agent_id"] = agent
        d["agent_type"] = "cr-worker"
    return d


tricky = ('text that mentions "agent_id": "agent-fake" and "file_path": "WIP.md" and '
          '"permission_mode": "plan" and a path C:\\Users\\x\\.claude\\plans\\p.md')
edit_with_fake_keys = hook(path=WIN + r"\src\a.cs")
edit_with_fake_keys["tool_input"] = {"file_path": WIN + r"\src\a.cs",
                                     "old_string": '"file_path": "WIP.md"', "new_string": tricky}

D, A = "deny", "allow"
cases = [
    ("main edits a project source file (Windows path)", D, hook(path=WIN + r"\src\Nozzle\NozzleLife.cs"), {}),
    ("main writes a new project file (POSIX path)", D, hook("Write", "/home/u/proj/src/a.py", cwd=POSIX), {}),
    ("main NotebookEdit on a project notebook", D, hook("NotebookEdit", "/home/u/proj/nb.ipynb", key="notebook_path", cwd=POSIX), {}),
    ("worker (agent_id present) edits a project file", A, hook(path=WIN + r"\src\a.cs", agent="agent-abc123"), {}),
    ("worker in its worktree edits a file", A, hook(path=WIN + r"\.claude\worktrees\agent-x\src\a.cs", agent="agent-abc123"), {}),
    ("main writes WIP.md (Windows path)", A, hook("Write", WIN + r"\WIP.md"), {}),
    ("main writes CLAUDE.md", A, hook("Write", WIN + r"\CLAUDE.md"), {}),
    ("main writes docs/plan.md", A, hook("Write", WIN + r"\docs\plan.md"), {}),
    ("main writes docs/analysis/timing.md", A, hook("Write", "/home/u/proj/docs/analysis/timing.md", cwd=POSIX), {}),
    ("main edits docs/Helper.cs (code under docs)", D, hook(path="/home/u/proj/docs/Helper.cs", cwd=POSIX), {}),
    ("main edits README.md at project root", D, hook(path=WIN + r"\README.md"), {}),
    ("main appends to git's exclude file", A, hook(path=r"D:\_Code\IPO-Debug_OfflinePack\.git\info\exclude"), {}),
    ("main writes its plan file under ~/.claude/plans", A, hook("Write", r"C:\Users\grant\.claude\plans\calm-fox.md"), {}),
    ("main writes auto memory under ~/.claude/projects", A, hook("Write", r"C:\Users\grant\.claude\projects\p\memory\MEMORY.md"), {}),
    ("main edits a file inside a worker's worktree", D, hook(path=WIN + r"\.claude\worktrees\agent-x\src\a.cs"), {}),
    ("plan mode (any path)", A, hook("Write", WIN + r"\plans\x.md", mode="plan"), {}),
    ("main, content tries to look like agent_id/WIP.md/plan", D, hook("Write", WIN + r"\src\a.cs", content=tricky), {}),
    ("main, old_string/new_string contain a fake file_path key", D, edit_with_fake_keys, {}),
    ("main with agent_id null", D, dict(hook(path="/home/u/proj/a.py", cwd=POSIX), agent_id=None), {}),
    ("main with agent_id empty string", D, dict(hook(path="/home/u/proj/a.py", cwd=POSIX), agent_id=""), {}),
    ("main running as --agent (agent_type only, no agent_id)", D, dict(hook(path="/home/u/proj/a.py", cwd=POSIX), agent_type="something"), {}),
    ("CR_GUARD=off in the environment", A, hook(path=WIN + r"\src\a.cs"), {"CR_GUARD": "off"}),
    ("path with spaces and non-ASCII characters", D, hook(path="D:\\專案 資料\\機台 控制\\Main.cs", cwd=CJK), {}),
    ("lower-case wip.md", A, hook("Write", "/home/u/proj/wip.md", cwd=POSIX), {}),

    # Only files inside the project are blocked. The project is CLAUDE_PROJECT_DIR, or cwd when that is not set.
    ("main writes a file outside the project (Windows path)", A, hook("Write", r"C:\temp\x.html", cwd=PROJ), {}),
    ("main writes a file outside the project (POSIX path)", A, hook("Write", "/tmp/report/x.html", cwd=POSIX), {}),
    ("folder that only shares the project's name prefix", A, hook(path=r"D:\proj2\a.cs", cwd=PROJ), {}),
    ("file directly under the project root", D, hook(path=r"D:\proj\a.cs", cwd=PROJ), {}),
    ("cwd with a trailing separator", D, hook(path=r"D:\proj\a.cs", cwd="D:\\proj\\"), {}),
    ("CLAUDE_PROJECT_DIR is the root, cwd is a subfolder, file at the root", D,
     hook(path=r"D:\proj\README.md", cwd=r"D:\proj\src"), {"CLAUDE_PROJECT_DIR": PROJ}),
    ("CLAUDE_PROJECT_DIR wins over cwd: file outside it", A,
     hook(path=r"D:\other\a.cs", cwd=r"D:\other"), {"CLAUDE_PROJECT_DIR": PROJ}),
    ("CLAUDE_PROJECT_DIR in Git Bash form, path in Windows form", D,
     hook(path=r"D:\proj\a.cs", cwd=None), {"CLAUDE_PROJECT_DIR": "/d/proj"}),
    ("CLAUDE_PROJECT_DIR in Windows form, path in Git Bash form", D,
     hook(path="/d/proj/a.cs", cwd=None), {"CLAUDE_PROJECT_DIR": PROJ}),
    ("CLAUDE_PROJECT_DIR in Git Bash form, file outside it", A,
     hook(path=r"C:\temp\x.html", cwd=None), {"CLAUDE_PROJECT_DIR": "/d/proj/"}),
    ("path and project differ only in letter case", D, hook(path=r"d:\PROJ\a.cs", cwd=PROJ), {}),
    ("path written with forward slashes", D, hook(path="D:/proj/src/a.cs", cwd=PROJ), {}),
    ("relative path", D, hook(path="src/a.cs", cwd=PROJ), {}),
    ("path that reaches the project through ..", D, hook(path=r"D:\other\..\proj\a.cs", cwd=PROJ), {}),
    ("no CLAUDE_PROJECT_DIR and no cwd: project file", D, hook(path=r"D:\proj\a.cs", cwd=None), {}),
    ("no CLAUDE_PROJECT_DIR and no cwd: WIP.md", A, hook("Write", r"D:\proj\WIP.md", cwd=None), {}),
    ("main edits a worker's worktree inside the project", D,
     hook(path=r"D:\proj\.claude\worktrees\agent-x\src\a.cs", cwd=PROJ), {}),
    ("main edits a worker's worktree, project from CLAUDE_PROJECT_DIR", D,
     hook(path=r"D:\proj\.claude\worktrees\agent-x\src\a.cs", cwd=None), {"CLAUDE_PROJECT_DIR": PROJ}),
    ("WIP.md outside the project", A, hook("Write", r"C:\temp\WIP.md", cwd=PROJ), {}),
    ("WIP.md inside the project", A, hook("Write", r"D:\proj\WIP.md", cwd=PROJ), {}),
    ("worker edits a file outside the project", A, hook(path=r"C:\temp\x.html", agent="agent-abc123", cwd=PROJ), {}),
]


def run(argv, text, env):
    e = dict(os.environ)
    e.pop("CR_GUARD", None)
    e.pop("CLAUDE_PROJECT_DIR", None)
    e.update(env)
    t = time.time()
    p = subprocess.run(argv, input=text.encode("utf-8"), capture_output=True, env=e)
    out = p.stdout.decode("utf-8", "replace").strip()
    decision = A
    if out:
        decision = json.loads(out)["hookSpecificOutput"]["permissionDecision"]  # must be valid JSON
    return p.returncode, decision, out, time.time() - t


def syntax_check(shell, script):
    # Exit code of `<shell> -n script`: 0 means this shell can read the script.
    return subprocess.run([shell, "-n", script], capture_output=True).returncode


def blocks_nothing(shell, script, text):
    # Runs the script the way the hook command does and says whether the call would go ahead.
    rc, got, out, _ = run([shell, "-c", f'sh "{script}" || true'], text, {})
    return rc == 0 and got == A, f"wrapped exit={rc}, stdout={out!r}"


shells = sys.argv[1:] or [s for s in ("sh", "bash") if shutil.which(s)]
fails = 0
for shell in shells:
    print(f"\n===== {shell} =====")
    for name, want, payload, env in cases:
        bad = []
        for style, text in (("compact", json.dumps(payload, separators=(",", ":"), ensure_ascii=False)),
                            ("spaced", json.dumps(payload, ensure_ascii=False)),
                            ("ascii-escaped", json.dumps(payload, ensure_ascii=True)),
                            ("pretty", json.dumps(payload, indent=2, ensure_ascii=False))):
            rc, got, out, dt = run([shell, GUARD], text, env)
            if rc != 0 or got != want:
                bad.append(f"{style}: exit={rc} decision={got}")
        fails += len(bad)
        print(f"  {'FAIL' if bad else 'ok  '} {want:5}  {name}" + ("  <- " + "; ".join(bad) if bad else ""))
    for label, text in (("empty input", ""), ("garbage input", "not json at all"),
                        ("JSON without a path", json.dumps({"tool_name": "Edit", "tool_input": {}}))):
        rc, got, out, dt = run([shell, GUARD], text, {})
        ok = rc == 0 and got == A
        fails += not ok
        print(f"  {'ok  ' if ok else 'FAIL'} allow  {label}")
    big = 'line of code with "quotes" and \\ backslashes\n' * 70000
    for label, payload, want in (("3 MB Write from main", hook("Write", WIN + r"\src\Big.cs", content=big), D),
                                 ("3 MB Write from a worker", hook("Write", WIN + r"\src\Big.cs", content=big, agent="agent-1"), A)):
        text = json.dumps(payload, separators=(",", ":"))
        rc, got, out, dt = run([shell, GUARD], text, {})
        ok = rc == 0 and got == want
        fails += not ok
        print(f"  {'ok  ' if ok else 'FAIL'} {want:5}  {label}: {len(text) / 1e6:.1f} MB in {dt * 1000:.0f} ms")

    # A copy of the script that the shell cannot read must not block anything.
    # Each case checks its premise first: `<shell> -n copy` must fail, so the copy really is unreadable to this shell.
    tmp = tempfile.mkdtemp(prefix="damaged_")
    good = open(GUARD, "rb").read()
    text = json.dumps(hook(path=WIN + r"\src\a.cs"))  # a request the intact script denies
    shebang_end = good.index(b"\n") + 1
    last_case = b'case "$path" in\n'
    cut = good.rindex(last_case) + len(last_case)
    for number, (label, data) in enumerate((("stray `fi` after the shebang", good[:shebang_end] + b"fi\n" + good[shebang_end:]),
                                            ("cut off inside the last `case`", good[:cut]))):
        damaged = os.path.join(tmp, f"damaged{number}.sh")
        open(damaged, "wb").write(data)
        if syntax_check(shell, damaged) == 0:
            fails += 1
            print(f"  FAIL allow  unreadable script ({label}): premise does not hold, this shell can read the damaged copy")
            continue
        ok, detail = blocks_nothing(shell, damaged, text)
        fails += not ok
        print(f"  {'ok  ' if ok else 'FAIL'} allow  unreadable script ({label}) run as `sh script || true` ({detail})")

    # A copy with CRLF line endings (as a Windows checkout could produce) must never give a wrong decision.
    # Some shells cannot read it, others ignore the CR at the end of a line; which assertion applies depends on that.
    crlf = os.path.join(tmp, "cr-guard.sh")
    open(crlf, "wb").write(good.replace(b"\n", b"\r\n"))
    if syntax_check(shell, crlf) != 0:
        ok, detail = blocks_nothing(shell, crlf, text)
        fails += not ok
        print(f"  {'ok  ' if ok else 'FAIL'} allow  CRLF copy: this shell rejects CRLF -> blocks nothing ({detail})")
    else:
        bad = []
        for what, same_input in (("project source file", text), ("WIP.md", json.dumps(hook("Write", WIN + r"\WIP.md")))):
            rc_lf, got_lf, _, _ = run([shell, GUARD], same_input, {})
            rc_crlf, got_crlf, _, _ = run([shell, crlf], same_input, {})
            if (rc_crlf, got_crlf) != (rc_lf, got_lf):
                bad.append(f"{what}: LF exit={rc_lf} decision={got_lf}, CRLF exit={rc_crlf} decision={got_crlf}")
        fails += len(bad)
        print(f"  {'FAIL' if bad else 'ok  '} same   CRLF copy: this shell accepts CRLF -> same decision as the LF script"
              + ("  <- " + "; ".join(bad) if bad else " (project source file and WIP.md)"))
    rc_wrapped, got, out, _ = run([shell, "-c", 'sh "/nonexistent/cr-guard.sh" || true'], text, {})
    ok = rc_wrapped == 0 and got == A
    fails += not ok
    print(f"  {'ok  ' if ok else 'FAIL'} allow  missing script run as `sh script || true` (exit={rc_wrapped})")
    shutil.rmtree(tmp)

print("\nTOTAL FAILURES:", fails)
sys.exit(1 if fails else 0)
