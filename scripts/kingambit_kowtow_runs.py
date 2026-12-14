"""Simulate Kingambit Kowtow Cleave movesets and append ranking results.

Adds the new charge-move combinations with every current Kingambit fast move,
including Low Kick. Existing Kingambit rows for other charges stay in place.
"""

from __future__ import annotations

import csv
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from attack140_shadow_230_grid import (  # noqa: E402
    COLUMNS as TYPE_COLUMNS,
    OUT as TYPE_OUT,
    TYPES,
    fight as type_fight,
    load_attackers,
    prepare,
    row_for,
)
from raid_damage_grid import (  # noqa: E402
    COLUMNS as BOSS_COLUMNS,
    OUT as BOSS_OUT,
    SEED,
    EARLY_MIN_DAMAGE,
    EARLY_STOP,
    eligible,
    fight as boss_fight,
    form_label,
    load_bosses,
    load_form_meta,
    load_winners,
)
from sim.raid import GameData  # noqa: E402

NAME = "Kingambit"
CHARGE = "Kowtow Cleave"


def charge_already_present(path: Path) -> bool:
    if not path.exists():
        return False
    with path.open(encoding="utf-8", newline="") as handle:
        return any(
            row["pokemon name"] == NAME and row["charge move"] == CHARGE
            for row in csv.DictReader(handle)
        )


def run_type_grid() -> int:
    if charge_already_present(TYPE_OUT):
        print(f"{NAME} {CHARGE} already has 230/230 rows", flush=True)
        return 0
    data = GameData()
    attackers = [attacker for attacker in load_attackers() if attacker["name"] == NAME]
    if not attackers:
        raise SystemExit(f"{NAME} is missing from the released attackers")
    for attacker in attackers:
        if CHARGE not in attacker["charge"]:
            raise SystemExit(f"{NAME} is missing {CHARGE} in pokemon.csv")
        attacker["charge"] = [CHARGE]
    profiles = prepare(data, attackers)
    matchups = sum(len(attacker["fast"]) * len(attacker["charge"]) * len(TYPES) for attacker in attackers)
    print(f"230/230 matchups {matchups}", flush=True)
    written = 0
    done = 0
    started = time.perf_counter()
    with TYPE_OUT.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=TYPE_COLUMNS)
        for attacker in attackers:
            pool = profiles[attacker["name"]]
            shadow = attacker["shadow"]
            for fast in attacker["fast"]:
                for charge in attacker["charge"]:
                    for typing in TYPES:
                        outcomes = [
                            type_fight(data, attacker["name"], fast, charge, typing, seed, pool, shadow)
                            for seed in range(10)
                        ]
                        if any(result.victory for result in outcomes):
                            outcomes.extend(
                                type_fight(data, attacker["name"], fast, charge, typing, seed, pool, shadow)
                                for seed in range(10, 1000)
                            )
                        row = row_for(attacker["name"], shadow, fast, charge, typing, outcomes)
                        if row is not None:
                            writer.writerow(row)
                            written += 1
                        done += 1
                    print(
                        f"{fast} / {charge}  {done}/{matchups}  wins {written}  "
                        f"{(time.perf_counter() - started) / 60:.1f} min",
                        flush=True,
                    )
        handle.flush()
    print(f"230/230 wrote {written} rows in {(time.perf_counter() - started) / 60:.1f} min", flush=True)
    return written


def run_boss_grid() -> int:
    if charge_already_present(BOSS_OUT):
        print(f"{NAME} {CHARGE} already has boss rows", flush=True)
        return 0
    data = GameData()
    beaten = load_winners()
    form_meta = load_form_meta()
    plans = []
    for boss_name, raid_tier in load_bosses():
        species = data.species(boss_name)
        matchups = [
            key
            for key in eligible(beaten, species.types)
            if key[0] == NAME and key[3] == CHARGE
        ]
        if not matchups:
            continue
        fast_pool = sorted(species.fast_moves)
        charge_pool = sorted(species.charge_moves)
        boss_sets = [(fast, charge) for fast in fast_pool for charge in charge_pool]
        plans.append((boss_name, raid_tier, matchups, boss_sets))
    total = sum(len(plan[2]) * len(plan[3]) for plan in plans)
    print(f"bosses {len(plans)} fights {total}", flush=True)
    written = 0
    done = 0
    started = time.perf_counter()
    with BOSS_OUT.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=BOSS_COLUMNS)
        for boss_name, raid_tier, matchups, boss_sets in plans:
            for name, shadow, fast, charge in matchups:
                meta = form_meta[name]
                form = form_label(name, shadow, meta["category"])
                legacy = "yes" if fast in meta["legacy"] or charge in meta["legacy"] else "no"
                for boss_fast, boss_charge in boss_sets:
                    result = boss_fight(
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
                    if done % 500 == 0:
                        handle.flush()
                        elapsed = time.perf_counter() - started
                        print(
                            f"{done}/{total} fights  {elapsed / 60:.1f} min  {done / max(elapsed, 1e-6):.1f}/s",
                            flush=True,
                        )
            handle.flush()
            print(
                f"{boss_name}  {done}/{total} fights  {(time.perf_counter() - started) / 60:.1f} min",
                flush=True,
            )
    print(f"boss wrote {written} rows in {(time.perf_counter() - started) / 60:.1f} min", flush=True)
    return written


def main() -> None:
    run_type_grid()
    run_boss_grid()


if __name__ == "__main__":
    main()
