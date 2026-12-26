"""Local CLI provider bridge, exercised against a fake CLI script (no real provider is run)."""

import base64
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from planfilm.agents import providers

ROOT = Path(providers.__file__).resolve().parents[1]
PNG = providers.PNG + b"\x00\x00\x00\rIHDR-test-pixels"

FAKE = r"""
import json, os, sys, time
tag = sys.argv[1]
plan = json.load(open(os.environ["FAKE_PLAN"], encoding="utf-8")).get(tag, {})
data = sys.stdin.buffer.read()
files = {name: open(name, "rb").read().hex() for name in sorted(os.listdir("."))}
log = {"argv": sys.argv[2:], "cwd": os.getcwd(), "stdin": data.decode("utf-8"), "files": files}
with open(os.path.join(os.environ["FAKE_LOG"], tag + ".json"), "w", encoding="utf-8") as f:
    json.dump(log, f)
if plan.get("bulk"):
    sys.stdout.buffer.write(b"x" * plan["bulk"])
    sys.stdout.flush()
time.sleep(plan.get("sleep", 0))
if plan.get("result") is not None and "-o" in sys.argv:
    with open(sys.argv[sys.argv.index("-o") + 1], "w", encoding="utf-8") as f:
        f.write(plan["result"])
sys.stdout.buffer.write(plan.get("stdout", "").encode("utf-8"))
sys.stderr.buffer.write(plan.get("stderr", "").encode("utf-8"))
sys.exit(plan.get("code", 0))
"""


class FakeCli(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.script = self.base / "fake cli ğüş.py"
        self.script.write_text(FAKE, encoding="utf-8")
        self.logs = self.base / "logs"
        self.logs.mkdir()
        self.plan_path = self.base / "plan.json"
        self.plan({})
        self.enterContext(
            patch.dict(os.environ, FAKE_PLAN=str(self.plan_path), FAKE_LOG=str(self.logs))
        )
        self.command = self.enterContext(
            patch.object(
                providers,
                "_command",
                side_effect=lambda name: [sys.executable, "-I", str(self.script), name],
            )
        )
        self.cancel = threading.Event()

    def plan(self, plans):
        self.plan_path.write_text(json.dumps(plans), encoding="utf-8")

    def log(self, tag):
        path = self.logs / f"{tag}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def claude_result(text, **extra):
    data = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": text,
        "modelUsage": {"claude-opus-5-5": {"outputTokens": 12}},
    }
    data.update(extra)
    return json.dumps(data)


