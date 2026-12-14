"""Machamp, regular and shadow, versus 18 tier-3 dummies at 230/230.

Each dummy has 230 Attack and 230 Defense. Boss fast and charge moves are the
shared raid profiles, one resisted, one neutral, and one super effective
against Fighting, and every boss move gets STAB. A seed draws the fast and
charge profiles independently. A matchup that loses its first 10 fights is
not run further. The CSV keeps only matchups with at least one win. Faints
count each faint as 1 and add the fraction of HP the surviving Pokemon has lost.
"""

from __future__ import annotations

import csv
import math
import random
import time
from pathlib import Path

from sim.raid import DATA, Attacker, GameData, _Move, _Species, simulate_raid

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "machamp_shadow_iv_results.csv"
TYPES = [
    "Normal", "Fighting", "Flying", "Poison", "Ground", "Rock", "Bug", "Ghost",
    "Steel", "Fire", "Water", "Grass", "Electric", "Psychic", "Ice", "Dragon",
    "Dark", "Fairy",
]
# Rock, Normal, and Flying are 0.625, 1.0, and 1.6 against Fighting.
BOSS_FAST = {
    "Resisted": _Move("Raid Fast (Resisted)", "Rock", "fast", 13, 9, 1000, 800),
    "Neutral": _Move("Raid Fast (Neutral)", "Normal", "fast", 13, 9, 1000, 800),
    "Super": _Move("Raid Fast (Super)", "Flying", "fast", 13, 9, 1000, 800),
}
BOSS_CHARGE = {
    "Resisted": _Move("Raid Charge (Resisted)", "Rock", "charge", 100, -50, 3500, 2600),
    "Neutral": _Move("Raid Charge (Neutral)", "Normal", "charge", 100, -50, 3500, 2600),
    "Super": _Move("Raid Charge (Super)", "Flying", "charge", 100, -50, 3500, 2600),
}
IVS = (
    (15, 15, 15),
    (0, 0, 0),
    (6, 6, 6),
    (10, 10, 10),
    (15, 0, 15),
    (0, 15, 0),
    (15, 10, 15),
    (10, 15, 10),
)
COLUMNS = [
    "shadow",
    "attack iv",
    "defense iv",
    "hp iv",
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


def machamp_moves() -> tuple[list[str], list[str]]:
    fast, charge = [], []
    with (DATA / "pokemon.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["pokemon_name"] != "Machamp":
                continue
            fast = _split(row["fast_moves"])
            charge = _split(row["charge_moves"])
    if not fast or not charge:
        raise SystemExit("Machamp moves were not found")
    return fast, charge


def _split(text: str) -> list[str]:
    names = []
    for part in text.split(", "):
        part = part.strip()
        if part.endswith("*"):
            part = part[:-1]
        if part:
            names.append(part)
    return names


def load_data() -> GameData:
    data = GameData()
    for move in (*BOSS_FAST.values(), *BOSS_CHARGE.values()):
        data.moves[move.name] = move
    learned_fast = frozenset(move.name for move in BOSS_FAST.values())
    learned_charge = frozenset(move.name for move in BOSS_CHARGE.values())
    for typing in TYPES:
        data.pokemon[f"Dummy {typing}"] = _Species(
            name=f"Dummy {typing}",
            types=(typing,),
            attack=230,
            stamina=200,
            defense=230,
            fast_moves=learned_fast,
            charge_moves=learned_charge,
        )
    return data


def boss_moves(seed: int) -> tuple[_Move, _Move]:
    rng = random.Random(seed)
    return rng.choice(list(BOSS_FAST.values())), rng.choice(list(BOSS_CHARGE.values()))


def fight(data, fast, charge, typing, seed, shadow, ivs):
    boss_fast, boss_charge = boss_moves(seed)
    attack_iv, defense_iv, hp_iv = ivs
    party = [
        Attacker(
            "Machamp",
            fast,
            charge,
            attack_iv=attack_iv,
            defense_iv=defense_iv,
            hp_iv=hp_iv,
            shadow=shadow,
        )
        for _ in range(6)
    ]
    result = simulate_raid(
        party,
        f"Dummy {typing}",
        boss_fast.name,
        boss_charge.name,
        raid_tier=3,
        seed=seed,
        data=data,
        boss_always_stab=True,
    )
    return result


def row_for(shadow, ivs, fast, charge, typing, wins) -> dict | None:
    if not wins:
        return None
    times = [result.elapsed_seconds for result in wins]
    used = [result.pokemon_used for result in wins]
    attack_iv, defense_iv, hp_iv = ivs
    return {
        "shadow": "yes" if shadow else "no",
        "attack iv": attack_iv,
        "defense iv": defense_iv,
        "hp iv": hp_iv,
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
    started = time.perf_counter()
    data = load_data()
    fast_moves, charge_moves = machamp_moves()
    total = len(fast_moves) * len(charge_moves) * len(TYPES) * len(IVS) * 2
    print(
        f"movesets {len(fast_moves) * len(charge_moves)} "
        f"fast {fast_moves} charge {charge_moves} matchups {total}",
        flush=True,
    )
    done = 0
    written = 0
    with OUT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        for shadow in (False, True):
            for ivs in IVS:
                for fast in fast_moves:
                    for charge in charge_moves:
                        for typing in TYPES:
                            probe = [
                                fight(data, fast, charge, typing, seed, shadow, ivs)
                                for seed in range(10)
                            ]
                            wins = [result for result in probe if result.victory]
                            if wins:
                                wins.extend(
                                    result
                                    for result in (
                                        fight(data, fast, charge, typing, seed, shadow, ivs)
                                        for seed in range(10, 1000)
                                    )
                                    if result.victory
                                )
                                row = row_for(shadow, ivs, fast, charge, typing, wins)
                                writer.writerow(row)
                                written += 1
                                handle.flush()
                            done += 1
                            if done % 48 == 0:
                                elapsed = (time.perf_counter() - started) / 60
                                print(
                                    f"{done}/{total} rows {written} {elapsed:.1f} min",
                                    flush=True,
                                )
    elapsed = (time.perf_counter() - started) / 60
    print(f"done {written} winning rows of {total} in {elapsed:.1f} min", flush=True)


if __name__ == "__main__":
    main()
