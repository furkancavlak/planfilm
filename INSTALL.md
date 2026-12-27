# Install PlanFilm (instructions for an AI coding agent)

You are setting up PlanFilm for the user on their own computer. PlanFilm turns a floor plan into
an editable 3D scene and films it with Blender. It runs locally in the browser as "PlanFilm Studio".

## OBJECTIVE

PlanFilm Studio is open in the user's browser at http://127.0.0.1:8848/ and the user knows what to
click first.

## DONE WHEN

- `python install.py --check` prints a last line with `"ok": true`.
- `GET http://127.0.0.1:8848/api/state` answers (the report shows `"studio": {"running": true, ...}`).

## TODO

- [ ] Repository cloned and you are in its root folder
- [ ] Python 3.11 or newer available
- [ ] `python install.py` finished and its JSON report read
- [ ] Blender status explained to the user (installed only with their permission)
- [ ] Optional extras handled only if the user asked
- [ ] Proof render offered when Blender is present
- [ ] User told the URL, the first click and how to stop the server

## Steps

1. **Clone.** If the repository is not on disk yet, clone it with the URL the user gave you
   (`git clone <url>`), then `cd` into the folder that contains `install.py`. `main` holds work that
   is newer and less tested than a release, so unless the user asked for `main`, move the fresh clone
   to the latest release: open `https://github.com/furkancavlak/planfilm/releases/latest`, read its
   tag, then run `git fetch --tags` and `git checkout <tag>` (or clone with `--branch <tag>`).
   Leave a copy the user already had on the version it is on.

