# Contributing to PlanFilm

English · [Türkçe](CONTRIBUTING.tr.md)

Thank you for looking. PlanFilm is a small project, and help of every size is welcome, including help that needs no code at all.

## Ways to help without writing code

- **Try it and report what happened.** Install PlanFilm, try the Avlu example or your own drawing, and [open a bug report](https://github.com/furkancavlak/planfilm/issues/new/choose) when something goes wrong. The form asks for the output of `python install.py --check`, which changes nothing on your computer.
- **Test it on a real Mac.** The checks run on macOS in the cloud, but reports from real Macs are still missing. See [issue #4](https://github.com/furkancavlak/planfilm/issues/4).
- **Show what you made.** Post a picture or a film in [Show and tell](https://github.com/furkancavlak/planfilm/discussions/categories/show-and-tell).
- **Improve the wording.** If a sentence in the README, the manual or the Studio is unclear, say so in an issue or send a change.

Questions go to [Q&A in Discussions](https://github.com/furkancavlak/planfilm/discussions/categories/q-a). Please do not attach drawings you want to keep private: the repository is public.

## Where to start

- Issues labelled [`good first issue`](https://github.com/furkancavlak/planfilm/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22) are small and self-contained.
- Issues labelled [`roadmap`](https://github.com/furkancavlak/planfilm/issues?q=is%3Aissue+is%3Aopen+label%3Aroadmap) are the larger directions. Comment on one before you start, so the work is not done twice.

## Setting up for development

You need Git and Python 3.11 or newer. Blender 4.5 LTS is only needed for pictures and films.

```sh
git clone https://github.com/furkancavlak/planfilm.git
cd planfilm
python install.py --no-start
```

On Windows use `py -3 install.py --no-start`; on macOS and Linux `python3` if `python` is not found. This creates the `.venv` folder and installs the packages without starting the Studio. Other options: `--blender` downloads Blender 4.5 LTS into `local/blender`, `--mcp` adds the packages for the MCP server (some MCP tests are skipped without them), and `--help` lists them all. [INSTALL.md](INSTALL.md) explains each one.

Run the tests and the plan check with the Python inside `.venv`:

```sh
# Windows
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe -m planfilm inspect examples/avlu.json

# macOS and Linux
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m planfilm inspect examples/avlu.json
```

The first command takes several minutes. `tools/run_tests.py` runs the same files side by side in about one, and takes words to run only a part (`tools/run_tests.py packs`):

```sh
.venv/bin/python tools/run_tests.py
```

If you changed light, colour, material, garden, furniture or camera, draw the board of twelve frames before and after, and look at both. It needs Blender and the furniture packs. A frame the program's own review rejects (blank, blocked, crushed to black) is marked `KUSUR` (fault) and listed at the end; the review does not replace your eyes.

```sh
.venv/bin/python tools/quality_board.py local/pano/once
.venv/bin/python tools/quality_board.py local/pano/sonra --beside local/pano/once
```

On Windows write `.venv\Scripts\python.exe` instead of `.venv/bin/python`.

For a quick render once Blender is installed: `.venv/bin/python -m planfilm render examples/avlu.json --view top --quality draft --out local/out` (on Windows `.venv\Scripts\python.exe` instead). The picture lands in `local/out`.

## The code in five lines

All of these live in [`planfilm/`](planfilm/), except the web pages in [`web/`](web/).

- `planfilm/reader/` reads a drawing and makes a first draft of the plan.
- `planfilm/agents/contract.py` checks that a plan is valid.
- `planfilm/agents/adviser.py` only suggests limited changes; a suggestion is never applied to the source plan without the user's approval.
- `planfilm/studio/` and `web/` run the Studio, where the user edits and reviews.
- `engine.py` sends the checked plan to Blender and checks the outputs; the `blend_*.py` files build the scene, the lights, the furniture and the motion.

The plan format is described in [docs/contract.txt](docs/contract.txt).

## Rules for a change

The [pull request template](.github/PULL_REQUEST_TEMPLATE.md) asks for these:

- **Issue first.** Comment on an open one or [open a new one](https://github.com/furkancavlak/planfilm/issues/new/choose), and keep one issue to one pull request. A typo, a broken link or another small fix can come straight as a pull request.
- Say in one or two sentences what changed and why, and link the issue.
- All tests (`python tools/run_tests.py`) and `python -m planfilm inspect examples/avlu.json` pass.
- If you changed a Blender script, render one example frame and look at it; for light, colour, material, garden, furniture or camera, the board of twelve frames before and after. Use `examples/avlu.json` for visual tests.
- If the picture changes, attach the same frame before and after.
- Do not commit personal drawings, model outputs, absolute paths from your computer, or keys. `local/` is ignored by Git for this reason.
- If a shared data format changes, update `docs/contract.txt`, the code that writes it, the code that reads it and the tests together.
- AI assistance is welcome. Mention it in the pull request.

## What we do not take

- Large changes that were not agreed on in an issue first.
- Code, models, pictures or sounds whose licence does not allow sharing them here.
- Code that only changes formatting, or that its sender has not read and tried.

## How a change reaches users

A merged change lands on `main`. Users get it with the next [release](https://github.com/furkancavlak/planfilm/releases), because the one-line installer takes the latest release and not `main`. Larger changes come out as a test release first, for example `v2.0.0-beta.1`. The maintainer writes the release and [CHANGELOG.md](CHANGELOG.md); you do not need to edit either.

## What the checks do

Every pull request runs the [PlanFilm checks](.github/workflows/verify.yml) on GitHub:

- **contracts** (Ubuntu): installs the packages, runs the tests and `inspect examples/avlu.json`, compiles the Python files, checks the JavaScript in `web/` and runs the MCP tests.
- **tests** (Ubuntu, macOS, Windows): runs the tests; on Windows it also runs the encoding tests on the old code page.
- **install** (Ubuntu, macOS, Windows): starts the Studio with `install.py`, checks it and stops it.
- **render** (Ubuntu, macOS, Windows): downloads the official Blender 4.5 LTS from a folder whose name has a space and a Turkish letter, and renders a draft of the example on the CPU.

If this is your first contribution, a maintainer has to approve the run before the checks start. That is a GitHub safety setting, not a judgement of your change.

## README panels

The pictures in the README are generated. Their templates and words are in [`tools/readme/`](tools/readme/), and `tools/readme/build.py` renders them to the `.webp` files in `.github/readme/`. Never edit those `.webp` files by hand: change the template or the words and build again. After you change a link in the README, run:

```sh
python tools/readme/check_links.py README.md README.tr.md
```

## Contribution terms

By ticking the box in the pull request you accept these four points:

- **Licence.** Your contribution (code, text, pictures, models) is published under the [MIT licence](LICENSE), like the rest of PlanFilm. It stays yours; everyone may use it under that licence, also in paid products.
- **Your right to send it.** You made it, or you are allowed to share it under this licence. You have read what you send. If an AI tool wrote it, you are still the one responsible for it.
- **No payment.** Contributing is voluntary. It gives you no right to payment or a share, even if PlanFilm or a paid product built on it earns money one day, unless Furkan Cavlak agreed to it with you in writing.
- **No warranty, no support duty.** You give the contribution as it is and owe no support for it. PlanFilm owes you no support either, and may decline a contribution or remove it later.

## Language

Issues and pull requests in English or Turkish are both fine.

To add a Studio language, copy `web/lang/tr.json` and keep its IDs and placeholder names.
Add the language code and number locale in `web/lang.js`, update the header switch,
and serve the new file through the Studio's static file table. Add a matching
catalog in `planfilm/shared/lang/` and register the code in `planfilm/shared/lang.py`.
Use the Turkish source sentences as keys and keep their placeholders. Extend
the API's `_language` metadata and the web reader to carry one alternate value
per supported language so previews can still switch in place. Run
`python -m unittest tests.test_language` before submitting a translation.

For a counted label, use `tn()` with one Turkish template and English
`one` and `other` templates under the same ID. Keep all values in the template
so languages can move a number or name to where it reads naturally.
