"""Pure helpers of install.py, without creating a venv, starting Blender or using the network."""

import io
import json
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import install  # noqa: E402


class VersionAndPathTests(unittest.TestCase):
    def test_version_gate(self):
        self.assertTrue(install.version_ok((3, 11, 0)))
        self.assertTrue(install.version_ok((3, 14, 5, "final", 0)))
        self.assertFalse(install.version_ok((3, 10, 12)))
        self.assertFalse(install.version_ok((2, 7, 18)))

    def test_venv_python_per_os(self):
        root = Path("project")
        self.assertEqual(install.venv_python(root, "nt"), root / ".venv" / "Scripts" / "python.exe")
        self.assertEqual(install.venv_python(root, "posix"), root / ".venv" / "bin" / "python")

    def test_record_path_is_per_port(self):
        self.assertEqual(install.record_path("r", 8871), Path("r") / "local" / "studio-8871.json")
        self.assertNotEqual(install.record_path("r", 8848), install.record_path("r", 8871))

    def test_check_children_write_no_bytecode(self):
        self.assertEqual(install.check_cmd("py", "-m", "planfilm", "doctor")[:2], ["py", "-B"])
        self.assertEqual(install.CHECK_ENV, {"PYTHONDONTWRITEBYTECODE": "1"})

    def test_python_version_text(self):
        self.assertEqual(install.parse_python_version("3.12.4\n"), (3, 12))
        self.assertIsNone(install.parse_python_version(""))

    def test_blender_version_line(self):
        self.assertEqual(install.parse_blender_version("Blender 4.5.14 LTS"), "4.5.14")
        self.assertEqual(install.parse_blender_version("Blender 5.0"), "5.0")
        self.assertIsNone(install.parse_blender_version("command not found"))


class CheckBlenderTests(unittest.TestCase):
    """engine.find_blender (through `planfilm doctor`) is the only search; install.py adds the version."""

    def check(self, doctor, version):
        warnings = []
        with mock.patch.object(install, "doctor", return_value=doctor), \
                mock.patch.object(install, "blender_version", return_value=version):
            return install.check_blender(Path("/v/python"), False, warnings), warnings

    def test_found_lts(self):
        info, warnings = self.check("/p/local/blender/blender", "4.5.18")
        self.assertEqual(info, {"found": True, "path": "/p/local/blender/blender", "version": "4.5.18"})
        self.assertEqual(warnings, [])

    def test_other_version_warns(self):
        info, warnings = self.check("/Applications/Blender.app/Contents/MacOS/Blender", "5.0.1")
        self.assertTrue(info["found"])
        self.assertIn("only Blender 4.5 LTS is tested", warnings[0])

    def test_missing_gives_hint(self):
        info, warnings = self.check(None, None)
        self.assertFalse(info["found"])
        self.assertEqual(info["install_hint"]["command"], "python install.py --blender")
        self.assertTrue(warnings)


class HintAndReportTests(unittest.TestCase):
    def test_install_hint_per_platform(self):
        win = install.install_hint("win32")
        self.assertEqual(win["command"], "python install.py --blender")
        self.assertEqual([o.get("command") for o in win["options"]][:2],
                         ["python install.py --blender", "winget install --id BlenderFoundation.Blender.LTS.4.5 -e --source winget"])
        self.assertIn("1.5 GB", win["options"][0]["note"])
        for platform in ("darwin", "linux"):
            hint = install.install_hint(platform)
            self.assertEqual(hint["options"][0]["command"], "python install.py --blender")
            self.assertNotIn("winget", json.dumps(hint))
            self.assertEqual(hint["options"][-1], {"manual": hint["manual"]})
            self.assertEqual(hint["url"], "https://www.blender.org/download/lts/4-5/")
            self.assertIn("local/blender-path.txt", hint["manual"])
            self.assertIn("PLANFILM_BLENDER", hint["manual"])

    def test_next_step_offers_the_blender_download(self):
        steps = dict(python="3.12.4", venv=".venv", packages="ok", blender={"found": False})
        self.assertTrue(any("python install.py --blender" in s for s in install.build_report(steps, [])["next"]))
        steps["blender"] = {"found": True, "path": "/b/blender", "version": "4.5.14"}
        self.assertFalse(any("--blender" in s for s in install.build_report(steps, [])["next"]))

    def test_foreground_report_says_closing_the_window_stops(self):
        steps = dict(python="3.12.4", venv=".venv", packages="ok", blender={"found": True},
                     studio={"running": False, "foreground": True, "url": "http://127.0.0.1:8848/", "pid": None})
        text = " ".join(install.build_report(steps, [])["next"])
        self.assertIn("pencereyi kapatınca", text)
        self.assertNotIn("--stop", text)

    def test_report_shape(self):
        steps = dict(
            python="3.12.4", venv=".venv", packages="ok", materials="builtin",
            blender={"found": False, "install_hint": install.install_hint("linux")},
            studio={"running": True, "reused": False, "url": "http://127.0.0.1:8848/", "pid": 7, "log": "local/studio.log"},
        )
        report = install.build_report(steps, ["w"])
        self.assertEqual(
            list(report),
            ["ok", "python", "venv", "packages", "blender", "materials", "film_pack", "studio", "warnings",
             "next"],
        )
        self.assertTrue(report["ok"])
        self.assertTrue(2 <= len(report["next"]) <= 4)
        self.assertTrue(any("install.py --stop" in s for s in report["next"]))
        self.assertTrue(any("Blender" in s for s in report["next"]))
        json.dumps(report)

    def test_failed_report_has_error(self):
        report = install.build_report({"python": "3.12.4"}, [], error="pip failed")
        self.assertFalse(report["ok"])
        self.assertEqual(report["error"], "pip failed")
        self.assertTrue(report["next"])


