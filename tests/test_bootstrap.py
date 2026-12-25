"""Offline checks of the launchers and one-line bootstrap scripts (no network, nothing run end to end)."""

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
POSIX_SCRIPTS = ("start.sh", "PlanFilm.command", "kur.sh")


def find_sh():
    found = shutil.which("sh")
    if found:
        return found
    git_sh = Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Git" / "bin" / "sh.exe"
    return str(git_sh) if git_sh.is_file() else None


class ScriptTextTests(unittest.TestCase):
    def test_posix_scripts_use_lf_and_a_shebang(self):
        for name in POSIX_SCRIPTS:
            data = (REPO / name).read_bytes()
            self.assertNotIn(b"\r", data, name)
            self.assertTrue(data.startswith(b"#!/bin/sh\n"), name)

    def test_cmd_launchers_use_crlf(self):
        for name in ("start.cmd", "avlu.cmd", "setup-mcp.cmd"):
            data = (REPO / name).read_bytes()
            self.assertEqual(data.count(b"\n"), data.count(b"\r\n"), name)

    def test_bootstrap_repo_is_one_obvious_line(self):
        for name in ("kur.sh", "kur.ps1"):
            text = (REPO / name).read_text(encoding="utf-8")
            self.assertEqual(len(re.findall(r'^\s*\$?REPO\s*=\s*"[^"]+/[^"]+"\s*$', text, re.M)), 1, name)
            self.assertIn("/releases/latest", text, name)
            self.assertNotIn("--branch main", text, name)

    def test_no_sudo_and_no_policy_change(self):
        kur_sh = (REPO / "kur.sh").read_text(encoding="utf-8")
        commands = [line for line in kur_sh.splitlines() if not line.lstrip().startswith(("#", "say"))]
        self.assertFalse(any(re.search(r"\bsudo\b", line) for line in commands))
        self.assertNotIn("Set-ExecutionPolicy", (REPO / "kur.ps1").read_text(encoding="utf-8"))

    def test_kur_ps1_is_ascii_for_powershell_5(self):
        (REPO / "kur.ps1").read_bytes().decode("ascii")

    def test_human_launchers_hand_over_to_install_py(self):
        for name in ("PlanFilm.command", "kur.sh"):
            self.assertIn("install.py --ask --foreground", (REPO / name).read_text(encoding="utf-8"), name)
        self.assertNotIn("--ask", (REPO / "start.sh").read_text(encoding="utf-8"))


@unittest.skipUnless(find_sh(), "no POSIX sh available")
class ShellSyntaxTests(unittest.TestCase):
    def test_sh_n(self):
        for name in POSIX_SCRIPTS:
            result = subprocess.run([find_sh(), "-n", str(REPO / name)], capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, name + ": " + result.stderr)


FAKES = {
    "git": r'''#!/bin/sh
echo "git $*" >> "$FAKE_LOG"
if [ -n "$REAL_GIT" ] && [ "$3" != remote ]; then exec "$REAL_GIT" "$@"; fi
case "$1" in
  clone) for last; do :; done; mkdir -p "$last/planfilm" "$last/.git"
         if [ -n "$FAKE_CLONE_FAIL" ]; then : > "$last/partial.pack"; exit 128; fi
         : > "$last/install.py"; : > "$last/.gitignore"; mkdir -p "$last/.github" ;;
  -C) shift 2
      case "$1" in
        remote) printf '%s\n' "${FAKE_ORIGIN:-https://github.com/furkancavlak/planfilm.git}" ;;
        status) if [ -n "$FAKE_DIRTY" ]; then echo " M install.py"; fi ;;
      esac ;;
esac
exit 0
''',
    "curl": r'''#!/bin/sh
echo "curl $*" >> "$FAKE_LOG"
case "$*" in
  *releases/latest) [ -n "$FAKE_OFFLINE" ] && exit 6
                    printf '%s' "${FAKE_LATEST-https://github.com/furkancavlak/planfilm/releases/tag/v1.2.3}" ;;
  *) echo archive-bytes ;;
esac
''',
    "tar": r'''#!/bin/sh
echo "tar $*" >> "$FAKE_LOG"
while read -r _; do :; done
dest=
while [ $# -gt 0 ]; do [ "$1" = -C ] && dest=$2; shift; done
mkdir -p "$dest/planfilm"; : > "$dest/install.py"
''',
    "python3": '#!/bin/sh\n[ "$1" = -c ] && exit 0\necho "python $*" >> "$FAKE_LOG"\nexit 0\n',
}
UTILS = ("sh", "ls", "mkdir", "mktemp", "dirname", "rmdir", "mv", "tr", "rm")


