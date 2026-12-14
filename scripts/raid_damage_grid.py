"""Damage race versus all released raidable tier 4 and 5 bosses.

Eligible attackers are the winning Pokemon-plus-moveset rows from
data/attack140_shadow_230_results.csv that beat at least one of the boss's
types. Shadow and regular stay separate. Each eligible moveset fights every
boss fast/charge pair once. The boss has effectively unlimited HP. There is
no 10-second relobby delay. A fight stops at 15 minutes, or at 3 minutes when
damage is still under 3500. Each row is one battle. Faints include the
partial HP lost on the active Pokemon.

Bosses are released raidable rows with raid tier 4 or 5. Mega legendaries and
primals are excluded: Mega Mewtwo X/Y, Mega Rayquaza, Mega Latias, Mega Latios,
Primal Kyogre, and Primal Groudon.

Party of 6, level 40, 15/15/15, extreme weather, no party power, no mega aura,
no adventure effect. Boss attack and defense still use the tier 4 or 5 CP
multiplier of 0.79. Boss moves include legacy, plus, and adventure-effect
moves. Seed is 0.

Each row also records form (regular, shadow, or mega) and whether the
attacker fast or charge move is a legacy move from pokemon.csv.
"""

from __future__ import annotations

import csv
import time
from pathlib import Path

from sim.raid import Attacker, GameData, simulate_raid

ROOT = Path(__file__).resolve().parents[1]
WINNERS = ROOT / "data" / "attack140_shadow_230_results.csv"
POKEMON = ROOT / "data" / "pokemon.csv"
OUT = ROOT / "data" / "raid_damage_results.csv"
BOSS_HP = 1_000_000_000
TIME_LIMIT = 900
EARLY_STOP = 180
EARLY_MIN_DAMAGE = 3500
SEED = 0
ALIASES = {
    "Zacian": "Zacian (Hero of Many Battles)",
    "Zamazenta": "Zamazenta (Hero of Many Battles)",
}
MEGA_LEGENDARY = {
    "Mega Mewtwo X",
    "Mega Mewtwo Y",
    "Mega Rayquaza",
    "Mega Latias",
    "Mega Latios",
    "Primal Kyogre",
    "Primal Groudon",
}
COLUMNS = [
    "pokemon name",
    "shadow",
    "form",
    "fast move",
    "charge move",
    "legacy move",
    "boss",
    "boss fast",
    "boss charge",
    "seed",
    "damage",
    "faints",
    "time",
    "stopped early",
]


def starred_moves(text: str) -> set[str]:
    names = set()
    for part in text.split(", "):
        part = part.strip()
        if part.endswith("*"):
            names.add(part[:-1])
    return names


def load_winners() -> dict[tuple[str, bool, str, str], set[str]]:
    beaten: dict[tuple[str, bool, str, str], set[str]] = {}
    with WINNERS.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            name = ALIASES.get(row["pokemon name"], row["pokemon name"])
            key = (name, row["shadow"] == "yes", row["fast move"], row["charge move"])
            beaten.setdefault(key, set()).add(row["boss"])
    return beaten


def load_bosses() -> list[tuple[str, int]]:
    bosses = []
    with POKEMON.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["released"] != "yes" or row["raidable"] != "yes":
                continue
            tier = int(row["raid_tier"])
            if tier not in (4, 5):
                continue
            name = row["pokemon_name"]
            if name in MEGA_LEGENDARY:
                continue
            bosses.append((name, tier))
    bosses.sort(key=lambda item: (item[1], item[0]))
    return bosses


def load_form_meta() -> dict[str, dict]:
    meta = {}
    with POKEMON.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            meta[row["pokemon_name"]] = {
                "category": row["category"],
                "legacy": starred_moves(row["fast_moves"]) | starred_moves(row["charge_moves"]),
            }
    return meta


def form_label(name: str, shadow: bool, category: str) -> str:
    if category == "mega" or name.startswith("Mega ") or name.startswith("Primal "):
        return "mega"
    if shadow:
        return "shadow"
    return "regular"


def eligible(beaten, boss_types):
    matchups = [key for key, types in beaten.items() if types & set(boss_types)]
    matchups.sort(key=lambda key: (key[0], key[1], key[2], key[3]))
    return matchups


def fight(data, name, shadow, fast, charge, boss_name, raid_tier, boss_fast, boss_charge):
    party = [Attacker(name, fast, charge, shadow=shadow) for _ in range(6)]
    return simulate_raid(
        party,
        boss_name,
        boss_fast,
        boss_charge,
        raid_tier=raid_tier,
        seed=SEED,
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
    form_meta = load_form_meta()
    missing = sorted({key[0] for key in beaten if key[0] not in data.pokemon})
    if missing:
        raise SystemExit(f"Winning Pokemon missing from the table: {missing}")

    bosses = load_bosses()
    plans = []
    for boss_name, raid_tier in bosses:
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
            f" fights {len(matchups) * len(boss_sets)}",
            flush=True,
        )

    total = sum(len(plan[3]) * len(plan[4]) for plan in plans)
    print(
        f"bosses {len(plans)} fights {total} time limit {TIME_LIMIT}s"
        f" early stop {EARLY_STOP}s under {EARLY_MIN_DAMAGE} damage seed {SEED}",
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
                meta = form_meta[name]
                form = form_label(name, shadow, meta["category"])
                legacy = "yes" if fast in meta["legacy"] or charge in meta["legacy"] else "no"
                for boss_fast, boss_charge in boss_sets:
                    result = fight(
                        data, name, shadow, fast, charge, boss_name, raid_tier, boss_fast, boss_charge
                    )
                    stopped_early = (
                        result.elapsed_seconds <= EARLY_STOP
                        and result.damage_dealt < EARLY_MIN_DAMAGE
                    )
                    writer.writerow(
                        {
                            "pokemon name": name,
                            "shadow": "yes" if shadow else "no",
                            "form": form,
                            "fast move": fast,
                            "charge move": charge,
                            "legacy move": legacy,
                            "boss": boss_name,
                            "boss fast": boss_fast,
                            "boss charge": boss_charge,
                            "seed": SEED,
                            "damage": result.damage_dealt,
                            "faints": round(result.pokemon_used, 4),
                            "time": result.elapsed_seconds,
                            "stopped early": "yes" if stopped_early else "no",
                        }
                    )
                    written += 1
                    done += 1
                    if done % 1000 == 0:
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