class ClaudeAskTests(FakeCli):
    def test_sends_native_images_without_tools_and_parses_fenced_json(self):
        self.plan({"claude": {"stdout": claude_result('```json\n{"oda": "salon"}\n```')}})
        prompt = "Planı incele: ışık, akış ve mahremiyet."
        result = providers.ask("claude", prompt, [PNG, PNG + b"2"], self.cancel)
        self.assertEqual(result, {"oda": "salon"})
        log = self.log("claude")
        argv = log["argv"]
        self.assertEqual(argv, providers._claude_command([]))
        self.assertEqual(argv[argv.index("--model") + 1], "claude-opus-5-5")
        self.assertEqual(argv[-2:], ["--tools", ""])
        for flag in (
            "-p",
            "--restricted",
            "--safe-mode",
            "--strict-mcp-config",
            "--no-chrome",
            "--no-session-persistence",
            "--disable-slash-commands",
        ):
            self.assertIn(flag, argv)
        self.assertNotIn("--bare", argv)
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "dontAsk")
        self.assertEqual(argv[argv.index("--input-format") + 1], "stream-json")
        self.assertEqual(argv[argv.index("--output-format") + 1], "stream-json")
        self.assertIn("--verbose", argv)
        lines = log["stdin"].splitlines()
        self.assertEqual(len(lines), 1)
        message = json.loads(lines[0])
        self.assertEqual(message["type"], "user")
        self.assertEqual(message["message"]["role"], "user")
        content = message["message"]["content"]
        self.assertEqual([part["type"] for part in content], ["image", "image", "text"])
        self.assertEqual(content[0]["source"]["media_type"], "image/png")
        self.assertEqual(content[0]["source"]["type"], "base64")
        self.assertEqual(base64.b64decode(content[1]["source"]["data"]), PNG + b"2")
        self.assertEqual(content[2]["text"], prompt)
        self.assertEqual(log["files"], {})
        work = Path(log["cwd"]).resolve()
        self.assertFalse(work.is_relative_to(ROOT))
        self.assertFalse(work.exists())

    def test_other_model_is_refused(self):
        usage = {"claude-sonnet-5-5": {"outputTokens": 12}}
        self.plan({"claude": {"stdout": claude_result('{"a": 1}', modelUsage=usage)}})
        with self.assertRaisesRegex(ValueError, "farklı bir model"):
            providers.ask("claude", "x", [PNG], self.cancel)

    def test_stream_transcript_is_accepted_and_init_model_checked(self):
        init = json.dumps({"type": "system", "subtype": "init", "model": "claude-opus-5-5"})
        self.plan({"claude": {"stdout": init + "\n" + claude_result('{"a": 1}') + "\n"}})
        self.assertEqual(providers.ask("claude", "x", [], self.cancel), {"a": 1})
        init = json.dumps({"type": "system", "subtype": "init", "model": "claude-haiku-5-5"})
        self.plan({"claude": {"stdout": init + "\n" + claude_result('{"a": 1}') + "\n"}})
        with self.assertRaisesRegex(ValueError, "farklı bir model"):
            providers.ask("claude", "x", [], self.cancel)

    def test_login_error_is_safe(self):
        stdout = claude_result("Not logged in · Please run /login", is_error=True)
        self.plan({"claude": {"stdout": stdout, "stderr": "gizli@example.com", "code": 1}})
        with self.assertRaises(ValueError) as caught:
            providers.ask("claude", "x", [PNG], self.cancel)
        message = str(caught.exception)
        self.assertIn("oturumu açık değil", message)
        self.assertNotIn("example.com", message)
        self.assertNotIn("/login", message)

    def test_credit_and_model_errors_without_json(self):
        self.plan({"claude": {"stderr": "Credit balance is too low", "code": 1}})
        with self.assertRaisesRegex(ValueError, "kredi"):
            providers.ask("claude", "x", [PNG], self.cancel)
        text = "There's an issue with the selected model. You may not have access to it."
        self.plan({"claude": {"stdout": claude_result(text, is_error=True), "code": 1}})
        with self.assertRaisesRegex(ValueError, "claude-opus-5-5 modelini"):
            providers.ask("claude", "x", [PNG], self.cancel)

    def test_fable_uses_claude_cli_with_its_own_model(self):
        usage = {"claude-fable-5-2": {"outputTokens": 12}}
        self.plan({"claude": {"stdout": claude_result('{"a": 1}', modelUsage=usage)}})
        self.assertEqual(providers.ask("fable", "x", [PNG], self.cancel), {"a": 1})
        argv = self.log("claude")["argv"]
        self.assertEqual(argv, providers._claude_command([], "fable"))
        self.assertEqual(argv[argv.index("--model") + 1], "claude-fable-5-2")
        self.assertEqual(argv[-2:], ["--tools", ""])
        self.assertEqual(providers.LABELS["fable"], "Claude Code")
        # An Opus answer is not accepted for a Fable request.
        self.plan({"claude": {"stdout": claude_result('{"a": 1}')}})
        with self.assertRaisesRegex(ValueError, "farklı bir model"):
            providers.ask("fable", "x", [PNG], self.cancel)

    def test_malformed_answers_are_rejected(self):
        for answer in ("Tamam, plan güzel!", "[1, 2]", '{"a": NaN}', '{"a": 1} ve devamı'):
            with self.subTest(answer=answer):
                self.plan({"claude": {"stdout": claude_result(answer)}})
                with self.assertRaisesRegex(ValueError, "JSON"):
                    providers.ask("claude", "x", [PNG], self.cancel)
        self.plan({"claude": {"stdout": "not json at all"}})
        with self.assertRaisesRegex(ValueError, "tamamlanamadı"):
            providers.ask("claude", "x", [PNG], self.cancel)