def posix(path):
    return str(path).replace("\\", "/")


class Releases:
    """A small upstream with v1.0.0, v1.0.1, v2.0.0-beta.1 and a newer main, reached through the real git."""

    def __init__(self, folder):
        self.git, self.path, self.clock = shutil.which("git"), folder / "upstream", 1_700_000_000
        self.path.mkdir()
        self.run("init", "--quiet", "--initial-branch=main")
        for name, tag in (("a", "v1.0.0"), ("b", "v1.0.1"), ("c", "v2.0.0-beta.1"), ("d", None)):
            self.commit(name, tag)
        self.env = {
            "REAL_GIT": posix(self.git), "REAL_PATH": os.environ["PATH"], "GIT_CONFIG_COUNT": "2",
            "GIT_CONFIG_KEY_0": f"url.{self.path.as_uri()}.insteadOf",
            "GIT_CONFIG_VALUE_0": "https://github.com/furkancavlak/planfilm.git",
            "GIT_CONFIG_KEY_1": "core.autocrlf", "GIT_CONFIG_VALUE_1": "false",
        }

    def run(self, *args, at=None):
        who = {f"GIT_{role}_{field}": value for role in ("AUTHOR", "COMMITTER")
               for field, value in (("NAME", "t"), ("EMAIL", "t@example.com"), ("DATE", f"{self.clock} +0000"))}
        unsigned = ("-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false")
        return subprocess.run([self.git, "-C", str(at or self.path), *unsigned, *args], check=True, capture_output=True,
                              text=True, timeout=60, env={**os.environ, **who}).stdout.strip()

    def commit(self, name, tag=None, at=None):
        at = at or self.path
        self.clock += 60
        (at / "planfilm").mkdir(exist_ok=True)
        (at / "planfilm" / "__init__.py").write_text(name, encoding="ascii")
        (at / "install.py").touch()
        (at / "start.cmd").write_bytes(b'@echo start-cmd>>"%FAKE_LOG%"\r\n')
        self.run("add", "-A", at=at)
        self.run("commit", "--quiet", "-m", name, at=at)
        if tag:
            self.run("tag", tag, at=at)

    def installed(self, target):
        return (target / "planfilm" / "__init__.py").read_text(encoding="ascii")


def latest(tag):
    return {"FAKE_LATEST": "https://github.com/furkancavlak/planfilm/releases" + (f"/tag/{tag}" if tag else "")}


class ReleaseTests:
    """What either installer does with a real clone. ``self.kur(**env)`` runs it, ``self.target()`` is the folder."""

    def setUp(self):
        super().setUp()
        if not shutil.which("git"):
            self.skipTest("git not found")
        self.prepare()
        self.up = Releases(self.home.parent)

    def expect(self, name, **env):
        result, _log = self.kur(**{**self.up.env, **env})
        said = result.stdout + result.stderr
        self.assertEqual(self.up.installed(self.target()), name, said)
        return said

    def test_latest_release_then_the_next_one(self):
        self.expect("a", **latest("v1.0.0"))
        self.expect("b", **latest("v1.0.1"))
        self.assertIn("v1.0.1", self.expect("b", **latest("v1.0.1")))

    def test_a_chosen_version_needs_no_lookup(self):
        self.expect("c", PLANFILM_VERSION="v2.0.0-beta.1", FAKE_OFFLINE="1")
        self.expect("c", **latest("v1.0.1"))  # a test release is not left without being asked
        self.expect("b", PLANFILM_VERSION="v1.0.1")
        self.expect("d", PLANFILM_VERSION="main")
        self.up.commit("e")
        self.expect("e", PLANFILM_VERSION="main")

    def test_an_older_install_of_main_moves_to_the_release_but_never_back(self):
        self.expect("d", PLANFILM_VERSION="main")
        self.expect("d", **latest("v1.0.1"))
        self.up.commit("e", "v2.0.0")
        self.expect("e", **latest("v2.0.0"))

    def test_an_install_made_before_releases_is_moved(self):
        # The former installer cloned the main branch itself.
        subprocess.run([self.up.git, "clone", "--quiet", "--depth", "1", "https://github.com/furkancavlak/planfilm.git",
                        str(self.target())], check=True, timeout=60, env={**os.environ, **self.up.env})
        self.up.commit("e", "v2.0.0")
        self.expect("e", **latest("v2.0.0"))

    def test_own_commits_and_a_missing_version_leave_the_install_alone(self):
        self.expect("a", **latest("v1.0.0"))
        self.expect("a", PLANFILM_VERSION="v9.9.9")
        self.expect("a", FAKE_OFFLINE="1")
        self.up.commit("mine", at=self.target())
        self.expect("mine", **latest("v1.0.1"))

    def test_nothing_is_written_without_a_version(self):
        for env in (latest(None), {"FAKE_OFFLINE": "1"}, {"PLANFILM_VERSION": "--upload-pack=x"},
                    {"PLANFILM_VERSION": "v9.9.9"}):
            with self.subTest(env=env):
                result, log = self.kur(**{**self.up.env, **env})
                self.assertFalse(self.target().exists(), result.stdout + result.stderr)
                self.assertEqual([p.name for p in self.home.iterdir() if p.name.startswith(".planfilm")], [])
                self.assertNotIn("start-cmd", log)
                self.assertNotIn("--branch main", log)


