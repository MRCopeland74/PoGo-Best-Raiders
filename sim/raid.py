"""Raid battle on a 0.5 second clock, for one trainer or a lobby of up to 20.

The boss opens with two fast moves back to back, then waits 1.5, 2.0, or 2.5
seconds between later fast moves. A charge move is chosen with a 50 percent
chance when the boss can pay for it, and the next move starts as soon as that
charge move's duration ends. Published gym and raid AI uses 1.5 to 2.5
seconds for that pause, so 2.5 is included alongside 1.5 and 2.0.

Each trainer attacks on their own. A boss attack hits every trainer who is
still in the battle, using that trainer's defense. Trainers who have fainted
out and are rejoining are not hit, and the others keep fighting.

Damage uses the gym and raid formula. Energy from damage taken is 0.5 per HP,
on top of the energy a fast move grants. Move durations stay in milliseconds;
the clock only advances in 0.5 second steps, and a hit lands on the first
step that reaches the move's damage window.
"""

from __future__ import annotations

import csv
import math
import random
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
TICK_SECONDS = 0.5
ENERGY_CAP = 100
RELOBBY_SECONDS = 10
MAX_TRAINERS = 20

# Fixed boss HP, attack/defense CPM, and timer. Tier 4 is a Mega raid.
RAID_TIERS = {
    1: {"hp": 600, "cpm": 0.5974, "time_limit": 180},
    3: {"hp": 3600, "cpm": 0.73, "time_limit": 180},
    4: {"hp": 9000, "cpm": 0.79, "time_limit": 300},
    5: {"hp": 15000, "cpm": 0.79, "time_limit": 300},
}

# Extreme weather boosts nothing. Every other weather boosts its types by 1.2.
WEATHER_TYPES = {
    "extreme": frozenset(),
    "sunny": frozenset({"Fire", "Grass", "Ground"}),
    "rain": frozenset({"Water", "Electric", "Bug"}),
    "partly cloudy": frozenset({"Normal", "Rock"}),
    "cloudy": frozenset({"Fairy", "Fighting", "Poison"}),
    "windy": frozenset({"Dragon", "Flying", "Psychic"}),
    "snow": frozenset({"Ice", "Steel"}),
    "fog": frozenset({"Ghost", "Dark"}),
}

# Fast attacks required before the next charge move is doubled.
PARTY_POWER_FASTS = {2: 18, 3: 9, 4: 6}

BOSS_FAST_DELAYS = (1.5, 2.0, 2.5)

# Game master shadowPokemonAttackBonusMultiplier and shadowPokemonDefenseBonusMultiplier.
SHADOW_ATTACK_MULTIPLIER = 1.2
SHADOW_DEFENSE_MULTIPLIER = 0.8333333


@dataclass(frozen=True)
class Attacker:
    """One Pokemon in a trainer's party of up to six."""

    name: str
    fast_move: str
    charge_move: str
    level: float = 40
    attack_iv: int = 15
    defense_iv: int = 15
    hp_iv: int = 15
    shadow: bool = False


@dataclass(frozen=True)
class Trainer:
    """One trainer in the raid lobby.

    Mega, Zacian, and Zamazenta apply to this trainer. A mega that is still
    in the battle boosts every trainer's damage: 1.3 when the move matches
    mega_types, otherwise 1.1. Several megas use the highest of those bonuses.
    Leave mega_types empty for the flat 1.1 bonus. Party membership controls
    who fills a Party Power meter. A solo lobby still uses party_size for that
    meter, because the rest of the party is not in the battle.
    """

    party: list[Attacker]
    name: str = ""
    mega: bool = False
    mega_types: list[str] | None = None
    zacian_adventure: bool = False
    zamazenta_adventure: bool = False
    in_party: bool = True


@dataclass
class TrainerResult:
    name: str
    damage_dealt: int
    faints: int
    relobbies: int