class CodexAskTests(FakeCli):
    def test_images_are_relative_files_and_prompt_is_stdin(self):
        self.plan(
            {
                "codex": {
                    "result": '{"tasarım": "açık mutfak"}',
                    "stderr": "OpenAI Codex\nmodel: gpt-6.3-astra\nsandbox: read-only\n",
                }
            }
        )
        prompt = "Çizimi değerlendir; ölçüleri değiştirme."
        result = providers.ask("codex", prompt, [PNG, PNG + b"b"], self.cancel)
        self.assertEqual(result, {"tasarım": "açık mutfak"})
        log = self.log("codex")
        argv = log["argv"]
        self.assertEqual(argv, providers._codex_command([], 2))
        self.assertEqual(argv[:3], ["exec", "-m", "gpt-6.3-astra"])
        self.assertEqual(argv[argv.index("--sandbox") + 1], "read-only")
        self.assertEqual(argv[argv.index("-c") + 1], 'web_search="disabled"')
        for flag in ("--ignore-user-config", "--ephemeral", "--skip-git-repo-check"):
            self.assertIn(flag, argv)
        disabled = [argv[i + 1] for i, value in enumerate(argv) if value == "--disable"]
        self.assertEqual(disabled, list(providers.CODEX_DISABLED))
        self.assertEqual(
            argv[-7:], ["-i", "image1.png", "-i", "image2.png", "-o", "result.txt", "-"]
        )
        self.assertEqual(log["stdin"], prompt)
        self.assertEqual(
            log["files"], {"image1.png": PNG.hex(), "image2.png": (PNG + b"b").hex()}
        )
        work = Path(log["cwd"]).resolve()
        self.assertFalse(work.is_relative_to(ROOT))
        self.assertFalse(work.exists())

    def test_reported_model_mismatch_is_refused(self):
        self.plan({"codex": {"result": '{"a": 1}', "stderr": "model: gpt-5\n"}})
        with self.assertRaisesRegex(ValueError, "farklı bir model"):
            providers.ask("codex", "x", [PNG], self.cancel)

    def test_failures_map_to_safe_messages(self):
        cases = {
            "You've hit your usage limit. Upgrade to Plus.": "kredi",
            "Error: 401 Unauthorized token=abc123": "oturumu açık değil",
            "The model `gpt-6.3-astra` does not exist or you do not have access": "modelini",
            "something odd happened at /home/gizli": "çıkış kodu 1",
        }
        for stderr, expected in cases.items():
            with self.subTest(stderr=stderr):
                self.plan({"codex": {"stderr": stderr, "code": 1}})
                with self.assertRaises(ValueError) as caught:
                    providers.ask("codex", "x", [PNG], self.cancel)
                self.assertIn(expected, str(caught.exception))
                self.assertNotIn("abc123", str(caught.exception))
                self.assertNotIn("gizli", str(caught.exception))

    def test_missing_result_file_fails(self):
        self.plan({"codex": {"stdout": '{"a": 1}'}})
        with self.assertRaisesRegex(ValueError, "Codex"):
            providers.ask("codex", "x", [PNG], self.cancel)