@unittest.skipUnless(find_sh(), "no POSIX sh available")
class KurShBase(unittest.TestCase):
    """kur.sh with a temporary HOME and fake git/curl/tar/python3 on a minimal PATH (no network)."""

    def setUp(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.home, self.bin, self.log = tmp / "home", tmp / "bin", tmp / "log.txt"
        self.home.mkdir()
        self.bin.mkdir()
        self.log.touch()
        if os.name == "nt":  # Git for Windows: usr/bin has the utilities but no git, curl or python
            self.sh = str(Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Git" / "usr" / "bin" / "sh.exe")
            if not Path(self.sh).is_file():
                self.skipTest("Git for Windows usr/bin/sh.exe not found")
            self.utils = str(Path(self.sh).parent)
        else:
            utils = tmp / "utils"
            utils.mkdir()
            for name in UTILS:
                found = shutil.which(name)
                if not found:
                    self.skipTest(name + " not found")
                os.symlink(found, utils / name)
            self.sh, self.utils = str(utils / "sh"), str(utils)

    def fakes(self, *names):
        for name in names:
            path = self.bin / name
            path.write_text(FAKES[name], encoding="utf-8", newline="\n")
            path.chmod(0o755)

    def kur(self, **env):
        full = {"PATH": str(self.bin) + os.pathsep + self.utils, "HOME": str(self.home),
                "FAKE_LOG": posix(self.log), "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
        full.update(env)
        result = subprocess.run([self.sh, posix(REPO / "kur.sh")], env=full, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        return result, self.log.read_text(encoding="utf-8")

    def target(self):
        return self.home / "PlanFilm"


class KurShBehaviourTests(KurShBase):
    def test_fresh_install_prefers_git(self):
        self.fakes("git", "curl", "tar", "python3")
        result, log = self.kur()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("git clone --depth 1 --branch v1.2.3 -c advice.detachedHead=false https://github.com/furkancavlak/planfilm.git", log)
        self.assertNotIn("archive", log)
        self.assertTrue((self.target() / "install.py").is_file())
        self.assertIn("python install.py --ask --foreground", log)

    def test_new_target_receives_the_whole_clone(self):
        self.fakes("git", "curl", "python3")
        result, _log = self.kur()
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in (".git", ".gitignore", ".github", "install.py", "planfilm"):
            self.assertTrue((self.target() / name).exists(), name)
        self.assertEqual([p.name for p in self.home.iterdir()], ["PlanFilm"])

    def test_existing_empty_target_is_kept_and_filled(self):
        self.fakes("git", "curl", "python3")
        self.target().mkdir()
        before = os.stat(self.target()).st_ino
        result, log = self.kur()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(os.stat(self.target()).st_ino, before, "the user's folder must not be replaced")
        for name in (".git", ".gitignore", ".github", "install.py", "planfilm"):
            self.assertTrue((self.target() / name).exists(), name)
        self.assertEqual([p.name for p in self.home.iterdir()], ["PlanFilm"], "staging folder removed")
        self.assertIn("python install.py --ask --foreground", log)

    def test_interrupted_clone_leaves_nothing_and_the_next_run_works(self):
        self.fakes("git", "curl", "python3")
        result, log = self.kur(FAKE_CLONE_FAIL="1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("git clone", log)
        self.assertEqual(list(self.home.iterdir()), [], "no target and no staging folder left")
        self.assertNotIn("python", log)
        result, log = self.kur()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.target() / "install.py").is_file())
        self.assertEqual([p.name for p in self.home.iterdir()], ["PlanFilm"])

    def test_archive_without_planfilm_is_discarded(self):
        self.fakes("curl", "python3")
        (self.bin / "tar").write_text('#!/bin/sh\nwhile read -r _; do :; done\nexit 0\n', encoding="utf-8", newline="\n")
        (self.bin / "tar").chmod(0o755)
        result, _log = self.kur()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_archive_of_main_when_chosen(self):
        self.fakes("curl", "tar", "python3")
        _result, log = self.kur(PLANFILM_VERSION="main")
        self.assertIn("/archive/refs/heads/main.tar.gz", log)
        self.assertNotIn("releases/latest", log)

    def test_git_without_curl_needs_a_chosen_version(self):
        self.fakes("git", "python3")
        result, log = self.kur()
        self.assertEqual((result.returncode, log), (1, ""))
        self.assertIn("PLANFILM_VERSION", result.stderr)

    def test_archive_when_git_is_missing(self):
        self.fakes("curl", "tar", "python3")
        result, log = self.kur()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("curl -fsSL https://github.com/furkancavlak/planfilm/archive/refs/tags/v1.2.3.tar.gz", log)
        self.assertIn("tar -xzf -", log)
        self.assertTrue((self.target() / "install.py").is_file())
        self.assertEqual([p.name for p in self.home.iterdir()], ["PlanFilm"], "no staging folder left behind")
        self.assertIn("python install.py --ask --foreground", log)

    def test_non_empty_foreign_folder_is_refused(self):
        self.fakes("git", "curl", "tar", "python3")
        self.target().mkdir()
        (self.target() / "notes.txt").write_text("mine", encoding="utf-8")
        result, log = self.kur()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(log, "")
        self.assertEqual([p.name for p in self.target().iterdir()], ["notes.txt"])

    def existing_clone(self):
        for sub in ("planfilm", ".git"):
            (self.target() / sub).mkdir(parents=True, exist_ok=True)
        (self.target() / "install.py").touch()

    def test_clone_of_another_repository_is_not_pulled(self):
        self.fakes("git", "curl", "python3")
        self.existing_clone()
        result, log = self.kur(FAKE_ORIGIN="https://github.com/someone/fork.git")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("remote get-url origin", log)
        self.assertNotIn("fetch", log)
        self.assertIn("python install.py --ask --foreground", log)

    def test_only_a_clean_clone_of_this_repository_is_updated(self):
        self.fakes("git", "curl", "python3")
        self.existing_clone()
        _result, log = self.kur(FAKE_ORIGIN="git@github.com:FurkanCavlak/planfilm.git")
        self.assertIn("fetch --quiet origin refs/tags/v1.2.3:refs/tags/v1.2.3", log)
        _result, log = self.kur(FAKE_ORIGIN="https://github.com/furkancavlak/planfilm", FAKE_DIRTY="1")
        self.assertEqual(log.count("fetch"), 1, "a dirty tree must not be updated")


class KurShReleaseTests(ReleaseTests, KurShBase):
    def prepare(self):
        self.fakes("git", "curl", "python3")


FAKE_GIT_CMD = r"""@echo off
echo git %*>>"%FAKE_LOG%"
if defined REAL_GIT if not "%3"=="remote" goto real
if "%1"=="clone" goto clone
if "%3"=="remote" echo %FAKE_ORIGIN%
exit /b 0
:real
set "PATH=%PATH%;%REAL_PATH%"
"%REAL_GIT%" %*
exit /b %errorlevel%
:clone
if not "%~2"=="" (
  shift
  goto clone
)
mkdir "%~1\planfilm"
if defined FAKE_CLONE_FAIL (
  type nul > "%~1\partial.pack"
  exit /b 128
)
type nul > "%~1\install.py"
type nul > "%~1\.gitignore"
mkdir "%~1\.git"
copy /y "%FAKE_START%" "%~1\start.cmd" >nul
exit /b 0
"""


# A function wins over the cmdlet of the same name, so no test asks GitHub for the latest release.
FAKE_WEB = """function Invoke-WebRequest {
  if ($env:FAKE_OFFLINE) { throw 'offline' }
  $page = if ($env:FAKE_LATEST) { $env:FAKE_LATEST } else { 'https://github.com/furkancavlak/planfilm/releases/tag/v1.2.3' }
  [pscustomobject]@{ BaseResponse = [pscustomobject]@{ ResponseUri = [Uri]$page } }
}
"""


@unittest.skipUnless(os.name == "nt" and shutil.which("powershell"), "kur.ps1 runs on Windows PowerShell")
class KurPs1Base(unittest.TestCase):
    """kur.ps1 run as `irm ... | iex` would run it, with a temp USERPROFILE and a fake git.cmd."""

    def setUp(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.home, self.bin, self.log = tmp / "home", tmp / "bin", tmp / "log.txt"
        self.home.mkdir()
        self.bin.mkdir()
        self.log.touch()
        (self.bin / "git.cmd").write_text(FAKE_GIT_CMD.replace("\n", "\r\n"), encoding="ascii", newline="")
        self.start = tmp / "start.cmd"
        self.start.write_text('@echo start-cmd %*>>"%FAKE_LOG%"\r\n', encoding="ascii", newline="")

    def kur(self, **env):
        system32 = str(Path(os.environ.get("SYSTEMROOT", "C:/Windows")) / "System32")
        full = {k: v for k, v in os.environ.items() if k.upper() not in ("PATH", "PLANFILM_DIR", "HOME")}
        full.update(PATH=str(self.bin) + ";" + system32, USERPROFILE=str(self.home), FAKE_LOG=str(self.log),
                    FAKE_START=str(self.start), FAKE_ORIGIN="https://github.com/furkancavlak/planfilm.git",
                    KUR_PS1=str(REPO / "kur.ps1"))
        full.update(env)
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             FAKE_WEB + "Get-Content -Raw -LiteralPath $env:KUR_PS1 | Invoke-Expression"],
            env=full, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=120,
        )
        return result, self.log.read_text(encoding="ascii", errors="replace")

    def target(self):
        return self.home / "PlanFilm"

    def entries(self):  # PowerShell itself creates AppData under USERPROFILE
        return [p.name for p in self.home.iterdir() if p.name != "AppData"]


class KurPs1BehaviourTests(KurPs1Base):
    def test_fresh_install_clones_via_staging_and_runs_start_cmd(self):
        result, log = self.kur()
        self.assertIn("git clone --depth 1 --branch v1.2.3 -c advice.detachedHead=false https://github.com/furkancavlak/planfilm.git", log)
        self.assertTrue((self.target() / "install.py").is_file(), result.stdout + result.stderr)
        self.assertEqual(self.entries(), ["PlanFilm"])
        self.assertIn("start-cmd", log)

    def test_existing_empty_target_is_kept_and_filled(self):
        self.target().mkdir()
        before = os.stat(self.target()).st_ino
        result, log = self.kur()
        self.assertEqual(os.stat(self.target()).st_ino, before, result.stdout + result.stderr)
        for name in (".git", ".gitignore", "install.py", "planfilm", "start.cmd"):
            self.assertTrue((self.target() / name).exists(), name)
        self.assertEqual(self.entries(), ["PlanFilm"])
        self.assertIn("start-cmd", log)

    def test_interrupted_clone_leaves_nothing(self):
        result, log = self.kur(FAKE_CLONE_FAIL="1")
        self.assertIn("git clone", log)
        self.assertEqual(self.entries(), [], result.stdout + result.stderr)
        self.assertNotIn("start-cmd", log)
        _result, log = self.kur()
        self.assertTrue((self.target() / "install.py").is_file())

    def test_non_empty_foreign_folder_is_refused(self):
        self.target().mkdir()
        (self.target() / "notes.txt").write_text("mine", encoding="utf-8")
        _result, log = self.kur()
        self.assertEqual(log, "")
        self.assertEqual([p.name for p in self.target().iterdir()], ["notes.txt"])

    def test_clone_of_another_repository_is_not_pulled(self):
        for sub in ("planfilm", ".git"):
            (self.target() / sub).mkdir(parents=True)
        (self.target() / "install.py").touch()
        shutil.copy(self.start, self.target() / "start.cmd")
        _result, log = self.kur(FAKE_ORIGIN="git@github.com:someone/fork.git")
        self.assertIn("remote get-url origin", log)
        self.assertNotIn("fetch", log)
        self.assertIn("start-cmd", log)
        _result, log = self.kur(FAKE_ORIGIN="git@github.com:FurkanCavlak/planfilm.git")
        self.assertIn("fetch --quiet origin refs/tags/v1.2.3:refs/tags/v1.2.3", log)


class KurPs1ReleaseTests(ReleaseTests, KurPs1Base):
    def prepare(self):
        pass


@unittest.skipUnless(shutil.which("powershell"), "Windows PowerShell not available")
class PowerShellSyntaxTests(unittest.TestCase):
    def test_kur_ps1_parses(self):
        script = (
            "$errors = $null; $tokens = $null; "
            "[void][System.Management.Automation.Language.Parser]::ParseFile($env:PLANFILM_PS1, [ref]$tokens, [ref]$errors); "
            "Write-Output $errors.Count"
        )
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, timeout=120, env={**os.environ, "PLANFILM_PS1": str(REPO / "kur.ps1")},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "0", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