@dataclass
class RaidResult:
    victory: bool
    elapsed_seconds: float
    time_limit_seconds: int
    boss_hp_remaining: int
    boss_hp_total: int
    damage_dealt: int
    faints: int
    relobbies: int
    trainers: list[TrainerResult] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)
    pokemon_used: float | None = None
    frames: list[dict] = field(default_factory=list)

    @property
    def dps(self) -> float:
        if self.elapsed_seconds <= 0:
            return 0.0
        return self.damage_dealt / self.elapsed_seconds


@dataclass
class _Move:
    name: str
    move_type: str
    category: str
    power: float
    energy: float
    duration_ms: int
    window_ms: int

    @property
    def charge_cost(self) -> float:
        return abs(self.energy) if self.category == "charge" else 0.0


@dataclass
class _Species:
    name: str
    types: tuple[str, ...]
    attack: int
    stamina: int
    defense: int
    fast_moves: frozenset[str]
    charge_moves: frozenset[str]


@dataclass
class _ActiveMove:
    move: _Move
    elapsed_ms: int = 0
    applied: bool = False
    credited: bool = False
    party_boost: bool = False
    party_fasts_after: int = 0
    party_ready_after: bool = False


class GameData:
    def __init__(self) -> None:
        self.pokemon = _load_pokemon()
        self.moves = _load_moves()
        self.chart = _load_chart()
        self.cpm_by_level = _load_cpm()

    def cpm(self, level: float) -> float:
        if level < 1 or level > max(self.cpm_by_level):
            raise ValueError(f"Level {level} is outside 1 to {max(self.cpm_by_level)}")
        if level != int(level) and abs(level * 2 - round(level * 2)) > 1e-6:
            raise ValueError(f"Level {level} must be a whole or half level")
        if level == int(level):
            return self.cpm_by_level[int(level)]
        lower = self.cpm_by_level[int(level)]
        upper = self.cpm_by_level[int(level) + 1]
        return math.sqrt(lower * upper)

    def species(self, name: str) -> _Species:
        try:
            return self.pokemon[name]
        except KeyError as error:
            raise ValueError(f"Unknown Pokemon {name!r}") from error

    def move(self, name: str) -> _Move:
        key = name[:-1] if name.endswith("*") else name
        try:
            return self.moves[key]
        except KeyError as error:
            raise ValueError(f"Unknown move {name!r}") from error


