#!/usr/bin/env python3
"""One-command PlanFilm setup for people and coding agents.

    python install.py            set up and open PlanFilm Studio
    python install.py --check    report the current state, change nothing
    python install.py --stop     stop the Studio this script started on --port
    python install.py --blender  also download a portable Blender 4.5 LTS if none is found

Progress goes to stderr. The last stdout line is always one JSON report (see
INSTALL.md); only --help prints plain text. With --foreground the report is
printed before Studio runs attached in this console; Studio's own output goes
to stderr, so stdout is still exactly that one line. --ask is the only place
that reads stdin, and only when stdin and stdout are a terminal. Standard library only; the syntax
stays Python 3.8 compatible so that an old interpreter still reaches the
version message below.
"""

import argparse
import http.client
import json
import os
import re
import signal
import subprocess
import sys
import time
import uuid
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

MIN_PYTHON = (3, 11)
ROOT = Path(__file__).resolve().parent
LTS_URL = "https://www.blender.org/download/lts/4-5/"
WINGET_ID = "BlenderFoundation.Blender.LTS.4.5"
BLENDER_FLAG_CMD = "python install.py --blender"
ASK_BLENDER = ("Blender bulunamadı. Film üretmek için Blender 4.5 LTS şimdi proje klasörüne indirilsin mi "
               "(~400 MB indirme, ~1,5 GB disk, yönetici izni gerekmez)? [E/h] ")
ASK_FILM = ("Filmin ücretsiz doku ve mobilya paketi şimdi indirilsin mi "
            "(~%d MB, ücretsiz; Poly Haven ve GitHub)? Paket olmadan film kodla çizilen dokularla hazırlanır. [E/h] ")
