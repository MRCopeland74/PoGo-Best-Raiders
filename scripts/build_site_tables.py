"""Build the ranking tables used by the type view and the raid-boss view.

Type view source: data/attack140_shadow_230_results.csv.
Each dummy type is a 3,600 HP tier-3 boss. DPS against a dummy type is
3600 / mean win time when that matchup has a recorded win, otherwise 0.
A type ranking averages that DPS across the dummy types the selected
attacker type is super effective against. Water averages Fire, Ground, and
Rock. Normal is not super effective against any type, so it has no average.

Boss view source: data/raid_damage_results.csv.
Boss movesets are averaged into one row per attacker form, moveset, and boss.
The ranking score is mean adjusted DPS: damage / (time + 2 * faints).

Points use 4% bands of the filtered ranking. The top 4% get 10, the next 4%
get 8, then 6, 4, and 2. Every later band gets 0. Filters are applied before
the bands are counted.
"""

from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = DATA / "site"
DUMMY_HP = 3600
ALIASES = {
    "Zacian": "Zacian (Hero of Many Battles)",
    "Zamazenta": "Zamazenta (Hero of Many Battles)",
}
TYPES = [
    "Normal", "Fighting", "Flying", "Poison", "Ground", "Rock", "Bug", "Ghost",
    "Steel", "Fire", "Water", "Grass", "Electric", "Psychic", "Ice", "Dragon",
    "Dark", "Fairy",
]


def starred_moves(text: str) -> set[str]:
    names = set()
    for part in text.split(", "):
        part = part.strip()
        if part.endswith("*"):
            names.add(part[:-1])
    return names