def simulate_raid(
    attackers: list[Attacker] | list[Trainer],
    boss_name: str,
    boss_fast_move: str,
    boss_charge_move: str,
    raid_tier: int,
    *,
    weather: str = "extreme",
    party_power: bool = False,
    party_size: int | None = None,
    mega: bool = False,
    mega_types: list[str] | None = None,
    zacian_adventure: bool = False,
    zamazenta_adventure: bool = False,
    seed: int | None = None,
    time_limit: int | None = None,
    log: bool = False,
    data: GameData | None = None,
    boss_always_stab: bool = False,
    trace: bool = False,
    boss_hp: int | None = None,
    relobby_seconds: float | None = None,
    faint_limit: int | None = None,
    early_stop_seconds: float | None = None,
    early_stop_min_damage: int | None = None,
) -> RaidResult:
    """Simulate one trainer, or a lobby of trainers, against a raid boss.

    Pass a list of Attacker for one trainer. The keyword mega, Zacian, and
    Zamazenta flags apply to that trainer. Pass a list of Trainer when the
    lobby has more than one player; those flags on each Trainer then apply to
    that player. A keyword mega on a multi-trainer call is an extra boost that
    stays on for the whole battle.

    Each party is at most six Pokemon. When a trainer's party faints, that
    trainer is out for relobby_seconds (default 10) and then returns at full
    HP and zero energy. Set relobby_seconds to 0 to rejoin immediately.
    Everyone else keeps fighting. Boss HP is the tier HP unless boss_hp is
    set. The tier CP multiplier stays in place either way. faint_limit stops
    the fight once that many attackers have fainted. early_stop_seconds with
    early_stop_min_damage ends the fight early when damage is still below the
    cutoff at that time.
    """

    roster, raid_mega = _normalize_roster(
        attackers,
        mega,
        mega_types,
        zacian_adventure,
        zamazenta_adventure,
    )
    if raid_tier not in RAID_TIERS:
        raise ValueError(f"Raid tier must be one of {sorted(RAID_TIERS)}")
    weather_key = weather.strip().lower()
    if weather_key not in WEATHER_TYPES:
        raise ValueError(f"Unknown weather {weather!r}. Use one of {sorted(WEATHER_TYPES)}")
    if faint_limit is not None and faint_limit <= 0:
        raise ValueError("faint_limit must be positive")
    if (early_stop_seconds is None) != (early_stop_min_damage is None):
        raise ValueError("early_stop_seconds and early_stop_min_damage must be set together")
    if early_stop_seconds is not None and early_stop_seconds <= 0:
        raise ValueError("early_stop_seconds must be positive")
    if early_stop_min_damage is not None and early_stop_min_damage < 0:
        raise ValueError("early_stop_min_damage cannot be negative")
    meter_size = _resolve_party_size(roster, party_power, party_size)

    data = data or GameData()
    tier = RAID_TIERS[raid_tier]
    limit = tier["time_limit"] if time_limit is None else time_limit
    rejoin_seconds = RELOBBY_SECONDS if relobby_seconds is None else relobby_seconds
    if rejoin_seconds < 0:
        raise ValueError("relobby_seconds cannot be negative")
    rng = random.Random(seed)

    boss_species = data.species(boss_name)
    boss_fast = _checked_move(data, boss_species, boss_fast_move, "fast")
    boss_charge = _checked_move(data, boss_species, boss_charge_move, "charge")
    boss_attack = (boss_species.attack + 15) * tier["cpm"]
    boss_defense = (boss_species.defense + 15) * tier["cpm"]
    weather_types = WEATHER_TYPES[weather_key]
    raid_mega_types = set(mega_types or []) if raid_mega else set()

    trainers = []
    for index, trainer in enumerate(roster, start=1):
        state = _trainer_state(data, trainer)
        if not state["name"]:
            state["name"] = f"Trainer {index}"
        trainers.append(state)
    boss_hp_total = tier["hp"] if boss_hp is None else boss_hp
    boss_hp = boss_hp_total
    boss_energy = 0.0
    boss_move: _ActiveMove | None = None
    boss_delay_ticks = 0
    opening_fasts = 2
    delay_after_current = 0
    events: list[dict] = []
    frames: list[dict] = []
    tick = 0
    limit_ticks = int(round(limit / TICK_SECONDS))
    early_stop_ticks = (
        None if early_stop_seconds is None else int(round(early_stop_seconds / TICK_SECONDS))
    )
    early_checked = False
    tick_attacker = ""
    tick_boss = ""

    def record(kind: str, **payload: object) -> None:
        nonlocal tick_attacker, tick_boss
        note = ""
        if kind == "attacker_move":
            note = f"{payload['move']} starts"
        elif kind == "attacker_hit":
            note = f"{payload['move']} hits {payload['damage']}"
        elif kind == "boss_move":
            note = f"{payload['move']} starts"
        elif kind == "boss_hit":
            note = f"{payload['move']} hits {payload['damage']}"
        elif kind == "faint":
            note = f"{payload['pokemon']} faints"
        elif kind == "swap":
            note = f"swap to {payload['pokemon']}"
        elif kind == "relobby":
            note = "relobby"
        elif kind == "rejoin":
            note = f"{payload['pokemon']} rejoins"
        if note and kind.startswith("boss"):
            tick_boss = f"{tick_boss}; {note}" if tick_boss else note
        elif note:
            tick_attacker = f"{tick_attacker}; {note}" if tick_attacker else note
        if log:
            events.append({"time": tick * TICK_SECONDS, "kind": kind, **payload})

    def snapshot() -> None:
        if not trace:
            return
        party = trainers[0]["party"]
        active = trainers[0]["active"]
        frames.append(
            {
                "time": (tick + 1) * TICK_SECONDS,
                "boss_hp": max(boss_hp, 0),
                "party_hp": [max(fighter["hp"], 0) for fighter in party],
                "active": None if active is None else party.index(active),
                "attacker": tick_attacker,
                "boss": tick_boss,
            }
        )

    while tick < limit_ticks and boss_hp > 0:
        for trainer in trainers:
            if trainer["relobby_ticks"] > 0:
                trainer["relobby_ticks"] -= 1
                if trainer["relobby_ticks"] == 0:
                    for fighter in trainer["party"]:
                        fighter["hp"] = fighter["max_hp"]
                        fighter["energy"] = 0.0
                    trainer["slot"] = 0
                    trainer["active"] = trainer["party"][0]
                    trainer["move"] = None
                    record("rejoin", trainer=trainer["name"], pokemon=trainer["active"]["name"])
            elif trainer["move"] is None and trainer["active"] is not None:
                use_party = party_power and trainer["in_party"]
                trainer["move"] = _start_attacker_move(
                    trainer["active"],
                    use_party,
                    meter_size,
                    trainer["party_fasts"],
                    trainer["party_ready"],
                )
                trainer["party_fasts"] = trainer["move"].party_fasts_after
                trainer["party_ready"] = trainer["move"].party_ready_after
                record(
                    "attacker_move",
                    trainer=trainer["name"],
                    pokemon=trainer["active"]["name"],
                    move=trainer["move"].move.name,
                    party_boost=trainer["move"].party_boost,
                )

        if boss_move is None:
            if boss_delay_ticks > 0:
                boss_delay_ticks -= 1
            else:
                use_charge = (
                    opening_fasts <= 0
                    and boss_charge.charge_cost > 0
                    and boss_energy >= boss_charge.charge_cost
                    and rng.random() < 0.5
                )
                chosen = boss_charge if use_charge else boss_fast
                if chosen.category == "charge":
                    boss_energy -= chosen.charge_cost
                    delay_after_current = 0
                else:
                    # The first opener is followed immediately by the second.
                    # The pause comes after the second opener, and after every later fast move.
                    if opening_fasts > 1:
                        delay_after_current = 0
                    else:
                        delay_after_current = int(rng.choice(BOSS_FAST_DELAYS) / TICK_SECONDS)
                    if opening_fasts > 0:
                        opening_fasts -= 1
                boss_move = _ActiveMove(chosen)
                record("boss_move", move=chosen.name)

        if boss_move is not None:
            _advance(boss_move)
        for trainer in trainers:
            if trainer["move"] is not None:
                _advance(trainer["move"])

        if boss_move is not None and boss_move.applied and not boss_move.credited:
            for trainer in trainers:
                active = trainer["active"]
                if active is None or trainer["relobby_ticks"] > 0:
                    continue
                dealt = _hit(
                    data,
                    move=boss_move.move,
                    attack=boss_attack,
                    defense=active["defense"],
                    attacker_types=(boss_move.move.move_type,) if boss_always_stab else boss_species.types,
                    defender_types=active["types"],
                    weather_types=weather_types,
                    mega=False,
                    mega_types=set(),
                    party_boost=False,
                    zacian=False,
                )
                active["hp"] -= dealt
                active["energy"] = min(ENERGY_CAP, active["energy"] + dealt * 0.5)
                record(
                    "boss_hit",
                    trainer=trainer["name"],
                    move=boss_move.move.name,
                    damage=dealt,
                    target=active["name"],
                )
            if boss_move.move.category == "fast":
                boss_energy = min(ENERGY_CAP, boss_energy + boss_move.move.energy)
            boss_move.credited = True

        for trainer in trainers:
            active = trainer["active"]
            attacker_move = trainer["move"]
            if (
                attacker_move is None
                or active is None
                or not attacker_move.applied
                or attacker_move.credited
                or boss_hp <= 0
            ):
                continue
            mega_on, boosted_types = _mega_bonus(attacker_move.move.move_type, trainers, raid_mega, raid_mega_types)
            dealt = _hit(
                data,
                move=attacker_move.move,
                attack=active["attack"],
                defense=boss_defense,
                attacker_types=active["types"],
                defender_types=boss_species.types,
                weather_types=weather_types,
                mega=mega_on,
                mega_types=boosted_types,
                party_boost=attacker_move.party_boost,
                zacian=trainer["zacian"],
            )
            dealt = min(dealt, boss_hp)
            boss_hp -= dealt
            trainer["damage"] += dealt
            boss_energy = min(ENERGY_CAP, boss_energy + dealt * 0.5)
            if attacker_move.move.category == "fast":
                active["energy"] = min(ENERGY_CAP, active["energy"] + attacker_move.move.energy)
            attacker_move.credited = True
            record(
                "attacker_hit",
                trainer=trainer["name"],
                move=attacker_move.move.name,
                damage=dealt,
            )

        if boss_hp <= 0:
            boss_hp = 0
            snapshot()
            tick += 1
            break

        for trainer in trainers:
            active = trainer["active"]
            if active is None or active["hp"] > 0:
                continue
            trainer["faints"] += 1
            record("faint", trainer=trainer["name"], pokemon=active["name"])
            trainer["move"] = None
            trainer["slot"] += 1
            if trainer["slot"] >= len(trainer["party"]):
                trainer["relobbies"] += 1
                if rejoin_seconds <= 0:
                    for fighter in trainer["party"]:
                        fighter["hp"] = fighter["max_hp"]
                        fighter["energy"] = 0.0
                    trainer["slot"] = 0
                    trainer["active"] = trainer["party"][0]
                    trainer["move"] = None
                    record("rejoin", trainer=trainer["name"], pokemon=trainer["active"]["name"])
                else:
                    trainer["relobby_ticks"] = int(rejoin_seconds / TICK_SECONDS)
                    trainer["active"] = None
                    record("relobby", trainer=trainer["name"])
            else:
                trainer["active"] = trainer["party"][trainer["slot"]]
                trainer["active"]["hp"] = trainer["active"]["max_hp"]
                trainer["active"]["energy"] = 0.0
                record("swap", trainer=trainer["name"], pokemon=trainer["active"]["name"])

        if faint_limit is not None and sum(item["faints"] for item in trainers) >= faint_limit:
            snapshot()
            tick += 1
            break

        if boss_move is not None and boss_move.elapsed_ms >= boss_move.move.duration_ms:
            boss_delay_ticks = delay_after_current
            boss_move = None
        for trainer in trainers:
            attacker_move = trainer["move"]
            if attacker_move is not None and attacker_move.elapsed_ms >= attacker_move.move.duration_ms:
                trainer["move"] = None

        snapshot()
        tick_attacker = ""
        tick_boss = ""
        tick += 1

        if (
            early_stop_ticks is not None
            and not early_checked
            and tick >= early_stop_ticks
        ):
            early_checked = True
            dealt = sum(trainer["damage"] for trainer in trainers)
            if dealt < early_stop_min_damage:
                break

    elapsed = tick * TICK_SECONDS
    pokemon_used = 0.0
    for trainer in trainers:
        active = trainer["active"]
        if active is None or active["max_hp"] <= 0:
            pokemon_used += float(trainer["faints"])
        else:
            remaining = min(max(active["hp"], 0), active["max_hp"]) / active["max_hp"]
            pokemon_used += trainer["faints"] + (1 - remaining)
    trainer_results = [
        TrainerResult(
            name=trainer["name"],
            damage_dealt=trainer["damage"],
            faints=trainer["faints"],
            relobbies=trainer["relobbies"],
        )
        for trainer in trainers
    ]
    return RaidResult(
        victory=boss_hp <= 0,
        elapsed_seconds=elapsed,
        time_limit_seconds=limit,
        boss_hp_remaining=max(boss_hp, 0),
        boss_hp_total=boss_hp_total,
        damage_dealt=boss_hp_total - max(boss_hp, 0),
        faints=sum(item.faints for item in trainer_results),
        relobbies=sum(item.relobbies for item in trainer_results),
        trainers=trainer_results,
        events=events,
        pokemon_used=pokemon_used,
        frames=frames,
    )