class StopDecisionTests(unittest.TestCase):
    TOKEN = "6d869901fdbf46e181816d700ae6e472"
    RECORD = {"pid": 42, "port": 8871, "instance": TOKEN, "started": "2026-12-21T00:00:00Z",
              "created": "Mon Dec 21 00:00:00 2026"}
    OURS = ["/x/.venv/bin/python", "-m", "planfilm", "studio", "--port", "8871", "--instance", TOKEN]

    def decide(self, record, probe, argv, started="Mon Dec 21 00:00:00 2026"):
        return install.stop_decision(record, probe, argv, 8871, started)

    def test_no_record(self):
        self.assertEqual(self.decide(None, ("planfilm", {"instance": self.TOKEN}), self.OURS), install.NO_RECORD)

    def test_live_same_instance_is_killed(self):
        self.assertEqual(self.decide(self.RECORD, ("planfilm", {"instance": self.TOKEN}), self.OURS), install.KILL)

    def test_live_same_instance_but_pid_reused(self):
        self.assertEqual(self.decide(self.RECORD, ("planfilm", {"instance": self.TOKEN}), ["notepad.exe"]),
                         install.FOREIGN_PID)
        self.assertEqual(self.decide(self.RECORD, ("planfilm", {"instance": self.TOKEN}), None), install.FOREIGN_PID)

    def test_live_other_instance_or_no_app(self):
        self.assertEqual(self.decide(self.RECORD, ("planfilm", {"instance": "f" * 32}), self.OURS), install.FOREIGN)
        self.assertEqual(self.decide(self.RECORD, ("planfilm", {"instance": ""}), self.OURS), install.FOREIGN)
        self.assertEqual(self.decide(self.RECORD, ("other", None), self.OURS), install.FOREIGN)

    def test_down_with_matching_argv(self):
        self.assertEqual(self.decide(self.RECORD, ("down", None), self.OURS), install.KILL_STALE)
        # The token is the proof; an unreadable start time does not block the kill.
        self.assertEqual(self.decide(self.RECORD, ("down", None), self.OURS, ""), install.KILL_STALE)

    def test_unreadable_argv_is_no_proof(self):
        self.assertEqual(self.decide(self.RECORD, ("down", None), None), install.DROP_UNPROVEN)

    def test_same_second_pid_reuse_with_another_token(self):
        other = self.OURS[:-1] + ["f" * 32]
        self.assertEqual(self.decide(self.RECORD, ("down", None), other), install.DROP_STALE)

    def test_token_inside_a_longer_element_is_not_proof(self):
        base = self.OURS[:-2]
        for argv in (base + ["--instance", self.TOKEN + "ff"], base + ["--instance", "x" + self.TOKEN],
                     base + ["--instance=" + self.TOKEN], base + ["--instance " + self.TOKEN],
                     ["python", "-m", "planfilm", "studio", "--port", "88710", "--instance", self.TOKEN],
                     ["python", "-m", "planfilm.studio2", "--port", "8871", "--instance", self.TOKEN], []):
            self.assertEqual(self.decide(self.RECORD, ("down", None), argv), install.DROP_STALE, argv)

    def test_proc_cmdline_keeps_elements_with_spaces_whole(self):
        data = ("python\0-c\0-m planfilm studio --port 8871 --instance %s\0" % self.TOKEN).encode()
        argv = install.proc_argv(data)
        self.assertEqual(argv, ["python", "-c", "-m planfilm studio --port 8871 --instance " + self.TOKEN])
        self.assertEqual(self.decide(self.RECORD, ("down", None), argv), install.DROP_STALE)
        exact = install.proc_argv(b"\0".join(x.encode() for x in self.OURS) + b"\0")
        self.assertEqual(exact, self.OURS)
        self.assertEqual(install.proc_argv(b""), [])

    def test_start_time_differs(self):
        self.assertEqual(self.decide(self.RECORD, ("down", None), self.OURS, "Tue Dec 22 09:00:00 2026"),
                         install.DROP_UNPROVEN)

    def test_token_format(self):
        self.assertTrue(install.valid_record(self.RECORD, 8871))
        for token in ("", "abc", self.TOKEN.upper(), self.TOKEN + "0", self.TOKEN[:-1] + "g", " " + self.TOKEN[1:]):
            self.assertFalse(install.valid_record(dict(self.RECORD, instance=token), 8871), token)
            self.assertFalse(install.studio_argv_matches(self.OURS[:-1] + [token], 8871, token), token)

    def test_invalid_records_never_authorise_a_kill(self):
        missing = {k: v for k, v in self.RECORD.items() if k != "created"}
        cases = [missing, dict(self.RECORD, pid="42"), dict(self.RECORD, pid=True), dict(self.RECORD, port="8871"),
                 dict(self.RECORD, port=8848), dict(self.RECORD, instance=""), dict(self.RECORD, instance=7),
                 dict(self.RECORD, instance="abc"), dict(self.RECORD, created=None), {}]
        for record in cases:
            for probe in (("down", None), ("planfilm", {"instance": self.TOKEN})):
                self.assertEqual(self.decide(record, probe, self.OURS), install.DROP_INVALID, (record, probe))

    def test_ps_never_truncates(self):
        with mock.patch.object(install, "run", return_value=subprocess.CompletedProcess([], 0, stdout="x\n")) as run, \
                mock.patch.object(install.os, "name", "posix"):
            install.command_line(42)
            install.process_started(42)
        for call in run.call_args_list:
            self.assertEqual(call[0][0][:2], ["ps", "-ww"])

    def test_studio_launch_carries_the_token(self):
        log = Path(self.enterContext(tempfile.TemporaryDirectory())) / "studio.log"
        with mock.patch.object(install.subprocess, "Popen") as popen:
            install.start_studio(Path("/v/python"), 8871, None, log, self.TOKEN)
        self.assertTrue(install.studio_argv_matches([str(c) for c in popen.call_args[0][0]], 8871, self.TOKEN))


