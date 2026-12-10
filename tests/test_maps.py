"""Tests for shipped map data and build selection (dotatables.maps)."""
import gzip
import json
import os
import struct
import unittest

from dotatables import maps


class MapsTest(unittest.TestCase):
    def test_map_by_build(self):
        old_fow, old_g = os.environ.pop("DOTAPARSE_FOW", None), os.environ.pop("DOTAPARSE_GROUND", None)
        try:
            self.assertEqual({maps.map_id(b) for b in (6980, 6984, 6986, 6987, 6992, 6993, 6995, 6997, 6999, 7001, 7005)},
                             {"7fc24ff13fcbe684"})
            self.assertEqual({maps.map_id(b) for b in (7006, 7008, 7010)}, {"bb596a9cfe0ccd13"})
            self.assertEqual({maps.map_id(b) for b in (7013, 7023)}, {"5676956ce31bae0a"})
            next_build = max(hi for _, _, hi in maps.MAPS) + 1  # first build past the shipped range
            for b in (6957, 6979, 6994, 7000, next_build):
                with self.assertRaises(ValueError):
                    maps.map_id(b)
            self.assertTrue(maps.fow_file(6992).endswith("maps/7fc24ff13fcbe684/fow.bin.gz"))
            self.assertTrue(maps.ground_file(6997).endswith("maps/7fc24ff13fcbe684/ground.json.gz"))
            self.assertTrue(maps.fow_file(7010).endswith("maps/bb596a9cfe0ccd13/fow.bin.gz"))
            self.assertTrue(maps.ground_file(7006).endswith("maps/bb596a9cfe0ccd13/ground.json.gz"))
            with self.assertRaises(RuntimeError):
                maps.ground_file(None)
            os.environ["DOTAPARSE_FOW"] = "/x/fow.bin"
            os.environ["DOTAPARSE_GROUND"] = "/x/g.json"
            self.assertEqual((maps.fow_file(6957), maps.ground_file(None)), ("/x/fow.bin", "/x/g.json"))
        finally:
            os.environ.pop("DOTAPARSE_FOW", None)
            os.environ.pop("DOTAPARSE_GROUND", None)
            if old_fow is not None:
                os.environ["DOTAPARSE_FOW"] = old_fow
            if old_g is not None:
                os.environ["DOTAPARSE_GROUND"] = old_g

    def test_shipped_files(self):
        for mid in sorted({k for k, _, _ in maps.MAPS}):
            d = maps.DIR / mid
            meta = json.loads((d / "meta.json").read_text())
            self.assertTrue(meta["vpk_sha256"].startswith(mid))
            b = gzip.decompress((d / maps.FOW).read_bytes())
            self.assertEqual(b[:4], b"FOW3")
            n, nt = struct.unpack_from("<ii", b, 4)
            self.assertEqual((n, nt), (296, meta["trees"]))
            self.assertEqual(len(b), 12 + n * n + 12 * nt + 4 + 4 * 24)
            power, bounty = maps._spots(str(d / maps.FOW))
            self.assertEqual([list(s) for s in power + bounty], meta["runes"]["power"] + meta["runes"]["bounty"])
            g = json.loads(gzip.decompress((d / maps.GROUND).read_bytes()))
            self.assertEqual((g["origin"], g["step"], g["cells"]), (-9472, 64, 296))
            self.assertEqual(len(g["rows"]), 296)


if __name__ == "__main__":
    unittest.main()