def _normalize_roster(attackers, mega, mega_types, zacian, zamazenta) -> tuple[list[Trainer], bool]:
    if not attackers:
        raise ValueError("A raid needs at least one trainer")
    if len(attackers) > MAX_TRAINERS:
        raise ValueError(f"A raid lobby holds at most {MAX_TRAINERS} trainers")
    if isinstance(attackers[0], Trainer):
        if any(not isinstance(item, Trainer) for item in attackers):
            raise ValueError("Pass a party of Pokemon or a list of trainers, not a mix")
        for trainer in attackers:
            _check_party(trainer.party)
        return list(attackers), mega
    if any(isinstance(item, Trainer) for item in attackers):
        raise ValueError("Pass a party of Pokemon or a list of trainers, not a mix")
    _check_party(attackers)
    solo = Trainer(
        list(attackers),
        mega=mega,
        mega_types=mega_types,
        zacian_adventure=zacian,
        zamazenta_adventure=zamazenta,
    )
    return [solo], False


def _check_party(party: list[Attacker]) -> None:
    if not party or len(party) > 6:
        raise ValueError("A raid party needs 1 to 6 Pokemon")
    for attacker in party:
        if not isinstance(attacker, Attacker):
            raise ValueError("Each party entry must be an Attacker")
        _check_ivs(attacker)