@unittest.skipUnless(sys.platform == "win32", "CommandLineToArgvW")
class WindowsArgvTests(unittest.TestCase):
    TOKEN = StopDecisionTests.TOKEN

    def test_quoting_rules_the_old_splitter_got_wrong(self):
        cases = {
            'x a"b c"d': ["x", "ab cd"],              # adjacent quoted pieces form one element
            '"C:\\p f\\py.exe" -m planfilm': ["C:\\p f\\py.exe", "-m", "planfilm"],
            'x "a\\"b"': ["x", 'a"b'],                 # backslash-escaped quote
            'x "--instance ' + "a" * 32 + '"': ["x", "--instance " + "a" * 32],
        }
        for cmdline, argv in cases.items():
            self.assertEqual(install.windows_argv(cmdline), argv, cmdline)
        self.assertEqual(install.windows_argv(""), [])

    def test_real_child_with_spaces_and_non_ascii(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())) / "örnek klasör ç"
        folder.mkdir()
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "-m", "planfilm", "studio",
                                  "--port", "8871", "--instance", self.TOKEN, "--workspace", str(folder)],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        argv = install.process_argv(child.pid)
        self.assertEqual(argv[1:], ["-c", "import time; time.sleep(60)", "-m", "planfilm", "studio", "--port", "8871",
                                    "--instance", self.TOKEN, "--workspace", str(folder)])
        self.assertTrue(install.studio_argv_matches(argv, 8871, self.TOKEN))
        record = dict(StopDecisionTests.RECORD, pid=child.pid)
        self.assertEqual(install.stop_decision(record, ("down", None), argv, 8871, ""), install.KILL_STALE)
        other = dict(record, instance="f" * 32)
        self.assertEqual(install.stop_decision(other, ("down", None), argv, 8871, ""), install.DROP_STALE)


