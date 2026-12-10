# dota-tables

Versioned Dota 2 game data shared across `dota-parse`, `dota-bc-bot` and `dota-workshop`: frozen id vocabularies,
per-build KeyValues tables, and VPK-derived map data (fog-of-war grid, rune spawners, ground heights). The package is pure
Python standard library, with no third-party runtime dependencies.

## Contents

- `dotatables/tables/vocab/`: frozen integer-id lists (`abilities.json`, `items.json`, `modifiers.json`, `heroes.json`)
  and their canonical hash (`dotatables.vocab.vocab_hash()`).
- `dotatables/tables/builds/<build>/`: per-build static tables (`abilities.json`, `units.json`, `items.json`,
  `cast_points.json`, `game.json`) generated from pinned
  [GameTracking-Dota2](https://github.com/SteamTracking/GameTracking-Dota2) commits (`scripts/update_tables.py`,
  [SOURCES.md](dotatables/tables/SOURCES.md)).
- `dotatables/maps/<vpk_id>/`: fog-of-war grid + rune spawners (`fow.bin.gz`) and ground-height grid (`ground.json.gz`)
  extracted from `dota.vpk` (`scripts/map_extract.py`, [docs/map-extract.md](docs/map-extract.md)).

## Supported builds

| Patch | Server builds | KV set (`builds/`) | Map (`maps/`) |
|---|---|---|---|
| 7.42 | 6980–6993 | A (`6987`) | `7fc24ff13fcbe684` |
| 7.42a | 6995–6999 | B (`6997`) | `7fc24ff13fcbe684` |
| 7.42a (Dark Carnival) | 7001–7005 | C (`7010`) | `7fc24ff13fcbe684` |
| 7.42a (Dark Carnival) | 7006–7011 | C (`7010`) | `bb596a9cfe0ccd13` |
| later builds | 7013–7023 | D (`7023`) | `5676956ce31bae0a` |

Builds 6980–6999 and 7001–7005 share the 2394-tree map (`7fc24ff1...`); builds 7006–7011 ship `bb596a9c...` (2396 trees);
builds 7013–7023 ship `5676956c...` (2405 trees). Set D and map `5676956c...` were added by the automatic build check
(`.github/workflows/check-builds.yml`); MidDuel uses builds up to 7010 only.

## Usage

```bash
uv sync --extra test
uv run pytest tests                       # or: python -m unittest discover -s tests
```

Other projects depend on it by git URL, e.g. `dotatables @ git+https://github.com/lasthitlab/dota-tables@<commit>`.
The map extraction scripts need numpy (`uv sync --extra map`).

Regenerate KV tables from GameTracking-Dota2 (cached in `~/.cache/dotatables/npc` or `$DOTATABLES_NPC_CACHE`):

```bash
python scripts/update_tables.py
python scripts/update_tables.py --offline
```

## License and game data

The code (`dotatables/*.py`, `scripts/`, `tests/`) is under the MIT License ([LICENSE](LICENSE)).

The data files under `dotatables/tables/` and `dotatables/maps/` are derived from Dota 2's game files (via
GameTracking-Dota2 and `dota.vpk`; [THIRD_PARTY.md](THIRD_PARTY.md)). They are not covered by the MIT License: the
underlying game data belongs to Valve Corporation, and they are provided only so that the dependent projects can
reproduce their results, with no claim of ownership. If you are a rights holder and want something removed, email
[lasthitlab@proton.me](mailto:lasthitlab@proton.me).

Dota 2 is a trademark of Valve Corporation. This project is not affiliated with or endorsed by Valve.

## Citation and contact

dota-tables supports the [MidDuel](https://huggingface.co/datasets/lasthitlab/MidDuel) dataset and
[dota-bc-bot](https://github.com/lasthitlab/dota-bc-bot); please cite MidDuel (its dataset card gives the BibTeX).
Questions and bug reports: open an issue, or email [lasthitlab@proton.me](mailto:lasthitlab@proton.me).