def _resolve_party_size(roster: list[Trainer], party_power: bool, party_size: int | None) -> int | None:
    if not party_power:
        return None
    members = sum(1 for trainer in roster if trainer.in_party)
    if party_size is not None:
        if party_size not in PARTY_POWER_FASTS:
            raise ValueError("Party size must be 2, 3, or 4 when party power is on")
        if len(roster) > 1 and members != party_size:
            raise ValueError("party_size must match how many trainers have in_party set")
        return party_size
    if len(roster) == 1:
        return 4
    if members not in PARTY_POWER_FASTS:
        raise ValueError("Party power needs 2, 3, or 4 trainers with in_party set")
    return members


def _trainer_state(data: GameData, trainer: Trainer) -> dict:
    party = [_fighter(data, attacker, trainer.zamazenta_adventure) for attacker in trainer.party]
    return {
        "name": trainer.name,
        "party": party,
        "slot": 0,
        "active": party[0],
        "move": None,
        "relobby_ticks": 0,
        "faints": 0,
        "relobbies": 0,
        "damage": 0,
        "party_fasts": 0,
        "party_ready": False,
        "mega": trainer.mega,
        "mega_types": set(trainer.mega_types or []),
        "zacian": trainer.zacian_adventure,
        "in_party": trainer.in_party,
    }


