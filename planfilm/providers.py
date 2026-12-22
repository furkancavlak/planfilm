"""Local Claude Code and Codex CLI bridge for optional Studio vision agents.

Only the user's installed, unmodified official CLIs are started. Their own sign-in sessions
are used; this module never reads tokens, credential stores or account details and never
reports raw CLI output. Requests run hidden in a fresh temporary directory outside the project
with constant arguments, an explicit model, a bounded wait, bounded output and process-tree
termination on cancellation, timeout, output flooding or interruption (Ctrl+C).

Background jobs should call ``validate(provider)`` first so no session is started while the CLI
is missing, signed out or its sign-in state cannot be verified.
"""

from __future__ import annotations

import base64
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

MODELS = {"claude": "claude-opus-5-5", "codex": "gpt-6.3-astra", "fable": "claude-fable-5-2"}
LABELS = {"claude": "Claude Code", "codex": "Codex", "fable": "Claude Code"}

ASK_TIMEOUT = 300
STATUS_TIMEOUT = 15
POLL_INTERVAL = 0.1
LOGIN_SETTLE = 2.0
LOGIN_START = 10.0
OUTPUT_LIMIT = 8 * 1024 * 1024
ERROR_LIMIT = 256 * 1024
MAX_PROMPT = 200_000
MAX_IMAGES = 8
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_TOTAL_IMAGE_BYTES = 24 * 1024 * 1024
PNG = b"\x89PNG\r\n\x1a\n"

CODEX_DISABLED = (
    "hooks",
    "plugins",
    "apps",
    "shell_tool",
    "unified_exec",
    "multi_agent",
    "multi_agent_v2",
    "in_app_browser",
)

# npm shims (.cmd) are replaced by the real program so cmd.exe never parses arguments.
_SHIMS = {
    "claude": (
        "node_modules/@anthropic-ai/claude-code/bin/claude.exe",
        "node_modules/@anthropic-ai/claude-code/cli.js",
    ),
    "codex": (None, "node_modules/@openai/codex/bin/codex.js"),
}

# Prevent automatic IDE attachment. Keep inherited sandbox, network, authentication
# and nested-session policies intact, including when Studio itself runs in an agent.
_INHERITED_SESSION = frozenset({"CLAUDE_CODE_SSE_PORT", "ENABLE_IDE_INTEGRATION"})

# Where each CLI keeps its sign-in when the user moved it. A new terminal does not inherit
# Studio's environment, so these are repeated there; otherwise status() would look elsewhere.
_LOGIN_HOMES = {"claude": "CLAUDE_CONFIG_DIR", "codex": "CODEX_HOME"}

# Linux terminals and the option after which each one takes a program and its arguments.
_LINUX_TERMINALS = (
    ("x-terminal-emulator", "-e"),
    ("gnome-terminal", "--"),
    ("ptyxis", "--"),
    ("konsole", "-e"),
    ("xfce4-terminal", "-x"),
    ("kitty", None),
    ("alacritty", "-e"),
    ("foot", None),
    ("xterm", "-e"),
)

_LOGINS: dict[str, subprocess.Popen] = {}
_LOGIN_LOCK = threading.Lock()


