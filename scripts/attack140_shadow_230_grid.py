"""Released Pokemon with attack above 140, regular and shadow, versus 230/230 dummies.

Boss fast and charge moves use the shared raid profiles. For each attacker, one
profile is resisted, one is neutral, and one is super effective against that
Pokemon when such a type exists. Every boss move gets STAB. A matchup that
loses its first 10 fights is dropped. The CSV keeps only matchups with a win.
Shadow uses the game-master 1.2 attack and 0.8333333 defense multipliers.
The faints columns count each faint as 1 and add the fraction of HP the
surviving Pokemon has lost.
"""

from __future__ import annotations

import csv
import math
import random
import sys
import time
from pathlib import Path

from sim.raid import DATA, Attacker, GameData, _Move, _Species, simulate_raid

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "attack140_shadow_230_results.csv"
TYPES = [
    "Normal", "Fighting", "Flying", "Poison", "Ground", "Rock", "Bug", "Ghost",
    "Steel", "Fire", "Water", "Grass", "Electric", "Psychic", "Ice", "Dragon",
    "Dark", "Fairy",
]
COLUMNS = [
    "pokemon name",
    "shadow",
    "fast move",
    "charge move",
    "boss",
    "wins",
    "time mean",
    "time median",
    "time 5th",
    "time 95th",
    "faints mean",
    "faints median",
    "faints 5th",
    "faints 95th",
]


def percentile(values: list[float], pct: float) -> float:
    xs = sorted(values)
    k = (len(xs) - 1) * (pct / 100)
    lo = math.floor(k)
    hi = math.ceil(k)
    if lo == hi:
        return xs[int(k)]
    return xs[lo] * (hi - k) + xs[hi] * (k - lo)


def split_moves(text: str) -> list[str]:
    names = []
    for part in text.split(", "):
        part = part.strip()
        if part.endswith("*"):
            part = part[:-1]
        if part:
            names.append(part)
    return names


def effectiveness(chart: dict, move_type: str, defender_types: tuple[str, ...]) -> float:
    value = 1.0
    for defending in defender_types:
        value *= chart[move_type][defending]
    return value


def boss_move_types(chart: dict, defender_types: tuple[str, ...]) -> dict[str, str]:
    """One attacking type for each effectiveness bucket that exists."""

    buckets: dict[str, list[tuple[float, str]]] = {"super": [], "neutral": [], "resisted": []}
    for attack_type in TYPES:
        value = effectiveness(chart, attack_type, defender_types)
        if value > 1:
            buckets["super"].append((value, attack_type))
        elif abs(value - 1) < 1e-9:
            buckets["neutral"].append((value, attack_type))
        else:
            buckets["resisted"].append((value, attack_type))
    chosen = {}
    if buckets["super"]:
        chosen["super"] = min(buckets["super"], key=lambda item: (abs(item[0] - 1.6), TYPES.index(item[1])))[1]
    if buckets["neutral"]:
        chosen["neutral"] = buckets["neutral"][0][1]
    if buckets["resisted"]:
        single = [item for item in buckets["resisted"] if abs(item[0] - 0.625) < 1e-6]
        pool = single or buckets["resisted"]
        chosen["resisted"] = min(pool, key=lambda item: (abs(item[0] - 0.625), TYPES.index(item[1])))[1]
    return chosen


