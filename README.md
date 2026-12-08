The default player classes for [Fatal Contact](https://github.com/zees-games/game-fatal-contact): one class per team, each with a rigged body model, and its LODs. This repo holds only the manifest (`classes.json`), credits and tools. The models are on the GameSpice CDN and you fetch them with `./fetch-content.sh`.

Store page: [FC Player Classes (asset 152)](https://moddingcommunity.com/a/152-fc-player-classes)

| SWAT (team 1) | Military (team 2) |
|---|---|
| ![SWAT LOD0, LOD1, LOD2](https://raw.githubusercontent.com/zees-games/fc-player-classes/main/docs/img/swat_lods.jpg) | ![Military LOD0, LOD1, LOD2](https://raw.githubusercontent.com/zees-games/fc-player-classes/main/docs/img/military_lods.jpg) |

## Download / Getting started

This is a content pack for a GameSpice game, not a standalone download. Install [Godot 4.7](https://godotengine.org/download), then let [gs-bootstrap](https://github.com/gamespice-platform/bootstrap) clone the game and link this pack into it:

```bash
git clone https://github.com/gamespice-platform/bootstrap.git
cd gs-bootstrap
./bootstrap.sh
```

The large content files are not in git: `./fetch-content.sh` here (or bootstrap) fetches them as pinned in `content.lock.json`.

A ready-to-play bundle is not available yet; it is planned with the games' next release.

## What's in it

| What | Count | Which |
| --- | --- | --- |
| Classes (`classes.json`) | 2 | SWAT, Military |

## Classes

| Class | Team | Body file | LOD tris (0 / 1 / 2) |
|---|---|---|---|
| SWAT | 1 (side a) | `fc_swat.glb` | 9999 / 3000 / 1200 |
| Military | 2 (side b) | `fc_military.glb` | 9998 / 2997 / 784 |

Both bodies use the gs-player-char kit skeleton (43 bones, 1.8 m), so every kit animation plays on them. Each one ships as a `.glb` with PNG/JPEG textures and as a `.webp.glb` for web builds. The schema is in [docs/manifest.md](docs/manifest.md).

## Quick start

| Step | Command |
|---|---|
| Fetch the models into `assets/models/` | `./fetch-content.sh` (Windows: `fetch-content.ps1`) |
| Check the manifest | `python3 tools/models.py check` |
| Check the fetched files against the manifest | `python3 tools/models.py check --files` |

Fatal Contact loads a team body by file name (`<body_id>.glb`) from its team-body folders, so the fetched files drop in without being renamed.

## Updating a model

| Step | Command |
|---|---|
| Prepare the body with gs-player-char's avatar prep | see [docs/models.md](docs/models.md) |
| Copy the prepared kit GLBs into `assets/models/` | `python3 tools/models.py stage <prep out dir>` |
| Pin bytes and sha256 into `classes.json` | `python3 tools/models.py pin` |
| Publish and update `content.lock.json` | `tools/publish.sh <version> --token-file <creator token>` |

Commit `classes.json` and `content.lock.json` together. Model files are never committed.

## Quality and ongoing improvement

These models keep improving: LOD tuning, far impostors, compressed textures and first-person arm fixes are tracked on Nightly under the fc-player-classes project. Re-fetch after a new lock lands.

## Status

This repository is still a big work in progress and in active development. A lot already works, but it is not ready for general release or use yet: expect rough edges, crashes and breaking changes. No dates are promised.

- Models and class definitions are added progressively and quality keeps improving; see the quality note above.
- It is meant for games built on GameSpice (see [gs-bootstrap](https://github.com/gamespice-platform/bootstrap)) and is one part of a very large codebase: many addons and many games, which is a big part of why things take time to finish and polish.
- Report problems on the [issue tracker](https://github.com/zees-games/fc-player-classes/issues).

## Credits

| Model | Author | Licence |
|---|---|---|
| SWAT operator | SpatialNeglect, from parts by bobeer, VassKacsoHunor, Simon Coenen, Bzovius, Albin, Shedmon and h1ggs | CC BY 4.0 |
| Military character | jayb3e | CC BY 4.0 |

Full credits with links are in [CREDITS.md](CREDITS.md). The code and manifest are MIT ([LICENSE](LICENSE)). Per-file licences are in `licence.json` and `assets/models/licence.json`.
