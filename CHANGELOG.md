# Changelog

What changed for people who use PlanFilm. The newest version is on top; the maintainer updates this file with each [release](https://github.com/furkancavlak/planfilm/releases).

## Unreleased

**Better**

- Interior shots can now reuse geometry after the house finishes assembling. The renderer restores the build animation after each shot and keeps the same lighting and sampling settings ([#148](https://github.com/furkancavlak/planfilm/issues/148)).
- Studio and the download checker read each furniture model record once per operation. The next request picks up changes to the library. The [performance guide](docs/performance.md) shows how to compare the same workflow across versions ([#136](https://github.com/furkancavlak/planfilm/issues/136)).

## 2.1.0 (2026-12-28)

**New**

- Studio in English, with a TR / EN switch at the top ([#123](https://github.com/furkancavlak/planfilm/pull/123)).
- A setup card in Studio: it shows whether Blender and the optional texture pack are there and downloads what is missing ([#122](https://github.com/furkancavlak/planfilm/pull/122)).
- The user manual in English, `docs/manual.md` ([#121](https://github.com/furkancavlak/planfilm/pull/121)).

**Better**

- Rooms get their daylight from the sun and the windows instead of large hidden lamps ([#130](https://github.com/furkancavlak/planfilm/pull/130)).
- For every room shot the program places the sun so that its light falls where the camera looks ([#131](https://github.com/furkancavlak/planfilm/pull/131)).
- In the evening and at night the lamps in the room are lit ([#132](https://github.com/furkancavlak/planfilm/pull/132)).
- Walls, floors, wood, glass, cloth and plants have relief and a shine of their own instead of one smooth surface ([#134](https://github.com/furkancavlak/planfilm/pull/134)).

**Slower**

- Room shots at 720p and 1080p use 128 samples per pixel so that the new light does not flicker, so a film takes longer than with 2.0.0. The time shown before a film starts counts this ([#129](https://github.com/furkancavlak/planfilm/pull/129)).

## 2.0.0 (2026-12-27)

The same program as the test release `2.0.0-beta.1` of the same day; only the step counter in Studio and the READMEs changed after it.

**New**

- A finished film: own shot list, light, colour, titles and music for every plan, in 360p, 720p, 1080p and 4K, with the expected time before it starts ([#27](https://github.com/furkancavlak/planfilm/pull/27), [#54](https://github.com/furkancavlak/planfilm/pull/54)).
- Studio offers one look, the stone house. Plans saved with another look still open and keep it ([#54](https://github.com/furkancavlak/planfilm/pull/54)).
- Every room is furnished with pieces of real size, also L-shaped rooms and rooms with a slanted wall ([#43](https://github.com/furkancavlak/planfilm/pull/43), [#48](https://github.com/furkancavlak/planfilm/pull/48)).
- A garden that fits the house, each part with its own switch ([#45](https://github.com/furkancavlak/planfilm/pull/45), [#54](https://github.com/furkancavlak/planfilm/pull/54)).
- The furniture set of the stone house comes with the film pack ([#118](https://github.com/furkancavlak/planfilm/pull/118)).
- A narrow stair where a wide one does not fit ([#116](https://github.com/furkancavlak/planfilm/pull/116)).
- Room names can be corrected and a missing front door added before the film ([#92](https://github.com/furkancavlak/planfilm/pull/92)).

**Better**

- Many more drawings are read: hatched, solid and hollow walls, two storeys on one sheet, catalogue pages, photographed and old paper ([#53](https://github.com/furkancavlak/planfilm/pull/53), [#61](https://github.com/furkancavlak/planfilm/pull/61), [#70](https://github.com/furkancavlak/planfilm/pull/70), [#80](https://github.com/furkancavlak/planfilm/pull/80), [#112](https://github.com/furkancavlak/planfilm/pull/112)).
- Studio says when a drawing was probably read wrong, and why ([#99](https://github.com/furkancavlak/planfilm/pull/99)).
- The built scene is compared with the plan before rendering ([#47](https://github.com/furkancavlak/planfilm/pull/47)).
- The one-line installer takes the latest release instead of `main`. `PLANFILM_VERSION` chooses another version ([#23](https://github.com/furkancavlak/planfilm/pull/23)).

## 1.0.1 (2026-12-25)

**Security**

- Every address and shape from a plan or a drawing is checked before it reaches the Studio page ([#17](https://github.com/furkancavlak/planfilm/pull/17)).

**Fixed**

- Metres typed with a comma (`17,20`) are read correctly in every browser language ([#20](https://github.com/furkancavlak/planfilm/pull/20)).
- Sinks and window sills no longer render black ([#16](https://github.com/furkancavlak/planfilm/pull/16), by @themirproject).
- Signing in to Claude Code or Codex from the Studio opens a visible terminal on macOS and Linux ([#15](https://github.com/furkancavlak/planfilm/pull/15), by @themirproject).
- Room names are read with whichever reader knows Turkish, and Doctor and the Studio say when Turkish is missing ([#13](https://github.com/furkancavlak/planfilm/pull/13), by @jwalith4418-Mj).

**Docs**

- Current steps for opening PlanFilm on macOS for the first time ([#18](https://github.com/furkancavlak/planfilm/pull/18), by @themirproject).

## 1.0.0 (2026-12-21)

The first public release. See its [release notes](https://github.com/furkancavlak/planfilm/releases/tag/v1.0.0).