class EmitTests(unittest.TestCase):
    def test_second_report_goes_to_stderr(self):
        out, err = io.StringIO(), io.StringIO()
        install.EMITTED[0] = False
        with mock.patch("sys.stdout", out), mock.patch("sys.stderr", err):
            install.emit({"ok": True})
            install.emit({"ok": False})
        self.assertEqual(out.getvalue().splitlines(), ['{"ok": true}'])
        self.assertIn('{"ok": false}', err.getvalue())


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        state = {"blender": None, "busy": False, "error": None}
        if self.path == "/api/state" and self.server.mode in ("planfilm", "no-app"):
            if self.server.mode == "planfilm":
                state.update(app="planfilm", instance="tok")
            body, code = json.dumps(state).encode(), 200
        else:
            body, code = b"<html>other</html>", 404 if self.server.mode == "planfilm" else 200
        self.server.hosts.append(self.headers.get("Host"))
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class ProbeTests(unittest.TestCase):
    def serve(self, mode):
        server = HTTPServer(("127.0.0.1", 0), Handler)
        server.mode, server.hosts = mode, []
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server, "http://127.0.0.1:%d/" % server.server_port

    def test_planfilm_answers(self):
        server, url = self.serve("planfilm")
        status, data = install.probe_state(url)
        self.assertEqual(status, "planfilm")
        self.assertEqual(data["instance"], "tok")
        self.assertEqual(server.hosts, ["127.0.0.1:%d" % server.server_port])

    def test_other_program_on_port(self):
        _server, url = self.serve("other")
        self.assertEqual(install.probe_state(url), ("other", None))

    def test_state_without_app_is_another_program(self):
        _server, url = self.serve("no-app")
        self.assertEqual(install.probe_state(url), ("other", None))

    def test_nothing_listening(self):
        # A bound socket that never listens: the port stays ours and connects are refused.
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(sock.close)
        sock.bind(("127.0.0.1", 0))
        url = "http://127.0.0.1:%d/" % sock.getsockname()[1]
        self.assertEqual(install.probe_state(url, timeout=1), ("down", None))


NOT_FOUND = {"found": False, "install_hint": {"command": "python install.py --blender"}}
FOUND = {"found": True, "path": "/p/local/blender/blender", "version": "4.5.14"}


class FetchResultTests(unittest.TestCase):
    def test_success_line(self):
        out = "progress\n" + json.dumps({"ok": True, "action": "installed", "version": "4.5.14", "executable": "x"})
        self.assertEqual(install.parse_fetch_result(0, out),
                         {"ok": True, "action": "installed", "error": None, "exit_code": 0})

    def test_failure_line_and_garbage(self):
        out = json.dumps({"ok": False, "error": "Not enough disk space"})
        self.assertEqual(install.parse_fetch_result(5, out),
                         {"ok": False, "action": None, "error": "Not enough disk space", "exit_code": 5})
        self.assertIn("code 4", install.parse_fetch_result(4, "Traceback ...")["error"])
        self.assertFalse(install.parse_fetch_result(0, json.dumps({"ok": False}))["ok"])

    def test_fetch_runs_the_contract_command_with_the_venv_python(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "tools").mkdir()
        (root / "tools" / "fetch_blender.py").touch()
        done = subprocess.CompletedProcess([], 5, stdout='{"ok": false, "error": "Not enough disk space"}\n')
        with mock.patch.object(install, "ROOT", root), \
                mock.patch.object(install, "run_streaming", return_value=done) as run, \
                mock.patch("sys.stderr", io.StringIO()):
            result = install.fetch_blender(Path("/v/python"))
        self.assertEqual(run.call_args[0][0], [Path("/v/python"), root / "tools" / "fetch_blender.py", "--install"])
        self.assertEqual(result["exit_code"], 5)
        self.assertFalse(result["ok"])


