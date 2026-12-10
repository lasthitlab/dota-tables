"""Check SteamTracking/GameTracking-Dota2 for new Dota 2 builds and optionally apply updates.

Pure stdlib (plus numpy only when --vpk/--vrf is used for map_extract.py).

Usage:
    python scripts/check_new_builds.py [--apply] [--vpk PATH --vrf PATH] [--json-out FILE] [--md-out FILE]
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import update_tables as ut
from dotatables import maps, vocab

REPO = "SteamTracking/GameTracking-Dota2"
API = f"https://api.github.com/repos/{REPO}"
RAW = f"https://raw.githubusercontent.com/{REPO}"


def _headers() -> dict[str, str]:
    h = {"User-Agent": "dota-tables-build-check"}
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if tok:
        h["Authorization"] = f"Bearer {tok}"
    return h


def _get_json(url: str) -> Any:
    req = urllib.request.Request(url, headers=_headers())
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def _get_text(url: str) -> str:
    req = urllib.request.Request(url, headers=_headers())
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", errors="replace")


def _manifest_vpk_sha1(sha: str) -> str | None:
    txt = _get_text(f"{RAW}/{sha}/manifests/manifest_373301.txt")
    for line in txt.splitlines():
        if "maps\\dota.vpk" in line or "maps/dota.vpk" in line:
            parts = line.split()
            for p in parts:
                if re.fullmatch(r"[0-9a-f]{40}", p):
                    return p
    return None


def _diff_kv_tables(ref_dir: Path, gen_dir: Path) -> dict[str, list[str]]:
    """Compare the 5 generated JSON tables ignoring top-level 'source'."""
    diffs: dict[str, list[str]] = {}
    for p in sorted(ref_dir.glob("*.json")):
        a = json.loads(p.read_text())
        b = json.loads((gen_dir / p.name).read_text())
        a.pop("source", None)
        b.pop("source", None)
        if a == b:
            continue
        notes: list[str] = []
        if p.name == "abilities.json":
            ra, rb = a["tables"]["abilities"]["rows"], b["tables"]["abilities"]["rows"]
            cols = a["tables"]["abilities"]["columns"]
            for k in sorted(set(ra) | set(rb)):
                if ra.get(k) != rb.get(k):
                    ch = [(cols[i], ra[k][i], rb[k][i]) for i in range(len(cols)) if ra.get(k, [None]*len(cols))[i] != rb.get(k, [None]*len(cols))[i]]
                    notes.append(f"{k}: {ch}")
        elif p.name == "cast_points.json":
            aa, ab = a["abilities"], b["abilities"]
            for k in sorted(set(aa) | set(ab)):
                if aa.get(k) != ab.get(k):
                    notes.append(f"{k}: {aa.get(k)} -> {ab.get(k)}")
        else:
            notes.append("data payload changed")
        diffs[p.name] = notes
    return diffs


def check(cache_dir: Path) -> dict[str, Any]:
    cur_max_kv = max(hi for _, _, hi in vocab.KVS)
    cur_max_map = max(hi for _, _, hi in maps.MAPS)
    cur_max = max(cur_max_kv, cur_max_map)
    latest_kv_key = vocab.KVS[-1][0]
    latest_kv_build = vocab.KV_BUILD[latest_kv_key]
    base_sha = ut.BUILDS[latest_kv_build]

    cmp = _get_json(f"{API}/compare/{base_sha}...HEAD")
    new_builds: list[tuple[int, str, str]] = []
    for c in cmp.get("commits", []):
        msg = c["commit"]["message"].splitlines()[0]
        m = re.match(r"^(\d{4,5})\s*\|", msg)
        if m:
            b = int(m.group(1))
            if b > cur_max:
                new_builds.append((b, c["sha"], c["commit"]["committer"]["date"]))
    new_builds.sort()
    if not new_builds:
        return {
            "status": "UP_TO_DATE",
            "current_max_build": cur_max,
            "latest_build": cur_max,
            "new_builds": [],
            "kv_changed": False,
            "map_changed": False,
        }

    latest_build, latest_sha, latest_date = new_builds[-1]
    old_vpk_sha1 = _manifest_vpk_sha1(base_sha)
    new_vpk_sha1 = _manifest_vpk_sha1(latest_sha)
    map_changed = (old_vpk_sha1 != new_vpk_sha1)

    # Dry-run update_tables.py for latest_build
    ut.BUILDS[str(latest_build)] = latest_sha
    with tempfile.TemporaryDirectory() as td:
        ut.main(["--build", str(latest_build), "--cache", str(cache_dir), "--out", td])
        kv_diffs = _diff_kv_tables(vocab.BUILDS / latest_kv_build, Path(td) / str(latest_build))
    kv_changed = bool(kv_diffs)

    if map_changed:
        status = "MAP_CHANGED"
    elif kv_changed:
        status = "KV_CHANGED"
    else:
        status = "HOTFIX"

    return {
        "status": status,
        "current_max_build": cur_max,
        "latest_build": latest_build,
        "latest_sha": latest_sha,
        "latest_date": latest_date,
        "first_new_build": new_builds[0][0],
        "new_builds": [{"build": b, "sha": s, "date": d} for b, s, d in new_builds],
        "kv_changed": kv_changed,
        "kv_diffs": kv_diffs,
        "map_changed": map_changed,
        "old_vpk_sha1": old_vpk_sha1,
        "new_vpk_sha1": new_vpk_sha1,
    }


def _next_kv_key() -> str:
    last = vocab.KVS[-1][0]
    assert len(last) == 1 and "A" <= last < "Z", f"unexpected KV set key {last!r}"
    return chr(ord(last) + 1)


def _extend_range_in_file(path: Path, old_hi: int, new_hi: int) -> None:
    text = path.read_text()
    pattern = rf"(\([^)]*,\s*){old_hi}(\))"
    matches = list(re.finditer(pattern, text))
    if not matches:
        raise RuntimeError(f"{path}: could not find range ending in {old_hi}")
    m = matches[-1]
    path.write_text(text[:m.start()] + f"{m.group(1)}{new_hi}{m.group(2)}" + text[m.end():])


def apply_update(rep: dict[str, Any], cache_dir: Path, vpk: Path | None, vrf: Path | None) -> list[str]:
    actions: list[str] = []
    if rep["status"] == "UP_TO_DATE":
        return actions

    lo, hi = rep["first_new_build"], rep["latest_build"]
    cur_max = rep["current_max_build"]
    sha = rep["latest_sha"]
    vocab_py = ROOT / "dotatables" / "vocab.py"
    maps_py = ROOT / "dotatables" / "maps.py"

    # 1. KV update
    if not rep["kv_changed"]:
        _extend_range_in_file(vocab_py, cur_max, hi)
        actions.append(f"Extended latest KV set in `dotatables/vocab.py` to `{hi}` (no KV data diff).")
    else:
        new_key = _next_kv_key()
        bstr = str(hi)
        # Update scripts/update_tables.py BUILDS
        ut_py = ROOT / "scripts" / "update_tables.py"
        ut_txt = ut_py.read_text()
        ut_txt = re.sub(r'(\nBUILDS\s*=\s*\{[^}]+)(\})', rf'\1,\n          "{bstr}": "{sha}"\2', ut_txt, count=1)
        ut_py.write_text(ut_txt)

        # Update tests/fixtures/npc_md5.json
        man_path = ROOT / "tests" / "fixtures" / "npc_md5.json"
        man = json.loads(man_path.read_text())
        ref_files = sorted(next(iter(man.values())).keys())
        man[sha] = {rel: hashlib.md5((cache_dir / sha / rel).read_bytes()).hexdigest() for rel in ref_files}
        man_path.write_text(json.dumps(man, indent=2, sort_keys=True) + "\n")

        # Generate builds/<hi>/
        subprocess.check_call([sys.executable, str(ut_py), "--build", bstr, "--offline", "--cache", str(cache_dir)])

        # Register new KV set in dotatables/vocab.py
        v_txt = vocab_py.read_text()
        # KVS is one line of tuples: append before the line's closing parenthesis
        v_txt, n = re.subn(r'^(KVS\s*=\s*\(.*)\)\s*$', rf'\1, ("{new_key}", {lo}, {hi}))', v_txt, count=1, flags=re.M)
        assert n == 1, "vocab.py: no one-line KVS"
        v_txt = re.sub(r'(KV_BUILD\s*=\s*\{[^}]+)(\})', rf'\1, "{new_key}": "{bstr}"\2', v_txt, count=1)
        vocab_py.write_text(v_txt)

        # Update SOURCES.md
        src_md = ROOT / "dotatables" / "tables" / "SOURCES.md"
        s_txt = src_md.read_text()
        # a row after the last row of the KV set table (| set | build | `commit` | note |)
        lines = s_txt.split("\n")
        last = max(i for i, l in enumerate(lines) if re.match(r"^\| [A-Z] \| \d+ \| `[0-9a-f]{40}` \|", l))
        lines.insert(last + 1, f"| {new_key} | {bstr} | `{sha}` | {lo}–{hi} (auto-generated by check_new_builds.py) |")
        s_txt = "\n".join(lines)
        # Update md5 table header & rows
        builds = sorted(p.name for p in (ROOT / "dotatables" / "tables" / "builds").iterdir())
        files = sorted(p.name for p in (ROOT / "dotatables" / "tables" / "builds" / builds[0]).iterdir())
        hdr = "| file | " + " | ".join(builds) + " |\n|" + "|".join(["---"] * (len(builds) + 1)) + "|"
        rows = []
        for f in files:
            sums = [f"`{hashlib.md5((ROOT / 'dotatables' / 'tables' / 'builds' / b / f).read_bytes()).hexdigest()}`" for b in builds]
            rows.append(f"| `{f}` | " + " | ".join(sums) + " |")
        new_tbl = hdr + "\n" + "\n".join(rows)
        s_txt, n = re.subn(r"\| file \| \d+ \|[\s\S]*?(?=\n\nTo regenerate)", lambda m: new_tbl, s_txt, count=1)
        assert n == 1, "SOURCES.md: no md5 table (| file | <build> | ...)"
        src_md.write_text(s_txt)
        actions.append(f"Added KV set `{new_key}` (`builds/{bstr}/`, `{lo}–{hi}`) from `{sha[:10]}`.")

    # 2. Map update
    if not rep["map_changed"]:
        _extend_range_in_file(maps_py, cur_max, hi)
        actions.append(f"Extended latest map range in `dotatables/maps.py` to `{hi}` (`dota.vpk` unchanged).")
    elif vpk and vrf:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            subprocess.check_call([sys.executable, str(ROOT / "scripts" / "map_extract.py"),
                                   "--vpk", str(vpk), "--vrf", str(vrf), "--out", str(out)])
            subprocess.check_call([sys.executable, str(ROOT / "scripts" / "fow_pack.py"),
                                   str(out), str(out / "fow.bin")])
            meta = json.loads((out / "meta.json").read_text())
            vpk_id = meta["vpk_sha256"][:16]
            latest_map_id = maps.MAPS[-1][0]
            ref_dir = maps.DIR / latest_map_id
            same_fow = gzip.decompress((ref_dir / maps.FOW).read_bytes()) == (out / "fow.bin").read_bytes()
            same_grd = gzip.decompress((ref_dir / maps.GROUND).read_bytes()) == (out / "ground.json").read_bytes()
            if same_fow and same_grd:
                _extend_range_in_file(maps_py, cur_max, hi)
                actions.append(f"`dota.vpk` changed (`{vpk_id}`), but extracted `fow.bin` & `ground.json` are byte-identical to `{latest_map_id}`; extended `MAPS` to `{hi}`.")
            else:
                dst = maps.DIR / vpk_id
                dst.mkdir(parents=True, exist_ok=True)
                with open(dst / maps.FOW, "wb") as f:
                    f.write(gzip.compress((out / "fow.bin").read_bytes(), compresslevel=9, mtime=0))
                with open(dst / maps.GROUND, "wb") as f:
                    f.write(gzip.compress((out / "ground.json").read_bytes(), compresslevel=9, mtime=0))
                shutil.copy2(out / "meta.json", dst / "meta.json")
                m_txt = maps_py.read_text()
                m_txt = re.sub(r'(MAPS\s*=\s*\([\s\S]*?)(\n\))', rf'\1\n    ("{vpk_id}", {lo}, {hi}),\2', m_txt, count=1)
                maps_py.write_text(m_txt)
                actions.append(f"Extracted new map `dotatables/maps/{vpk_id}/` (`trees={meta['trees']}`) and registered `{lo}–{hi}` in `MAPS`.")
    else:
        actions.append(f"**Action required**: `dota.vpk` changed (`{rep['old_vpk_sha1'][:10]}` -> `{rep['new_vpk_sha1'][:10]}`); re-run with `--vpk` and `--vrf` to extract the new map.")

    return actions


def format_markdown(rep: dict[str, Any], actions: list[str]) -> str:
    lines = [
        f"## Dota 2 build update: `{rep['current_max_build']}` → `{rep['latest_build']}` (`{rep['status']}`)",
        "",
        f"- **New builds**: {', '.join(str(x['build']) for x in rep['new_builds'])}",
        f"- **Latest GameTracking-Dota2 commit**: `{rep.get('latest_sha', '')}` ({rep.get('latest_date', '')})",
        f"- **KV changed**: `{rep['kv_changed']}`",
        f"- **Map (`dota.vpk`) changed**: `{rep['map_changed']}` (`{rep.get('old_vpk_sha1')}` → `{rep.get('new_vpk_sha1')}`)",
        "",
    ]
    if rep.get("kv_diffs"):
        lines.append("### KV payload diffs")
        for fn, notes in rep["kv_diffs"].items():
            lines.append(f"- **`{fn}`** ({len(notes)} changes):")
            for n in notes[:20]:
                lines.append(f"  - `{n}`")
        lines.append("")
    if actions:
        lines.append("### Applied changes")
        for a in actions:
            lines.append(f"- {a}")
        lines.append("")
    lines.extend([
        "### Review checklist",
        "- [ ] Check whether any new hero/ability/item/modifier requires appending to frozen `vocab/` (note: changes `vocab_hash()`).",
        "- [ ] Update `tests/test_maps.py`, `tests/test_tables.py`, and `README.md` if new build ranges were added.",
        "- [ ] Test a sample `.dem` from the new build with `dota-parse` (`scripts/parse.py` + `datacheck`).",
    ])
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Check GameTracking-Dota2 for new builds and optionally apply updates.")
    ap.add_argument("--apply", action="store_true", help="Apply updates to the working tree.")
    ap.add_argument("--vpk", type=Path, default=None, help="Path to new game/dota/maps/dota.vpk (when map changed).")
    ap.add_argument("--vrf", type=Path, default=None, help="Path to Source2Viewer-CLI executable (when map changed).")
    ap.add_argument("--cache", type=Path, default=Path(os.environ.get("DOTATABLES_NPC_CACHE",
                    os.environ.get("DOTABC_NPC_CACHE", Path.home() / ".cache/dotatables/npc"))))
    ap.add_argument("--json-out", type=Path, default=None)
    ap.add_argument("--md-out", type=Path, default=None)
    a = ap.parse_args(argv)

    rep = check(a.cache)
    actions = apply_update(rep, a.cache, a.vpk, a.vrf) if a.apply else []
    if a.json_out:
        a.json_out.write_text(json.dumps({**rep, "actions": actions}, indent=2) + "\n")
    if a.md_out and rep["status"] != "UP_TO_DATE":
        a.md_out.write_text(format_markdown(rep, actions))
    print(json.dumps({"status": rep["status"], "current_max_build": rep["current_max_build"],
                      "latest_build": rep["latest_build"], "kv_changed": rep["kv_changed"],
                      "map_changed": rep["map_changed"], "actions": actions}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
