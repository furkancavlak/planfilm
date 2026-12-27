"""Install a portable, pinned Blender LTS for PlanFilm from download.blender.org.

Only --install (without --dry-run) makes network requests or writes files.
The archive is checked against the pinned byte count and SHA-256 before it is
opened. Blender is unpacked under local/blender/ and its executable is written
to local/blender-path.txt, which planfilm.engine.find_blender() honours before
PATH. A Blender the user registered there themselves is kept unless --force.

Source: https://download.blender.org/release/Blender4.5/
Hashes: https://download.blender.org/release/Blender4.5/blender-4.5.18.sha256
Blender is GPL-2.0-or-later, https://www.blender.org/about/license/

Exit codes: 0 ok, 2 usage, 3 unsupported platform, 4 network error,
5 not enough disk space, 6 verification failed, 7 extraction failed.
The last line on stdout is always one JSON object.
"""

import argparse
import hashlib
import json
import os
import platform as host_platform
import posixpath
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid
import zipfile
from http.client import HTTPException
from pathlib import Path, PurePosixPath
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1] / "local"
VERSION = "4.5.18"
DOWNLOADS = "https://download.blender.org/release/Blender4.5"
DOWNLOAD_PAGE = "https://www.blender.org/download/lts/4-5/"
USER_AGENT = "PlanFilm/0.1 (portable Blender install)"
PATH_FILE = "blender-path.txt"
MARKER = ".planfilm-install.json"

# Pinned files of the official release folder (listing and blender-4.5.18.sha256,
# both read on 2026-12-21). "unpacked" is the space the extracted files need:
# measured from the zip central directories for Windows, a generous estimate
# for the Linux tarball and the macOS disk images.
MANIFEST = {
    "windows-x64": {
        "file": f"blender-{VERSION}-windows-x64.zip",
        "size": 398359975,
        "sha256": "a30713554b8fe83e92114d7792a75cbc5204333b6edd886852c82195572a6c34",
        "unpacked": 923145342,
    },
    "windows-arm64": {
        "file": f"blender-{VERSION}-windows-arm64.zip",
        "size": 254451863,
        "sha256": "a714ee15dfb68b67a7bbec837229e00952a562a2e1446bfd153b09673db273d9",
        "unpacked": 705662054,
    },
    "macos-arm64": {
        "file": f"blender-{VERSION}-macos-arm64.dmg",
        "size": 311549057,
        "sha256": "b3d17097e7ae8550183897d4a7455cabb96cfb4dfe9c377d7a9085d23c6cf507",
        "unpacked": 1100000000,
        "unpacked_estimated": True,
    },
    "macos-x64": {
        "file": f"blender-{VERSION}-macos-x64.dmg",
        "size": 339781312,
        "sha256": "3a63826aa6611f00cfbd1dd6d5861af3c59559a45a7c233c53777b10924dee35",
        "unpacked": 1200000000,
        "unpacked_estimated": True,
    },
    "linux-x64": {
        "file": f"blender-{VERSION}-linux-x64.tar.xz",
        "size": 377791068,
        "sha256": "1109ac2261edee8d1074283ddefc6f150a7590e1d6c73ac00144ce64cc81ffad",
        "unpacked": 1400000000,
        "unpacked_estimated": True,
    },
}

ARCH = {
    "amd64": "x64",
    "x86_64": "x64",
    "x64": "x64",
    "arm64": "arm64",
    "aarch64": "arm64",
}
OS_NAME = {"win32": "windows", "cygwin": "windows", "darwin": "macos", "linux": "linux"}
EXECUTABLES = {"windows": "blender.exe", "linux": "blender"}