class BlenderStepTests(unittest.TestCase):
    def step(self, argv, checks, download=None, tty=False):
        args = install.parse_args(argv)
        warnings = []
        with mock.patch.object(install, "check_blender", side_effect=[dict(c) for c in checks]) as check, \
                mock.patch.object(install, "fetch_blender", return_value=download) as fetch, \
                mock.patch.object(install, "interactive", return_value=tty), \
                mock.patch("builtins.input", side_effect=AssertionError("input() must not be called")):
            info = install.blender_step(Path("/v/python"), args, warnings)
        return info, warnings, fetch, check

    def test_download_then_found(self):
        ok = {"ok": True, "action": "installed", "error": None, "exit_code": 0}
        info, warnings, fetch, check = self.step(["--blender"], [NOT_FOUND, FOUND], ok)
        fetch.assert_called_once()
        self.assertEqual(check.call_count, 2)
        self.assertTrue(info["found"])
        self.assertEqual(info["download"], ok)
        self.assertEqual(warnings, [])

    def test_failed_download_is_a_warning(self):
        bad = {"ok": False, "action": None, "error": "Not enough disk space", "exit_code": 5}
        info, warnings, _fetch, _check = self.step(["--blender"], [NOT_FOUND, NOT_FOUND], bad)
        self.assertFalse(info["found"])
        self.assertEqual(info["download"]["exit_code"], 5)
        self.assertTrue(any("exit 5" in w for w in warnings))

    def test_already_found_is_a_no_op(self):
        info, _warnings, fetch, check = self.step(["--blender"], [FOUND])
        fetch.assert_not_called()
        self.assertEqual(check.call_count, 1)
        self.assertNotIn("download", info)

    def test_check_never_downloads(self):
        _info, warnings, fetch, _check = self.step(["--check", "--blender"], [NOT_FOUND])
        fetch.assert_not_called()
        self.assertIn("--blender is ignored with --check.", warnings)

    def test_ask_without_a_terminal_never_prompts(self):
        _info, _warnings, fetch, _check = self.step(["--ask"], [NOT_FOUND], tty=False)
        fetch.assert_not_called()
        with mock.patch("builtins.input", side_effect=AssertionError("input() must not be called")):
            self.assertFalse(install.ask_blender())  # unittest's stdin is not a terminal either

    def test_ask_on_a_terminal_defaults_to_yes(self):
        ok = {"ok": True, "action": "installed", "error": None, "exit_code": 0}
        args = install.parse_args(["--ask"])
        for answer, fetched in (("", True), ("E", True), ("h", False)):
            with mock.patch.object(install, "check_blender", side_effect=[dict(NOT_FOUND), dict(FOUND)]), \
                    mock.patch.object(install, "fetch_blender", return_value=ok) as fetch, \
                    mock.patch.object(install, "interactive", return_value=True), \
                    mock.patch("builtins.input", return_value=answer), \
                    mock.patch("sys.stderr", io.StringIO()):
                install.blender_step(Path("/v/python"), args, [])
            self.assertEqual(fetch.called, fetched, answer)


class ForegroundTests(unittest.TestCase):
    def run_install(self, argv, probe):
        out, seen = io.StringIO(), {}

        class Proc:
            def wait(self):  # the report must already be on stdout while Studio runs
                seen["report"] = json.loads(out.getvalue().strip().splitlines()[-1])
                return 7

        def attached(cmd):
            seen["cmd"] = cmd
            self.assertEqual(out.getvalue(), "", "the report waits until the process exists")
            return Proc()

        with mock.patch.object(install, "ensure_venv", return_value=".venv"), \
                mock.patch.object(install, "ensure_packages", return_value="ok"), \
                mock.patch.object(install, "blender_step", return_value=dict(FOUND)), \
                mock.patch.object(install, "materials_state", return_value="builtin"), \
                mock.patch.object(install, "probe_state", return_value=probe), \
                mock.patch.object(install, "start_attached", side_effect=attached) as run, \
                mock.patch.object(install, "start_studio", side_effect=AssertionError("no detached start")), \
                mock.patch.object(install.webbrowser, "open") as browser, \
                mock.patch.object(install, "record_path", side_effect=AssertionError("no pid record")), \
                mock.patch("sys.stdout", out), mock.patch("sys.stderr", io.StringIO()):
            code = install.install(install.parse_args(argv))
        return code, out.getvalue(), seen, run, browser

    def test_json_line_comes_after_start_and_before_wait(self):
        code, text, seen, _run, _browser = self.run_install(["--foreground", "--no-open", "--port", "8871"], ("down", None))
        self.assertEqual(code, 7)
        self.assertEqual(len(text.strip().splitlines()), 1)
        report = seen["report"]
        self.assertTrue(report["ok"])
        self.assertEqual(report["studio"], {"running": False, "foreground": True,
                                            "url": "http://127.0.0.1:8871/", "pid": None})
        self.assertEqual(seen["cmd"][1:], ["-m", "planfilm", "studio", "--port", "8871"])

    def test_open_flag_reaches_studio(self):
        _code, _text, seen, _run, _browser = self.run_install(["--foreground"], ("down", None))
        self.assertEqual(seen["cmd"][-1], "--open")

    def test_running_planfilm_is_reused(self):
        code, text, _seen, run, browser = self.run_install(["--foreground"], ("planfilm", {"app": "planfilm"}))
        self.assertEqual(code, 0)
        run.assert_not_called()
        browser.assert_called_once_with("http://127.0.0.1:8848/")
        self.assertTrue(json.loads(text.strip().splitlines()[-1])["studio"]["reused"])