def status() -> dict:
    """Check the two CLIs in parallel and report the shared Claude sign-in for Fable."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {name: pool.submit(_status_one, name) for name in ("claude", "codex")}
        entries = {name: future.result() for name, future in futures.items()}
    entries["fable"] = dict(
        entries["claude"],
        model=MODELS["fable"],
        message=entries["claude"]["message"].replace(MODELS["claude"], MODELS["fable"]),
    )
    return entries


def login(provider: str) -> dict:
    """Open the provider's own interactive sign-in in a visible terminal (user-requested).

    ``window`` tells whether a terminal was opened. ``command`` is the same sign-in as a shell
    command the user can run by hand; it is None on Windows, where the console always opens.
    """
    _check_provider(provider)
    if provider == "fable":
        provider = "claude"
    label = LABELS[provider]
    command = _command(provider)
    if command is None:
        raise ValueError(_missing(provider))
    arguments = ["auth", "login"] if provider == "claude" else ["login"]
    if os.name != "nt":
        return _login_posix(provider, [*command, *arguments])
    opened = {"window": True, "command": None}
    with _LOGIN_LOCK:
        running = _LOGINS.get(provider)
        if running is not None and running.poll() is None:
            return opened
        options: dict = {
            "cwd": tempfile.gettempdir(),
            "env": _environment(),
            "creationflags": getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
        }
        try:
            process = subprocess.Popen([*command, *arguments], **options)
        except OSError as error:
            raise ValueError(f"{label} girişi başlatılamadı.") from error
        _LOGINS[provider] = process
    try:
        code = process.wait(timeout=LOGIN_SETTLE)
    except subprocess.TimeoutExpired:
        return opened
    if code:
        raise ValueError(f"{label} girişi başlatılamadı. Terminal penceresini kontrol edin.")
    return opened


def _login_posix(provider: str, command: list[str]) -> dict:
    """Run the sign-in in a new terminal window; without one, only the command is returned."""
    home = _LOGIN_HOMES[provider]
    if value := os.environ.get(home):
        command = ["env", f"{home}={value}", *command]
    line = shlex.join(command)
    with _LOGIN_LOCK:
        running = _LOGINS.get(provider)
        window = running is not None and running.poll() is None
        if not window:
            process = _open_terminal(line, LABELS[provider])
            window = process is not None
            if process is not None:
                _LOGINS[provider] = process
    return {"window": window, "command": line}


def _terminals(script: str) -> list[list[str]]:
    """Commands that open ``script`` in a terminal window, in order of preference."""
    if sys.platform == "darwin":
        return [["/usr/bin/open", "-a", "Terminal", script]]
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return []
    found = ((_which(name), option) for name, option in _LINUX_TERMINALS)
    return [
        [path, *([option] if option else []), "/bin/sh", script] for path, option in found if path
    ]


def _open_terminal(line: str, label: str) -> subprocess.Popen | None:
    """Start the first terminal that really runs the sign-in; None when none does.

    A terminal can report success without running anything: macOS Terminal types the script's
    path into the user's shell, where a stray key press breaks it. The script removes itself as
    its first step, so its disappearance is the proof that the sign-in started.
    """
    try:
        handle, name = tempfile.mkstemp(prefix="planfilm-login-", suffix=".command")
    except OSError:
        return None
    script = Path(name)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(
                "#!/bin/sh\n"
                f"rm -f {shlex.quote(name)}\n"
                f"{line}\n"
                f"echo; echo {shlex.quote(f'{label} girişi bitti. Studio sayfasına dönebilirsin.')}\n"
                "printf \"Kapatmak için Enter'a bas. \"\n"
                "read -r _\n"
            )
        script.chmod(0o700)
        for terminal in _terminals(name):
            try:
                process = subprocess.Popen(
                    terminal,
                    cwd=tempfile.gettempdir(),
                    env=_environment(),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
            except OSError:
                continue
            deadline = time.monotonic() + LOGIN_START
            while script.exists():
                if process.poll():
                    break  # this terminal failed; try the next one
                if time.monotonic() >= deadline:
                    script.unlink(missing_ok=True)
                    return None  # a window may be open, so do not open another
                time.sleep(POLL_INTERVAL)
            else:
                return process
    except OSError:
        pass
    script.unlink(missing_ok=True)
    return None


def validate(provider: str) -> None:
    """Refuse to start a request unless the CLI is installed and verifiably signed in.

    Meant for the start of a background job, before ``ask``; raises ValueError with the same
    safe Turkish message ``status()`` shows.
    """
    _check_provider(provider)
    entry = _status_one(provider)
    if not entry["connected"]:
        raise ValueError(entry["message"] or f"{LABELS[provider]} oturum durumu doğrulanamadı.")


def ask(provider: str, prompt: str, images: list[bytes], cancel: threading.Event) -> dict:
    """Send a prompt and sanitized PNG images to the local CLI and return its JSON object."""
    _check_provider(provider)
    _check_request(prompt, images)
    if cancel.is_set():
        raise ValueError("Yapay zekâ isteği iptal edildi.")
    cli = "claude" if provider == "fable" else provider
    command = _command(cli)
    if command is None:
        raise ValueError(_missing(provider))
    with tempfile.TemporaryDirectory(prefix="planfilm-ai-", ignore_cleanup_errors=True) as work:
        if cli == "claude":
            return _ask_claude(command, prompt, images, cancel, Path(work), provider)
        return _ask_codex(command, prompt, images, cancel, Path(work))


# ---------------------------------------------------------------- provider specifics


def _status_one(provider: str) -> dict:
    cli = "claude" if provider == "fable" else provider
    label = LABELS[provider]
    entry = {"installed": False, "connected": False, "model": MODELS[provider], "message": ""}
    try:
        command = _command(cli)
    except OSError:
        command = None
    if command is None:
        entry["message"] = _missing(provider)
        return entry
    entry["installed"] = True
    arguments = ["auth", "status", "--json"] if cli == "claude" else ["login", "status"]
    try:
        with tempfile.TemporaryDirectory(prefix="planfilm-ai-", ignore_cleanup_errors=True) as work:
            code, out, err = _run(
                [*command, *arguments],
                cwd=Path(work),
                timeout=STATUS_TIMEOUT,
                label=label,
                limit=ERROR_LIMIT,
            )
    except (ValueError, OSError):
        entry["message"] = f"{label} oturum durumu doğrulanamadı."
        return entry
    state = _claude_logged_in(out) if cli == "claude" else _codex_logged_in(code, out, err)
    entry["connected"] = state is True
    if state is True:
        entry["message"] = (
            f"{label} oturumu açık. İstekler kendi hesabınızdan {MODELS[provider]} ile yapılır."
        )
    elif state is False:
        entry["message"] = f"{label} oturumu kapalı. Giriş düğmesiyle resmî oturumu açın."
    else:
        entry["message"] = f"{label} oturum durumu doğrulanamadı."
    return entry


def _claude_logged_in(out: str) -> bool | None:
    """Read only the loggedIn flag; account fields in the JSON are ignored."""
    try:
        data = json.loads(out)
    except ValueError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("loggedIn"), bool):
        return None
    return data["loggedIn"]


def _codex_logged_in(code: int, out: str, err: str) -> bool | None:
    text = f"{out}\n{err}".lower()
    if "not logged in" in text:
        return False
    if code == 0 and "logged in" in text:
        return True
    return None


def _claude_command(command: list[str], provider: str = "claude") -> list[str]:
    return [
        *command,
        "-p",
        "--model",
        MODELS[provider],
        "--input-format",
        "stream-json",
        "--output-format",
        "stream-json",
        "--verbose",
        "--restricted",
        "--safe-mode",
        "--strict-mcp-config",
        "--no-chrome",
        "--no-session-persistence",
        "--disable-slash-commands",
        "--permission-mode",
        "dontAsk",
        # Last on purpose: an empty tool list must not swallow any following argument.
        "--tools",
        "",
    ]


def _ask_claude(command, prompt, images, cancel, work: Path, provider: str) -> dict:
    label = LABELS[provider]
    content = [
        {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/png",
                "data": base64.b64encode(image).decode("ascii"),
            },
        }
        for image in images
    ]
    content.append({"type": "text", "text": prompt})
    message = {"type": "user", "message": {"role": "user", "content": content}}
    line = json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n"
    code, out, err = _run(
        _claude_command(command, provider),
        cwd=work,
        stdin=line,
        timeout=ASK_TIMEOUT,
        cancel=cancel,
        label=label,
    )
    envelope = _claude_envelope(out)
    if envelope is None:
        raise ValueError(_failure(provider, f"{out[-4000:]}\n{err}", code))
    detail = envelope.get("result")
    if (
        code
        or envelope.get("is_error") is True
        or envelope.get("subtype", "success") != "success"
        or not isinstance(detail, str)
    ):
        reason = detail if isinstance(detail, str) else ""
        raise ValueError(_failure(provider, f"{reason}\n{err}", code))
    _check_claude_model(envelope, provider)
    return _json_object(detail, label)


def _claude_envelope(out: str) -> dict | None:
    """Accept the json result object or, defensively, a stream-json/array transcript."""
    text = out.strip()
    if not text:
        return None
    candidates: list = []
    try:
        parsed = json.loads(text)
    except ValueError:
        for row in text.splitlines():
            try:
                candidates.append(json.loads(row))
            except ValueError:
                continue
    else:
        candidates = parsed if isinstance(parsed, list) else [parsed]
    model = None
    result = None
    for item in candidates:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "system" and isinstance(item.get("model"), str):
            model = item["model"]
        if item.get("type") == "result" or ("result" in item and "is_error" in item):
            result = item
    if result is not None and model is not None:
        result = {**result, "_init_model": model}
    return result


def _check_claude_model(envelope: dict, provider: str) -> None:
    wanted = MODELS[provider]
    refused = ValueError("Claude Code farklı bir model kullandı; yanıt kullanılmadı.")
    started = envelope.get("_init_model")
    if started is not None and not started.startswith(wanted):
        raise refused
    usage = envelope.get("modelUsage")
    if isinstance(usage, dict) and usage:
        if not any(isinstance(key, str) and key.startswith(wanted) for key in usage):
            raise refused


def _codex_command(command: list[str], count: int) -> list[str]:
    arguments = [
        *command,
        "exec",
        "-m",
        MODELS["codex"],
        "--ignore-user-config",
        "--ephemeral",
        "--skip-git-repo-check",
        "--sandbox",
        "read-only",
        "-c",
        'web_search="disabled"',
    ]
    for feature in CODEX_DISABLED:
        arguments.extend(("--disable", feature))
    for index in range(1, count + 1):
        arguments.extend(("-i", f"image{index}.png"))
    arguments.extend(("-o", "result.txt", "-"))
    return arguments


def _ask_codex(command, prompt, images, cancel, work: Path) -> dict:
    label = LABELS["codex"]
    for index, image in enumerate(images, 1):
        (work / f"image{index}.png").write_bytes(image)
    code, out, err = _run(
        _codex_command(command, len(images)),
        cwd=work,
        stdin=prompt.encode("utf-8"),
        timeout=ASK_TIMEOUT,
        cancel=cancel,
        label=label,
    )
    reported = re.search(r"^\s*model:\s*(\S+)", f"{err}\n{out}", re.MULTILINE | re.IGNORECASE)
    if reported and reported.group(1) != MODELS["codex"]:
        raise ValueError("Codex farklı bir model kullandı; yanıt kullanılmadı.")
    result = work / "result.txt"
    if code or not result.is_file():
        raise ValueError(_failure("codex", f"{err}\n{out[-4000:]}", code))
    if result.stat().st_size > OUTPUT_LIMIT:
        raise ValueError(f"{label} yanıtı çok büyük.")
    text = result.read_bytes().decode("utf-8", errors="replace")
    return _json_object(text, label)


# ---------------------------------------------------------------- shared helpers


def _check_provider(provider) -> None:
    if not isinstance(provider, str) or provider not in MODELS:
        raise ValueError("Yapay zekâ sağlayıcısı claude, codex veya fable olmalı.")


def _check_request(prompt, images) -> None:
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Yapay zekâ isteği boş.")
    if len(prompt) > MAX_PROMPT:
        raise ValueError("Yapay zekâ isteği çok uzun.")
    if not isinstance(images, list) or len(images) > MAX_IMAGES:
        raise ValueError(f"En fazla {MAX_IMAGES} görsel gönderilebilir.")
    total = 0
    for image in images:
        if not isinstance(image, bytes) or not image.startswith(PNG):
            raise ValueError("Yapay zekâya yalnızca temizlenmiş PNG görseller gönderilebilir.")
        if len(image) > MAX_IMAGE_BYTES:
            raise ValueError("Görsel yapay zekâ için çok büyük.")
        total += len(image)
    if total > MAX_TOTAL_IMAGE_BYTES:
        raise ValueError("Görseller yapay zekâ için toplamda çok büyük.")


def _missing(provider: str) -> str:
    return f"{LABELS[provider]} kurulu değil. Resmî CLI'yi kurup Studio'yu yeniden deneyin."


def _command(provider: str) -> list[str] | None:
    """Locate the official CLI, preferring the real program behind an npm .cmd shim."""
    found = _which(provider)
    if not found and provider == "claude":
        for name in ("claude.exe", "claude"):
            local = Path.home() / ".local" / "bin" / name
            if local.is_file():
                found = str(local)
                break
    if not found and os.name != "nt":
        found = _posix_fallback(provider)
    if not found:
        return None
    path = Path(found).absolute()
    if os.name != "nt" and _node_script(path):
        # npm links a ``#!/usr/bin/env node`` script; a short PATH may lack node, so look
        # beside the script, on PATH, then in the same folders the CLIs are looked up in.
        node = path.parent / "node"
        launcher = str(node) if node.is_file() else (_which("node") or _posix_fallback("node"))
        if launcher:
            return [str(Path(launcher).absolute()), str(path)]
    if path.suffix.lower() not in {".cmd", ".bat"}:
        return [str(path)]
    native, script = _SHIMS[provider]
    if native is not None and (path.parent / native).is_file():
        return [str(path.parent / native)]
    if (path.parent / script).is_file():
        node = path.parent / "node.exe"
        launcher = str(node) if node.is_file() else _which("node")
        if launcher:
            return [str(Path(launcher).absolute()), str(path.parent / script)]
    return [str(path)]


# A Studio opened from Finder or a desktop launcher gets a short PATH without Homebrew,
# npm or the native installers, so their usual folders are checked as well.
_POSIX_SYSTEM_DIRS = ("/opt/homebrew/bin", "/usr/local/bin")


def _node_script(path: Path) -> bool:
    try:
        return path.resolve().suffix.lower() in {".js", ".mjs", ".cjs"}
    except (OSError, RuntimeError):
        return False


def _posix_fallback(name: str) -> str | None:
    home = Path.home()
    folders = [home / ".local" / "bin"]
    if name == "claude":
        folders.append(home / ".claude" / "local")
    folders += [home / ".npm-global" / "bin", home / ".volta" / "bin", home / ".bun" / "bin"]
    folders += [Path(p) for p in _POSIX_SYSTEM_DIRS]
    for folder in folders:
        candidate = folder / name
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def _which(name: str) -> str | None:
    """Find a program on PATH without ever resolving it from the current directory.

    On Windows ``shutil.which`` searches the working directory first and returns a relative
    path for such hits (also for relative PATH entries). Those are ignored and only absolute
    PATH folders are searched instead, so a stray program next to Studio is never started.
    """
    found = shutil.which(name)
    if not found or Path(found).is_absolute():
        return found
    if os.name == "nt":
        suffixes = [s for s in os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").split(";") if s]
    else:
        suffixes = [""]
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        folder = Path(entry.strip().strip('"')) if entry.strip() else None
        if folder is None or not folder.is_absolute():
            continue
        for suffix in suffixes:
            candidate = folder / f"{name}{suffix}"
            if candidate.is_file() and (os.name == "nt" or os.access(candidate, os.X_OK)):
                return str(candidate)
    return None


def _json_object(text: str, label: str) -> dict:
    """Parse one JSON object, tolerating a Markdown fence or a short preamble only."""
    invalid = ValueError(f"{label} yanıtı geçerli bir JSON nesnesi değil.")

    def reject(_constant):
        raise invalid

    body = text.strip()
    fence = re.fullmatch(r"```[a-zA-Z]*\s*\n(.*?)\n?```", body, re.DOTALL)
    if fence:
        body = fence.group(1).strip()
    decoder = json.JSONDecoder(parse_constant=reject)
    try:
        value = decoder.decode(body)
    except ValueError:
        start = body.find("{")
        if start < 0:
            raise invalid from None
        try:
            value, end = decoder.raw_decode(body, start)
        except ValueError:
            raise invalid from None
        if body[end:].strip().strip("`").strip():
            raise invalid from None
    if not isinstance(value, dict):
        raise invalid
    return value


def _failure(provider: str, text: str, code: int) -> str:
    """Map CLI failures to safe Turkish messages without echoing any raw output."""
    label = LABELS[provider]
    low = text.lower()
    auth = (
        "not logged in",
        "/login",
        "login required",
        "unauthorized",
        "not authenticated",
        "authentication",
        "invalid api key",
        "sign in",
        "logged out",
    )
    if any(word in low for word in auth) or re.search(r"\b401\b", low):
        return f"{label} oturumu açık değil. Studio'daki giriş düğmesiyle resmî oturumu açın."
    if "model" in low and any(
        word in low
        for word in (
            "not found",
            "not available",
            "not supported",
            "does not exist",
            "unknown",
            "invalid",
            "access",
        )
    ):
        return f"{label} hesabınız {MODELS[provider]} modelini kullanamıyor."
    credit = ("credit", "billing", "quota", "usage limit", "rate limit", "insufficient", "payment")
    if any(word in low for word in credit) or re.search(r"\b(402|429)\b", low):
        return f"{label} hesabında kullanım limiti veya kredi yetersiz."
    if any(word in low for word in ("overloaded", "unavailable")) or re.search(
        r"\b(500|502|503|529)\b", low
    ):
        return f"{label} hizmeti şu an yoğun; biraz sonra yeniden deneyin."
    if any(word in low for word in ("network", "connection", "enotfound", "econn", "dns")):
        return f"{label} sağlayıcıya bağlanamadı. Ağ bağlantısını kontrol edin."
    return f"{label} isteği tamamlanamadı (çıkış kodu {code})."


class _Sink:
    """Drain a pipe in the background as data arrives, keeping bounded memory.

    The first ``limit`` bytes are kept, plus the last ``tail`` bytes when asked (stderr: the
    banner at the start and the error at the end matter). ``total`` counts every byte read so
    the caller can stop a flooding child early. ``read1`` returns whatever is available instead
    of waiting for a full 64 KiB block, so limits are noticed while the child is still running.
    """

    def __init__(self, stream, limit: int, tail: int = 0):
        self.head = bytearray()
        self.tail = bytearray()
        self.total = 0
        self.limit = limit
        self.keep = tail
        self.thread = threading.Thread(target=self._drain, args=(stream,), daemon=True)
        self.thread.start()

    @property
    def overflow(self) -> bool:
        return self.total > self.limit

    def _drain(self, stream) -> None:
        read = getattr(stream, "read1", None) or stream.read
        try:
            while chunk := read(65536):
                self.total += len(chunk)
                room = self.limit - len(self.head)
                if room > 0:
                    self.head += chunk[:room]
                    chunk = chunk[room:]
                if chunk and self.keep:
                    self.tail += chunk
                    del self.tail[: -self.keep]
        except (OSError, ValueError):
            pass

    def text(self) -> str:
        data = bytes(self.head)
        if self.tail:
            data += b"\n" + bytes(self.tail)
        return data.decode("utf-8", errors="replace")


def _close(stream) -> None:
    try:
        if stream is not None:
            stream.close()
    except (OSError, ValueError):
        pass


def _feed(stream, data: bytes) -> None:
    try:
        if data:
            stream.write(data)
            stream.flush()
    except (OSError, ValueError):
        pass
    finally:
        _close(stream)


def _environment() -> dict[str, str]:
    """The user's environment minus parent agent/IDE session markers, without colour codes."""
    environment = {
        key: value for key, value in os.environ.items() if key.upper() not in _INHERITED_SESSION
    }
    environment["NO_COLOR"] = "1"
    return environment