class ControlTests(FakeCli):
    def test_timeout_stops_the_process(self):
        self.plan({"claude": {"sleep": 30}})
        started = time.monotonic()
        with patch.object(providers, "ASK_TIMEOUT", 1):
            with self.assertRaisesRegex(ValueError, "1 saniye içinde yanıt vermedi"):
                providers.ask("claude", "x", [PNG], self.cancel)
        self.assertLess(time.monotonic() - started, 20)

    def test_cancellation_stops_the_process(self):
        self.plan({"codex": {"sleep": 30, "result": '{"a": 1}'}})
        timer = threading.Timer(0.5, self.cancel.set)
        timer.start()
        self.addCleanup(timer.cancel)
        started = time.monotonic()
        with self.assertRaisesRegex(ValueError, "iptal"):
            providers.ask("codex", "x", [PNG], self.cancel)
        self.assertLess(time.monotonic() - started, 20)

    def test_already_cancelled_request_starts_nothing(self):
        self.cancel.set()
        with self.assertRaisesRegex(ValueError, "iptal"):
            providers.ask("claude", "x", [PNG], self.cancel)
        self.command.assert_not_called()
        self.assertIsNone(self.log("claude"))

    def test_output_is_bounded(self):
        self.plan({"claude": {"bulk": 50_000, "sleep": 30}})
        started = time.monotonic()
        with patch.object(providers, "OUTPUT_LIMIT", 1000):
            with self.assertRaisesRegex(ValueError, "çok büyük"):
                providers.ask("claude", "x", [PNG], self.cancel)
        self.assertLess(time.monotonic() - started, 20)

    def test_invalid_requests_start_nothing(self):
        cases = [
            ("gemini", "x", [PNG]),
            ("claude", "", [PNG]),
            ("claude", "x" * (providers.MAX_PROMPT + 1), [PNG]),
            ("claude", "x", [b"\xff\xd8\xff\xe0 jpeg with exif"]),
            ("codex", "x", ["not bytes"]),
            ("codex", "x", [PNG] * (providers.MAX_IMAGES + 1)),
            ("codex", "x", (PNG,)),
        ]
        for provider, prompt, images in cases:
            with self.subTest(provider=provider, images=len(images)):
                with self.assertRaises(ValueError):
                    providers.ask(provider, prompt, images, self.cancel)
        self.command.assert_not_called()

    def test_missing_cli(self):
        self.command.side_effect = lambda name: None
        with self.assertRaisesRegex(ValueError, "Codex kurulu değil"):
            providers.ask("codex", "x", [PNG], self.cancel)