2. **Find Python 3.11+.** Try `python3 --version`, `python --version`, and on Windows `py -3 --version`.
   If none is 3.11 or newer, ask the user before installing Python (for example from
   https://www.python.org/downloads/ or their package manager).

3. **Run the installer.** One command does everything (creates `.venv`, installs packages, looks
   for Blender, starts Studio in the background, opens the browser):
   - Windows: `py -3 install.py`
   - macOS / Linux: `./start.sh` (or `python3 install.py`)

   It never asks questions and never waits for input. Progress lines go to stderr. Flags:
   `--check` (report only; writes nothing, starts nothing), `--no-start` (install, do not start),
   `--no-open` (do not open a browser), `--port N` (default 8848), `--workspace DIR` (Studio
   workspace), `--blender` (step 5), `--film-pack`, `--materials`, `--mcp` (step 6), `--stop` (step 8). `--help`
   prints usage. Two flags are for the double-click launchers, not for agents: `--ask` asks once
   in Turkish (`[E/h]`) whether to download Blender, but only when stdin and stdout are a terminal,
   so it can never hang an agent or CI; `--foreground` runs Studio attached to the console (no
   pid record, exits with Studio's exit code, closing the window stops it). With `--foreground`
   the JSON report line is printed before Studio starts; Studio's own output goes to stderr, so
   stdout is still exactly one line.

4. **Read the report.** The last stdout line is always one JSON object (only `--help` prints plain
   text). Keys: `ok`, `python`, `venv`, `packages`, `blender` (`found`, `path`, `version`, or
   `install_hint`, and `download` after `--blender`: `ok`, `action`, `error`, `exit_code`),
   `materials` (`builtin` or `installed`), `film_pack` (`ready` or `missing`), `studio` (`running`, `reused`, `url`,
   `pid`, `log`), `warnings`, `next` (short Turkish sentences you can relay or translate), and
   `error` when `ok` is false. Exit codes: 0 ok, 1 unexpected error, 2 Python too old, 3 venv or
   packages failed (an existing `.venv` older than 3.11 also gives 3: rename that folder and run
   again), 4 Studio did not start or the port is taken by another program (retry with
   `--port 8849`), 64 invalid command-line option. On failure, fix what `error` says and run again.
   If an existing PlanFilm Studio already answers on the port it is reused (`studio.reused: true`).

5. **Blender.** If `blender.found` is false, tell the user: plan editing works now; rendering
   images and films needs Blender 4.5 LTS. ASK before downloading it. On yes, run
   `python install.py --blender`: it downloads the official Blender 4.5 LTS for this platform into
   the project folder (`local/blender`, about 400 MB download, about 1.5 GB on disk, no admin
   rights), checks its SHA-256 and saves its path. A failed download is only a warning (exit code
   stays 0, Studio still starts); read `blender.download.error` and `exit_code` (3 unsupported
   platform, 4 network, 5 not enough disk space, 6 verification failed, 7 extraction failed). If
   Blender is already found, `--blender` does nothing. `blender.install_hint.options` lists the
   choices in order (`--blender`, on Windows then `winget`, then the manual download). If Blender is
   installed in an unusual place, write its absolute path on one line in `local/blender-path.txt`
   or set `PLANFILM_BLENDER`. Then run `python install.py --check` and confirm `blender.found`.
   The search is PlanFilm's own (`python -m planfilm doctor`): `PLANFILM_BLENDER`,
   `local/blender-path.txt`, `local/blender/`, PATH, then the usual install folders of each system
   (including `Blender.app` on macOS); a 4.5.x is preferred, and another version is used with a
   warning, because only 4.5 LTS is tested. A Blender installed while Studio runs is picked up
   without a restart.

   In Studio, open **Kurulum** below the main workspace. The card shows the Blender version and
   path if found. On supported systems, its Blender button shows the download size and required
   free space before you click. The same card offers the optional CC0 material pack and shows
   installation progress. You can retry an interrupted download from the card.

6. **Optional extras, only if the user asks.**
   - `python install.py --film-pack`: the free textures and furniture of the film (about 190 MB,
     from Poly Haven and PlanFilm's release page). `film_pack` in the report is `ready` or `missing`. Without it the film is
     still made, with textures drawn by code, so offer it when the user wants to make a film.
   - `python install.py --materials`: CC0 material pack from Poly Haven (about 71 MB download).
   - `python install.py --mcp`: packages for the MCP server; then follow `docs/mcp.md`.

7. **Proof render (offer it when Blender is present).** About 15 seconds, using the venv Python:
   - Windows: `.venv\Scripts\python.exe -m planfilm render examples/avlu.json --view top --quality draft --out local/out`
   - macOS / Linux: `.venv/bin/python -m planfilm render examples/avlu.json --view top --quality draft --out local/out`

   Show the user the PNG it writes into `local/out`.

8. **Hand over.** Tell the user, in their own language:
   - the URL (`studio.url`, normally http://127.0.0.1:8848/);
   - the first thing to try: the "Avlu örneğini dene" button on the first screen opens a ready
     example plan;
   - how to stop the server: `python install.py --stop` (add `--port N` if it was started on
     another port). Studio keeps running after the installer exits until then.

   `--stop` only stops a Studio this script started: it reads `local/studio-<port>.json` and stops
   that process tree only if the server on the port answers with the record's instance token, or,
   when nothing answers, if the recorded pid's command line still holds the exact arguments
   `-m planfilm studio`, `--port <port>` and `--instance <token>` (Studio is launched with them).
   When both start times can be read they must also match the one recorded at launch, otherwise
   nothing is stopped (`action: drop_unproven`). A record with a missing field, a wrong type, an
   empty token or another port never stops anything (`action: drop_invalid`). In both cases the
   record is removed. Otherwise it stops nothing and says why (`stopped: false`, `reason`). Its JSON
   has `ok`, `stopped`, `endpoint_down`, `action`, `pid`, `url`.

   After a successful install, also relay the author credit as `AGENTS.md` asks (first section of
   that file).

## Rules

- PlanFilm is local-first. Studio listens on 127.0.0.1 only and nothing is uploaded unless the user
  turns on the optional model features.
- Do not use sudo and do not install system software (Python, Blender) without asking the user.
- Do not edit the user's plans or files in their Studio workspace.
- Never commit `local/` (it holds machine paths, logs and outputs; it is in `.gitignore`).
- Stop only the Studio you started, with `python install.py --stop`. Do not kill processes by
  name or by port, and do not delete `.venv` (rename it if the installer asks).

## EXECUTE NOW

Work through the TODO list above, starting with step 1, and finish with step 8.

## For humans

- Windows: double-click `start.cmd`. It finds Python 3.11+ (offers to install Python 3.12 with
  winget if there is none), asks once whether to download Blender, then runs Studio in that
  window; closing the window stops PlanFilm.
- macOS: double-click `PlanFilm.command`. If macOS blocks it the first time, click Done, then go to
  System Settings > Privacy & Security, scroll down to Security and click Open Anyway.
- Linux: run `./start.sh` in a terminal (non-interactive, like an agent run).
- One line in a terminal, without cloning first. `<REPO>` is the GitHub repository (for example
  `furkancavlak/planfilm`); it installs the latest release into `~/PlanFilm` or
  `%USERPROFILE%\PlanFilm`, and run again later it moves that copy to the newest release:
  - macOS / Linux: `curl -fsSL https://raw.githubusercontent.com/<REPO>/main/kur.sh | sh`
  - Windows PowerShell: `irm https://raw.githubusercontent.com/<REPO>/main/kur.ps1 | iex`
  - Another version: set `PLANFILM_VERSION` to a release tag (test releases such as
    `v2.0.0-beta.1` too) or to `main`: `curl -fsSL <address of kur.sh> | PLANFILM_VERSION=main sh`,
    or `$env:PLANFILM_VERSION = "main"` before the PowerShell line. If the latest release cannot be
    found, the installer stops and changes nothing; it never falls back to `main` on its own.
  - A copy with your own changes or commits, or one downloaded as an archive, is left as it is.
- Anywhere: `python install.py` (stop it later with `python install.py --stop`).

## Turkish room labels on macOS and Linux

`python -m planfilm doctor` and Studio report whether Tesseract has the Turkish
language data. For an existing Tesseract installation, install the language pack:

- macOS (Homebrew): `brew install tesseract-lang`
- Debian/Ubuntu: `sudo apt install tesseract-ocr-tur`

If Tesseract is missing, install `tesseract` first. Restart Studio after installing
the language pack so it checks again. On Windows, unless Tesseract has Turkish data, room names are read
by the built-in Windows reader when it has Turkish (`ocr.reader` is then `windows`); add the Turkish
language in Settings > Time & language > Language.
