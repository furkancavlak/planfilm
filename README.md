<div align="center">

<img src=".github/readme/lang-en-on.webp" height="36" alt="English">&nbsp;<a href="README.tr.md"><img src=".github/readme/lang-tr-off.webp" height="36" alt="Türkçe"></a>

<img src=".github/readme/en/hero.webp" width="800" alt="PlanFilm: from floor plan to walkthrough film. The example shows a pool with a pink flamingo float, an open-plan living room and kitchen, and a wide view of the stone house and garden.">

A free app that turns a floor plan drawing into a furnished home and a film that walks through it.

<a href="#tell-your-agent-it-installs"><img src=".github/readme/en/btn-kur.webp" height="44" alt="Install with your agent"></a>
<a href="https://youtu.be/KnTww3LzX6o"><img src=".github/readme/en/btn-video.webp" height="44" alt="Watch the video"></a>
<a href="docs/manual.md"><img src=".github/readme/en/btn-kilavuz.webp" height="44" alt="Read the guide"></a>

**Windows** · **macOS** · **Linux** &nbsp;·&nbsp; free and open source, runs on your own computer

<img src="https://img.shields.io/badge/licence-MIT-50ad9c?style=flat-square" alt="Licence: MIT">
<img src="https://img.shields.io/badge/Python-3.11%2B-50ad9c?style=flat-square" alt="Python 3.11 or newer">
<img src="https://img.shields.io/badge/Blender-4.5%20LTS-50ad9c?style=flat-square" alt="Blender 4.5 LTS">
<a href="https://github.com/furkancavlak/planfilm/actions/workflows/verify.yml"><img src="https://github.com/furkancavlak/planfilm/actions/workflows/verify.yml/badge.svg" alt="Checks"></a>
<a href="https://github.com/furkancavlak/planfilm/stargazers"><img src="https://img.shields.io/github/stars/furkancavlak/planfilm?style=flat-square&color=50ad9c&label=stars" alt="Stars"></a>
<a href="https://github.com/furkancavlak/planfilm/forks"><img src="https://img.shields.io/github/forks/furkancavlak/planfilm?style=flat-square&color=50ad9c&label=forks" alt="Forks"></a>
<br>
<img src="https://hits.sh/github.com/furkancavlak/planfilm.svg?style=flat-square&label=visitors&color=50ad9c" alt="Visitors">
<img src="https://img.shields.io/github/last-commit/furkancavlak/planfilm?style=flat-square&color=50ad9c&label=last%20update" alt="Last update">
<a href="https://github.com/furkancavlak/planfilm/issues"><img src="https://img.shields.io/github/issues/furkancavlak/planfilm?style=flat-square&color=50ad9c&label=open%20issues" alt="Open issues"></a>
<a href="https://github.com/furkancavlak/planfilm/pulls"><img src="https://img.shields.io/badge/contributions-welcome-50ad9c?style=flat-square" alt="Contributions welcome"></a>

</div>

## Tell your agent, it installs

If you use an AI coding assistant such as Claude Code or Codex, copy this sentence and paste it in. It does the setup, then you run everything from the PlanFilm page in your browser.

```text
Download this repository, read its INSTALL.md and set PlanFilm up for me: https://github.com/furkancavlak/planfilm
```

<div align="center">

<picture>
  <source media="(max-width: 600px)" srcset=".github/readme/en/ajan-mobil.webp">
  <img src=".github/readme/en/ajan.webp" width="800" alt="Three cards show pasting a prompt, the agent's setup checklist, and the PlanFilm Studio upload screen.">
</picture>

</div>

Studio supports Turkish and English. Use the TR / EN switch at the top to change languages. Choose **Try the Avlu example** on the first screen to try Studio with a sample plan.

[→ What the agent does, step by step](INSTALL.md)

## From plan to film, one flow

Upload a picture of the floor plan and type how wide the house is. PlanFilm finds the walls, rooms, doors and windows and furnishes the home. You check the plan and the furniture, choose what the garden has and how large the film is; the shots, light, titles and music are done for you.

<div align="center">

<img src=".github/readme/demo.webp" width="800" alt="A 15 second film made with PlanFilm from the example plan: the drawing, brick walls going up, the tiled roof closing, the pool in front of the stone house, the living room, the whole garden.">