def load_pokemon() -> dict[str, dict]:
    pokemon = {}
    with (DATA / "pokemon.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            pokemon[row["pokemon_name"]] = row
    return pokemon


def load_move_types() -> dict[str, str]:
    types = {}
    with (DATA / "moves.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            types[row["move_name"]] = row["type"]
    return types


def load_chart() -> dict[str, dict[str, float]]:
    chart = {}
    with (DATA / "type_effectiveness.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            chart[row["attacker"]] = {name: float(row[name]) for name in TYPES}
    return chart


def form_label(name: str, shadow: str, category: str) -> str:
    if category == "mega" or name.startswith("Mega ") or name.startswith("Primal "):
        return "mega"
    if shadow == "yes":
        return "shadow"
    return "regular"


def resolve_name(name: str, pokemon: dict[str, dict]) -> str:
    if name in pokemon:
        return name
    alias = ALIASES.get(name)
    if alias and alias in pokemon:
        return alias
    return name


def move_flags(species: dict | None, fast: str, charge: str, move_types: dict[str, str]) -> tuple[str, str, str, str]:
    legacy = set()
    if species is not None:
        legacy = starred_moves(species["fast_moves"]) | starred_moves(species["charge_moves"])
    fast_type = move_types.get(fast, "")
    charge_type = move_types.get(charge, "")
    same = "yes" if fast_type and fast_type == charge_type else "no"
    legacy_flag = "yes" if fast in legacy or charge in legacy else "no"
    return fast_type, charge_type, same, legacy_flag


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def build_type_attackers(pokemon: dict[str, dict], move_types: dict[str, str]) -> list[dict]:
    grouped: dict[tuple, dict[str, dict]] = defaultdict(dict)
    with (DATA / "attack140_shadow_230_results.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            name = resolve_name(row["pokemon name"], pokemon)
            key = (name, row["shadow"], row["fast move"], row["charge move"])
            grouped[key][row["boss"]] = row

    rows = []
    missing = set()
    for (name, shadow, fast, charge), by_type in grouped.items():
        species = pokemon.get(name)
        if species is None:
            missing.add(name)
            continue
        form = form_label(name, shadow, species["category"])
        fast_type, charge_type, same, legacy = move_flags(species, fast, charge, move_types)
        out = {
            "pokemon name": name,
            "shadow": shadow,
            "form": form,
            "type1": species["type1"],
            "type2": species["type2"],
            "fast move": fast,
            "charge move": charge,
            "fast type": fast_type,
            "charge type": charge_type,
            "same type moves": same,
            "legacy move": legacy,
        }
        for typing in TYPES:
            result = by_type.get(typing)
            if result is None:
                out[f"dps {typing}"] = 0
                out[f"wins {typing}"] = 0
            else:
                out[f"dps {typing}"] = round(DUMMY_HP / float(result["time mean"]), 3)
                out[f"wins {typing}"] = int(result["wins"])
        rows.append(out)
    if missing:
        raise SystemExit(f"Type-view Pokemon missing from pokemon.csv: {sorted(missing)}")
    rows.sort(key=lambda row: (row["pokemon name"], row["form"], row["fast move"], row["charge move"]))
    return rows


def build_boss_attackers(pokemon: dict[str, dict], move_types: dict[str, str]) -> list[dict]:
    grouped: dict[tuple, list[dict]] = defaultdict(list)
    with (DATA / "raid_damage_results.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (
                row["pokemon name"],
                row["shadow"],
                row["form"],
                row["fast move"],
                row["charge move"],
                row["legacy move"],
                row["boss"],
            )
            grouped[key].append(row)

    rows = []
    missing = set()
    for (name, shadow, form, fast, charge, legacy, boss), fights in grouped.items():
        species = pokemon.get(name)
        if species is None:
            missing.add(name)
            continue
        fast_type, charge_type, same, _legacy = move_flags(species, fast, charge, move_types)
        damage = [int(item["damage"]) for item in fights]
        faints = [float(item["faints"]) for item in fights]
        times = [float(item["time"]) for item in fights]
        adjusted = [
            int(item["damage"]) / (float(item["time"]) + 2 * float(item["faints"]))
            for item in fights
        ]
        rows.append(
            {
                "pokemon name": name,
                "shadow": shadow,
                "form": form,
                "type1": species["type1"],
                "type2": species["type2"],
                "fast move": fast,
                "charge move": charge,
                "fast type": fast_type,
                "charge type": charge_type,
                "same type moves": same,
                "legacy move": legacy,
                "boss": boss,
                "fights": len(fights),
                "mean damage": round(sum(damage) / len(damage), 2),
                "mean faints": round(sum(faints) / len(faints), 4),
                "mean time": round(sum(times) / len(times), 2),
                "mean adj dps": round(sum(adjusted) / len(adjusted), 4),
                "early stops": sum(1 for item in fights if item["stopped early"] == "yes"),
            }
        )
    if missing:
        raise SystemExit(f"Boss-view Pokemon missing from pokemon.csv: {sorted(missing)}")
    rows.sort(key=lambda row: (row["boss"], -row["mean adj dps"], row["pokemon name"]))
    return rows


def strong_against(chart: dict[str, dict[str, float]], attack_type: str) -> list[str]:
    return [name for name in TYPES if chart[attack_type][name] == 1.6]


def type_score(row: dict, targets: list[str]) -> float | None:
    if not targets:
        return None
    return sum(float(row[f"dps {name}"]) for name in targets) / len(targets)


def points_for_rank(index: int, count: int) -> int:
    """Points for a 0-based position in a ranking of `count` rows."""
    if count <= 0:
        return 0
    band = int((index / count) / 0.04)
    return max(0, 10 - 2 * band)


def main() -> None:
    pokemon = load_pokemon()
    move_types = load_move_types()
    chart = load_chart()

    type_rows = build_type_attackers(pokemon, move_types)
    type_fields = [
        "pokemon name", "shadow", "form", "type1", "type2",
        "fast move", "charge move", "fast type", "charge type",
        "same type moves", "legacy move",
    ]
    for typing in TYPES:
        type_fields.extend([f"dps {typing}", f"wins {typing}"])
    write_csv(OUT / "type_attackers.csv", type_fields, type_rows)

    matchups = []
    for attack_type in TYPES:
        targets = strong_against(chart, attack_type)
        matchups.append(
            {
                "attacker type": attack_type,
                "super effective against": ", ".join(targets),
                "target count": len(targets),
            }
        )
    write_csv(
        OUT / "type_targets.csv",
        ["attacker type", "super effective against", "target count"],
        matchups,
    )

    boss_rows = build_boss_attackers(pokemon, move_types)
    write_csv(
        OUT / "boss_attackers.csv",
        [
            "pokemon name", "shadow", "form", "type1", "type2",
            "fast move", "charge move", "fast type", "charge type",
            "same type moves", "legacy move", "boss", "fights",
            "mean damage", "mean faints", "mean time", "mean adj dps", "early stops",
        ],
        boss_rows,
    )

    water = strong_against(chart, "Water")
    print(f"type attackers {len(type_rows)}")
    print(f"boss attackers {len(boss_rows)}")
    print(f"Water super effective against {', '.join(water)}")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