def _mega_bonus(
    move_type: str,
    trainers: list[dict],
    raid_mega: bool,
    raid_mega_types: set[str],
) -> tuple[bool, set[str]]:
    """Highest mega bonus currently on the field, plus a raid-wide keyword mega."""

    any_mega = raid_mega
    matched = raid_mega and move_type in raid_mega_types
    for trainer in trainers:
        if not trainer["mega"] or trainer["relobby_ticks"] > 0 or trainer["active"] is None:
            continue
        any_mega = True
        if move_type in trainer["mega_types"]:
            matched = True
    if not any_mega:
        return False, set()
    return True, ({move_type} if matched else set())


def _check_ivs(attacker: Attacker) -> None:
    for name, value in (
        ("attack IV", attacker.attack_iv),
        ("defense IV", attacker.defense_iv),
        ("HP IV", attacker.hp_iv),
    ):
        if not 0 <= value <= 15:
            raise ValueError(f"{name} must be from 0 to 15")


def _checked_move(data: GameData, species: _Species, move_name: str, category: str) -> _Move:
    move = data.move(move_name)
    if move.category != category:
        raise ValueError(f"{move.name} is a {move.category} move, not a {category} move")
    pool = species.fast_moves if category == "fast" else species.charge_moves
    if move.name not in pool:
        raise ValueError(f"{species.name} cannot learn {move.name}")
    return move


