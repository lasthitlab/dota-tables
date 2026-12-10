# Third-party software and sources

- Per-build KV tables (`dotatables/tables/builds/`) are generated from
  [GameTracking-Dota2](https://github.com/SteamTracking/GameTracking-Dota2) at the commits pinned in
  `dotatables/tables/SOURCES.md`.
- Map data (`dotatables/maps/`) is extracted from `dota.vpk` using
  [Source2Viewer-CLI](https://github.com/ValveResourceFormat/ValveResourceFormat) (ValveResourceFormat, MIT, v20.1).

These data files are derived from Valve's game files and are not covered by this repository's MIT License; see the
README's "License and game data".

Dota 2 is a trademark of Valve Corporation. This project is not affiliated with or endorsed by Valve.
