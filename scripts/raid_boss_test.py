"""Winning 230/230 movesets against six released raid bosses.

Shadow and regular stay separate. A moveset is eligible when it beat at least
one of the boss's types in data/attack140_shadow_230_results.csv. Boss HP is
6500. Attack and defense still use the tier 4 or 5 CP multiplier of 0.79.
Each fight draws one fast move and one charge move from the boss's full list,
including legacy, plus, and adventure-effect moves. A matchup with no win in
the first 10 fights is dropped. Winners run 1000 fights. Times and faints are
recorded only on wins.

Party of 6, level 40, 15/15/15, extreme weather, no party power, no mega aura,
no adventure effect. The timer stays 300 seconds.
"""

from __future__ import annotations

import csv
import math
import random
import time
from pathlib import Path

from sim.raid import DATA, Attacker, GameData, simulate_raid

ROOT = Path(__file__).resolve().parents[1]
WINNERS = ROOT / "data" / "attack140_shadow_230_results.csv"
OUT = ROOT / "data" / "raid_boss_test_results.csv"
BOSS_HP = 6500
PROBE = 10
SIMS = 1000
# The unsuffixed rows were removed. They shared the Hero stats and moves.
ALIASES = {
    "Zacian": "Zacian (Hero of Many Battles)",
    "Zamazenta": "Zamazenta (Hero of Many Battles)",
}
BOSSES = [
    ("Kyogre", 5),
    ("Rayquaza", 5),
    ("Deoxys", 5),
    ("Darkrai", 5),
    ("Mega Charizard X", 4),
    ("Mega Charizard Y", 4),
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


def load_winners() -> dict[tuple[str, bool, str, str], set[str]]:
    beaten: dict[tuple[str, bool, str, str], set[str]] = {}
    with WINNERS.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            name = ALIASES.get(row["pokemon name"], row["pokemon name"])
            key = (name, row["shadow"] == "yes", row["fast move"], row["charge move"])
            beaten.setdefault(key, set()).add(row["boss"])
    return beaten


def eligible(beaten, boss_types):
    matchups = [
        key
        for key, types in beaten.items()
        if types & set(boss_types)
    ]
    matchups.sort(key=lambda key: (key[0], key[1], key[2], key[3]))
    return matchups


def fight(data, name, shadow, fast, charge, boss_name, raid_tier, fast_pool, charge_pool, seed):
    rng = random.Random(seed)
    boss_fast = rng.choice(fast_pool)
    boss_charge = rng.choice(charge_pool)
    party = [Attacker(name, fast, charge, shadow=shadow) for _ in range(6)]
    return simulate_raid(
        party,
        boss_name,
        boss_fast,
        boss_charge,
        raid_tier=raid_tier,
        seed=seed,
        data=data,
        boss_hp=BOSS_HP,
    )


def row_for(name, shadow, fast, charge, boss_name, outcomes) -> dict | None:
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
        "boss": boss_name,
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
    data = GameData()
    beaten = load_winners()
    missing = sorted({key[0] for key in beaten if key[0] not in data.pokemon})
    if missing:
        raise SystemExit(f"Winning Pokemon missing from the table: {missing}")

    plans = []
    for boss_name, raid_tier in BOSSES:
        species = data.species(boss_name)
        matchups = eligible(beaten, species.types)
        fast_pool = sorted(species.fast_moves)
        charge_pool = sorted(species.charge_moves)
        if not fast_pool or not charge_pool:
            raise SystemExit(f"{boss_name} has an empty move list")
        plans.append((boss_name, raid_tier, species.types, matchups, fast_pool, charge_pool))
        print(
            f"{boss_name} tier {raid_tier} types {'/'.join(species.types)}"
            f" matchups {len(matchups)}"
            f" fast {len(fast_pool)} charge {len(charge_pool)}",
            flush=True,
        )

    total = sum(len(plan[3]) for plan in plans)
    print(f"matchups {total} boss hp {BOSS_HP}", flush=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    done = 0
    started = time.perf_counter()
    with OUT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        handle.flush()
        for boss_name, raid_tier, _types, matchups, fast_pool, charge_pool in plans:
            for name, shadow, fast, charge in matchups:
                outcomes = [
                    fight(data, name, shadow, fast, charge, boss_name, raid_tier, fast_pool, charge_pool, seed)
                    for seed in range(PROBE)
                ]
                if any(result.victory for result in outcomes):
                    outcomes.extend(
                        fight(
                            data, name, shadow, fast, charge, boss_name, raid_tier, fast_pool, charge_pool, seed
                        )
                        for seed in range(PROBE, SIMS)
                    )
                row = row_for(name, shadow, fast, charge, boss_name, outcomes)
                if row is not None:
                    writer.writerow(row)
                    written += 1
                    handle.flush()
                done += 1
            elapsed = time.perf_counter() - started
            print(
                f"{boss_name}  {done}/{total} matchups  {written} wins  {elapsed / 60:.1f} min",
                flush=True,
            )
    print(f"done {written} rows in {(time.perf_counter() - started) / 60:.1f} min -> {OUT}", flush=True)


if __name__ == "__main__":
    main()