def _fighter(data: GameData, attacker: Attacker, zamazenta: bool) -> dict:
    species = data.species(attacker.name)
    fast = _checked_move(data, species, attacker.fast_move, "fast")
    charge = _checked_move(data, species, attacker.charge_move, "charge")
    cpm = data.cpm(attacker.level)
    defense_scale = 1.1 if zamazenta else 1.0
    if attacker.shadow:
        attack_scale = SHADOW_ATTACK_MULTIPLIER
        defense_scale *= SHADOW_DEFENSE_MULTIPLIER
    else:
        attack_scale = 1.0
    max_hp = max(10, math.floor((species.stamina + attacker.hp_iv) * cpm))
    return {
        "name": species.name,
        "types": species.types,
        "attack": (species.attack + attacker.attack_iv) * cpm * attack_scale,
        "defense": (species.defense + attacker.defense_iv) * cpm * defense_scale,
        "max_hp": max_hp,
        "hp": max_hp,
        "energy": 0.0,
        "fast": fast,
        "charge": charge,
    }


def _start_attacker_move(active, party_power, party_size, party_fasts, party_ready) -> _ActiveMove:
    charge = active["charge"]
    if charge.charge_cost > 0 and active["energy"] >= charge.charge_cost:
        active["energy"] -= charge.charge_cost
        boosted = party_power and party_ready
        move = _ActiveMove(charge, party_boost=boosted)
        move.party_fasts_after = party_fasts
        move.party_ready_after = False if boosted else party_ready
        return move

    fasts_after = party_fasts
    ready_after = party_ready
    if party_power and not party_ready:
        fasts_after += 1
        if fasts_after >= PARTY_POWER_FASTS[party_size]:
            ready_after = True
            fasts_after = 0
    move = _ActiveMove(active["fast"])
    move.party_fasts_after = fasts_after
    move.party_ready_after = ready_after
    return move


def _advance(state: _ActiveMove) -> None:
    state.elapsed_ms += int(TICK_SECONDS * 1000)
    if not state.applied and state.elapsed_ms >= state.move.window_ms:
        state.applied = True


def _hit(
    data: GameData,
    *,
    move: _Move,
    attack: float,
    defense: float,
    attacker_types: tuple[str, ...],
    defender_types: tuple[str, ...],
    weather_types: frozenset[str],
    mega: bool,
    mega_types: set[str],
    party_boost: bool,
    zacian: bool,
) -> int:
    """floor(0.5 * power * attack / defense * modifier) + 1."""

    modifier = 1.0
    if move.move_type in attacker_types:
        modifier *= 1.2
    for defending in defender_types:
        modifier *= data.chart[move.move_type][defending]
    if move.move_type in weather_types:
        modifier *= 1.2
    if mega:
        modifier *= 1.3 if move.move_type in mega_types else 1.1
    if party_boost and move.category == "charge":
        modifier *= 2
    if zacian:
        modifier *= 1.1
    raw = 0.5 * move.power * (attack / defense) * modifier
    return math.floor(raw) + 1