class StatusTests(FakeCli):
    def test_connected_without_account_details(self):
        account = {"loggedIn": True, "email": "gizli@example.com", "orgName": "Gizli A.Ş."}
        self.plan(
            {
                "claude": {"stdout": json.dumps(account)},
                "codex": {"stderr": "Logged in using ChatGPT\n"},
            }
        )
        result = providers.status()
        self.assertEqual(set(result), {"claude", "codex", "fable"})
        for name, model in (
            ("claude", "claude-opus-5-5"),
            ("codex", "gpt-6.3-astra"),
            ("fable", "claude-fable-5-2"),
        ):
            entry = result[name]
            self.assertEqual(set(entry), {"installed", "connected", "model", "message"})
            self.assertEqual(entry["model"], model)
            self.assertIs(entry["installed"], True)
            self.assertIs(entry["connected"], True)
            self.assertIn("açık", entry["message"])
        self.assertNotIn("gizli", json.dumps(result, ensure_ascii=False).lower())
        self.assertIn("claude-fable-5-2", result["fable"]["message"])
        self.assertNotIn("claude-opus-5-5", result["fable"]["message"])
        self.assertEqual(self.log("claude")["argv"], ["auth", "status", "--json"])
        self.assertEqual(self.log("codex")["argv"], ["login", "status"])

    def test_logged_out_and_unknown(self):
        self.plan(
            {
                "claude": {"stdout": '{"loggedIn": false}', "code": 1},
                "codex": {"stderr": "Not logged in\n", "code": 1},
            }
        )
        result = providers.status()
        for name in ("claude", "codex"):
            self.assertIs(result[name]["installed"], True)
            self.assertIs(result[name]["connected"], False)
            self.assertIn("kapalı", result[name]["message"])
        self.plan({"claude": {"stdout": "???"}, "codex": {"code": 2}})
        result = providers.status()
        for name in ("claude", "codex"):
            self.assertIs(result[name]["connected"], False)
            self.assertIn("doğrulanamadı", result[name]["message"])

    def test_slow_status_is_bounded(self):
        self.plan({"claude": {"sleep": 30}, "codex": {"sleep": 30}})
        started = time.monotonic()
        with patch.object(providers, "STATUS_TIMEOUT", 1):
            result = providers.status()
        self.assertLess(time.monotonic() - started, 20)
        self.assertIs(result["claude"]["connected"], False)
        self.assertIs(result["codex"]["connected"], False)

    def test_not_installed(self):
        self.command.side_effect = lambda name: None
        result = providers.status()
        for name in ("claude", "codex"):
            self.assertEqual(
                result[name],
                {
                    "installed": False,
                    "connected": False,
                    "model": providers.MODELS[name],
                    "message": providers._missing(name),
                },
            )


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.npm = self.base / "Npm Klasörü ğüş"
        self.npm.mkdir()
        self.found = {}
        self.enterContext(
            patch.object(providers.shutil, "which", side_effect=lambda n: self.found.get(n))
        )
        self.enterContext(patch.object(providers.Path, "home", return_value=self.base / "home"))
        # Hermetic on a Mac or Linux machine that has the real CLIs installed.
        self.enterContext(patch.object(providers, "_POSIX_SYSTEM_DIRS", ()))

    def touch(self, relative):
        path = self.npm / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
        return path

    def test_claude_shim_prefers_native_executable(self):
        self.found["claude"] = str(self.touch("claude.cmd"))
        native = self.touch("node_modules/@anthropic-ai/claude-code/bin/claude.exe")
        self.touch("node_modules/@anthropic-ai/claude-code/cli.js")
        self.assertEqual(providers._command("claude"), [str(native)])

    def test_shim_uses_node_and_script(self):
        self.found["codex"] = str(self.touch("codex.CMD"))
        script = self.touch("node_modules/@openai/codex/bin/codex.js")
        node = self.touch("node.exe")
        self.assertEqual(providers._command("codex"), [str(node), str(script)])
        node.unlink()
        system_node = self.base / "node" / "node.exe"
        self.found["node"] = str(system_node)
        self.assertEqual(providers._command("codex"), [str(system_node), str(script)])

    def test_shim_without_known_layout_is_used_directly(self):
        shim = self.touch("codex.cmd")
        self.found["codex"] = str(shim)
        self.assertEqual(providers._command("codex"), [str(shim)])

    def test_plain_executable_and_native_installer(self):
        program = self.touch("claude")
        self.found["claude"] = str(program)
        self.assertEqual(providers._command("claude"), [str(program)])
        del self.found["claude"]
        self.assertIsNone(providers._command("claude"))
        self.assertIsNone(providers._command("codex"))
        local = self.base / "home" / ".local" / "bin" / "claude.exe"
        local.parent.mkdir(parents=True)
        local.touch()
        self.assertEqual(providers._command("claude"), [str(local)])


class FakeProcess:
    def __init__(self, code=None):
        self.code = code

    def poll(self):
        return self.code

    def wait(self, timeout=None):
        if self.code is None:
            raise subprocess.TimeoutExpired("cli", timeout)
        return self.code


class WindowsLoginTests(unittest.TestCase):
    """The console path; os.name is patched so it is covered on every system."""

    OPENED = {"window": True, "command": None}

    def setUp(self):
        tempfile.gettempdir()  # resolved before os.name changes
        self.enterContext(patch.object(providers.os, "name", "nt"))
        self.enterContext(patch.dict(providers._LOGINS, clear=True))
        self.enterContext(
            patch.object(providers, "_command", side_effect=lambda name: [f"{name}-bin"])
        )
        self.popen = self.enterContext(
            patch.object(providers.subprocess, "Popen", return_value=FakeProcess())
        )

    def test_starts_official_login_in_visible_terminal_once(self):
        self.assertEqual(providers.login("claude"), self.OPENED)
        self.assertEqual(providers.login("claude"), self.OPENED)
        self.popen.assert_called_once()
        args, options = self.popen.call_args
        self.assertEqual(args[0], ["claude-bin", "auth", "login"])
        self.assertNotIn("stdout", options)
        self.assertEqual(
            options["creationflags"], getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
        )
        providers.login("codex")
        self.assertEqual(self.popen.call_args[0][0], ["codex-bin", "login"])

    def test_failures_raise(self):
        self.popen.return_value = FakeProcess(1)
        with self.assertRaisesRegex(ValueError, "Codex girişi başlatılamadı"):
            providers.login("codex")
        self.popen.side_effect = OSError("gizli yol")
        with self.assertRaises(ValueError) as caught:
            providers.login("claude")
        self.assertNotIn("gizli", str(caught.exception))
        with self.assertRaises(ValueError):
            providers.login("other")

    def test_quick_success_and_missing_cli(self):
        self.popen.return_value = FakeProcess(0)
        self.assertEqual(providers.login("codex"), self.OPENED)
        providers._command.side_effect = lambda name: None
        with self.assertRaisesRegex(ValueError, "kurulu değil"):
            providers.login("claude")