def _kill(process: subprocess.Popen) -> None:
    if os.name == "nt":
        taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"
        try:
            subprocess.run(
                [str(taskkill), "/PID", str(process.pid), "/T", "/F"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.SubprocessError):
            pass
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            pass
    try:
        process.kill()
    except OSError:
        pass
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def _run(
    command: list[str],
    *,
    cwd: Path,
    timeout: float,
    label: str,
    stdin: bytes = b"",
    cancel: threading.Event | None = None,
    limit: int | None = None,
) -> tuple[int, str, str]:
    """Run a hidden child with bounded output; stop the whole tree on cancel, timeout or flood.

    Limits are read at call time (``OUTPUT_LIMIT`` by default). stdout beyond ``limit`` or
    stderr beyond ``max(limit, OUTPUT_LIMIT)`` stops the child. Any exception here, including
    KeyboardInterrupt, still terminates the process tree before propagating.
    """
    out_limit = OUTPUT_LIMIT if limit is None else limit
    err_flood = max(out_limit, OUTPUT_LIMIT)
    too_big = f"{label} yanıtı çok büyük."
    options: dict = {}
    if os.name == "nt":
        options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
    else:
        options["start_new_session"] = True
    try:
        process = subprocess.Popen(
            command,
            cwd=str(cwd),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=_environment(),
            close_fds=True,
            **options,
        )
    except OSError as error:
        raise ValueError(f"{label} başlatılamadı.") from error
    out = _Sink(process.stdout, out_limit)
    err = _Sink(process.stderr, ERROR_LIMIT, tail=ERROR_LIMIT)
    feeder = threading.Thread(target=_feed, args=(process.stdin, stdin), daemon=True)
    feeder.start()
    deadline = time.monotonic() + timeout
    stop = None
    try:
        while True:
            try:
                process.wait(timeout=POLL_INTERVAL)
                break
            except subprocess.TimeoutExpired:
                pass
            if cancel is not None and cancel.is_set():
                stop = "Yapay zekâ isteği iptal edildi."
            elif out.overflow or err.total > err_flood:
                stop = too_big
            elif time.monotonic() >= deadline:
                stop = f"{label} {round(timeout)} saniye içinde yanıt vermedi."
            if stop:
                break
    finally:
        if process.returncode is None:
            _kill(process)
        # A reader blocked on a pipe still held by a stray grandchild keeps the stream's lock;
        # closing it then would hang, so only streams whose thread has finished are closed.
        for thread, stream in (
            (feeder, process.stdin),
            (out.thread, process.stdout),
            (err.thread, process.stderr),
        ):
            thread.join(timeout=5)
            if not thread.is_alive():
                _close(stream)
    if stop:
        raise ValueError(stop)
    if out.overflow or err.total > err_flood:
        raise ValueError(too_big)
    return process.returncode, out.text(), err.text()