def _load_pokemon() -> dict[str, _Species]:
    pokemon = {}
    with (DATA / "pokemon.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            types = tuple(part for part in (row["type1"], row["type2"]) if part)
            pokemon[row["pokemon_name"]] = _Species(
                name=row["pokemon_name"],
                types=types,
                attack=int(row["attack"]),
                stamina=int(row["stamina"]),
                defense=int(row["defense"]),
                fast_moves=_move_pool(row["fast_moves"]),
                charge_moves=_move_pool(row["charge_moves"]),
            )
    return pokemon


def _move_pool(text: str) -> frozenset[str]:
    names = []
    for part in text.split(", "):
        part = part.strip()
        if not part:
            continue
        if part.endswith("*"):
            part = part[:-1]
        names.append(part)
    return frozenset(names)


def _load_moves() -> dict[str, _Move]:
    moves = {}
    with (DATA / "moves.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            power = float(row["power"]) if row["power"] else 0.0
            energy = float(row["energy"]) if row["energy"] else 0.0
            duration = int(float(row["duration"])) if row["duration"] else 500
            window = int(float(row["damage_window_start"])) if row["damage_window_start"] else duration
            moves[row["move_name"]] = _Move(
                name=row["move_name"],
                move_type=row["type"],
                category=row["category"],
                power=power,
                energy=energy,
                duration_ms=duration,
                window_ms=min(window, duration),
            )
    return moves


def _load_chart() -> dict[str, dict[str, float]]:
    chart: dict[str, dict[str, float]] = {}
    with (DATA / "type_effectiveness.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            attacker = row["attacker"]
            chart[attacker] = {
                defending: float(value)
                for defending, value in row.items()
                if defending != "attacker"
            }
    return chart


def _load_cpm() -> dict[int, float]:
    path = DATA / "cp_multiplier.csv"
    if not path.exists():
        raise FileNotFoundError("data/cp_multiplier.csv is missing. Run scripts/build_tables.py.")
    values = {}
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            values[int(row["level"])] = float(row["cp_multiplier"])
    return values


def _demo() -> None:
    """Level 40 Machamp versus a tier 3 Snorlax, with every modifier off."""

    data = GameData()
    attack = (234 + 15) * data.cpm(40)
    defense = (169 + 15) * 0.73
    # Counter is Fighting, Snorlax is Normal: 1.6, and Machamp gets STAB.
    counter = data.move("Counter")
    modifier = 1.2 * 1.6
    expected = math.floor(0.5 * counter.power * (attack / defense) * modifier) + 1
    dealt = _hit(
        data,
        move=counter,
        attack=attack,
        defense=defense,
        attacker_types=("Fighting",),
        defender_types=("Normal",),
        weather_types=frozenset(),
        mega=False,
        mega_types=set(),
        party_boost=False,
        zacian=False,
    )
    if dealt != expected:
        raise SystemExit(f"Damage check failed: {dealt} != {expected}")

    party = [Attacker("Machamp", "Counter", "Dynamic Punch") for _ in range(6)]
    result = simulate_raid(
        party,
        "Snorlax",
        "Zen Headbutt",
        "Body Slam",
        raid_tier=3,
        seed=1,
        data=data,
    )
    if not result.victory or result.elapsed_seconds != 116.0 or result.faints != 5:
        raise SystemExit(
            f"Solo raid changed: {result.elapsed_seconds}s, {result.faints} faints, win={result.victory}"
        )
    print(
        f"{'win' if result.victory else 'timeout'} in {result.elapsed_seconds:.1f}s"
        f" / {result.time_limit_seconds}s,"
        f" boss HP {result.boss_hp_remaining}/{result.boss_hp_total},"
        f" faints {result.faints}, relobbies {result.relobbies},"
        f" DPS {result.dps:.2f}"
    )
    print(f"Counter damage check: {dealt}")

    duo = simulate_raid(
        [
            Trainer(party, name="Alex"),
            Trainer(party, name="Blair", mega=True, mega_types=["Fighting"]),
        ],
        "Snorlax",
        "Zen Headbutt",
        "Body Slam",
        raid_tier=3,
        seed=1,
        log=True,
        data=data,
    )
    first_hits = [event for event in duo.events if event["kind"] == "boss_hit"][:2]
    if len(first_hits) != 2 or first_hits[0]["damage"] != first_hits[1]["damage"]:
        raise SystemExit(f"Boss hit did not land on both trainers: {first_hits}")
    if not duo.victory or duo.elapsed_seconds >= result.elapsed_seconds:
        raise SystemExit(f"Two trainers were not faster: {duo.elapsed_seconds}s")
    if sum(item.damage_dealt for item in duo.trainers) != duo.damage_dealt:
        raise SystemExit("Trainer damage does not add up to the boss HP removed")
    print(
        f"two trainers win in {duo.elapsed_seconds:.1f}s,"
        f" {duo.trainers[0].name} {duo.trainers[0].damage_dealt} damage,"
        f" {duo.trainers[1].name} {duo.trainers[1].damage_dealt} damage"
    )


if __name__ == "__main__":
    _demo()