@unittest.skipIf(os.name == "nt", "macOS and Linux terminals")
class PosixLoginTests(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(tempfile, "tempdir", str(self.temp)))
        self.enterContext(patch.dict(providers._LOGINS, clear=True))
        self.enterContext(patch.dict(os.environ))
        for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "DISPLAY", "WAYLAND_DISPLAY"):
            os.environ.pop(name, None)
        self.cli = ["/opt/with space/claude"]
        self.enterContext(patch.object(providers, "_command", side_effect=lambda name: self.cli))

    def popen(self, *results):
        """Fake terminals; one given as (process, True) runs the script, which removes itself."""
        waiting = list(results)
        self.text = None

        def start(arguments, **options):
            process, runs = waiting.pop(0)
            if runs:
                script = Path(arguments[-1])
                self.mode = script.stat().st_mode & 0o777
                self.text = script.read_text(encoding="utf-8")
                script.unlink()
            return process

        return self.enterContext(patch.object(providers.subprocess, "Popen", side_effect=start))

    def scripts(self):
        return list(self.temp.glob("planfilm-login-*"))

    def test_macos_opens_terminal_with_a_private_script(self):
        popen = self.popen((FakeProcess(0), True))
        with patch.object(providers.sys, "platform", "darwin"):
            result = providers.login("fable")
        self.assertEqual(
            result, {"window": True, "command": "'/opt/with space/claude' auth login"}
        )
        self.assertEqual(popen.call_args[0][0][:-1], ["/usr/bin/open", "-a", "Terminal"])
        self.assertTrue(popen.call_args[0][0][-1].endswith(".command"))
        self.assertEqual(self.mode, 0o700)
        self.assertIn(result["command"] + "\n", self.text)

    def test_command_is_returned_when_no_window_opens(self):
        self.popen((FakeProcess(1), False))
        with patch.object(providers.sys, "platform", "darwin"):
            result = providers.login("codex")
        self.assertEqual(result, {"window": False, "command": "'/opt/with space/claude' login"})
        self.assertEqual(self.scripts(), [])

    def test_a_window_that_never_runs_the_script_is_not_reported_as_open(self):
        os.environ["DISPLAY"] = ":0"
        for platform in ("darwin", "linux"):
            with (
                self.subTest(platform=platform),
                patch.object(providers.sys, "platform", platform),
                patch.object(providers, "_which", side_effect=lambda name: f"/usr/bin/{name}"),
                patch.object(providers, "LOGIN_START", 0.2),
            ):
                popen = self.popen((FakeProcess(0), False))
                result = providers.login("claude")
                self.assertFalse(result["window"])
                self.assertIn("auth login", result["command"])
                popen.assert_called_once()
                self.assertEqual(self.scripts(), [])

    def test_linux_without_a_display_starts_nothing(self):
        popen = self.popen()
        with patch.object(providers.sys, "platform", "linux"):
            self.assertFalse(providers.login("claude")["window"])
        popen.assert_not_called()
        self.assertEqual(self.scripts(), [])

    def test_linux_tries_the_next_terminal_and_opens_one_window(self):
        os.environ["DISPLAY"] = ":0"
        found = {"konsole": "/usr/bin/konsole", "xterm": "/usr/bin/xterm"}
        popen = self.popen((FakeProcess(1), False), (FakeProcess(), True))
        with (
            patch.object(providers.sys, "platform", "linux"),
            patch.object(providers, "_which", side_effect=found.get),
        ):
            self.assertTrue(providers.login("claude")["window"])
            self.assertTrue(providers.login("claude")["window"])
        self.assertEqual(
            [call[0][0][:-1] for call in popen.call_args_list],
            [[path, "-e", "/bin/sh"] for path in found.values()],
        )

    def test_script_runs_the_cli_with_its_own_settings_folder_and_removes_itself(self):
        log = self.temp / "log.txt"
        cli = self.temp / "fake cli"
        cli.write_text(
            f'#!/bin/sh\necho "$CLAUDE_CONFIG_DIR|$*" > "{log}"\nexit 1\n', encoding="utf-8"
        )
        cli.chmod(0o700)
        self.cli = [str(cli)]
        os.environ["CLAUDE_CONFIG_DIR"] = "/tmp/it's mine"
        # A bare shell stands in for the terminal window and does not pass the variable on.
        shell = lambda script: [["/usr/bin/env", "-u", "CLAUDE_CONFIG_DIR", "/bin/sh", script]]
        with patch.object(providers, "_terminals", side_effect=shell):
            self.assertTrue(providers.login("claude")["window"])
        providers._LOGINS["claude"].wait(timeout=10)
        self.assertEqual(log.read_text(encoding="utf-8"), "/tmp/it's mine|auth login\n")
        self.assertEqual(self.scripts(), [])