def load_attackers() -> list[dict]:
    attackers = []
    with (DATA / "pokemon.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["released"] != "yes" or int(row["attack"]) <= 140:
                continue
            fast = split_moves(row["fast_moves"])
            charge = split_moves(row["charge_moves"])
            if not fast or not charge:
                continue
            types = tuple(part for part in (row["type1"], row["type2"]) if part)
            base = {
                "name": row["pokemon_name"],
                "types": types,
                "fast": fast,
                "charge": charge,
            }
            attackers.append({**base, "shadow": False})
            if row["shadow"] == "yes":
                attackers.append({**base, "shadow": True})
    return attackers


def prepare(data: GameData, attackers: list[dict]) -> dict[str, tuple[list[_Move], list[_Move]]]:
    profiles: dict[str, tuple[list[_Move], list[_Move]]] = {}
    learned_fast: set[str] = set()
    learned_charge: set[str] = set()
    for typing in TYPES:
        data.pokemon[f"Dummy {typing}"] = _Species(
            name=f"Dummy {typing}",
            types=(typing,),
            attack=230,
            stamina=200,
            defense=230,
            fast_moves=frozenset(),
            charge_moves=frozenset(),
        )
    seen: set[str] = set()
    for attacker in attackers:
        if attacker["name"] in seen:
            continue
        seen.add(attacker["name"])
        chosen = boss_move_types(data.chart, attacker["types"])
        fast_moves = []
        charge_moves = []
        for _label, move_type in chosen.items():
            fast = _Move(f"Raid Fast ({move_type})", move_type, "fast", 13, 9, 1000, 800)
            charge = _Move(f"Raid Charge ({move_type})", move_type, "charge", 100, -50, 3500, 2600)
            data.moves[fast.name] = fast
            data.moves[charge.name] = charge
            fast_moves.append(fast)
            charge_moves.append(charge)
            learned_fast.add(fast.name)
            learned_charge.add(charge.name)
        profiles[attacker["name"]] = (fast_moves, charge_moves)
    for typing in TYPES:
        species = data.pokemon[f"Dummy {typing}"]
        data.pokemon[f"Dummy {typing}"] = _Species(
            name=species.name,
            types=species.types,
            attack=species.attack,
            stamina=species.stamina,
            defense=species.defense,
            fast_moves=frozenset(learned_fast),
            charge_moves=frozenset(learned_charge),
        )
    return profiles


def fight(data, name, fast, charge, typing, seed, pool, shadow):
    rng = random.Random(seed)
    boss_fast = rng.choice(pool[0])
    boss_charge = rng.choice(pool[1])
    party = [Attacker(name, fast, charge, shadow=shadow) for _ in range(6)]
    return simulate_raid(
        party,
        f"Dummy {typing}",
        boss_fast.name,
        boss_charge.name,
        raid_tier=3,
        seed=seed,
        data=data,
        boss_always_stab=True,
    )


def row_for(name, shadow, fast, charge, typing, outcomes) -> dict | None:
    wins = [result for result in outcomes if result.victory]
    if not wins:
        return None
    times = [result.elapsed_seconds for result in wins]
    used = [result.pokemon_used for result in wins]
    return {
        "pokemon name": name,
        "shadow": "yes" if shadow else "no",
        "fast move": fast,
        "charge move": charge,
        "boss": typing,
        "wins": len(wins),
        "time mean": round(sum(times) / len(times), 2),
        "time median": round(percentile(times, 50), 2),
        "time 5th": round(percentile(times, 5), 2),
        "time 95th": round(percentile(times, 95), 2),
        "faints mean": round(sum(used) / len(used), 2),
        "faints median": round(percentile(used, 50), 2),
        "faints 5th": round(percentile(used, 5), 2),
        "faints 95th": round(percentile(used, 95), 2),
    }


def main() -> None:
    only = sys.argv[1] if len(sys.argv) > 1 else None
    data = GameData()
    attackers = load_attackers()
    if only:
        attackers = [attacker for attacker in attackers if attacker["name"] == only]
        if not attackers:
            raise SystemExit(f"No released attacker named {only!r} with attack above 140")
    profiles = prepare(data, attackers)
    matchups = sum(len(attacker["fast"]) * len(attacker["charge"]) * len(TYPES) for attacker in attackers)
    species = len({attacker["name"] for attacker in attackers})
    print(f"pokemon {species} variants {len(attackers)} matchups {matchups}", flush=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    done = 0
    started = time.perf_counter()
    with OUT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        handle.flush()
        for attacker in attackers:
            pool = profiles[attacker["name"]]
            shadow = attacker["shadow"]
            for fast in attacker["fast"]:
                for charge in attacker["charge"]:
                    for typing in TYPES:
                        outcomes = [
                            fight(data, attacker["name"], fast, charge, typing, seed, pool, shadow)
                            for seed in range(10)
                        ]
                        if any(result.victory for result in outcomes):
                            outcomes.extend(
                                fight(data, attacker["name"], fast, charge, typing, seed, pool, shadow)
                                for seed in range(10, 1000)
                            )
                        row = row_for(attacker["name"], shadow, fast, charge, typing, outcomes)
                        if row is not None:
                            writer.writerow(row)
                            written += 1
                            handle.flush()
                        done += 1
            elapsed = time.perf_counter() - started
            label = attacker["name"] + (" shadow" if shadow else "")
            print(
                f"{label}  {done}/{matchups} matchups  {written} wins  {elapsed / 60:.1f} min",
                flush=True,
            )
    print(f"done {written} rows in {(time.perf_counter() - started) / 60:.1f} min -> {OUT}", flush=True)


if __name__ == "__main__":
    main()
