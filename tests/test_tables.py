"""Tests for vocabularies, SOURCES.md md5s, and offline regeneration of per-build tables."""
import hashlib
import importlib.util
import json
import os
import re
import tempfile
import unittest
from pathlib import Path

from dotatables import vocab

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "dotatables" / "tables"
VOCAB_HASH = "dac1aae62d05c323d83926cd72e37b3e"


def update_tables():
    spec = importlib.util.spec_from_file_location("update_tables", ROOT / "scripts" / "update_tables.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class TablesTest(unittest.TestCase):
    def test_sources_md5(self):
        text = (TABLES / "SOURCES.md").read_text()
        builds = sorted(p.name for p in (TABLES / "builds").iterdir())
        cols = " \\| ".join(["`([0-9a-f]{32})`"] * len(builds))
        rows = {m[0]: m[1:] for m in re.findall(rf"^\| `(\w+\.json)` \| {cols} \|$", text, re.M)}
        files = sorted(p.name for p in (TABLES / "builds" / builds[0]).iterdir())
        self.assertEqual(sorted(rows), files)
        for f, sums in rows.items():
            for b, s in zip(builds, sums):
                self.assertEqual(hashlib.md5((TABLES / "builds" / b / f).read_bytes()).hexdigest(), s, f"{b}/{f}")
        for b, sha in update_tables().BUILDS.items():
            self.assertIn(f"| {b} | `{sha}` |", text)

    def test_vocab_hash_and_helpers(self):
        self.assertEqual(vocab.vocab_hash(), VOCAB_HASH)
        self.assertEqual(vocab.hero_key("CDOTA_Unit_Hero_Void_Spirit"), "void_spirit")
        self.assertEqual(vocab.hero_key("SandKing"), "sand_king")
        self.assertEqual(vocab.kv_set(6987), "A")
        self.assertEqual(vocab.kv_set(6997), "B")
        self.assertEqual(vocab.kv_set(6999), "B")
        self.assertEqual(vocab.kv_set(7001), "C")
        self.assertEqual(vocab.kv_set(7010), "C")
        self.assertEqual(vocab.kv_set(7023), "D")
        next_build = max(hi for _, _, hi in vocab.KVS) + 1  # first build past the shipped range
        for b in (6994, 7000, next_build):
            with self.assertRaises(ValueError):
                vocab.kv_set(b)
        self.assertIn("towers", vocab.game("A"))
        self.assertIn("hero", vocab.unit_attack("B"))

    def test_regenerate(self):
        u = update_tables()
        cache = Path(os.environ.get("DOTATABLES_NPC_CACHE",
                     os.environ.get("DOTABC_NPC_CACHE", Path.home() / ".cache/dotabc/npc")))
        if not all((cache / sha / r).exists() for sha in u.BUILDS.values() for r in u.npc_files()):
            self.skipTest(f"npc files not cached in {cache}")
        man = json.loads((ROOT / "tests" / "fixtures" / "npc_md5.json").read_text())
        self.assertEqual(sorted(man), sorted(u.BUILDS.values()))
        with tempfile.TemporaryDirectory() as td:
            u.main(["--offline", "--cache", str(cache), "--out", td])
            for b in u.BUILDS:
                got = sorted(p.name for p in Path(td, b).iterdir())
                self.assertEqual(got, sorted(p.name for p in (TABLES / "builds" / b).iterdir()))
                for f in got:
                    self.assertEqual(Path(td, b, f).read_bytes(), (TABLES / "builds" / b / f).read_bytes(), f"{b}/{f}")


if __name__ == "__main__":
    unittest.main()
