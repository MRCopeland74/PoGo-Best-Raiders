"""Machamp versus 18 single-type tier-3 dummies.

Each dummy has 200 Attack and 200 Defense. Its fast and charge moves are the
shared raid profiles: 3 fast and 3 charge, one resisted, one neutral, and one
super effective against Fighting. Every boss move gets STAB. A matchup that
loses its first 10 fights is not run further.
"""

from __future__ import annotations

import csv
import json
import math
import random
from pathlib import Path

from sim.raid import (
    DATA,
    Attacker,
    GameData,
    _Move,
    _Species,
    simulate_raid,
)

ROOT = Path(__file__).resolve().parents[1]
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


def percentile(values: list[float], pct: float) -> float:
    xs = sorted(values)
    k = (len(xs) - 1) * (pct / 100)
    lo = math.floor(k)
    hi = math.ceil(k)
    if lo == hi:
        return xs[int(k)]
    return xs[lo] * (hi - k) + xs[hi] * (k - lo)


def machamp_moves(data: GameData) -> tuple[list[str], list[str]]:
    fast, charge = [], []
    with (DATA / "pokemon.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["pokemon_name"] != "Machamp":
                continue
            for name in _split(row["fast_moves"]):
                fast.append(name)
            for name in _split(row["charge_moves"]):
                charge.append(name)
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
            attack=200,
            stamina=200,
            defense=200,
            fast_moves=learned_fast,
            charge_moves=learned_charge,
        )
    return data


def boss_moves(seed: int) -> tuple[_Move, _Move]:
    rng = random.Random(seed)
    return rng.choice(list(BOSS_FAST.values())), rng.choice(list(BOSS_CHARGE.values()))


def fight(data, fast: str, charge: str, typing: str, seed: int, trace: bool = False):
    boss_fast, boss_charge = boss_moves(seed)
    party = [Attacker("Machamp", fast, charge) for _ in range(6)]
    return simulate_raid(
        party,
        f"Dummy {typing}",
        boss_fast.name,
        boss_charge.name,
        raid_tier=3,
        seed=seed,
        data=data,
        boss_always_stab=True,
        trace=trace,
    ), boss_fast.name, boss_charge.name


def summarize(fast: str, charge: str, typing: str, outcomes: list) -> dict:
    wins = [result for result, _fast, _charge in outcomes if result.victory]
    row = {
        "fast_move": fast,
        "charge_move": charge,
        "boss_type": typing,
        "wins": len(wins),
        "attempts": len(outcomes),
    }
    if not wins:
        return row
    times = [result.elapsed_seconds for result, _fast, _charge in outcomes if result.victory]
    used = [result.pokemon_used for result, _fast, _charge in outcomes if result.victory]
    row.update(
        {
            "time_mean": round(sum(times) / len(times), 2),
            "time_median": round(percentile(times, 50), 2),
            "time_p05": round(percentile(times, 5), 2),
            "time_p95": round(percentile(times, 95), 2),
            "used_mean": round(sum(used) / len(used), 2),
            "used_median": round(percentile(used, 50), 2),
            "used_p05": round(percentile(used, 5), 2),
            "used_p95": round(percentile(used, 95), 2),
        }
    )
    return row


def main() -> None:
    data = load_data()
    fast_moves, charge_moves = machamp_moves(data)
    rows = []
    total = len(fast_moves) * len(charge_moves) * len(TYPES)
    done = 0
    for fast in fast_moves:
        for charge in charge_moves:
            for typing in TYPES:
                outcomes = [fight(data, fast, charge, typing, seed) for seed in range(10)]
                if any(result.victory for result, _fast, _charge in outcomes):
                    outcomes.extend(
                        fight(data, fast, charge, typing, seed) for seed in range(10, 1000)
                    )
                rows.append(summarize(fast, charge, typing, outcomes))
                done += 1
                if done % 24 == 0:
                    print(f"{done}/{total}", flush=True)

    out = ROOT / "data" / "machamp_type_results.json"
    out.write_text(json.dumps(rows), encoding="utf-8")
    print(f"wrote {out}")
    wins = sum(1 for row in rows if row["wins"])
    print(f"matchups with a win: {wins}/{len(rows)}")

    result, boss_fast, boss_charge = fight(
        data, "Counter", "Dynamic Punch", "Normal", seed=1, trace=True
    )
    log = {
        "fast_move": "Counter",
        "charge_move": "Dynamic Punch",
        "boss_type": "Normal",
        "seed": 1,
        "boss_fast": boss_fast,
        "boss_charge": boss_charge,
        "victory": result.victory,
        "elapsed_seconds": result.elapsed_seconds,
        "pokemon_used": result.pokemon_used,
        "frames": result.frames,
    }
    log_path = ROOT / "data" / "machamp_battle_log.json"
    log_path.write_text(json.dumps(log), encoding="utf-8")
    print(
        f"log victory={result.victory} time={result.elapsed_seconds} "
        f"used={result.pokemon_used} frames={len(result.frames)} "
        f"boss {boss_fast} / {boss_charge}"
    )


if __name__ == "__main__":
    main()
