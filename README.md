# dota-tables

Versioned Dota 2 game data shared across `dota-parse`, `dota-bc-bot` and `dota-workshop`: frozen id vocabularies,
per-build KeyValues tables, and VPK-derived map data (fog-of-war grid, rune spawners, ground heights). Pure Python
standard library with zero third-party runtime dependencies.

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
| 7.42a (Dark Carnival) | 7006–7010 | C (`7010`) | `bb596a9cfe0ccd13` |

Builds 6980–6999 and 7001–7005 share the 2394-tree map (`7fc24ff1...`); builds 7006–7010 ship `bb596a9c...` (2396 trees).

## Usage

```bash
pip install -e .
python -m unittest discover -s tests
```

Regenerate KV tables from GameTracking-Dota2 (cached in `~/.cache/dotatables/npc` or `$DOTATABLES_NPC_CACHE`):

```bash
python scripts/update_tables.py
python scripts/update_tables.py --offline
```

## License

MIT License ([LICENSE](LICENSE)). Third-party notices in [THIRD_PARTY.md](THIRD_PARTY.md).

Dota 2 is a trademark of Valve Corporation. This project is not affiliated with or endorsed by Valve.