<img src=".github/readme/en/studio.webp" width="800" alt="PlanFilm Studio screenshots: switches for the garden, pool and seating area, followed by the furnished floor plan in the plan editor.">

</div>

[→ How the walkthrough is filmed (Turkish)](docs/tur-yapim.md)

## One stone house, finished inside and out

Version 2 offers one look and fills it: tiled roof, stone walls, furnished rooms, and a garden with a pool, loungers, a dining corner, flowers and lights. It is made for detached houses with one or two storeys. The garden and each of its parts can be switched off.

Plans saved with one of the ten styles and gardens of version 1 still open and keep their look.

[→ The film in the manual](docs/manual.md#the-edited-film) &nbsp;·&nbsp; [→ Textures and light](docs/manual.md#textures-and-light)

## Your agent as architect, interior designer and critic

This part is optional and off by default. If you connect Claude Code or Codex with your own account, three roles look at your drawing and your draft, and nothing is saved without your approval.

<div align="center">

<picture>
  <source media="(max-width: 600px)" srcset=".github/readme/en/roller-mobil.webp">
  <img src=".github/readme/en/roller.webp" width="800" alt="Three role cards: the architect reviews the drawing, the interior designer compares layouts, the visual critic looks at a Blender draft frame.">
</picture>

</div>

Model calls go to the provider you chose and can use up your quota or cost money. Drawings are sent only after you turn sharing on. A separate MCP connection lets an outside agent read the open plan and suggest a route for you to review.

[→ Connection, privacy and limits (Turkish)](docs/model-agents.md) &nbsp;·&nbsp; [→ Connecting an agent over MCP (Turkish)](docs/mcp.md)

## Install

Download the [latest release](https://github.com/furkancavlak/planfilm/releases/latest) (Source code, zip), then start PlanFilm the way your computer prefers. It sets up its own Python packages and opens in your browser at `http://127.0.0.1:8848/`.

<div align="center">

<picture>
  <source media="(max-width: 600px)" srcset=".github/readme/en/kurulum-mobil.webp">
  <img src=".github/readme/en/kurulum.webp" width="800" alt="Three platform cards: on Windows double-click start.cmd, on macOS double-click PlanFilm.command, on Linux run ./start.sh.">
</picture>

</div>

Or one line in a terminal, without downloading first. It installs the latest release into a `PlanFilm` folder in your home folder; run it again to update.

```sh
curl -fsSL https://raw.githubusercontent.com/furkancavlak/planfilm/main/kur.sh | sh
```

```powershell
irm https://raw.githubusercontent.com/furkancavlak/planfilm/main/kur.ps1 | iex
```

| You need | Notes |
| --- | --- |
| Python 3.11 or newer | The Windows launcher offers to install Python 3.12 if none is found. |
| Blender 4.5 LTS | Needed for pictures and films, not for editing the plan. `python install.py --blender` downloads it into the project folder: about 400 MB, about 1.5 GB on disk, no admin rights. |
| A graphics card | Optional. Without a supported GPU, Blender renders on the CPU, only slower. |
| Film pack | Free stone, tile, fabric and furniture for the film, with the whole set of the stone house (about 190 MB). The launcher asks once; Studio also has a button for it, or run `python install.py --film-pack`. |
| Material pack | Optional. `python install.py --materials` adds the CC0 textures (about 71 MB). |

| If this happens | Do this |
| --- | --- |
| Blender is not found | Run `python install.py --blender`, or write the full path of your Blender on one line in `local/blender-path.txt`. |
| Port 8848 is busy | Start on another port: `python install.py --port 8849`. |
| macOS will not open `PlanFilm.command` | Click Done, then go to System Settings > Privacy & Security, scroll down to Security and click Open Anyway. Once is enough. |
| You want to stop PlanFilm | `python install.py --stop`, or close the window if you started it with `start.cmd`. |

[→ Every installer option](INSTALL.md)

## Made with PlanFilm

Blender frames of the example home, made with version 1 and its different facades, gardens and styles. Version 2 offers the stone house.

<div align="center">

<img src=".github/readme/mozaik.webp" width="800" alt="A mosaic of PlanFilm renders: a modern house with a pool, a stone house, a Bodrum house with blue shutters and lavender, living rooms in several styles, a sofa close-up and a dark timber house in autumn.">

</div>

## How it works

A drawing becomes a plan you can check, and only the plan you approved goes to Blender. Each step is its own part of the code, so you can see where a result came from.

<div align="center">

<picture>
  <source media="(max-width: 600px)" srcset=".github/readme/en/nasil-mobil.webp">
  <img src=".github/readme/en/nasil.webp" width="800" alt="Five steps: drawing, reading walls and rooms, your check, the 3D scene in Blender, stills and film.">
</picture>

</div>

[→ The plan format](docs/contract.txt) &nbsp;·&nbsp; [→ Notes for contributors (Turkish)](AGENTS.md)

## Find your way in

| Use | Run | Build |
| --- | --- | --- |
| [Full manual](docs/manual.md) | [Installer and its options](INSTALL.md) | [Plan format](docs/contract.txt) |
| [Agents and privacy (Turkish)](docs/model-agents.md) | [Connect an agent over MCP (Turkish)](docs/mcp.md) | [Notes for contributors (Turkish)](AGENTS.md) |
| [The look of the renders (Turkish)](docs/art-direction.md) | [Making the tour (Turkish)](docs/tur-yapim.md) | [Camera motion (Turkish)](docs/tur-hareket.md) |
| [Gardens and landscape (Turkish)](docs/tur-peyzaj.md) | [Tour automation (Turkish)](docs/tur-otomasyon.md) | [How these README panels are made](tools/readme/) |

## What's ready, what's next

**Ready today**

- [x] A stone house with furnished rooms and a full garden
- [x] A finished film with titles and music, from a 360p draft to 1080p (4K is offered; a whole film in it has not been tried yet)
- [x] Realistic pictures and a home tour film, made in Blender
- [x] Runs on your own computer
- [x] Your agent in three separate roles: architect, interior designer and critic
- [x] Three short steps from the plan to the film
- [x] One click puts a ready furniture set into an empty room

**Planned**

- [ ] The surroundings modelled from the home's real plot ([#8](https://github.com/furkancavlak/planfilm/issues/8))
- [ ] A virtual tour you can walk through on the web ([#9](https://github.com/furkancavlak/planfilm/issues/9))
- [ ] Clients decorate the interior on the web with one click ([#11](https://github.com/furkancavlak/planfilm/issues/11))
- [ ] A photorealistic film look ([#12](https://github.com/furkancavlak/planfilm/issues/12))
- [ ] And many more ideas: [see everything on the roadmap](https://github.com/furkancavlak/planfilm/issues?q=is%3Aissue+is%3Aopen+label%3Aroadmap)

Smaller open tasks, such as the English interface and reports from real Macs, are in the [issues](https://github.com/furkancavlak/planfilm/issues). Have an idea or found a problem? [Open one](https://github.com/furkancavlak/planfilm/issues/new).

Questions go to [Discussions](https://github.com/furkancavlak/planfilm/discussions); how to help, with or without code, is in [CONTRIBUTING.md](CONTRIBUTING.md).

## Built in the open

PlanFilm is MIT licensed: you may use, change and share it, also for paid work, as long as the copyright line and licence text stay in the copies. It was made by Furkan Cavlak, who shares his work on [YouTube](https://www.youtube.com/@furkancavlak).

- Textures, panoramas and models come from [Poly Haven](https://polyhaven.com/license) and [ambientCG](https://docs.ambientcg.com/license/) under CC0. They are downloaded on request into `local/` and are not part of this repository.
- The stone house's own furniture, garden pieces, rugs, paintings and tiles are MIT like the program: use, change and share them. Furkan Cavlak made the models with [Tripo Studio](https://studio.tripo3d.ai/) from product pictures drawn by an AI image tool; the rugs, paintings and tiles are AI-made pictures too. Five pieces of the set are Poly Haven models (CC0). Every record in `planfilm/furniture/models/` names its source and licence.
- The roof shapes use a straight skeleton ported from Max Zhao's [gingerplan](https://github.com/mzhao1599/gingerplan) (MIT); the notice is in `planfilm/building/roofs.py`.
- Rendering is done by [Blender](https://www.blender.org/), which you install separately.

**What it is not.** PlanFilm makes presentation pictures and films, not construction drawings. Check the measurements and every opening with your architect before you build, and treat the roof, facade, garden and pool as illustrations. Clear, straight drawings work best; dimension lines, hatching, thin walls and low-quality scans often need correcting by hand.

If PlanFilm was useful to you, a star on this repository helps other people find it.

[MIT licence](LICENSE)