class ParsingTests(unittest.TestCase):
    def test_json_object_tolerates_fence_and_preamble_only(self):
        parse = providers._json_object
        self.assertEqual(parse('Sonuç:\n{"a": [1, 2]}', "X"), {"a": [1, 2]})
        self.assertEqual(parse('```\n{"a": 1}\n```', "X"), {"a": 1})
        for text in ("", "{}{}", '{"a": Infinity}', "```json\n[]\n```"):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    parse(text, "X")


class InterruptingEvent(threading.Event):
    """Behaves like an unset event for a few polls, then acts like Ctrl+C in the waiter."""

    def __init__(self, polls):
        super().__init__()
        self.polls = polls

    def is_set(self):
        self.polls -= 1
        if self.polls < 0:
            raise KeyboardInterrupt
        return False


class TransportTests(FakeCli):
    def test_stderr_flood_is_refused(self):
        self.plan({"codex": {"stderr": "e" * 5000, "result": '{"a": 1}'}})
        with patch.object(providers, "OUTPUT_LIMIT", 1000):
            with self.assertRaisesRegex(ValueError, "Codex yanıtı çok büyük"):
                providers.ask("codex", "x", [PNG], self.cancel)

    def test_interrupt_kills_child_and_propagates(self):
        self.plan({"claude": {"sleep": 30}})
        started = time.monotonic()
        with self.assertRaises(KeyboardInterrupt):
            providers.ask("claude", "x", [PNG], InterruptingEvent(20))
        self.assertLess(time.monotonic() - started, 8)
        self.assertIsNotNone(self.log("claude"))

    def test_ide_markers_dropped_but_parent_restrictions_maintained(self):
        markers = {
            "CLAUDE_CODE_SSE_PORT": "4242",
            "ENABLE_IDE_INTEGRATION": "1",
        }
        policies = {
            "CLAUDECODE": "1",
            "CLAUDE_CODE_ENTRYPOINT": "cli",
            "CODEX_SANDBOX": "seatbelt",
            "CODEX_SANDBOX_NETWORK_DISABLED": "1",
        }
        with patch.dict(os.environ, {**markers, **policies, "PLANFILM_KEEP": "yes"}):
            environment = providers._environment()
        for key in markers:
            self.assertNotIn(key, environment)
        for key in policies:
            self.assertEqual(environment[key], policies[key])
        self.assertEqual(environment["PLANFILM_KEEP"], "yes")
        self.assertEqual(environment["NO_COLOR"], "1")
        self.assertEqual(environment["FAKE_PLAN"], str(self.plan_path))


