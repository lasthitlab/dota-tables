"""Regenerate the per-build tables dotabc/tables/builds/<build>/ from the game's npc KeyValues files.

The source is the GameTracking-Dota2 repository (github.com/SteamTracking/GameTracking-Dota2) at a pinned commit per
build (BUILDS), never a game install. The files read are scripts/npc/npc_abilities.txt, npc_units.txt, items.txt and
heroes/npc_dota_hero_<hero>.txt for the heroes of vocab/heroes.json (plus npc_dota_hero_base.txt). They are fetched once
into a local cache (default ~/.cache/dotabc/npc, or $DOTABC_NPC_CACHE) and checked against tests/fixtures/npc_md5.json.

    python scripts/update_tables.py [--build 6987 ...] [--cache DIR] [--offline] [--out DIR]

Writes per build: abilities.json (static ability rows per level), units.json (heroes and lane units), items.json (the item
attribute vectors), cast_points.json (first cast point and behaviour flags per vocabulary
ability), game.json (the game values the replay builder and the loader need that a replay does not network). Every value is a number or a flag string derived from the KV; no game text is written. The ability, hero and
item names are the frozen vocabularies of dotabc/tables/vocab.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any, Sequence

def print0(*args, **kwargs) -> None:
    print(*args, flush=True, **kwargs)


ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "dotatables" / "tables"
VOCAB = TABLES / "vocab"
MANIFEST = ROOT / "tests" / "fixtures" / "npc_md5.json"
REPO = "SteamTracking/GameTracking-Dota2"
RAW = "https://raw.githubusercontent.com/" + REPO + "/{sha}/game/dota/pak01_dir/scripts/npc/{rel}"
# build -> the GameTracking-Dota2 commit whose scripts/npc is that build's (the latest npc change at or before it)
BUILDS = {"6987": "187933a057569d5d04fca9778b3ea68abea53b4f",
          "6997": "779b862944daee39901a2a656867668eab44dc43",
          "7010": "339707f3ca903ad033caa4aa2775e3180686802e",
          "7023": "1a22075c2b5392332161d2ba95e0580f3cff2ca6",
          "7035": "397eee03046d14317770b141a0281f5f0800d9a1"}
CLIP = 3.0  # a model input is min(value / scale, CLIP): e.g. a global cast range 999999, a 3000 s duration


# ---- KeyValues text

TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|([{}])|(//[^\n]*)|(#base[^\n]*)|([^\s{}"]+)')


def parse(text: str, bare: bool = True) -> dict[str, Any]:
    """KeyValues text as nested dicts (a repeated key: the last wins; leaf values are strings).

    Args:
        text: the KV text (comments and #base lines skipped).
        bare: also read unquoted tokens; False reads quoted tokens only.

    Returns:
        The top-level dict.
    """
    stack, cur, key = [], {}, None
    for m in TOKEN.finditer(text):
        s, br, com, base, tok = m.groups()
        if com is not None or base is not None or (tok is not None and not bare):
            continue
        if br == "{":
            d = {}
            if key is not None:
                cur[key] = d
            stack.append(cur); cur = d; key = None
        elif br == "}":
            cur = stack.pop() if stack else cur; key = None
        else:
            tok = s if s is not None else tok
            if key is None:
                key = tok
            else:
                cur[key] = tok; key = None
    return cur


def num(v: Any, level: int = 1) -> float | None:
    """A KV value at an ability level.

    Args:
        v: a string ("a b c": one value per level; "+x", "x%", "=x" read as x), a dict (its "value"), or None.
        level: the 1-based level; past the listed values, the last.

    Returns:
        The number, or None if v is missing or not numeric.
    """
    if isinstance(v, dict):
        v = v.get("value")
    if v is None:
        return None
    parts = str(v).replace("%", "").replace("=", "").replace("+", "").split()
    try:
        vals = [float(p) for p in parts]
    except ValueError:
        return None
    return vals[min(level, len(vals)) - 1] if vals else None


def first_num(v: Any, default: float = 0.0) -> float:
    """The first number in a value (its level-1 value), parsed loosely.

    Args:
        v: a string, a dict (its "value"), or anything str() can render.
        default: the result when v holds no number.

    Returns:
        The first decimal number found in str(v), else default.
    """
    if isinstance(v, dict):
        v = v.get("value", "")
    m = re.search(r"-?\d+(?:\.\d+)?", str(v))
    return float(m.group()) if m else default


# ---- the npc files

def hero_names() -> list[str]:
    """The hero names of vocab/heroes.json.

    Returns:
        The names, in file order.
    """
    return json.loads((VOCAB / "heroes.json").read_text())["names"]


def npc_files() -> list[str]:
    """The npc files read.

    Returns:
        Paths relative to scripts/npc: the abilities, units and items files, then the hero files.
    """
    return (["npc_abilities.txt", "npc_units.txt", "items.txt", "heroes/npc_dota_hero_base.txt"]
            + [f"heroes/npc_dota_hero_{h}.txt" for h in hero_names()])


def md5(b: bytes) -> str:
    """The hex md5 of b.

    Args:
        b: the bytes.

    Returns:
        32 hex digits.
    """
    return hashlib.md5(b).hexdigest()


def fetch(sha: str, cache: Path, offline: bool) -> Path:
    """The cache directory of a commit with every npc_files() entry, fetching the missing ones.

    Args:
        sha: the GameTracking-Dota2 commit.
        cache: the cache root (files go under cache/sha/).
        offline: never fetch.

    Returns:
        cache/sha.

    Raises:
        FileNotFoundError: offline and a file is not cached.
        ValueError: a file's md5 differs from the manifest's entry for it.
    """
    d = cache / sha
    want = json.loads(MANIFEST.read_text()).get(sha, {}) if MANIFEST.exists() else {}
    for rel in npc_files():
        f = d / rel
        if not f.exists():
            if offline:
                raise FileNotFoundError(f"{f} not in the cache (run without --offline to fetch it)")
            f.parent.mkdir(parents=True, exist_ok=True)
            with urllib.request.urlopen(RAW.format(sha=sha, rel=rel), timeout=120) as r:
                b = r.read()
            f.with_suffix(".part").write_bytes(b)
            f.with_suffix(".part").replace(f)
        if rel in want and md5(f.read_bytes()) != want[rel]:
            raise ValueError(f"{f}: md5 {md5(f.read_bytes())} is not the manifest's {want[rel]}")
    return d


def read(f: Path, bare: bool = True) -> dict[str, Any]:
    """parse() of a KV file.

    Args:
        f: the file.
        bare: see parse().

    Returns:
        The top-level dict.
    """
    return parse(f.read_text(errors="replace"), bare)


def hero_files(d: Path) -> list[Path]:
    """The hero files of npc_files() in an npc directory.

    Args:
        d: the npc directory.

    Returns:
        d/heroes/<file>, sorted.
    """
    return sorted((d / "heroes" / Path(r).name) for r in npc_files() if r.startswith("heroes/"))


def load(d: Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    """The KV blocks of an npc directory by name.

    An ability defined in a hero file overrides npc_abilities.txt; a hero is npc_dota_hero_base with its own keys on
    top.

    Args:
        d: the npc directory.

    Returns:
        (abilities, heroes, units, items).
    """
    abil, heroes, base = {}, {}, {}
    na = read(d / "npc_abilities.txt")
    abil.update({k: v for k, v in next(iter(na.values())).items() if isinstance(v, dict)} if len(na) == 1 else na)
    for f in hero_files(d):
        h = read(f)
        h = h.get("DOTAHeroes", h)
        for k, v in h.items():
            if not isinstance(v, dict):
                continue
            if k == "npc_dota_hero_base":
                base = v
            elif k.startswith("npc_dota_hero_"):
                heroes[k] = v
                for ak, av in (v.get("AbilityDefinitions") or {}).items():
                    if isinstance(av, dict):
                        abil[ak] = av
        for k, v in h.items():  # ability blocks at a hero file's top level
            if (isinstance(v, dict) and not k.startswith("npc_dota_hero_")
                    and ("AbilityBehavior" in v or "AbilityValues" in v)):
                abil[k] = v
    heroes = {k: {**base, **v} for k, v in heroes.items()}
    nu = read(d / "npc_units.txt")
    ni = read(d / "items.txt")
    return abil, heroes, nu.get("DOTAUnits", nu), ni.get("DOTAAbilities", ni)


# ---- static rows (abilities.json, units.json)

DMG = {"DAMAGE_TYPE_PHYSICAL": 0, "DAMAGE_TYPE_MAGICAL": 1, "DAMAGE_TYPE_PURE": 2}
TEAM = {"DOTA_UNIT_TARGET_TEAM_FRIENDLY": 0, "DOTA_UNIT_TARGET_TEAM_ENEMY": 1, "DOTA_UNIT_TARGET_TEAM_BOTH": 2}
TTYPE = {"DOTA_UNIT_TARGET_HERO": 0, "DOTA_UNIT_TARGET_BASIC": 1, "DOTA_UNIT_TARGET_BUILDING": 2,
         "DOTA_UNIT_TARGET_TREE": 3}
BEHAV = {"PASSIVE": 0, "AURA": 1, "NO_TARGET": 2, "UNIT_TARGET": 3, "POINT": 4, "AOE": 5, "CHANNELLED": 6, "TOGGLE": 7,
         "AUTOCAST": 8}


def special(av: dict[str, Any] | None, level: int, pat: str) -> float | None:
    """The largest AbilityValues entry whose key matches a pattern, at a level (talents and tooltips skipped).

    Args:
        av: the AbilityValues block (None or empty: no match).
        level: the 1-based level.
        pat: a case-insensitive regex searched in each key.

    Returns:
        The largest numeric match, or None.
    """
    best = None
    for k, v in (av or {}).items():
        if re.search(pat, k, re.I) and not k.startswith("special_bonus") and "tooltip" not in k:
            x = num(v, level)
            if x is not None and (best is None or x > best):
                best = x
    return best


def ability_rows(abil: dict[str, Any], names: list[str]) -> tuple[list[str], list[int], dict[str, list[float]]]:
    """The static ability table (abilities.json "abilities").

    Args:
        abil: the ability KV blocks by name.
        names: the vocabulary abilities.

    Returns:
        (columns, scale per column, rows): rows keyed "name:level" for level 1..max level (an innate ability: 1);
        an ability missing from the KV gets one zero row "name:1".
    """
    cols = (["cast_range", "cooldown", "mana_cost", "damage", "radius", "duration", "cast_point", "max_level"]
            + [f"dmg_{k[12:].lower()}" for k in DMG] + [f"team_{k[22:].lower()}" for k in TEAM]
            + [f"type_{k[17:].lower()}" for k in TTYPE] + [f"beh_{k.lower()}" for k in BEHAV]
            + ["armor_bonus", "regen_bonus", "innate", "hero_levelup", "in_kv"])
    scale = [1000, 100, 200, 500, 1000, 10, 1, 4] + [1] * (len(cols) - 13) + [10, 10, 1, 1, 1]
    rows = {}
    for n in names:
        a = abil.get(n)
        if a is None:
            rows[f"{n}:1"] = [0.0] * len(cols)
            continue
        av = a.get("AbilityValues", {}) or {}
        innate = a.get("Innate") == "1"
        mx = 1 if innate else int(num(a.get("MaxLevel"))
                                  or (3 if a.get("AbilityType") == "ABILITY_TYPE_ULTIMATE" else 4))
        hl = any(isinstance(v, dict) and "hero_levelup" in v for v in av.values())
        for lv in range(1, mx + 1):
            def g(key, pat):
                x = num(a.get(key), lv)
                return x if x is not None else special(av, lv, pat)
            r = [g("AbilityCastRange", r"^(abilitycastrange|cast_range|range)$"),
                 g("AbilityCooldown", r"^(abilitycooldown|cooldown)$"),
                 g("AbilityManaCost", r"^(abilitymanacost|mana_cost)$"),
                 g("AbilityDamage", r"(^|_)damage$"),
                 special(av, lv, r"radius|aoe|area_of_effect|width"),
                 g("AbilityDuration", r"duration"),
                 num(a.get("AbilityCastPoint"), lv), float(mx)]
            r = [float(x or 0.0) for x in r]
            r += [1.0 if a.get("AbilityUnitDamageType", "") == k else 0.0 for k in DMG]
            team = a.get("AbilityUnitTargetTeam", "")
            r += [1.0 if team == k or (k.endswith("BOTH") and "|" in team) else 0.0 for k in TEAM]
            tt = a.get("AbilityUnitTargetType", "") or ""
            r += [1.0 if k in tt else 0.0 for k in TTYPE]
            beh = a.get("AbilityBehavior", "")
            r += [1.0 if re.search(rf"DOTA_ABILITY_BEHAVIOR_{k}\b", beh) else 0.0 for k in BEHAV]
            r += [float(special(av, lv, r"^(bonus_)?armor$") or 0.0),
                  float(special(av, lv, r"^(bonus_)?health_regen$") or 0.0),
                  float(innate), float(hl), 1.0]
            rows[f"{n}:{lv}"] = r
    return cols, scale, rows


def hero_rows(heroes: dict[str, Any]) -> tuple[list[str], list[int], dict[str, list[float]]]:
    """The static hero table (units.json "heroes").

    Args:
        heroes: the hero KV blocks by npc name.

    Returns:
        (columns, scale per column, rows keyed by the name without npc_dota_hero_).
    """
    cols = ["ranged", "bat", "attack_range", "projectile_speed", "attack_point", "damage", "move_speed", "turn_rate",
            "armor", "str", "agi", "int", "str_gain", "agi_gain", "int_gain", "prim_str", "prim_agi", "prim_int",
            "prim_all",
            "vision_day", "vision_night", "hp_regen", "mana_regen"]
    scale = [1, 2, 1000, 1000, 1, 100, 500, 1, 10, 30, 30, 30, 5, 5, 5, 1, 1, 1, 1, 2000, 2000, 5, 5]
    rows = {}
    for k, h in heroes.items():
        f = lambda key: float(num(h.get(key)) or 0.0)
        pa = h.get("AttributePrimary", "")
        rows[k.removeprefix("npc_dota_hero_")] = [
            float(h.get("AttackCapabilities") == "DOTA_UNIT_CAP_RANGED_ATTACK"), f("AttackRate"), f("AttackRange"),
            f("ProjectileSpeed"), f("AttackAnimationPoint"), (f("AttackDamageMin") + f("AttackDamageMax")) / 2,
            f("MovementSpeed"), f("MovementTurnRate"), f("ArmorPhysical"), f("AttributeBaseStrength"),
            f("AttributeBaseAgility"), f("AttributeBaseIntelligence"), f("AttributeStrengthGain"),
            f("AttributeAgilityGain"), f("AttributeIntelligenceGain"),
            float(pa == "DOTA_ATTRIBUTE_STRENGTH"), float(pa == "DOTA_ATTRIBUTE_AGILITY"),
            float(pa == "DOTA_ATTRIBUTE_INTELLECT"), float(pa == "DOTA_ATTRIBUTE_ALL"), f("VisionDaytimeRange"),
            f("VisionNighttimeRange"), f("StatusHealthRegen"), f("StatusManaRegen")]
    return cols, scale, rows


# the mid towers (tier 1, 2) and the lane creeps; a tower's armor aura and truesight are not in the KV (the tier carries
# them)
UNITS = {"tower1": "npc_dota_goodguys_tower1_mid", "tower2": "npc_dota_goodguys_tower2_mid",
         "melee": "npc_dota_creep_goodguys_melee", "ranged": "npc_dota_creep_goodguys_ranged",
         "siege": "npc_dota_goodguys_siege", "flagbearer": "npc_dota_creep_goodguys_flagbearer"}


def unit_rows(units: dict[str, Any], abil: dict[str, Any]) -> tuple[list[str], list[int], dict[str, list[float]]]:
    """The static lane-unit table (units.json "units") for the UNITS entries.

    Args:
        units: the unit KV blocks by name (a missing unit: zeros).
        abil: the ability KV blocks (for the aura radius).

    Returns:
        (columns, scale per column, rows keyed by the UNITS keys).
    """
    cols = ["ranged", "hp", "armor", "magic_resist", "damage", "bat", "attack_range", "projectile_speed",
            "attack_point", "move_speed", "vision_day", "aura_radius", "tier", "bounty_gold", "bounty_xp"]
    scale = [1, 2000, 10, 100, 100, 2, 1000, 1000, 1, 500, 2000, 1000, 2, 100, 100]
    rows = {}
    for key, kv in UNITS.items():
        u = units.get(kv, {})
        f = lambda k: float(num(u.get(k)) or 0.0)
        aura = {}
        for ak in [v for k, v in u.items() if re.match(r"Ability\d+$", k) and v]:
            if "aura" in ak:
                aura = abil.get(ak, {}).get("AbilityValues", {}) or {}
        rows[key] = [float(u.get("AttackCapabilities") == "DOTA_UNIT_CAP_RANGED_ATTACK"), f("StatusHealth"),
                     f("ArmorPhysical"), f("MagicalResistance"), (f("AttackDamageMin") + f("AttackDamageMax")) / 2,
                     f("AttackRate"), f("AttackRange"),
                     f("ProjectileSpeed"), f("AttackAnimationPoint"), f("MovementSpeed"), f("VisionDaytimeRange"),
                     float(special(aura, 1, r"radius") or 0.0),
                     float(key[-1]) if key.startswith("tower") else 0.0, (f("BountyGoldMin") + f("BountyGoldMax")) / 2,
                     f("BountyXP")]
    return cols, scale, rows


# ---- item attribute vectors (items.json "attr": one row per vocab/items.json name)

HEAL = ("total_heal", "hp_restore", "health_restore", "heal", "total_health", "hp_heal", "instant_heal", "bonus_heal",
        "total_hp")
MANA = ("total_mana", "mana_restore", "replenish_amount", "mana_amount", "instant_mana", "total_mp", "replenish_mana")
BONUS = {"dmg": ("bonus_damage",), "as": ("bonus_attack_speed",), "armor": ("bonus_armor",),
         "ms": ("bonus_movement_speed", "bonus_movement", "movement_speed"),
         "str": ("bonus_strength", "bonus_all_stats", "bonus_stats"),
         "agi": ("bonus_agility", "bonus_all_stats", "bonus_stats"),
         "int": ("bonus_intellect", "bonus_intelligence", "bonus_all_stats", "bonus_stats"),
         "hpreg": ("bonus_health_regen", "bonus_regen", "health_regen"), "mpreg": ("bonus_mana_regen", "mana_regen"),
         "hp": ("bonus_health",), "mp": ("bonus_mana",)}
FLAGS = ("active", "no_target", "unit", "point", "immediate", "tree", "consumable")
SCALES = {"range": 1000, "cd": 60, "mana": 200, "charges": 3, "heal": 500, "mana_gain": 300, "duration": 30,
          "per_charge": 30, "dmg": 30, "as": 30, "armor": 5, "ms": 60, "str": 10, "agi": 10, "int": 10, "hpreg": 10,
          "mpreg": 5, "hp": 500, "mp": 500}
ATTRS = FLAGS + tuple(SCALES)


def item_attrs(d: dict[str, Any]) -> dict[str, float | int]:
    """An item's raw attributes (unscaled; FLAGS as 0/1, the SCALES keys as numbers).

    Args:
        d: the item's KV block.

    Returns:
        {attribute: value} for every name in ATTRS, plus "immediate" (not written).
    """
    b = d.get("AbilityBehavior", "")
    v = {k.lower(): first_num(x) for k, x in (d.get("AbilityValues") or {}).items()}
    a = {"active": int("PASSIVE" not in b and bool(b)), "no_target": int("NO_TARGET" in b),
         "unit": int("UNIT_TARGET" in b), "point": int("POINT" in b), "immediate": int("IMMEDIATE" in b),
         "range": first_num(d.get("AbilityCastRange")),
         "cd": first_num(d.get("AbilityCooldown")), "mana": first_num(d.get("AbilityManaCost")),
         "charges": first_num(d.get("ItemInitialCharges")), "consumable": int(str(d.get("ItemPermanent", "1")) == "0"),
         "tree": int("tree" in str(d.get("AbilityUnitTargetType", "")).lower() or "TREE" in b)}
    a["heal"] = next((v[k] for k in HEAL if k in v), 0.0)
    a["mana_gain"] = next((v[k] for k in MANA if k in v), 0.0)
    a["duration"] = next((v[k] for k in ("buff_duration", "duration", "heal_duration", "health_duration") if k in v),
                         0.0)
    for k, ks in BONUS.items():
        a[k] = next((v[n] for n in ks if n in v), 0.0)
    a["per_charge"] = next((v[k] for k in ("restore_per_charge", "health_per_charge", "mana_per_charge") if k in v),
                           0.0)
    if a["active"] and a["duration"]:  # an effect over time: its total
        a["heal"] = a["heal"] or a["hpreg"] * a["duration"]
        a["mana_gain"] = a["mana_gain"] or a["mpreg"] * a["duration"]
    return a


def attr_rows(items: dict[str, Any], names: list[str]) -> list[list[float]]:
    """The item attribute vectors (items.json "attr").

    Args:
        items: the item KV blocks by name.
        names: the vocabulary items.

    Returns:
        [names][len(ATTRS)]: FLAGS, then each SCALES value / its scale, rounded to 5 decimals ("?" and a name missing
        from the KV: zeros).
    """
    out = []
    for n in names:
        if n == "?" or not isinstance(items.get(n), dict):
            out.append([0.0] * len(ATTRS)); continue
        a = item_attrs(items[n])
        out.append([round(v, 5) for v in [float(a[k]) for k in FLAGS] + [float(a[k]) / s for k, s in SCALES.items()]])
    return out


# ---- game values (game.json)

TOWER_TIERS = {"1": "npc_dota_goodguys_tower1_mid", "2": "npc_dota_goodguys_tower2_mid"}
# the centre-to-centre distance a melee hit can span beyond the attack range: the two units' collision hulls (about
# 24 each for heroes; the hull sizes are engine constants, not in the npc files)
HULL_SLACK = 50.0
RANGE_ITEMS = ("item_dragon_lance", "item_hurricane_pike")  # base_attack_range: a ranged attacker's range bonus
# the attack-range modifiers of the early game and the ability whose bonus_attack_range (level 1) they give
RANGE_MODS = {"modifier_dragon_knight_dragon_form": "dragon_knight_elder_dragon_form",
              "modifier_earthshaker_enchant_totem": "earthshaker_enchant_totem"}


def game_values(abil: dict[str, Any], heroes: dict[str, Any], units: dict[str, Any],
                items: dict[str, Any]) -> dict[str, Any]:
    """The game values the replay builder (dota-parse) and the loader read per build (game.json).

    Args:
        abil, heroes, units, items: load()'s KV blocks.

    Returns:
        {"towers": {tier: {hp, dmg, spa, apt, proj, rng, armor}}: the mid towers' max health and attack stats in the
        builder's stored scales (dmg the mean of min and max; spa seconds per attack x 1000 at the tower's
        BaseAttackSpeed; apt the attack point x 1000; armor x 10),
        "tower_t2_min_dmg": the damage between the tier-1 and tier-2 towers' (a tower above it is tier 2 or higher),
        "melee": {"reach": the melee creep's attack range + HULL_SLACK, "radius": the longest melee attack range of
        a hero or the melee creep + HULL_SLACK} (the attack labels' melee matching distances),
        "range_bonus": {"items": RANGE_ITEMS' base_attack_range, "modifiers": RANGE_MODS' bonus_attack_range},
        "backdoor": {"radius", "activation_time"}: backdoor_protection's (an enemy creep within radius turns a tower's
        protection off; it is on again activation_time s after the last such moment)}.
    """
    f = lambda u, k, d=0.0: float(num(u.get(k)) if num(u.get(k)) is not None else d)
    towers = {}
    for tier, name in TOWER_TIERS.items():
        u = units[name]
        towers[tier] = {"hp": round(f(u, "StatusHealth")),
                        "dmg": round((f(u, "AttackDamageMin") + f(u, "AttackDamageMax")) / 2),
                        "spa": round(1000 * f(u, "AttackRate") * 100 / f(u, "BaseAttackSpeed", 100.0)),
                        "apt": round(1000 * f(u, "AttackAnimationPoint")), "proj": round(f(u, "ProjectileSpeed")),
                        "rng": round(f(u, "AttackRange")), "armor": round(10 * f(u, "ArmorPhysical"))}
    t2 = (towers["1"]["dmg"] + towers["2"]["dmg"]) / 2
    assert towers["1"]["dmg"] < t2 < towers["2"]["dmg"], towers
    melee = lambda u: u.get("AttackCapabilities") == "DOTA_UNIT_CAP_MELEE_ATTACK"
    creep = units["npc_dota_creep_goodguys_melee"]
    reach = max([f(h, "AttackRange") for h in heroes.values() if melee(h)] + [f(creep, "AttackRange")])
    bonus = lambda av, k: float(num((av or {}).get(k)) or 0.0)
    return {"towers": towers, "tower_t2_min_dmg": t2,
            "melee": {"reach": f(creep, "AttackRange") + HULL_SLACK, "radius": reach + HULL_SLACK},
            "range_bonus": {"items": {n: bonus(items[n].get("AbilityValues"), "base_attack_range") for n in RANGE_ITEMS},
                            "modifiers": {m: bonus(abil[a].get("AbilityValues"), "bonus_attack_range")
                                          for m, a in RANGE_MODS.items()}},
            "backdoor": {k: bonus(abil["backdoor_protection"].get("AbilityValues"), k) for k in ("radius", "activation_time")}}


# ---- cast points (cast_points.json)

def cast_points(d: Path, names: list[str]) -> dict[str, dict[str, Any]]:
    """The cast points and behaviour flags of the vocabulary abilities (cast_points.json).

    Read with quoted tokens only; a hero file's AbilityDefinitions first, then npc_abilities.txt.

    Args:
        d: the npc directory.
        names: the vocabulary abilities.

    Returns:
        name -> {cp: the first AbilityCastPoint value (0 none), behavior: the AbilityBehavior string}; a name in
        neither source is left out.
    """
    entry = lambda a: {"cp": first_num(a.get("AbilityCastPoint"), 0.0), "behavior": a.get("AbilityBehavior", "")}
    hero = {}
    for f in hero_files(d):
        for hd in read(f, bare=False).get("DOTAHeroes", {}).values():
            for n, a in ((hd.get("AbilityDefinitions") or {}) if isinstance(hd, dict) else {}).items():
                if isinstance(a, dict) and not n.startswith("special_bonus"):
                    hero[n] = a
    npc = read(d / "npc_abilities.txt", bare=False).get("DOTAAbilities", {})
    out = {}
    for n in names:
        a = hero.get(n) if n in hero else npc.get(n)
        if isinstance(a, dict):
            out[n] = entry(a)
    return out


# ---- writing

def dump(obj: Any) -> str:
    """Compact JSON plus a newline (the tables' byte format).

    Args:
        obj: a JSON-serialisable value.

    Returns:
        The text.
    """
    return json.dumps(obj, separators=(",", ":")) + "\n"


def build(build_: str, d: Path) -> dict[str, str]:
    """The table files of one build.

    Args:
        build_: the build (a BUILDS key).
        d: its npc directory (fetch()).

    Returns:
        file name -> text of builds/<build_>/.
    """
    sha = BUILDS[build_]
    src = f"Derived from {REPO} {sha} game/dota/pak01_dir/scripts/npc (build {build_}) by scripts/update_tables.py"
    ab_names = json.loads((VOCAB / "abilities.json").read_text())["names"]
    it_names = json.loads((VOCAB / "items.json").read_text())["names"]
    abil, heroes, units, items = load(d)
    tab = lambda c, s, r: {"columns": c, "scale": s, "rows": r}
    out = {"abilities.json": {"source": src, "clip": CLIP, "tables": {"abilities": tab(*ability_rows(abil, ab_names))}},
           "units.json": {"source": src, "clip": CLIP, "tables": {"heroes": tab(*hero_rows(heroes)),
                                                                   "units": tab(*unit_rows(units, abil))}},
           "items.json": {"source": src, "attrs": list(ATTRS), "names": it_names, "attr": attr_rows(items, it_names)},
           "cast_points.json": {"source": src, "abilities": cast_points(d, ab_names)},
           "game.json": {"source": src, **game_values(abil, heroes, units, items)}}
    for f in ("abilities.json", "units.json"):
        for name, t in out[f]["tables"].items():
            assert (len(t["columns"]) == len(t["scale"])
                    and all(len(v) == len(t["columns"]) for v in t["rows"].values())), name
    miss = [n for n in ab_names if n not in out["cast_points.json"]["abilities"]]
    if miss:
        print0(f"build {build_}: {len(miss)} vocab abilities in no KV (no cast point): {miss}", file=sys.stderr)
    return {k: dump(v) for k, v in out.items()}


def main(argv: Sequence[str] | None = None) -> None:
    """Fetch the npc files of the chosen builds and write their tables, printing each file's md5.

    Args:
        argv: the arguments (default sys.argv[1:]).
    """
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--build", action="append", choices=sorted(BUILDS), help="the builds (default: all)")
    ap.add_argument("--cache", type=Path,
                    default=Path(os.environ.get("DOTABC_NPC_CACHE", Path.home() / ".cache/dotabc/npc")))
    ap.add_argument("--offline", action="store_true", help="read the cache only")
    ap.add_argument("--out", type=Path, default=TABLES / "builds", help="writes OUT/<build>/")
    a = ap.parse_args(argv)
    for b in a.build or sorted(BUILDS):
        files = build(b, fetch(BUILDS[b], a.cache, a.offline))
        (a.out / b).mkdir(parents=True, exist_ok=True)
        for name, text in files.items():
            (a.out / b / name).write_text(text)
            print0(f"{a.out / b / name}  md5 {md5(text.encode())}")


if __name__ == "__main__":
    main()