EXIT_OK, EXIT_UNEXPECTED, EXIT_PYTHON, EXIT_PACKAGES, EXIT_STUDIO, EXIT_USAGE = 0, 1, 2, 3, 4, 64
NO_WINDOW = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
CHECK_ENV = {"PYTHONDONTWRITEBYTECODE": "1"}
# Every child gets these: a child Python then writes UTF-8 to our pipes whatever the
# console code page (cp1252 on GitHub's Windows runners), and we decode UTF-8.
CHILD_ENV = {"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}


def child_env(extra=None):
    env = dict(os.environ, **CHILD_ENV)
    env.update(extra or {})
    return env

# --stop decisions (see stop_decision)
NO_RECORD, KILL, FOREIGN, FOREIGN_PID, KILL_STALE, DROP_STALE, DROP_UNPROVEN, DROP_INVALID = (
    "no_record", "kill", "foreign", "foreign_pid", "kill_stale", "drop_stale", "drop_unproven", "drop_invalid",
)


class Failure(Exception):
    def __init__(self, code, message, **extra):
        Exception.__init__(self, message)
        self.code, self.extra = code, extra


class UsageError(Exception):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(message)


# ---------- pure helpers (unit-tested in tests/test_install.py) ----------


def version_ok(info):
    return tuple(info[:2]) >= MIN_PYTHON


def venv_python(root, os_name):
    if os_name == "nt":
        return Path(root) / ".venv" / "Scripts" / "python.exe"
    return Path(root) / ".venv" / "bin" / "python"


def record_path(root, port):
    return Path(root) / "local" / ("studio-%d.json" % int(port))


def check_cmd(py, *args):
    """A child Python that only inspects: no bytecode written (-B)."""
    return [str(py), "-B"] + [str(a) for a in args]


def parse_blender_version(text):
    match = re.search(r"Blender\s+(\d+\.\d+(?:\.\d+)?)", text or "")
    return match.group(1) if match else None


def parse_python_version(text):
    match = re.match(r"\s*(\d+)\.(\d+)", text or "")
    return (int(match.group(1)), int(match.group(2))) if match else None


def install_hint(platform):
    """Ordered options; the first is the portable download into the project folder."""
    manual = (
        "Install Blender 4.5 LTS from " + LTS_URL + ", then run `python install.py` again. "
        "If it is not found, write the absolute path of the blender executable on one line in "
        "local/blender-path.txt, or set the PLANFILM_BLENDER environment variable."
    )
    if platform == "darwin":
        manual = manual.replace("then run", "drag Blender.app into /Applications or ~/Applications, then run")
    elif not platform.startswith("win"):
        manual = manual.replace("then run", "unpack it into /opt/blender-4.5 or ~/blender-4.5, then run")
    options = [{"command": BLENDER_FLAG_CMD,
                "note": "portable Blender 4.5 LTS inside the project folder (local/blender), no admin rights; "
                        "about 400 MB download, about 1.5 GB on disk"}]
    if platform.startswith("win"):
        options.append({"command": "winget install --id " + WINGET_ID + " -e --source winget",
                        "note": "system-wide install with winget"})
    options.append({"manual": manual})
    return {"command": BLENDER_FLAG_CMD, "options": options, "url": LTS_URL,
            "size": "about 400 MB download, about 1.5 GB on disk", "manual": manual}


def parse_fetch_result(code, stdout):
    """tools/fetch_blender.py contract: the last stdout line is one JSON object."""
    lines = (stdout or "").strip().splitlines()
    try:
        data = json.loads(lines[-1]) if lines else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    ok = code == 0 and data.get("ok") is True
    error = None if ok else (data.get("error") or "tools/fetch_blender.py exited with code %s" % code)
    return {"ok": ok, "action": data.get("action"), "error": error, "exit_code": code}


def answer_is_yes(text):
    return (text or "").strip().lower() in ("", "e", "evet", "y", "yes")


def foreground_cmd(py, port, workspace, no_open):
    cmd = [str(py), "-m", "planfilm", "studio", "--port", str(port)]
    if workspace:
        cmd += ["--workspace", str(Path(workspace).expanduser().resolve())]
    return cmd if no_open else cmd + ["--open"]


def probe_state(url, timeout=5.0):
    """('planfilm', state) when PlanFilm Studio answers, ('down', None) when nothing
    listens, ('other', None) when anything else answers on the port."""
    parts = urlsplit(url)
    host, port = parts.hostname or "127.0.0.1", parts.port or 80
    # Windows retries a refused localhost connect for about 2 s, so a failed or slow
    # connect means "nothing listens"; only errors after connecting mean "someone else".
    conn = http.client.HTTPConnection(host, port, timeout=max(timeout, 5.0))
    try:
        try:
            conn.connect()
        except OSError:
            return "down", None
        conn.sock.settimeout(timeout)
        try:
            conn.request("GET", "/api/state", headers={"Host": "%s:%d" % (host, port)})
            response = conn.getresponse()
            body = response.read(5_000_000)
        except (OSError, http.client.HTTPException):
            return "other", None
    finally:
        conn.close()
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return "other", None
    if response.status == 200 and isinstance(data, dict) and data.get("app") == "planfilm":
        return "planfilm", data
    return "other", None


TOKEN_RE = re.compile(r"[0-9a-f]{32}")  # uuid4().hex, as studio_step generates it


def windows_argv(cmdline):
    """The exact argv Windows programs see, via shell32 CommandLineToArgvW; None if it fails."""
    if not (cmdline or "").strip():
        return []  # CommandLineToArgvW("") would return this program's own path
    try:
        import ctypes
        from ctypes import wintypes

        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        shell32.CommandLineToArgvW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
        shell32.CommandLineToArgvW.restype = ctypes.POINTER(wintypes.LPWSTR)
        kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
        kernel32.LocalFree.restype = wintypes.HLOCAL
        count = ctypes.c_int(0)
        argv = shell32.CommandLineToArgvW(cmdline, ctypes.byref(count))
        if not argv:
            return None
        try:
            return [argv[i] for i in range(count.value)]
        finally:
            kernel32.LocalFree(ctypes.cast(argv, wintypes.HLOCAL))
    except (OSError, AttributeError, ValueError):
        return None


def proc_argv(data):
    """/proc/<pid>/cmdline bytes -> the exact argv (NUL-separated)."""
    if not data:
        return []
    return [part.decode("utf-8", "surrogateescape") for part in data.rstrip(b"\0").split(b"\0")]


def has_pair(tokens, flag, value):
    return any(tokens[i] == flag and tokens[i + 1] == value for i in range(len(tokens) - 1))


def studio_argv_matches(argv, port, instance):
    """Exact argv elements: `-m planfilm studio`, `--port N` and `--instance TOKEN` (never a substring).

    On Windows and Linux argv is exact. On macOS it comes from `ps`, split on spaces, so an element
    containing spaces could look like several; there the proof rests on the token itself: a
    32-hex random value written only to this record and Studio's own command line."""
    if not argv or not TOKEN_RE.fullmatch(instance or ""):
        return False
    module = any(argv[i:i + 3] == ["-m", "planfilm", "studio"] for i in range(len(argv)))
    return module and has_pair(argv, "--port", str(int(port))) and has_pair(argv, "--instance", instance)


def valid_record(record, port):
    """All fields present with the right types, a non-empty token, and the requested port."""
    def is_int(value):
        return isinstance(value, int) and not isinstance(value, bool)

    return (
        isinstance(record, dict)
        and is_int(record.get("pid")) and record["pid"] > 0
        and is_int(record.get("port")) and record["port"] == int(port)
        and isinstance(record.get("instance"), str) and TOKEN_RE.fullmatch(record["instance"]) is not None
        and isinstance(record.get("created"), str)
    )


def stop_decision(record, probe, argv, port, started=""):
    """Kill only what this script provably started on this port.

    The proof is the record's instance token: either the server on the port answers with it, or
    (port closed) the recorded pid's argv carries it as `--instance TOKEN`. argv None means it
    could not be read exactly: no proof. The start time is an extra check when both sides are known."""
    if record is None:
        return NO_RECORD
    if not valid_record(record, port):
        return DROP_INVALID
    status, data = probe
    matches = studio_argv_matches(argv, port, record["instance"])
    if status == "planfilm":
        if data.get("instance") != record["instance"]:
            return FOREIGN
        return KILL if matches else FOREIGN_PID
    if status == "other":
        return FOREIGN
    if argv is None:
        return DROP_UNPROVEN
    if not matches:
        return DROP_STALE
    if record["created"] and started and started != record["created"]:
        return DROP_UNPROVEN
    return KILL_STALE


def next_steps(report):
    steps = []
    studio = report.get("studio") or {}
    if studio.get("foreground"):
        steps.append("PlanFilm Studio bu pencerede açılıyor: " + studio["url"])
        steps.append("Bu pencereyi kapatınca PlanFilm durur.")
    elif studio.get("running"):
        steps.append("PlanFilm Studio açık: " + studio["url"] + " adresini tarayıcıda aç.")
        steps.append("İlk ekranda 'Avlu örneğini dene' düğmesiyle hazır örnekten başla.")
        steps.append("Sunucuyu durdurmak için: python install.py --stop" + port_flag(studio["url"]))
    elif report.get("ok"):
        steps.append("PlanFilm kurulu; Studio'yu açmak için: python install.py")
        steps.append("Studio açılınca ilk ekranda 'Avlu örneğini dene' düğmesiyle başla.")
    if report.get("ok") and not (report.get("blender") or {}).get("found"):
        steps.append(
            "Plan düzenleme şimdi çalışır; film ve görsel için Blender gerekli: python install.py --blender "
            "onu proje klasörüne indirir (~400 MB, yönetici izni gerekmez)."
        )
    if not report.get("ok"):
        steps.append("Kurulum tamamlanmadı: 'error' alanındaki adımı düzeltip python install.py komutunu yeniden çalıştır.")
    return steps[:4]


def port_flag(url):
    port = urlsplit(url).port
    return "" if port in (None, 8848) else " --port %d" % port


def build_report(steps, warnings, error=None):
    report = {
        "ok": error is None,
        "python": steps.get("python"),
        "venv": steps.get("venv"),
        "packages": steps.get("packages"),
        "blender": steps.get("blender"),
        "materials": steps.get("materials"),
        "film_pack": steps.get("film_pack"),
        "studio": steps.get("studio"),
        "warnings": list(warnings),
    }
    if error is not None:
        report["error"] = error
    report["next"] = next_steps(report)
    return report


# ---------- side-effecting steps ----------


def say(text):
    print("[planfilm] " + text, file=sys.stderr, flush=True)


EMITTED = [False]


def emit(report):
    """The one JSON line on stdout; any later report goes to stderr instead."""
    if EMITTED[0]:
        say("Ek rapor (stdout'a yazılmadı): " + json.dumps(report))
        return
    EMITTED[0] = True
    print(json.dumps(report), flush=True)


def run(cmd, timeout=900, env=None):
    return subprocess.run(
        [str(c) for c in cmd], cwd=str(ROOT), stdin=subprocess.DEVNULL, capture_output=True, env=child_env(env),
        text=True, encoding="utf-8", errors="replace", timeout=timeout, creationflags=NO_WINDOW,
    )


def run_streaming(cmd, timeout):
    """Like run(), but the child's stderr goes straight to ours (progress stays visible)."""
    return subprocess.run(
        [str(c) for c in cmd], cwd=str(ROOT), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=None,
        env=child_env(), text=True, encoding="utf-8", errors="replace", timeout=timeout, creationflags=NO_WINDOW,
    )


def interactive():
    try:
        return sys.stdin.isatty() and sys.stdout.isatty()
    except (AttributeError, ValueError):
        return False


def ask(question):
    """--ask: the only input() in this script, and only on a terminal."""
    if not interactive():
        return False
    sys.stderr.write(question)
    sys.stderr.flush()
    try:
        return answer_is_yes(input())
    except (EOFError, KeyboardInterrupt):
        return False


def ask_blender():
    return ask(ASK_BLENDER)


def fetch_blender(py):
    script = ROOT / "tools" / "fetch_blender.py"
    if not script.is_file():
        return {"ok": False, "action": None, "error": "tools/fetch_blender.py is missing", "exit_code": None}
    say("Blender 4.5 LTS indiriliyor (~400 MB, local/blender)...")
    try:
        result = run_streaming([py, script, "--install"], timeout=7200)
    except (OSError, subprocess.SubprocessError) as e:
        return {"ok": False, "action": None, "error": "%s: %s" % (type(e).__name__, e), "exit_code": None}
    return parse_fetch_result(result.returncode, result.stdout)


def blender_step(py, args, warnings):
    found = []
    info = check_blender(py, args.check, found)
    if info.get("found") or args.check:
        if args.check and args.blender:
            warnings.append("--blender is ignored with --check.")
        warnings.extend(found)
        return info
    if not (args.blender or (args.ask and ask_blender())):
        warnings.extend(found)
        return info
    download = fetch_blender(py)
    if not download["ok"]:
        warnings.append("Blender download failed (exit %s): %s" % (download["exit_code"], download["error"]))
    found = []
    info = check_blender(py, False, found)
    warnings.extend(found)
    info["download"] = download
    return info


def film_step(py, args, warnings):
    """State of the film pack: ready or missing. Downloads it on --film-pack or a yes to --ask."""
    def state():
        try:
            result = run([py, "-m", "planfilm.furniture.film_pack"], timeout=60)
            return json.loads(result.stdout.strip().splitlines()[-1])
        except (IndexError, ValueError, OSError, subprocess.SubprocessError):
            return {}

    now = state()
    if now.get("ready") or args.check or not now:
        return "ready" if now.get("ready") else "missing"
    size = round(now.get("bytes", 0) / 1e6)
    if not (args.film_pack or (args.ask and ask(ASK_FILM % size))):
        return "missing"
    say("Film paketi indiriliyor (~%d MB)..." % size)
    try:
        result = run([py, "-m", "planfilm.furniture.film_pack", "--install"], timeout=3600)
        failure = tail(result.stderr or result.stdout, 3) if result.returncode else None
    except (OSError, subprocess.SubprocessError) as e:
        failure = "%s: %s" % (type(e).__name__, e)
    if failure:
        warnings.append("Film pack download failed: " + failure)
    return "ready" if state().get("ready") else "missing"


def start_attached(cmd):
    """Studio runs in this console; its stdout goes to our stderr so stdout stays one JSON line."""
    sys.stdout.flush()
    try:
        out = sys.stderr.fileno()
    except (AttributeError, ValueError, OSError):
        out = subprocess.DEVNULL
    return subprocess.Popen(cmd, cwd=str(ROOT), stdout=out, env=child_env())


def wait_attached(proc):
    try:
        return proc.wait()
    except KeyboardInterrupt:  # Studio got the Ctrl+C too; give it time to finish
        try:
            return proc.wait(timeout=10)
        except (KeyboardInterrupt, subprocess.TimeoutExpired):
            proc.terminate()
            return proc.wait()


def foreground_step(py, args):
    url = "http://127.0.0.1:%d/" % args.port
    status, _data = probe_state(url)
    if status == "planfilm":
        say("Studio zaten çalışıyor: " + url)
        if not args.no_open:
            webbrowser.open(url)
        return {"running": True, "reused": True, "url": url, "pid": None}, None
    if status == "other":
        raise Failure(EXIT_STUDIO, "Port %d is used by another program. Try: python install.py --port 8849" % args.port,
                      studio={"running": False, "url": url})
    return ({"running": False, "foreground": True, "url": url, "pid": None},
            foreground_cmd(py, args.port, args.workspace, args.no_open))


def run_check(py, *args, timeout=120):
    return run(check_cmd(py, *args), timeout=timeout, env=CHECK_ENV)


def tail(text, lines=20):
    return "\n".join((text or "").strip().splitlines()[-lines:])


def ensure_venv(py, check):
    if py.is_file():
        result = run_check(py, "-c", "import sys; print('%d.%d.%d' % sys.version_info[:3])", timeout=60)
        found = parse_python_version(result.stdout) if result.returncode == 0 else None
        if not found or not version_ok(found):
            raise Failure(
                EXIT_PACKAGES,
                "The existing .venv uses Python %s; PlanFilm needs 3.11+. Rename the .venv folder "
                "(for example to .venv-old) and run python install.py again." % (result.stdout.strip() or "that does not start"),
                venv="too old",
            )
        return ".venv"
    if check:
        raise Failure(EXIT_PACKAGES, "PlanFilm is not installed yet (.venv missing). Run: python install.py", venv="missing")
    say("Sanal ortam (.venv) kuruluyor...")
    result = run([sys.executable, "-m", "venv", str(ROOT / ".venv")], timeout=300)
    if result.returncode or not py.is_file():
        if sys.platform.startswith("linux"):
            fix = "sudo apt install python%d.%d-venv  (Debian/Ubuntu), then run python install.py again" % sys.version_info[:2]
        else:
            fix = "Reinstall Python 3.11+ from https://www.python.org/downloads/ with the venv module, then run python install.py again"
        raise Failure(EXIT_PACKAGES, "Could not create .venv: " + tail(result.stderr or result.stdout, 5), fix=fix, venv="failed")
    return ".venv"


def ensure_packages(py, check, mcp):
    imports = ("-c", "import cv2, numpy, PIL")
    if check:
        if run_check(py, *imports).returncode:
            raise Failure(EXIT_PACKAGES, "Packages are missing. Run: python install.py", packages="missing")
        return "ok"
    pip = [py, "-m", "pip", "--require-virtualenv", "--disable-pip-version-check", "install", "-q", "-r"]
    for name in ["requirements.txt"] + (["requirements-mcp.txt"] if mcp else []):
        say("Paketler kuruluyor: " + name)
        result = run(pip + [str(ROOT / name)])
        if result.returncode:
            raise Failure(EXIT_PACKAGES, "pip install -r %s failed:\n%s" % (name, tail(result.stderr or result.stdout)), packages="failed")
    result = run_check(py, *imports)
    if result.returncode:
        raise Failure(EXIT_PACKAGES, "Packages installed but import failed:\n" + tail(result.stderr), packages="failed")
    return "ok"


def doctor(py):
    result = run_check(py, "-m", "planfilm", "doctor")
    try:
        return json.loads(result.stdout.strip().splitlines()[-1]).get("blender")
    except (IndexError, ValueError, AttributeError):
        return None


def blender_version(path):
    try:
        lines = (run([path, "--version"], timeout=20).stdout or "").strip().splitlines()
        return parse_blender_version(lines[0] if lines else "")
    except (OSError, subprocess.SubprocessError):
        return None


def check_blender(py, check, warnings):
    """engine.find_blender() (via `planfilm doctor`) does all the searching; add the version."""
    current = doctor(py)
    if not current:
        warnings.append("Blender 4.5 LTS not found: plan editing works, rendering is disabled.")
        return {"found": False, "install_hint": install_hint(sys.platform)}
    version = blender_version(current)
    if not version or not version.startswith("4.5"):
        warnings.append("Blender %s found; only Blender 4.5 LTS is tested with PlanFilm." % (version or "of unknown version"))
    return {"found": True, "path": current, "version": version}


def materials_state():
    folder = ROOT / "local" / "materials"
    return "installed" if folder.is_dir() and any(folder.iterdir()) else "builtin"


def read_record(port):
    """None when there is no record; {} when it exists but cannot be parsed (an invalid record)."""
    path = record_path(ROOT, port)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def drop_record(port):
    try:
        record_path(ROOT, port).unlink()
    except OSError:
        pass


def old_pid_warning(warnings):
    if (ROOT / "local" / "studio.pid").exists():
        warnings.append("Ignored the old local/studio.pid file; records are now local/studio-<port>.json.")


def command_line(pid):
    try:
        if os.name == "nt":
            query = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
                     "(Get-CimInstance Win32_Process -Filter 'ProcessId=%d').CommandLine" % int(pid))
            return run(["powershell", "-NoProfile", "-NonInteractive", "-Command", query], timeout=60).stdout.strip()
        return run(["ps", "-ww", "-p", str(int(pid)), "-o", "command="], timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def process_argv(pid):
    """The pid's argv: [] when no such process, None when it cannot be read exactly enough."""
    if os.name == "nt":
        return windows_argv(command_line(pid))
    proc = Path("/proc") / str(int(pid))
    if Path("/proc/self/cmdline").exists():  # Linux
        if not proc.exists():
            return []
        try:
            return proc_argv((proc / "cmdline").read_bytes())
        except OSError:
            return None
    return command_line(pid).split()  # macOS: see studio_argv_matches


def process_started(pid):
    """The process start time as one normalised string, or "" when it cannot be read."""
    try:
        if os.name == "nt":
            query = ("$p = Get-CimInstance Win32_Process -Filter 'ProcessId=%d'; "
                     "if ($p) { $p.CreationDate.ToUniversalTime().ToString('o') }" % int(pid))
            text = run(["powershell", "-NoProfile", "-NonInteractive", "-Command", query], timeout=60).stdout
        else:
            text = run(["ps", "-ww", "-p", str(int(pid)), "-o", "lstart="], timeout=20, env={"LC_ALL": "C"}).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    return " ".join((text or "").split())


def alive(pid):
    if os.name == "nt":
        return bool(command_line(pid))
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def kill_tree(pid):
    """Stop pid and its children (POSIX: its process group, which start_new_session made)."""
    if os.name == "nt":
        run(["taskkill", "/PID", str(pid), "/T", "/F"], timeout=30)
        return
    try:
        group = os.getpgid(pid)
        own = group == os.getpgrp()
        send = (lambda sig: os.kill(pid, sig)) if own else (lambda sig: os.killpg(group, sig))
        send(signal.SIGTERM)
        for _ in range(40):
            if not alive(pid):
                return
            time.sleep(0.25)
        send(signal.SIGKILL)
    except ProcessLookupError:
        pass


def start_studio(py, port, workspace, log, instance):
    cmd = [str(py), "-m", "planfilm", "studio", "--port", str(port), "--instance", instance]
    if workspace:
        cmd += ["--workspace", str(Path(workspace).expanduser().resolve())]
    log.parent.mkdir(exist_ok=True)
    env = child_env({"PLANFILM_INSTANCE": instance})  # studio.log is read back as UTF-8
    with open(str(log), "ab") as out:
        kwargs = dict(cwd=str(ROOT), stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, env=env)
        if os.name != "nt":
            return subprocess.Popen(cmd, start_new_session=True, **kwargs)
        group = 0x00000200 | NO_WINDOW  # CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
        try:  # leave the caller's job object so the server outlives this script
            return subprocess.Popen(cmd, creationflags=group | 0x01000000, **kwargs)
        except OSError:
            return subprocess.Popen(cmd, creationflags=group, **kwargs)


def studio_step(py, args):
    url = "http://127.0.0.1:%d/" % args.port
    log, rel = ROOT / "local" / "studio.log", "local/studio.log"
    status, data = probe_state(url)
    if status == "planfilm":
        say("Studio zaten çalışıyor, yeniden kullanılıyor: " + url)
        record = read_record(args.port) or {}
        owned = valid_record(record, args.port) and record["instance"] == data.get("instance")
        pid = record["pid"] if owned else None
        info = {"running": True, "reused": True, "url": url, "pid": pid, "log": rel}
    elif status == "other":
        raise Failure(EXIT_STUDIO, "Port %d is used by another program. Try: python install.py --port 8849" % args.port,
                      studio={"running": False, "url": url})
    else:
        say("Studio başlatılıyor: " + url)
        instance = uuid.uuid4().hex
        proc = start_studio(py, args.port, args.workspace, log, instance)
        record = {"pid": proc.pid, "port": args.port, "instance": instance,
                  "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                  "created": process_started(proc.pid)}
        record_path(ROOT, args.port).write_text(json.dumps(record) + "\n", encoding="utf-8")
        deadline, up = time.time() + 40, False
        while time.time() < deadline and not up and proc.poll() is None:
            time.sleep(0.5)
            status, data = probe_state(url)
            up = status == "planfilm" and data.get("instance") == instance
        if not up:
            why = "exited before answering" if proc.poll() is not None else "did not answer within 40 s"
            if proc.poll() is None:
                kill_tree(proc.pid)  # we hold its handle, so this pid is certainly ours
                proc.wait(timeout=15)
            drop_record(args.port)
            try:
                text = log.read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
            raise Failure(EXIT_STUDIO, "Studio %s. Last log lines:\n%s" % (why, tail(text)),
                          studio={"running": False, "url": url, "log": rel})
        info = {"running": True, "reused": False, "url": url, "pid": proc.pid, "log": rel}
    if not args.no_open:
        webbrowser.open(url)
    return info


def stop(args):
    url = "http://127.0.0.1:%d/" % args.port
    warnings = []
    old_pid_warning(warnings)
    EMITTED[0] = False
    record = read_record(args.port)
    valid = record is not None and valid_record(record, args.port)
    probe = probe_state(url, timeout=3)
    argv = process_argv(record["pid"]) if valid else []
    started = process_started(record["pid"]) if valid and probe[0] == "down" and argv else ""
    action = stop_decision(record, probe, argv, args.port, started)
    pid = record.get("pid") if valid else None
    report = {"ok": True, "stopped": False, "action": action, "url": url,
              "pid": pid, "endpoint_down": probe[0] == "down", "warnings": warnings}
    if action == NO_RECORD:
        report["reason"] = "No local/studio-%d.json: this script did not start a Studio on port %d." % (args.port, args.port)
    elif action in (FOREIGN, FOREIGN_PID):
        report["reason"] = ("The server on port %d is not the Studio this script started; nothing was stopped." % args.port
                            if action == FOREIGN else "The recorded pid is no longer that Studio; nothing was stopped.")
    elif action == DROP_STALE:
        drop_record(args.port)
        report["reason"] = "The recorded Studio is no longer running; removed the stale record."
    elif action == DROP_INVALID:
        drop_record(args.port)
        report["reason"] = ("local/studio-%d.json is invalid (a field is missing or has the wrong type, or it is for "
                            "another port); nothing was stopped and the record was removed." % args.port)
    elif action == DROP_UNPROVEN:
        drop_record(args.port)
        report["reason"] = ("The recorded pid could not be proven to be this Studio (its argv could not be read "
                            "exactly, or its start time differs from the record); nothing was stopped and the "
                            "record was removed.")
    else:
        say("Studio durduruluyor (pid %d)..." % record["pid"])
        kill_tree(record["pid"])
        for _ in range(20):
            if probe_state(url, timeout=1)[0] == "down" and not alive(record["pid"]):
                break
            time.sleep(0.5)
        down, gone = probe_state(url, timeout=1)[0] == "down", not alive(record["pid"])
        if gone:
            drop_record(args.port)
        report.update(ok=down and gone, stopped=gone, endpoint_down=down)
        if not report["ok"]:
            report["error"] = "Studio did not stop cleanly (endpoint_down=%s, process_gone=%s)." % (down, gone)
    say(report.get("reason") or ("Studio durdu." if report["stopped"] else "Durdurulamadı."))
    emit(report)
    return EXIT_OK if report["ok"] else EXIT_STUDIO


def install(args):
    EMITTED[0] = False
    steps, warnings, code, error, launch = {}, [], EXIT_OK, None, None
    old_pid_warning(warnings)
    steps["python"] = sys.version.split()[0]
    say("Python " + steps["python"])
    py = venv_python(ROOT, os.name)
    try:
        steps["venv"] = ensure_venv(py, args.check)
        say("Sanal ortam hazır: .venv")
        steps["packages"] = ensure_packages(py, args.check, args.mcp)
        say("Paketler hazır.")
        steps["blender"] = blender_step(py, args, warnings)
        say("Blender: " + (steps["blender"].get("path") or "bulunamadı (plan düzenleme yine çalışır)"))
        if args.materials and not args.check:
            say("Malzeme paketi indiriliyor (~71 MB, CC0, Poly Haven)...")
            result = run([py, str(ROOT / "tools" / "fetch_materials.py"), "--install"], timeout=3600)
            if result.returncode:
                warnings.append("Material pack download failed: " + tail(result.stderr or result.stdout, 5))
        steps["materials"] = materials_state()
        say("Malzemeler: " + steps["materials"])
        steps["film_pack"] = film_step(py, args, warnings)
        say("Film paketi: " + ("hazır" if steps["film_pack"] == "ready" else "eksik (Studio'da tek düğmeyle ya da --film-pack ile iner)"))
        if args.check:
            url = "http://127.0.0.1:%d/" % args.port
            status, data = probe_state(url)
            record = read_record(args.port) or {}
            owned = status == "planfilm" and valid_record(record, args.port) and record["instance"] == data.get("instance")
            steps["studio"] = {"running": status == "planfilm", "url": url, "pid": record.get("pid") if owned else None}
            if status == "other":
                warnings.append("Port %d is used by another program." % args.port)
        elif args.no_start:
            pass
        elif args.foreground:
            steps["studio"], launch = foreground_step(py, args)
        else:
            steps["studio"] = studio_step(py, args)
    except Failure as e:
        code, error = e.code, str(e)
        for key in ("venv", "packages", "studio"):
            if key in e.extra:
                steps[key] = e.extra[key]
        if "fix" in e.extra:
            error += "\nFix: " + e.extra["fix"]
        say("HATA: " + error)
    proc = None
    if launch and code == EXIT_OK:  # --foreground: start first, so the report says what really happened
        try:
            proc = start_attached(launch)
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            code, error = EXIT_STUDIO, "Studio could not be started: %s: %s" % (type(e).__name__, e)
            steps["studio"] = dict(steps["studio"], foreground=False)
            say("HATA: " + error)
    emit(build_report(steps, warnings, error))
    if proc is not None:
        say("PlanFilm bu pencerede çalışıyor (%s); bu pencereyi kapatırsan PlanFilm durur." % steps["studio"]["url"])
        return wait_attached(proc)
    return code


def parse_args(argv):
    parser = Parser(description="Set up and start PlanFilm Studio.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="report only, change nothing")
    mode.add_argument("--stop", action="store_true", help="stop the Studio this script started on --port")
    parser.add_argument("--no-start", action="store_true", help="install but do not start Studio")
    parser.add_argument("--no-open", action="store_true", help="do not open the browser")
    parser.add_argument("--port", type=int, default=8848)
    parser.add_argument("--workspace", help="Studio workspace folder (passed to Studio)")
    parser.add_argument("--materials", action="store_true", help="download the optional CC0 material pack (~71 MB)")
    parser.add_argument("--film-pack", action="store_true", help="download the free pack of the stone-house film")
    parser.add_argument("--mcp", action="store_true", help="also install requirements-mcp.txt")
    parser.add_argument("--blender", action="store_true",
                        help="if no Blender is found, download a portable Blender 4.5 LTS into local/blender (~400 MB)")
    parser.add_argument("--ask", action="store_true", help="human mode: on a terminal, ask before downloading Blender")
    parser.add_argument("--foreground", action="store_true",
                        help="human mode: run Studio attached to this console instead of in the background")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        raise UsageError("--port must be between 1 and 65535")
    return args


def main(argv=None):
    EMITTED[0] = False
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    if not version_ok(sys.version_info):
        print("PlanFilm needs Python 3.11 or newer; this is Python %d.%d (%s). "
              "Install it from https://www.python.org/downloads/ and run install.py with it."
              % (sys.version_info[0], sys.version_info[1], sys.executable), file=sys.stderr)
        emit({"ok": False, "error": "Python 3.11+ required", "python": sys.version.split()[0]})
        return EXIT_PYTHON
    try:
        args = parse_args(argv)
    except UsageError as e:
        say("Geçersiz seçenek: %s (yardım: python install.py --help)" % e)
        emit({"ok": False, "error": "usage: %s" % e})
        return EXIT_USAGE
    try:
        return stop(args) if args.stop else install(args)
    except Exception as e:  # the JSON line must come out on every path
        say("Beklenmeyen hata: %s: %s" % (type(e).__name__, e))
        emit({"ok": False, "error": "unexpected %s: %s" % (type(e).__name__, e)})
        return EXIT_UNEXPECTED


if __name__ == "__main__":
    sys.exit(main())