class Failure(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


# Pure helpers -----------------------------------------------------------------


def detect_platform(sys_platform, machine, manifest=MANIFEST):
    """Map (sys.platform, platform.machine()) to a manifest key, or None."""
    system = OS_NAME.get(sys_platform) or OS_NAME.get(sys_platform.rstrip("0123456789"))
    arch = ARCH.get((machine or "").strip().lower())
    name = f"{system}-{arch}" if system and arch else None
    return name if name in manifest else None


def current_platform(manifest=MANIFEST):
    return detect_platform(sys.platform, host_platform.machine(), manifest)


def lookup(name, manifest=MANIFEST):
    if not name or name not in manifest:
        raise Failure(
            3,
            f"No pinned Blender {VERSION} build for platform {name or 'unknown'}. "
            f"Supported: {', '.join(manifest)}. Get Blender from {DOWNLOAD_PAGE} "
            "and write the path of its executable to local/blender-path.txt.",
        )
    return manifest[name]


def archive_url(entry, base=DOWNLOADS):
    return base.rstrip("/") + "/" + entry["file"]


def required_space(entry, already=0):
    """Bytes still to download plus the extracted size, with a 10 percent margin."""
    remaining = max(0, entry["size"] - max(0, already))
    return -(-(remaining + entry["unpacked"]) * 11 // 10)


def is_safe_member(name):
    """True for a relative archive member that stays inside the extraction folder."""
    if not name or "\x00" in name:
        return False
    text = name.replace("\\", "/")
    if text.startswith("/") or (len(text) > 1 and text[1] == ":"):
        return False
    return ".." not in PurePosixPath(text).parts


def is_executable(path):
    """Installed means: a file on Windows; a file with an execute bit elsewhere."""
    try:
        path = Path(path)
        if not path.is_file():
            return False
        return os.name == "nt" or os.access(path, os.X_OK)
    except (OSError, ValueError):
        return False


def find_executable(root, name):
    """Shallowest Blender executable for platform `name` under `root`, or None."""
    root = Path(root)
    if not root.is_dir():
        return None
    if name.startswith("macos"):
        hits = [
            app / "Contents" / "MacOS" / "Blender"
            for app in root.rglob("Blender.app")
            if is_executable(app / "Contents" / "MacOS" / "Blender")
        ]
    else:
        wanted = EXECUTABLES[name.split("-", 1)[0]]
        hits = [p for p in root.rglob(wanted) if is_executable(p)]
    hits.sort(key=lambda p: (len(p.relative_to(root).parts), str(p)))
    return hits[0] if hits else None


def path_file_decision(saved, saved_usable, ours, target, force=False):
    """What to do with local/blender-path.txt.

    saved: its current text (None when missing); saved_usable: it points to an
    existing executable; ours: local/blender/; target: the executable just found.
    Returns "write", "same", "overwrite" or "keep".
    """
    if not saved:
        return "write"
    current = Path(saved)
    if saved_usable and _same(current, target):
        return "same"
    if not saved_usable:
        return "write"
    if force or _inside(current, ours):
        return "overwrite"
    return "keep"


def _same(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _inside(path, folder):
    path = os.path.normcase(os.path.abspath(path))
    folder = os.path.normcase(os.path.abspath(folder))
    return path.startswith(folder.rstrip(os.sep) + os.sep)


def usable(path):
    try:
        return Path(path).is_absolute() and is_executable(path)
    except (OSError, ValueError):
        return False


def read_saved(local):
    try:
        text = (local / PATH_FILE).read_text(encoding="utf-8-sig").strip()
    except (OSError, UnicodeError):
        return None
    return text or None


def install_folder(local, name):
    return local / "blender" / f"blender-{VERSION}-{name}"


def marker_record(name, entry):
    return {"version": VERSION, "platform": name, "archive": entry["file"],
            "sha256": entry["sha256"]}


def read_marker(folder):
    try:
        data = json.loads((Path(folder) / MARKER).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def install_state(folder, name, entry):
    """("installed" | "incomplete" | "absent", executable or None) for one install folder.

    Installed needs the completion marker written by this tool for exactly the
    pinned version, platform and archive hash, and an executable Blender.
    """
    folder = Path(folder)
    if not folder.exists():
        return "absent", None
    exe = find_executable(folder, name)
    data = read_marker(folder)
    want = marker_record(name, entry)
    if exe and data and all(data.get(key) == value for key, value in want.items()):
        return "installed", exe
    return "incomplete", exe


def unique_sibling(path, tag):
    path = Path(path)
    while True:
        other = path.with_name(f"{path.name}.{tag}-{uuid.uuid4().hex[:8]}")
        if not other.exists():
            return other


def file_sha256(path):
    with Path(path).open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


# Side effects -----------------------------------------------------------------


def log(text):
    print("[fetch_blender] " + text, file=sys.stderr, flush=True)


def free_space(folder):
    probe = Path(folder)
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    return shutil.disk_usage(probe).free


def check_url(url, allow_local_http=False):
    """Only https://, plus http://localhost when the hidden --url-base test override is used."""
    parts = urlsplit(url)
    local = parts.hostname in {"localhost", "127.0.0.1", "::1"}
    if parts.scheme != "https" and not (allow_local_http and parts.scheme == "http" and local):
        raise Failure(4, f"Refusing a non-HTTPS download URL: {url}")


class SafeRedirect(HTTPRedirectHandler):
    """Follow a redirect only when its target passes check_url."""

    def __init__(self, allow_local_http=False):
        super().__init__()
        self.allow_local_http = allow_local_http

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl, self.allow_local_http)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url, headers, timeout, allow_local_http):
    opener = build_opener(SafeRedirect(allow_local_http))
    response = opener.open(Request(url, headers=headers), timeout=timeout)
    try:
        check_url(response.geturl(), allow_local_http)
    except Failure:
        response.close()
        raise
    return response


def download(url, part, size, timeout=60, allow_local_http=False, *, progress=None):
    """Fetch url into part, resuming an existing partial file with an HTTP Range."""
    check_url(url, allow_local_http)
    have = part.stat().st_size if part.is_file() else 0
    if have > size:
        part.unlink()
        have = 0
    if have == size:
        if progress:
            progress(have, size)
        return
    headers = {"User-Agent": USER_AGENT}
    if have:
        headers["Range"] = f"bytes={have}-"
    try:
        try:
            response = _open(url, headers, timeout, allow_local_http)
        except HTTPError as exc:
            if exc.code != 416 or not have:
                raise
            part.unlink()
            have = 0
            response = _open(url, {"User-Agent": USER_AGENT}, timeout, allow_local_http)
        with response:
            status = getattr(response, "status", 200)
            start = 0
            if status == 206:
                start = _range_start(response.headers.get("Content-Range", ""))
            if status != 206 or start != have:
                if have:
                    log("Server ignored the resume request; starting the download again.")
                have = 0
            mode = "ab" if have else "wb"
            part.parent.mkdir(parents=True, exist_ok=True)
            done, shown = have, -1
            if progress:
                progress(done, size)
            with part.open(mode) as file:
                while True:
                    chunk = response.read(1 << 20)
                    if not chunk:
                        break
                    done += len(chunk)
                    if done > size:
                        raise Failure(6, "The server sent more bytes than the pinned size.")
                    file.write(chunk)
                    if progress:
                        progress(done, size)
                    pct = done * 100 // size if size else 100
                    if pct // 5 != shown:
                        shown = pct // 5
                        log(f"download {pct:3d}% ({done // 1048576} / {size // 1048576} MB)")
    except (URLError, HTTPException, TimeoutError, ConnectionError) as exc:
        raise Failure(4, f"Download failed: {exc}. Run --install again to resume.") from exc


def _range_start(value):
    try:
        return int(value.split()[1].split("-")[0])
    except (IndexError, ValueError):
        return -1


def verify(part, entry):
    """Check size and SHA-256. On mismatch remove only the .part file written here."""
    actual = part.stat().st_size
    if actual == entry["size"]:
        with part.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
        if digest == entry["sha256"]:
            return
        problem = f"SHA-256 is {digest}, expected {entry['sha256']}"
    else:
        problem = f"size is {actual} bytes, expected {entry['size']}"
    part.unlink()
    raise Failure(6, f"Verification failed for {entry['file']}: {problem}. The file was deleted.")


def extract_zip(archive, target):
    with zipfile.ZipFile(archive) as bundle:
        members = bundle.infolist()
        bad = [m.filename for m in members if not is_safe_member(m.filename)]
        if bad:
            raise Failure(7, f"Unsafe path in archive: {bad[0]}")
        for member in members:
            path = Path(bundle.extract(member, target))
            # zipfile ignores Unix modes; restore them when the archive was made on Unix.
            mode = (member.external_attr >> 16) & 0o777
            if os.name == "posix" and member.create_system == 3 and mode and not member.is_dir():
                path.chmod(mode | stat.S_IRUSR)


def _within(path, root):
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def check_tar_member(member, target):
    """The checks of tarfile's "data" filter, for Python 3.11.0 to 3.11.3.

    Rejects devices and FIFOs, absolute or escaping link targets, and members whose
    destination leaves `target` through a link extracted before them (realpath).
    Hard link targets are relative to the archive root, symlink targets to the
    member's own folder.
    """
    if member.isdev():  # character and block devices and FIFOs
        raise Failure(7, f"Device or FIFO member in archive: {member.name}")
    if not (member.isfile() or member.isdir() or member.issym() or member.islnk()):
        raise Failure(7, f"Unsupported member type in archive: {member.name}")
    root = os.path.realpath(target)
    dest = os.path.join(root, *PurePosixPath(member.name).parts)
    if not _within(os.path.realpath(dest), root):
        raise Failure(7, f"Member leaves the destination: {member.name}")
    if member.issym() or member.islnk():
        link = member.linkname.replace("\\", "/")
        if not link or link.startswith("/") or (len(link) > 1 and link[1] == ":"):
            raise Failure(7, f"Absolute link in archive: {member.name} -> {member.linkname}")
        if member.issym():
            joined = posixpath.join(posixpath.dirname(member.name), link)
        else:
            joined = link
        lexical = posixpath.normpath(joined)
        if lexical == ".." or lexical.startswith("../"):
            raise Failure(7, f"Link leaves the destination: {member.name} -> {member.linkname}")
        if member.issym():
            resolved = os.path.realpath(os.path.join(os.path.dirname(dest), *link.split("/")))
        else:
            resolved = os.path.realpath(os.path.join(root, *lexical.split("/")))
        if not _within(resolved, root):
            raise Failure(7, f"Link leaves the destination: {member.name} -> {member.linkname}")


def extract_tar(archive, target):
    with tarfile.open(archive, "r:*") as bundle:
        members = bundle.getmembers()
        bad = [m.name for m in members if not is_safe_member(m.name)]
        if bad:
            raise Failure(7, f"Unsafe path in archive: {bad[0]}")
        if getattr(tarfile, "data_filter", None) is not None:
            bundle.extractall(target, filter="data")
            return
        # Python 3.11 before 3.11.4 has no extraction filters: check each member
        # against what is already on disk, then extract it alone. Newer tarfile
        # versions (only in tests, where data_filter is patched away) need the
        # unfiltered behaviour named, which 3.11.0 to 3.11.3 have by default.
        trusted = hasattr(tarfile, "fully_trusted_filter")
        unfiltered = {"filter": "fully_trusted"} if trusted else {}
        for member in members:
            check_tar_member(member, target)
            bundle.extract(member, target, set_attrs=True, **unfiltered)
            if member.isfile():
                dest = Path(target, *PurePosixPath(member.name).parts)
                dest.chmod((member.mode & 0o755) | stat.S_IRUSR | stat.S_IWUSR)


def _tool(name):
    return shutil.which(name)


def _detach(hdiutil, mount, *flags):
    """True when `hdiutil detach` succeeded; a failed or unrunnable call is False."""
    try:
        done = subprocess.run([hdiutil, "detach", *flags, str(mount)], capture_output=True)
    except OSError as exc:
        command = " ".join(["hdiutil", "detach", *flags])
        log(f"{command} could not run: {exc}")
        return False
    return done.returncode == 0


def extract_dmg(archive, target, warnings):
    hdiutil = _tool("hdiutil")
    if not hdiutil:
        raise Failure(7, "A .dmg can only be opened on macOS (hdiutil not found).")
    mount = Path(tempfile.mkdtemp(prefix="planfilm-blender-"))
    attached = False
    try:
        subprocess.run(
            [hdiutil, "attach", "-nobrowse", "-readonly", "-mountpoint", str(mount), str(archive)],
            check=True,
            capture_output=True,
        )
        attached = True
        app = mount / "Blender.app"
        if not app.is_dir():
            raise Failure(7, "Blender.app not found in the disk image.")
        copy = target / "Blender.app"
        ditto = _tool("ditto")
        if ditto:
            subprocess.run([ditto, str(app), str(copy)], check=True, capture_output=True)
        else:
            shutil.copytree(app, copy, symlinks=True)
    finally:
        detached = True
        if attached:
            detached = _detach(hdiutil, mount) or _detach(hdiutil, mount, "-force")
        if detached:
            try:
                mount.rmdir()
            except OSError:
                pass
        else:  # still mounted: leave the mount folder alone and tell the user
            text = (f"The Blender disk image is still mounted at {mount}. "
                    f'Detach it by hand: hdiutil detach -force "{mount}"')
            warnings.append(text)
            log("Warning: " + text)


def unpack(archive, folder, name, entry, warnings):
    """Extract into a temporary sibling and move it to `folder` only when complete.

    The completion marker is written inside the staging folder before the move, so
    a folder at `folder` that carries it was finished by this tool. An existing,
    incomplete `folder` is moved aside to a unique `.old-<random>` sibling, never
    deleted. Returns (executable, the folder moved aside or None).
    """
    staging = folder.with_name("." + folder.name + ".tmp-" + uuid.uuid4().hex[:8])
    staging.mkdir(parents=True)
    aside = None
    try:
        suffix = archive.name.removesuffix(".part")
        if suffix.endswith(".zip"):
            extract_zip(archive, staging)
        elif suffix.endswith((".tar.xz", ".tar.gz", ".tar")):
            extract_tar(archive, staging)
        elif suffix.endswith(".dmg"):
            extract_dmg(archive, staging, warnings)
        else:
            raise Failure(7, f"Unknown archive type: {archive.name}")
        if not find_executable(staging, name):
            raise Failure(7, "No Blender executable found in the extracted files.")
        record = {**marker_record(name, entry),
                  "installed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        (staging / MARKER).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        if folder.exists():
            aside = unique_sibling(folder, "old")
            folder.rename(aside)
            print(f"Moved the incomplete folder aside (nothing deleted): {aside}")
        try:
            staging.rename(folder)
        except OSError:
            if aside is not None and not folder.exists():
                aside.rename(folder)
                aside = None
            raise
    except Failure:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    except (OSError, zipfile.BadZipFile, tarfile.TarError, subprocess.CalledProcessError) as exc:
        shutil.rmtree(staging, ignore_errors=True)
        raise Failure(7, f"Extraction failed: {exc}") from exc
    return find_executable(folder, name), aside


def keep_archive_file(part, dest, entry):
    """Move the verified archive to `dest` without ever overwriting a file there."""
    if not dest.exists():
        part.rename(dest)
        return dest, "kept"
    if dest.is_file() and file_sha256(dest) == entry["sha256"]:
        part.unlink()
        print(f"An identical archive is already at {dest}; kept that one.")
        return dest, "existing-identical"
    for suffix in (".tar.xz", ".zip", ".dmg", ""):
        if dest.name.endswith(suffix):
            stem = dest.name[: len(dest.name) - len(suffix)] if suffix else dest.name
            break
    while True:
        other = dest.with_name(f"{stem}.{uuid.uuid4().hex[:8]}{suffix}")
        if not other.exists():
            break
    part.rename(other)
    print(f"A different file already has the name {dest.name}; left it untouched and "
          f"kept the downloaded archive as {other}")
    return other, "kept-under-new-name"


def register(local, executable, force):
    ours = local / "blender"
    saved = read_saved(local)
    saved_ok = saved is not None and usable(saved)
    decision = path_file_decision(saved, saved_ok, ours, executable, force)
    if decision in {"write", "overwrite"}:
        path = local / PATH_FILE
        tmp = path.with_name("." + PATH_FILE + ".tmp")
        tmp.write_text(str(executable) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    return decision, saved


# Commands ---------------------------------------------------------------------


def show_list(current, manifest, base):
    for name, entry in manifest.items():
        mark = "*" if name == current else " "
        mb = entry["size"] / 1e6
        print(f"{mark} {name:14} {entry['file']:38} {mb:7.1f} MB  sha256 {entry['sha256']}")
        print(f"  {'':14} {archive_url(entry, base)}")
    print(f"* = this machine ({current or 'unsupported'}). "
          f"Blender {VERSION} LTS, GPL-2.0-or-later.")
    return {"ok": True, "action": "list", "version": VERSION, "platform": current,
            "platforms": list(manifest)}


def check(local, name, entry):
    folder = install_folder(local, name)
    state, exe = install_state(folder, name, entry)
    saved = read_saved(local)
    saved_ok = saved is not None and usable(saved)
    points_ours = bool(state == "installed" and saved_ok and _same(saved, exe))
    words = {"installed": f"installed at {exe}",
             "incomplete": f"incomplete folder at {folder} (no valid completion marker"
                           f"{'' if exe else ', no executable'}); --install replaces it",
             "absent": "absent"}
    print(f"Pinned Blender {VERSION} for {name}: {words[state]}")
    if saved is None:
        print("local/blender-path.txt: missing")
    else:
        target = ("ours" if points_ours
                  else "existing executable" if saved_ok else "missing target")
        print(f"local/blender-path.txt: {saved} ({target})")
    if state != "installed":
        exe = None
    return {"ok": True, "action": "check", "version": VERSION, "platform": name,
            "state": state, "installed": state == "installed",
            "executable": str(exe) if exe else None,
            "path_file": "local/" + PATH_FILE, "path_file_target": saved,
            "path_file_usable": saved_ok, "path_file_is_ours": points_ours}


def fetch_verified(url, part, entry, allow_local_http, *, progress=None):
    """Download and verify; a resumed partial that fails is thrown away and fetched once anew."""
    resumed = part.is_file() and 0 < part.stat().st_size
    download(url, part, entry["size"], allow_local_http=allow_local_http, progress=progress)
    log("Verifying size and SHA-256")
    try:
        verify(part, entry)
    except Failure as exc:
        if exc.code != 6 or not resumed:
            raise
        log("The resumed download did not verify; downloading it again from the start.")
        part.unlink(missing_ok=True)
        download(url, part, entry["size"], allow_local_http=allow_local_http, progress=progress)
        verify(part, entry)


def install(
    local, name, entry, base, *, dry_run=False, force=False, keep_archive=False, progress=None
):
    blender_dir = local / "blender"
    folder = install_folder(local, name)
    part = blender_dir / (entry["file"] + ".part")
    url = archive_url(entry, base)
    result = {"ok": True, "version": VERSION, "platform": name, "path_file": "local/" + PATH_FILE}
    saved = read_saved(local)
    saved_ok = saved is not None and usable(saved)
    state, exe = install_state(folder, name, entry)
    if state != "installed":
        exe = None
    foreign = (saved_ok and not force and not _inside(saved, blender_dir)
               and not (exe and _same(saved, exe)))
    if foreign:
        print(f"Keeping the Blender already registered in local/{PATH_FILE}: {saved}")
        print("Use --force to replace it with the pinned portable build.")
        if not dry_run:
            return {**result, "action": "kept-user-blender", "executable": saved,
                    "installed": bool(exe), "bytes": 0}
        print("Dry run: this is what --install --force would do.")
    if exe:
        decision = "same" if saved_ok and _same(saved, exe) else "write"
        if not dry_run:
            decision, _ = register(local, exe, force)
        print(f"Blender {VERSION} already installed: {exe}")
        return {**result, "action": "already-installed" if decision == "same" else "registered",
                "executable": str(exe), "bytes": 0}
    have = part.stat().st_size if part.is_file() else 0
    need = required_space(entry, have)
    free = free_space(blender_dir)
    if dry_run:
        print(f"Would download {url}")
        print(f"  to {part} ({entry['size']} bytes, {have} already present)")
        print(f"  verify size {entry['size']} and sha256 {entry['sha256']}")
        if state == "incomplete":
            print(f"  move the incomplete {folder.name} aside to {folder.name}.old-<random>")
        print(f"  extract to {folder}")
        print(f"  write local/{PATH_FILE}")
        print(f"Required free space: {need / 1e9:.2f} GB"
              f"{' (estimated extracted size)' if entry.get('unpacked_estimated') else ''}"
              f", available: {free / 1e9:.2f} GB{'' if free >= need else ' (NOT ENOUGH)'}")
        return {**result, "action": "dry-run", "url": url, "bytes": entry["size"],
                "required_bytes": need, "free_bytes": free, "enough_space": free >= need,
                "executable": None, "target": str(folder), "keeps_user_blender": foreign,
                "state": state}
    if free < need:
        note = (" (the extracted size of this build is an estimate)"
                if entry.get("unpacked_estimated") else "")
        raise Failure(5, f"Not enough disk space: {need / 1e9:.2f} GB needed{note}, "
                         f"{free / 1e9:.2f} GB free on the drive of {blender_dir}.")
    blender_dir.mkdir(parents=True, exist_ok=True)
    log(f"Downloading {url}")
    fetch_verified(
        url, part, entry, allow_local_http=base.rstrip("/") != DOWNLOADS, progress=progress
    )
    log(f"Extracting to {folder}")
    warnings = []
    try:
        exe, aside = unpack(part, folder, name, entry, warnings)
    except Failure as exc:
        exc.warnings = warnings
        raise
    extra = {}
    if aside is not None:
        extra["moved_aside"] = str(aside)
    if not keep_archive:
        part.unlink()
    else:
        kept, how = keep_archive_file(part, blender_dir / entry["file"], entry)
        extra.update(archive=str(kept), archive_action=how)
    decision, _ = register(local, exe, force)
    print(f"Installed Blender {VERSION}: {exe}")
    for text in warnings:
        print("WARNING: " + text)
    return {**result, "action": "installed", "executable": str(exe), "bytes": entry["size"],
            "path_file_action": decision, "warnings": warnings, **extra}


def main(argv=None, local=None, manifest=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(description="Install a portable, pinned Blender for PlanFilm.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--list", action="store_true", help="Show the pinned files (offline).")
    mode.add_argument("--check", action="store_true", help="Report the local install (offline).")
    mode.add_argument("--install", action="store_true", help="Download, verify and register.")
    parser.add_argument("--dry-run", action="store_true", help="With --install: only explain.")
    parser.add_argument("--platform", metavar="NAME", help="Override detection.")
    parser.add_argument("--force", action="store_true", help="Replace a foreign blender-path.txt.")
    parser.add_argument("--keep-archive", action="store_true", help="Keep the downloaded archive.")
    parser.add_argument("--url-base", default=DOWNLOADS, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.dry_run and not args.install:
        parser.error("--dry-run only works with --install")
    local = Path(local) if local else ROOT
    manifest = manifest or MANIFEST
    detected = current_platform(manifest)
    name = args.platform or detected
    try:
        if args.list:
            report = show_list(name if name in manifest else None, manifest, args.url_base)
        else:
            entry = lookup(name, manifest)
            if args.check:
                report = check(local, name, entry)
            else:
                report = install(local, name, entry, args.url_base, dry_run=args.dry_run,
                                 force=args.force, keep_archive=args.keep_archive)
        code = 0
    except Failure as exc:
        log(str(exc))
        report, code = {"ok": False, "error": str(exc), "code": exc.code}, exc.code
        warnings = getattr(exc, "warnings", [])
        for text in warnings:
            print("WARNING: " + text)
        if warnings:
            report["warnings"] = warnings
    except OSError as exc:
        log(f"File error: {exc}")
        report, code = {"ok": False, "error": f"File error: {exc}", "code": 7}, 7
    # ASCII JSON: a non-ASCII path survives whatever decoding the reader uses.
    print(json.dumps(report), flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