FOREGROUND_RUN = r"""
import sys
from unittest import mock
sys.path.insert(0, sys.argv[1])
import install
with mock.patch.object(install, "ensure_venv", return_value=".venv"), \
        mock.patch.object(install, "ensure_packages", return_value="ok"), \
        mock.patch.object(install, "blender_step", return_value={"found": True}), \
        mock.patch.object(install, "materials_state", return_value="builtin"), \
        mock.patch.object(install, "probe_state", return_value=("down", None)), \
        mock.patch.object(install, "foreground_cmd",
                          return_value=[sys.executable, "-c", "print('studio-stdout-line'); import sys; sys.exit(3)"]):
    sys.exit(install.main(["--foreground", "--no-open", "--port", "8871"]))
"""


FAILING_POPEN = FOREGROUND_RUN.replace(
    'mock.patch.object(install, "foreground_cmd",',
    'mock.patch.object(install.subprocess, "Popen", side_effect=OSError("boom")), \\\n'
    '        mock.patch.object(install, "foreground_cmd",')


class ForegroundProcessTests(unittest.TestCase):
    def test_failing_popen_still_gives_one_json_line(self):
        repo = str(Path(install.__file__).resolve().parent)
        result = subprocess.run([sys.executable, "-B", "-c", FAILING_POPEN, repo], capture_output=True,
                                text=True, encoding="utf-8", timeout=120, stdin=subprocess.DEVNULL)
        self.assertEqual(result.returncode, 4, result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), 1, result.stdout)
        report = json.loads(lines[0])
        self.assertFalse(report["ok"])
        self.assertIn("boom", report["error"])

    def test_stdout_is_exactly_one_json_line(self):
        repo = str(Path(install.__file__).resolve().parent)
        result = subprocess.run([sys.executable, "-B", "-c", FOREGROUND_RUN, repo], capture_output=True,
                                text=True, encoding="utf-8", timeout=120, stdin=subprocess.DEVNULL)
        self.assertEqual(result.returncode, 3, result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), 1, result.stdout)
        self.assertTrue(json.loads(lines[0])["studio"]["foreground"])
        self.assertIn("studio-stdout-line", result.stderr)


class CheckLeavesTreeAloneTests(unittest.TestCase):
    """--check in a copy of a minimal tree (install.py only, no .venv) writes nothing."""

    def test_tree_unchanged(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "tree"
        (root / "local").mkdir(parents=True)
        (root / "install.py").write_bytes(Path(install.__file__).read_bytes())
        (root / "local" / "keep.txt").write_text("x", encoding="utf-8")

        def snapshot():
            return sorted((str(p.relative_to(root)), p.stat().st_size, p.stat().st_mtime_ns)
                          for p in root.rglob("*"))

        before = snapshot()
        result = subprocess.run([sys.executable, "-B", str(root / "install.py"), "--check", "--port", "8872"],
                                cwd=str(root), capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(result.returncode, 3)
        self.assertEqual(report["venv"], "missing")
        self.assertEqual(snapshot(), before)


class CommandLineTests(unittest.TestCase):
    def test_bad_flag_prints_json_and_exits_64(self):
        script = Path(install.__file__).resolve()
        result = subprocess.run(
            [sys.executable, "-B", str(script), "--nope"], capture_output=True, text=True, timeout=60,
            stdin=subprocess.DEVNULL,
        )
        self.assertEqual(result.returncode, 64)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertFalse(report["ok"])
        self.assertIn("--nope", report["error"])


if __name__ == "__main__":
    unittest.main()
