"""Damage race versus six released raid bosses, three seeds each.

Eligible attackers are the winning Pokemon-plus-moveset rows from
data/attack140_shadow_230_results.csv that beat at least one of the boss's
types. Shadow and regular stay separate. Each eligible moveset fights every
boss fast/charge pair once per seed. The boss has effectively unlimited HP.
There is no 10-second relobby delay. A fight stops at 15 minutes, or at
3 minutes when damage is still under 3500. Each row is one battle. Faints
include the partial HP lost on the active Pokemon.

Party of 6, level 40, 15/15/15, extreme weather, no party power, no mega aura,
no adventure effect. Boss attack and defense still use the tier 4 or 5 CP
multiplier of 0.79. Boss moves include legacy, plus, and adventure-effect
moves. Seeds are 0, 1, and 2.
"""

from __future__ import annotations

import csv
import time
from pathlib import Path

from sim.raid import Attacker, GameData, simulate_raid

ROOT = Path(__file__).resolve().parents[1]
WINNERS = ROOT / "data" / "attack140_shadow_230_results.csv"
OUT = ROOT / "data" / "raid_damage_test_results.csv"
BOSS_HP = 1_000_000_000
TIME_LIMIT = 900
EARLY_STOP = 180
EARLY_MIN_DAMAGE = 3500
SEEDS = (0, 1, 2)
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
    "boss fast",
    "boss charge",
    "seed",
    "damage",
    "faints",
    "time",
    "stopped early",
]


def load_winners() -> dict[tuple[str, bool, str, str], set[str]]:
    beaten: dict[tuple[str, bool, str, str], set[str]] = {}
    with WINNERS.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            name = ALIASES.get(row["pokemon name"], row["pokemon name"])
            key = (name, row["shadow"] == "yes", row["fast move"], row["charge move"])
            beaten.setdefault(key, set()).add(row["boss"])
    return beaten


def eligible(beaten, boss_types):
    matchups = [key for key, types in beaten.items() if types & set(boss_types)]
    matchups.sort(key=lambda key: (key[0], key[1], key[2], key[3]))
    return matchups


def fight(data, name, shadow, fast, charge, boss_name, raid_tier, boss_fast, boss_charge, seed):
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
        time_limit=TIME_LIMIT,
        relobby_seconds=0,
        early_stop_seconds=EARLY_STOP,
        early_stop_min_damage=EARLY_MIN_DAMAGE,
    )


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
        boss_sets = [(fast, charge) for fast in fast_pool for charge in charge_pool]
        plans.append((boss_name, raid_tier, species.types, matchups, boss_sets))
        print(
            f"{boss_name} tier {raid_tier} types {'/'.join(species.types)}"
            f" attackers {len(matchups)} boss movesets {len(boss_sets)}"
            f" fights {len(matchups) * len(boss_sets) * len(SEEDS)}",
            flush=True,
        )

    total = sum(len(plan[3]) * len(plan[4]) * len(SEEDS) for plan in plans)
    print(
        f"fights {total} time limit {TIME_LIMIT}s early stop {EARLY_STOP}s"
        f" under {EARLY_MIN_DAMAGE} damage seeds {list(SEEDS)}",
        flush=True,
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    done = 0
    started = time.perf_counter()
    with OUT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        handle.flush()
        for boss_name, raid_tier, _types, matchups, boss_sets in plans:
            for name, shadow, fast, charge in matchups:
                for boss_fast, boss_charge in boss_sets:
                    for seed in SEEDS:
                        result = fight(
                            data,
                            name,
                            shadow,
                            fast,
                            charge,
                            boss_name,
                            raid_tier,
                            boss_fast,
                            boss_charge,
                            seed,
                        )
                        stopped_early = (
                            result.elapsed_seconds <= EARLY_STOP
                            and result.damage_dealt < EARLY_MIN_DAMAGE
                        )
                        writer.writerow(
                            {
                                "pokemon name": name,
                                "shadow": "yes" if shadow else "no",
                                "fast move": fast,
                                "charge move": charge,
                                "boss": boss_name,
                                "boss fast": boss_fast,
                                "boss charge": boss_charge,
                                "seed": seed,
                                "damage": result.damage_dealt,
                                "faints": round(result.pokemon_used, 4),
                                "time": result.elapsed_seconds,
                                "stopped early": "yes" if stopped_early else "no",
                            }
                        )
                        written += 1
                        done += 1
                        if done % 500 == 0:
                            handle.flush()
                            elapsed = time.perf_counter() - started
                            print(
                                f"{done}/{total} fights  {elapsed / 60:.1f} min  {done / elapsed:.1f}/s",
                                flush=True,
                            )
            handle.flush()
            elapsed = time.perf_counter() - started
            print(
                f"{boss_name}  {done}/{total} fights  {elapsed / 60:.1f} min",
                flush=True,
            )
    print(
        f"done {written} rows in {(time.perf_counter() - started) / 60:.1f} min -> {OUT}",
        flush=True,
    )


if __name__ == "__main__":
    main()
