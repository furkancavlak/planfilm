# Changelog

What changed for people who use PlanFilm. The newest version is on top; the maintainer updates this file with each [release](https://github.com/furkancavlak/planfilm/releases).

## Unreleased

- The one-line installer takes the latest release instead of `main`. `PLANFILM_VERSION` chooses another version.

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