class SinkTests(unittest.TestCase):
    def test_small_chunks_arrive_while_pipe_stays_open(self):
        read_end, write_end = os.pipe()
        reader = open(read_end, "rb")
        try:
            sink = providers._Sink(reader, 1000)
            os.write(write_end, b"a" * 100)
            deadline = time.monotonic() + 5
            while sink.total < 100 and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertEqual(sink.total, 100)
            self.assertTrue(sink.thread.is_alive())
            os.write(write_end, b"b" * 1000)
            deadline = time.monotonic() + 5
            while not sink.overflow and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(sink.overflow)
        finally:
            os.close(write_end)
            sink.thread.join(timeout=5)
            reader.close()
        self.assertFalse(sink.thread.is_alive())
        self.assertEqual(sink.text(), "a" * 100 + "b" * 900)

    def test_head_and_tail_are_kept_with_bounded_memory(self):
        data = b"model: gpt-6.3-astra\n" + b"." * 100_000 + b"\nError: 401 Unauthorized"
        sink = providers._Sink(io.BytesIO(data), 30, tail=24)
        sink.thread.join(timeout=5)
        self.assertEqual(sink.total, len(data))
        self.assertEqual(len(sink.head), 30)
        self.assertEqual(len(sink.tail), 24)
        text = sink.text()
        self.assertTrue(text.startswith("model: gpt-6.3-astra"))
        self.assertTrue(text.endswith("Error: 401 Unauthorized"))


class ValidateTests(FakeCli):
    def test_only_a_verified_session_may_start(self):
        self.plan({"claude": {"stdout": '{"loggedIn": true}'}})
        self.assertIsNone(providers.validate("claude"))
        self.plan({"claude": {"stdout": '{"loggedIn": false}', "code": 1}})
        with self.assertRaisesRegex(ValueError, "kapalı"):
            providers.validate("claude")
        self.plan({"codex": {"stderr": "unexpected", "code": 3}})
        with self.assertRaisesRegex(ValueError, "doğrulanamadı"):
            providers.validate("codex")
        with self.assertRaises(ValueError):
            providers.validate("gemini")
        self.command.side_effect = lambda name: None
        with self.assertRaisesRegex(ValueError, "kurulu değil"):
            providers.validate("codex")


class WhichTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.folder = self.base / "Program Klasörü"
        self.folder.mkdir()
        self.name = "claude.exe" if os.name == "nt" else "claude"
        self.found = {}
        self.enterContext(
            patch.object(providers.shutil, "which", side_effect=lambda n: self.found.get(n))
        )
        self.enterContext(patch.object(providers.Path, "home", return_value=self.base / "home"))
        # Hermetic on a Mac or Linux machine that has the real CLIs installed.
        self.enterContext(patch.object(providers, "_POSIX_SYSTEM_DIRS", ()))
        self.enterContext(
            patch.dict(os.environ, PATH=os.pathsep.join(["relative-bin", str(self.folder)]))
        )
        if os.name == "nt":
            self.enterContext(patch.dict(os.environ, PATHEXT=".com;.exe"))

    def test_current_directory_hit_is_replaced_by_absolute_path_entry(self):
        self.found["claude"] = os.path.join(".", self.name)
        self.assertIsNone(providers._command("claude"))
        program = self.folder / self.name
        program.touch()
        program.chmod(0o755)
        self.assertEqual(providers._command("claude"), [str(program)])

    def test_absolute_and_missing_results_are_unchanged(self):
        absolute = str(self.base / self.name)
        self.found["codex"] = absolute
        self.assertEqual(providers._which("codex"), absolute)
        (self.folder / self.name).touch()
        self.assertIsNone(providers._which("node"))


if __name__ == "__main__":
    unittest.main()
