#!/usr/bin/env python3
"""Build the raid-sim Pokemon and move tables from the Pokemon GO game master.

Source files (downloaded, not hand-edited):
  data/raw/latest.json   PokeMiners game master
  data/raw/timestamp.txt game master timestamp, milliseconds
  data/raw/English.txt   PokeMiners English locale

Outputs:
  data/pokemon.csv
  data/moves.csv
  data/type_effectiveness.csv
  data/cp_multiplier.csv

Type chart
  Rows are the attacking type. Columns are the defending type. Values are the
  Pokemon GO raid multipliers from the game master: 1.6, 1, 0.625, and
  0.390625. Water attacking Fire is 1.6.

The released column is yes when that species can be obtained in Pokemon GO,
and no for the 65 species still unreleased as of December 1, 2026. Forms and
megas follow their species.

Pokemon rows
  One row per species, plus a row for each form whose types, stats, or moves
  differ. Event costumes are ignored. Mega evolutions and primal reversions
  are extra rows. Legacy moves (elite TM only, not in the current pool) get
  a trailing *. A mega plus-move gets a trailing + when it shares the base
  move's name. Form-change moves (Behemoth Blade, Freeze Shock, and the
  other adventure-effect charges) are added to the form that learns them.
  Keldeo Resolute Form also learns Secret Sword, which the game master does
  not list on the form, so that move is added and the form stays separate
  from Ordinary Keldeo. Kingambit also learns Low Kick and the legacy charge
  Kowtow Cleave, which newer game masters may still omit, so those are added
  from published Pokemon GO raid stats.
  pokedex_number is the National Dex number. shadow, dynamax,
  gigantamax, and raidable are yes or no. raidable is no for unreleased
  Pokemon, for mythicals other than the raidable set below, and for the
  Galarian birds and both Eternatus forms.

Raid tier
  4 for megas and primals
  5 for legendary, mythical, and ultra beast
  1 for a regular Pokemon that can still evolve
  3 for a regular Pokemon that cannot evolve further

The game does not publish a permanent raid tier for every species. Tiers 1
and 3 above are the split that stays inside the tiers this sim uses.

Move rows
  One row per gym/raid move. A plus-move is its own row, named with a trailing
  +. energy is the game-master delta: positive energy gained for a fast move,
  negative energy spent for a charge move. Times are milliseconds.
"""

from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data"

EVENT_FORM = re.compile(
    r"20\d{2}|COSTUME|GOFEST|COPY_|HALLOWEEN|CHRISTMAS|PARTY_HAT|FASHION"
)
REGION = {
    "ALOLA": "Alolan",
    "ALOLAN": "Alolan",
    "GALARIAN": "Galarian",
    "HISUIAN": "Hisuian",
    "PALDEAN": "Paldean",
}
# Full display name when the form id is not something the locale names well.
FULL_FORM_NAME = {
    ("MEWTWO", "A"): "Armored Mewtwo",
}
CLASS_CATEGORY = {
    "POKEMON_CLASS_LEGENDARY": "legendary",
    "POKEMON_CLASS_MYTHIC": "mythical",
    "POKEMON_CLASS_ULTRA_BEAST": "ultra beast",
}
# Species not obtainable in Pokemon GO as of December 1, 2026.
# Source: the 65 unreleased species tracked by One More Catch and pokemoncenter.ai
# after Pyukumuku's debut. Every form and mega of one of these species is unreleased.
UNRELEASED_DEX = {
    489, 490, 493,  # Phione, Manaphy, Arceus
    746, 772, 773, 801,  # Wishiwashi, Type: Null, Silvally, Magearna
    833, 834, 868, 869, 871, 875, 878, 879,  # Chewtle line, Milcery line, Pincurchin, Eiscue, Cufant line
    880, 881, 882, 883,  # Galar fossil Pokemon
    896, 897, 898, 902,  # Glastrier, Spectrier, Calyrex, Basculegion
    951, 952, 953, 954,  # Capsakid line, Rellor line
    963, 964, 967, 976, 981,  # Finizen line, Cyclizar, Veluza, Farigiraf
    984, 985, 986, 987, 988, 989, 990, 991, 992, 993, 994, 995,  # Paradox Pokemon
    1001, 1002, 1003, 1004, 1005, 1006, 1007, 1008, 1009, 1010,
    1014, 1015, 1016, 1017, 1018,
    1020, 1021, 1022, 1023, 1024, 1025,  # Treasures of Ruin through Pecharunt
}


def released_label(dex: int) -> str:
    return "no" if dex in UNRELEASED_DEX else "yes"


def yes_no(flag: bool) -> str:
    return "yes" if flag else "no"


# Species that can be caught as Dynamax, as of December 8, 2026.
# Pokemon GO Hub's Dynamax list, excluding Alolan Sandshrew and Sandslash
# (those debut December 21, 2026). Regional forms are not included unless the
# Hub lists that form; Galarian and Hisuian rows stay no.
DYNAMAX_SPECIES = {
    "BULBASAUR", "IVYSAUR", "VENUSAUR",
    "CHARMANDER", "CHARMELEON", "CHARIZARD",
    "SQUIRTLE", "WARTORTLE", "BLASTOISE",
    "CATERPIE", "METAPOD", "BUTTERFREE",
    "GROWLITHE", "ARCANINE",
    "ABRA", "KADABRA", "ALAKAZAM",
    "MACHOP", "MACHOKE", "MACHAMP",
    "GASTLY", "HAUNTER", "GENGAR",
    "KRABBY", "KINGLER",
    "HITMONLEE", "HITMONCHAN", "HITMONTOP",
    "RHYHORN", "RHYDON", "RHYPERIOR",
    "CHANSEY", "BLISSEY",
    "ELECTABUZZ", "ELECTIVIRE",
    "MAGIKARP", "GYARADOS",
    "LAPRAS",
    "EEVEE", "VAPOREON", "JOLTEON", "FLAREON", "ESPEON", "UMBREON",
    "LEAFEON", "GLACEON", "SYLVEON",
    "OMANYTE", "OMASTAR", "KABUTO", "KABUTOPS",
    "ARTICUNO", "ZAPDOS", "MOLTRES",
    "HOOTHOOT", "NOCTOWL",
    "SHUCKLE", "SNEASEL", "WEAVILE",
    "RAIKOU", "ENTEI", "SUICUNE", "LUGIA", "HO_OH",
    "RALTS", "KIRLIA", "GARDEVOIR", "GALLADE",
    "SABLEYE", "WAILMER", "WAILORD",
    "TRAPINCH", "VIBRAVA", "FLYGON",
    "FEEBAS", "MILOTIC",
    "SPHEAL", "SEALEO", "WALREIN",
    "BELDUM", "METANG", "METAGROSS",
    "REGIROCK", "REGICE", "REGISTEEL", "REGIDRAGO",
    "LATIAS", "LATIOS",
    "UXIE", "MESPRIT", "AZELF",
    "DIALGA", "PALKIA",
    "PIDOVE", "TRANQUILL", "UNFEZANT",
    "ROGGENROLA", "BOLDORE", "GIGALITH",
    "WOOBAT", "SWOOBAT",
    "DRILBUR", "EXCADRILL",
    "DARUMAKA", "DARMANITAN",
    "TRUBBISH", "GARBODOR",
    "CRYOGONAL",
    "DEINO", "ZWEILOUS", "HYDREIGON",
    "INKAY", "MALAMAR",
    "BOUNSWEET", "STEENEE", "TSAREENA",
    "PASSIMIAN", "DRAMPA",
    "MELTAN", "MELMETAL",
    "GROOKEY", "THWACKEY", "RILLABOOM",
    "SCORBUNNY", "RABOOT", "CINDERACE",
    "SOBBLE", "DRIZZILE", "INTELEON",
    "SKWOVET", "GREEDENT",
    "ROOKIDEE", "CORVISQUIRE", "CORVIKNIGHT",
    "WOOLOO", "DUBWOOL",
    "TOXTRICITY",
    "SIZZLIPEDE", "CENTISKORCH",
    "HATENNA", "HATTREM", "HATTERENE",
    "FALINKS", "DURALUDON",
    "KUBFU", "URSHIFU",
}

# Gigantamax species released through December 8, 2026. Bulbapedia Gigantamax (GO).
GIGANTAMAX_SPECIES = {
    "VENUSAUR", "CHARIZARD", "BLASTOISE", "BUTTERFREE", "PIKACHU", "MEOWTH",
    "MACHAMP", "GENGAR", "KINGLER", "LAPRAS", "SNORLAX", "GARBODOR",
    "RILLABOOM", "CINDERACE", "INTELEON", "TOXTRICITY", "GRIMMSNARL",
    "DURALUDON",
}

REGIONAL_FORM = ("GALARIAN", "HISUIAN", "ALOLA", "PALDEAN")

# Mythicals that have been raid bosses. Every other mythical is raidable no.
# Uxie, Mesprit, and Azelf are legendaries in the game master, so they are
# raidable through the legendary default.
RAIDABLE_MYTHICALS = {"DARKRAI", "DEOXYS", "GENESECT"}
RAIDABLE_MYTHICAL_FORMS = {("HOOPA", "UNBOUND")}
# Released, but not raid bosses.
NOT_RAIDABLE = {
    ("ARTICUNO", "GALARIAN"),
    ("ZAPDOS", "GALARIAN"),
    ("MOLTRES", "GALARIAN"),
    ("ETERNATUS", None),
    ("ETERNATUS", "NORMAL"),
    ("ETERNATUS", "ETERNAMAX"),
}

# Plus moves added after the August 28, 2026 game master. Raid stats from
# Pokemon GO Hub and gameinfo. Energy is the raid cost, stored negative.
EXTRA_PLUS_MOVES = [
    ("Fell Stinger+", "Bug", 140, -100, 2000, 1600, 1800),
    ("Dark Pulse+", "Dark", 150, -100, 3000, 1400, 2300),
    ("Night Shade+", "Ghost", 160, -100, 2500, 2000, 2400),
    ("Discharge+", "Electric", 150, -100, 2500, 1700, 2100),
    ("Brave Bird+", "Flying", 150, -100, 2000, 1000, 1600),
    ("Chilling Water+", "Water", 160, -100, 3500, 2000, 3100),
    ("Moonblast+", "Fairy", 160, -100, 4000, 2300, 3800),
    ("Ominous Wind+", "Ghost", 145, -100, 2500, 2050, 2300),
]
EXTRA_PLUS_ON_MEGA = {
    ("TEMP_EVOLUTION_MEGA", "BEEDRILL"): "Fell Stinger+",
    ("TEMP_EVOLUTION_MEGA", "HOUNDOOM"): "Dark Pulse+",
    ("TEMP_EVOLUTION_MEGA", "SABLEYE"): "Night Shade+",
    ("TEMP_EVOLUTION_MEGA", "MANECTRIC"): "Discharge+",
    ("TEMP_EVOLUTION_MEGA", "SLOWBRO"): "Chilling Water+",
}
# Megas that debuted after the game master. Stats match the live mega.
EXTRA_MEGAS = [
    {
        "base_name": "Clefable",
        "mega_name": "Mega Clefable",
        "type1": "Fairy",
        "type2": "Flying",
        "attack": 253,
        "stamina": 216,
        "defense": 205,
        "plus": "Moonblast+",
    },
    {
        "base_name": "Staraptor",
        "mega_name": "Mega Staraptor",
        "type1": "Fighting",
        "type2": "Flying",
        "attack": 278,
        "stamina": 198,
        "defense": 207,
        "plus": "Brave Bird+",
    },
    {
        "base_name": "Chandelure",
        "mega_name": "Mega Chandelure",
        "type1": "Ghost",
        "type2": "Fire",
        "attack": 335,
        "stamina": 155,
        "defense": 227,
        "plus": "Ominous Wind+",
    },
]
# Mega Evolutions in Pokemon Legends: Z-A that are not in Pokemon GO yet.
# GO has not published their Attack, Defense, Stamina, or plus moves, so the
# row keeps the base species' current GO stats and movepool. released is no.
SWITCH_UNRELEASED_MEGAS = [
    ("Meganium", "Mega Meganium", "Grass", "Fairy"),
    ("Emboar", "Mega Emboar", "Fire", "Fighting"),
    ("Feraligatr", "Mega Feraligatr", "Water", "Dragon"),
    ("Barbaracle", "Mega Barbaracle", "Rock", "Fighting"),
    ("Floette", "Mega Floette", "Fairy", ""),
    ("Meowstic", "Mega Meowstic", "Psychic", ""),
    ("Pyroar", "Mega Pyroar", "Fire", "Normal"),
    ("Scolipede", "Mega Scolipede", "Bug", "Poison"),
    ("Excadrill", "Mega Excadrill", "Ground", "Steel"),
    ("Garchomp", "Mega Garchomp Z", "Dragon", ""),
    ("Absol", "Mega Absol Z", "Dark", "Ghost"),
    ("Lucario", "Mega Lucario Z", "Fighting", "Steel"),
    ("Eelektross", "Mega Eelektross", "Electric", ""),
    ("Dragalge", "Mega Dragalge", "Poison", "Dragon"),
    ("Froslass", "Mega Froslass", "Ice", "Ghost"),
    ("Hawlucha", "Mega Hawlucha", "Fighting", "Flying"),
    ("Scrafty", "Mega Scrafty", "Dark", "Fighting"),
    ("Drampa", "Mega Drampa", "Normal", "Dragon"),
    ("Zygarde", "Mega Zygarde", "Dragon", "Ground"),
    ("Scovillain", "Mega Scovillain", "Grass", "Fire"),
    ("Glimmora", "Mega Glimmora", "Rock", "Poison"),
    ("Tatsugiri", "Mega Tatsugiri", "Dragon", "Water"),
    ("Baxcalibur", "Mega Baxcalibur", "Dragon", "Ice"),
    ("Chimecho", "Mega Chimecho", "Psychic", "Steel"),
    ("Golisopod", "Mega Golisopod", "Bug", "Steel"),
    ("Golurk", "Mega Golurk", "Ground", "Ghost"),
    ("Crabominable", "Mega Crabominable", "Fighting", "Ice"),
    ("Heatran", "Mega Heatran", "Fire", "Steel"),
    ("Darkrai", "Mega Darkrai", "Dark", ""),
    ("Magearna", "Mega Magearna", "Steel", "Fairy"),
    ("Zeraora", "Mega Zeraora", "Electric", ""),
]
# Adventure-effect charges the game master never puts on the form's movepool.
EXTRA_CHARGE_BY_FORM = {
    ("DIALGA", "ORIGIN"): "ROAR_OF_TIME",
    ("PALKIA", "ORIGIN"): "SPACIAL_REND",
}


TEMP_EVO_LABEL = {
    "TEMP_EVOLUTION_MEGA": "Mega",
    "TEMP_EVOLUTION_MEGA_X": "Mega X",
    "TEMP_EVOLUTION_MEGA_Y": "Mega Y",
    "TEMP_EVOLUTION_PRIMAL": "Primal",
}


def load_locale(path: Path) -> dict[str, str]:
    text: dict[str, str] = {}
    resource_id = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("RESOURCE ID: "):
            resource_id = line[len("RESOURCE ID: ") :]
        elif line.startswith("TEXT:") and resource_id:
            text[resource_id] = line[len("TEXT:") :].lstrip()
            resource_id = None
    return text


def load_game_master(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def dex_from_template(template_id: str) -> int | None:
    match = re.match(r"V(\d+)_POKEMON_", template_id)
    if not match:
        return None
    return int(match.group(1))


def type_name(raw: str | None) -> str:
    if not raw:
        return ""
    return raw.removeprefix("POKEMON_TYPE_").title()


def form_suffix(pokemon_id: str, form: str | None) -> str | None:
    if not form:
        return None
    prefix = pokemon_id + "_"
    if form.startswith(prefix):
        return form[len(prefix) :]
    return form


def is_event_form(suffix: str | None) -> bool:
    return bool(suffix and EVENT_FORM.search(suffix))


def humanize_id(raw: str) -> str:
    return " ".join(part.capitalize() for part in raw.split("_") if part)


def strip_fast(move_id: str) -> str:
    """Drop the fast-move marker whether it is a suffix or in the middle of an id."""
    if move_id.endswith("_FAST"):
        move_id = move_id[: -len("_FAST")]
    return move_id.replace("_FAST_", "_")


def locale_move_name(locale: dict[str, str], number: int | None, move_id: str) -> str:
    if number is not None:
        named = locale.get(f"move_name_{number:04d}")
        if named:
            return named
    base = strip_fast(move_id)
    if base.endswith("_PLUS_PLUS"):
        return humanize_id(base[: -len("_PLUS_PLUS")]) + "++"
    if base.endswith("_PLUS"):
        return humanize_id(base[: -len("_PLUS")]) + "+"
    return humanize_id(base)


def template_number(template_id: str) -> int | None:
    match = re.match(r"V(\d+)_MOVE_", template_id)
    if match:
        return int(match.group(1))
    return None


def species_name(locale: dict[str, str], dex: int, pokemon_id: str) -> str:
    named = locale.get(f"pokemon_name_{dex:04d}")
    if named and not named.startswith("--"):
        return named
    return humanize_id(pokemon_id)


def form_qualifier(locale: dict[str, str], pokemon_id: str, suffix: str) -> str:
    for key in (
        f"form_{pokemon_id.lower()}_{suffix.lower()}",
        f"form_{suffix.lower()}",
    ):
        label = locale.get(key)
        if label:
            return label
    return humanize_id(suffix)


def can_evolve(settings: dict) -> bool:
    pokemon_id = settings["pokemonId"]
    for branch in settings.get("evolutionBranch") or []:
        target = branch.get("evolution")
        if target and target != pokemon_id:
            return True
    for target in settings.get("evolutionIds") or []:
        if target and target != pokemon_id:
            return True
    return False


def stat_tuple(stats: dict) -> tuple[int, int, int]:
    return (
        int(stats["baseAttack"]),
        int(stats["baseStamina"]),
        int(stats["baseDefense"]),
    )


def raid_tier(category: str, evolves: bool) -> int:
    if category == "mega":
        return 4
    if category in ("legendary", "mythical", "ultra beast"):
        return 5
    if evolves:
        return 1
    return 3


class Move:
    def __init__(
        self,
        key,
        official_name: str,
        move_type: str,
        category: str,
        power,
        energy,
        duration,
        window_start,
        window_end,
        vfx: str,
        is_plus: bool,
    ):
        self.key = key
        self.official_name = official_name
        self.move_type = move_type
        self.category = category
        self.power = power
        self.energy = energy
        self.duration = duration
        self.window_start = window_start
        self.window_end = window_end
        self.vfx = vfx or ""
        self.is_plus = is_plus
        self.name = official_name


def as_int(value):
    if value is None:
        return ""
    number = float(value)
    if number.is_integer():
        return int(number)
    return number


def is_max_move(template_id: str, move_id: str) -> bool:
    return template_id.startswith("V") and (
        "_MOVE_MAX_" in template_id or move_id.startswith("MAX_")
    )


def build_moves(entries: list[dict], locale: dict[str, str]) -> dict:
    """Index gym/raid moves by the id stored on a Pokemon (string or int)."""
    moves: dict = {}
    vm_by_pokemon: dict[tuple[str, str], Move] = {}

    for entry in entries:
        settings = entry["data"].get("moveSettings")
        if not settings:
            continue
        template_id = entry["templateId"]
        raw_id = settings.get("movementId")
        if isinstance(raw_id, str):
            move_id = raw_id
        else:
            match = re.match(r"(?:VM_MOVE_.*_)?V?\d*_?MOVE_([A-Z0-9_]+)$", template_id)
            # VM templates look like VM_MOVE_TEMP_EVOLUTION_MEGA_V0071_POKEMON_VICTREEBEL
            # and do not end in the move name. Fall back to the numeric id.
            move_id = match.group(1) if match and template_id.startswith("V") else ""
        if is_max_move(template_id, move_id):
            continue
        # Boss-move slots and form-state markers, not learnable raid moves.
        if template_id.startswith("VN_BM_") or "GULP_MISSILE" in template_id:
            continue

        number = template_number(template_id)
        if template_id.startswith("VM_MOVE_"):
            official = ""
            is_plus = True
        else:
            official = locale_move_name(locale, number, move_id or str(raw_id))
            is_plus = official.endswith("+") or official.endswith("++")

        energy = settings.get("energyDelta")
        if isinstance(raw_id, str) and raw_id.endswith("_FAST"):
            category = "fast"
        elif isinstance(energy, (int, float)) and energy > 0 and not is_plus:
            category = "fast"
        else:
            category = "charge"
        # Splash, Yawn, and Transform are fast moves with no power field. They deal 0.
        power = settings.get("power")
        if power is None and category == "fast":
            power = 0

        move = Move(
            key=raw_id if raw_id is not None else template_id,
            official_name=official,
            move_type=type_name(settings.get("pokemonType")),
            category=category,
            power=as_int(power),
            energy=as_int(energy) if energy is not None else "",
            duration=as_int(settings.get("durationMs")),
            window_start=as_int(settings.get("damageWindowStartMs")),
            window_end=as_int(settings.get("damageWindowEndMs")),
            vfx=settings.get("vfxName") or "",
            is_plus=is_plus,
        )
        moves[move.key] = move
        if move_id and move_id not in moves:
            moves[move_id] = move

        if template_id.startswith("VM_MOVE_"):
            parsed = parse_vm_template(template_id)
            if parsed:
                vm_by_pokemon[parsed] = move

    disambiguate_names(moves)
    name_plus_moves(moves, vm_by_pokemon)
    register_extra_plus_moves(moves)
    return moves, vm_by_pokemon


def register_extra_plus_moves(moves: dict) -> None:
    """Plus moves that postdate this game master still need a move-table row."""
    existing = {move.name for move in moves.values()}
    for name, move_type, power, energy, duration, start, end in EXTRA_PLUS_MOVES:
        if name in existing:
            continue
        move = Move(
            key=name,
            official_name=name,
            move_type=move_type,
            category="charge",
            power=power,
            energy=energy,
            duration=duration,
            window_start=start,
            window_end=end,
            vfx="",
            is_plus=True,
        )
        moves[name] = move
        existing.add(name)


def parse_vm_template(template_id: str) -> tuple[str, str] | None:
    """Return (temp evo id, pokemon id) for a mega plus-move template."""
    match = re.match(
        r"VM_MOVE_(TEMP_EVOLUTION_(?:MEGA_X|MEGA_Y|MEGA|PRIMAL))_V\d+_POKEMON_(.+)",
        template_id,
    )
    if not match:
        return None
    return match.group(1), match.group(2)


def disambiguate_names(moves: dict) -> None:
    grouped: dict[str, list[Move]] = defaultdict(list)
    seen: set[int] = set()
    for move in moves.values():
        if id(move) in seen or not move.official_name:
            continue
        seen.add(id(move))
        grouped[move.official_name].append(move)

    for official, group in grouped.items():
        if len(group) == 1:
            group[0].name = official
            continue
        types = [move.move_type for move in group]
        def combat_stats(move: Move) -> tuple:
            return (
                move.move_type,
                move.category,
                move.power,
                move.energy,
                move.duration,
                move.window_start,
                move.window_end,
            )

        if len(set(types)) == len(group):
            for move in group:
                move.name = f"{official} ({move.move_type})"
            continue
        # Same display name. Aliases with identical raid stats share one row.
        # A different stat line keeps the plain name on the shortest id and
        # qualifies the rest: Hydro Pump vs Hydro Pump (Blastoise).
        clusters: dict[tuple, list[Move]] = defaultdict(list)
        for move in group:
            clusters[combat_stats(move)].append(move)
        plain_cluster = min(
            clusters.values(),
            key=lambda cluster: min(len(strip_fast(str(move.key))) for move in cluster),
        )
        plain = min(plain_cluster, key=lambda move: (len(strip_fast(str(move.key))), str(move.key)))
        plain_id = strip_fast(str(plain.key))
        for move in plain_cluster:
            move.name = official
        for cluster in clusters.values():
            if cluster is plain_cluster:
                continue
            sample = min(cluster, key=lambda move: (len(strip_fast(str(move.key))), str(move.key)))
            extra = strip_fast(str(sample.key))
            if extra.startswith(plain_id + "_"):
                extra = extra[len(plain_id) + 1 :]
            qualified = f"{official} ({humanize_id(extra)})" if extra else f"{official} ({sample.power})"
            for move in cluster:
                move.name = qualified


def name_plus_moves(moves: dict, vm_by_pokemon: dict[tuple[str, str], Move]) -> None:
    by_vfx: dict[str, list[Move]] = defaultdict(list)
    seen: set[int] = set()
    for move in moves.values():
        if id(move) in seen:
            continue
        seen.add(id(move))
        if move.vfx and not move.is_plus and move.official_name:
            by_vfx[move.vfx].append(move)

    for move in vm_by_pokemon.values():
        candidates = [
            base
            for base in by_vfx.get(move.vfx, [])
            if base.category == "charge" and base.move_type == move.move_type
        ]
        if not candidates:
            candidates = [base for base in by_vfx.get(move.vfx, []) if base.category == "charge"]
        if len(candidates) != 1:
            raise SystemExit(
                f"Could not match plus move vfx {move.vfx!r} to a base move "
                f"({len(candidates)} candidates)"
            )
        base_name = candidates[0].name
        same_stats = [
            other
            for other in vm_by_pokemon.values()
            if other.name == f"{base_name}+"
            and other.power == move.power
            and other.energy == move.energy
            and other.duration == move.duration
            and other.window_start == move.window_start
            and other.window_end == move.window_end
            and other.move_type == move.move_type
        ]
        if same_stats:
            move.name = same_stats[0].name
            move.official_name = move.name
            continue
        move.name = f"{base_name}+"
        move.official_name = move.name
        # Same display name with different stats needs a distinguisher.
        clashes = [
            other
            for other in vm_by_pokemon.values()
            if other is not move
            and other.name == move.name
            and (
                other.power != move.power
                or other.energy != move.energy
                or other.duration != move.duration
                or other.move_type != move.move_type
            )
        ]
        if clashes:
            move.name = f"{base_name}+ ({move.power})"
            move.official_name = move.name


def unique_moves(moves: dict) -> list[Move]:
    seen: set[int] = set()
    unique: list[Move] = []
    for move in moves.values():
        if id(move) in seen:
            continue
        if not move.name:
            continue
        seen.add(id(move))
        unique.append(move)
    # Plus-moves created only on the VM index are already in `moves` if we
    # stored them. VM moves are stored via vm_by_pokemon and also inserted
    # into `moves` only when their numeric id was used as the key. They are
    # in `moves` because build_moves assigns moves[raw_id] = move.
    by_name: dict[str, Move] = {}
    for move in unique:
        previous = by_name.get(move.name)
        if previous is None:
            by_name[move.name] = move
            continue
        same = (
            previous.move_type == move.move_type
            and previous.category == move.category
            and previous.power == move.power
            and previous.energy == move.energy
            and previous.duration == move.duration
            and previous.window_start == move.window_start
            and previous.window_end == move.window_end
        )
        if not same:
            raise SystemExit(f"Duplicate move name with different stats: {move.name}")
    unique = list(by_name.values())
    unique.sort(key=lambda move: (move.name.replace("+", "").casefold(), move.name.count("+"), move.name))
    return unique


def move_list(move_index: dict, raw_ids, elite_ids) -> list[str]:
    elite = set(elite_ids or [])
    names: list[str] = []
    seen: set[str] = set()

    def add(raw_id, starred: bool) -> None:
        move = move_index.get(raw_id)
        if move is None:
            raise SystemExit(f"Pokemon lists unknown move {raw_id!r}")
        label = move.name + ("*" if starred else "")
        if label in seen:
            return
        # A current-pool copy wins over a starred duplicate.
        plain = move.name
        if starred and plain in seen:
            return
        if not starred and (plain + "*") in seen:
            seen.remove(plain + "*")
            names.remove(plain + "*")
        seen.add(label)
        names.append(label)

    for raw_id in raw_ids or []:
        add(raw_id, starred=False)
    for raw_id in elite_ids or []:
        if raw_id not in (raw_ids or []):
            add(raw_id, starred=True)
    return names


def pokemon_display_name(
    locale: dict[str, str],
    pokemon_id: str,
    dex: int,
    suffix: str | None,
    several_forms: bool,
) -> str:
    species = species_name(locale, dex, pokemon_id)
    if not several_forms:
        return species
    override = FULL_FORM_NAME.get((pokemon_id, suffix or ""))
    if override:
        return override
    if suffix in (None, "NORMAL"):
        return species
    if suffix in REGION:
        return f"{REGION[suffix]} {species}"
    label = form_qualifier(locale, pokemon_id, suffix)
    # Locale labels sometimes already include the species: "Heat Rotom".
    if species.casefold() in label.casefold():
        return label
    return f"{species} ({label})"


def regional_form(suffix: str | None) -> bool:
    return bool(suffix and any(token in suffix for token in REGIONAL_FORM))


def form_can_dynamax(pokemon_id: str, suffix: str | None) -> bool:
    if pokemon_id not in DYNAMAX_SPECIES or regional_form(suffix):
        return False
    return True


def raidable_label(pokemon_id: str, suffix: str | None, category: str, released: str) -> str:
    if released == "no":
        return "no"
    if (pokemon_id, suffix) in NOT_RAIDABLE or (pokemon_id == "ETERNATUS"):
        return "no"
    if category == "mythical":
        if pokemon_id in RAIDABLE_MYTHICALS or (pokemon_id, suffix) in RAIDABLE_MYTHICAL_FORMS:
            return "yes"
        return "no"
    return "yes"


def form_can_gigantamax(pokemon_id: str, suffix: str | None) -> bool:
    if pokemon_id not in GIGANTAMAX_SPECIES or regional_form(suffix):
        return False
    # Gigantamax Pikachu and Meowth are the standard form. Costumes are not.
    if pokemon_id in ("PIKACHU", "MEOWTH"):
        return suffix in (None, "NORMAL")
    return True


def charge_has(charge: list[str], name: str) -> bool:
    return name in [part.rstrip("*") for part in charge]


def add_charge(charge: list[str], name: str) -> None:
    if not charge_has(charge, name):
        charge.append(name)


def replace_charge(charge: list[str], existing: str, replacement: str) -> list[str]:
    replaced = False
    updated = []
    for part in charge:
        if part.rstrip("*") == existing:
            if not replaced:
                updated.append(replacement)
                replaced = True
            continue
        updated.append(part)
    if not replaced:
        add_charge(updated, replacement)
    return updated


def move_name(move_index: dict, raw_id: str) -> str:
    move = move_index.get(raw_id)
    if move is None or not move.name:
        raise SystemExit(f"Form change lists unknown move {raw_id!r}")
    return move.name


def apply_form_moves(templates: list[dict], move_index: dict) -> None:
    """Copy adventure-effect charges onto the form that actually uses them."""
    by_form: dict[tuple[str, str | None], dict] = {}
    for row in templates:
        by_form[(row["pokemon_id"], row["suffix"])] = row

    for row in templates:
        for change in row["form_changes"]:
            for target in change["targets"]:
                target_row = by_form.get((row["pokemon_id"], target))
                if target_row is None:
                    continue
                existing = [move_name(move_index, raw) for raw in change["existing"]]
                replacement = [move_name(move_index, raw) for raw in change["replacement"]]
                if existing and len(existing) == len(replacement):
                    for old, new in zip(existing, replacement):
                        target_row["charge"] = replace_charge(target_row["charge"], old, new)
                else:
                    for new in replacement:
                        add_charge(target_row["charge"], new)

    for row in templates:
        extra = EXTRA_CHARGE_BY_FORM.get((row["pokemon_id"], row["suffix"]))
        if extra:
            add_charge(row["charge"], move_name(move_index, extra))


def choose_suffix(suffixes: set[str | None]) -> str | None:
    if None in suffixes or "NORMAL" in suffixes:
        return "NORMAL" if "NORMAL" in suffixes else None
    real = [suffix for suffix in suffixes if suffix]
    # Prefer the plain forme over a "complete X percent" alias of the same stats.
    real.sort(key=lambda suffix: ("COMPLETE_" in suffix, len(suffix), suffix))
    return real[0]


def mega_display_name(
    locale: dict[str, str],
    dex: int,
    species: str,
    temp_evo_id: str,
) -> str:
    extras = []
    prefix = f"pokemon_name_{dex:04d}_"
    for key, value in locale.items():
        if not key.startswith(prefix) or key == f"pokemon_name_{dex:04d}":
            continue
        if value.startswith("Gigantamax") or value.startswith("Dynamax"):
            continue
        extras.append(value)
    if temp_evo_id == "TEMP_EVOLUTION_MEGA_X":
        picked = [name for name in extras if name.endswith(" X")]
    elif temp_evo_id == "TEMP_EVOLUTION_MEGA_Y":
        picked = [name for name in extras if name.endswith(" Y")]
    elif temp_evo_id == "TEMP_EVOLUTION_PRIMAL":
        picked = [name for name in extras if name.startswith("Primal ")]
    else:
        picked = [
            name
            for name in extras
            if name.startswith("Mega ") and not name.endswith((" X", " Y"))
        ]
    if len(picked) == 1:
        return picked[0]
    kind = TEMP_EVO_LABEL[temp_evo_id]
    if kind == "Mega":
        return f"Mega {species}"
    if kind == "Mega X":
        return f"Mega {species} X"
    if kind == "Mega Y":
        return f"Mega {species} Y"
    return f"Primal {species}"


def build_pokemon(entries, locale, move_index, vm_by_pokemon):
    class_by_species: dict[str, str] = {}
    templates = []
    for entry in entries:
        settings = entry["data"].get("pokemonSettings")
        if not settings or "stats" not in settings:
            continue
        stats = settings["stats"]
        if not stats or stats.get("baseAttack") in (None, 0) and stats.get("baseStamina") in (None, 0):
            continue
        dex = dex_from_template(entry["templateId"])
        if not dex:
            continue
        pokemon_id = settings["pokemonId"]
        suffix = form_suffix(pokemon_id, settings.get("form"))
        category = CLASS_CATEGORY.get(settings.get("pokemonClass", ""), "")
        if category:
            class_by_species[pokemon_id] = category
        if is_event_form(suffix):
            continue
        if not settings.get("quickMoves") and not settings.get("cinematicMoves"):
            continue
        templates.append(
            {
                "pokemon_id": pokemon_id,
                "dex": dex,
                "suffix": suffix,
                "type1": type_name(settings.get("type")),
                "type2": type_name(settings.get("type2")),
                "stats": stat_tuple(stats),
                "fast": move_list(
                    move_index, settings.get("quickMoves"), settings.get("eliteQuickMove")
                ),
                "charge": move_list(
                    move_index,
                    list(settings.get("cinematicMoves") or [])
                    + [
                        move
                        for move in settings.get("nonTmCinematicMoves") or []
                        if move not in (settings.get("cinematicMoves") or [])
                    ],
                    settings.get("eliteCinematicMove"),
                ),
                "evolves": can_evolve(settings),
                "shadow": bool(settings.get("shadow")),
                "form_changes": [
                    {
                        "targets": [
                            form_suffix(pokemon_id, target)
                            for target in change.get("availableForm") or []
                        ],
                        "existing": [
                            move
                            for block in (change.get("moveReassignment") or {}).get("cinematicMoves") or []
                            for move in block.get("existingMoves") or []
                        ],
                        "replacement": [
                            move
                            for block in (change.get("moveReassignment") or {}).get("cinematicMoves") or []
                            for move in block.get("replacementMoves") or []
                        ],
                    }
                    for change in settings.get("formChange") or []
                    if (change.get("moveReassignment") or {}).get("cinematicMoves")
                ],
                "temp_evos": [
                    evo
                    for evo in settings.get("tempEvoOverrides") or []
                    if evo.get("tempEvoId") in TEMP_EVO_LABEL and evo.get("stats")
                ],
            }
        )

    apply_form_moves(templates, move_index)
    # Resolute Form learns Secret Sword on the form change. The game master
    # leaves that move off the form, and without it Resolute matches Ordinary.
    for row in templates:
        if row["pokemon_id"] == "KELDEO" and row["suffix"] == "RESOLUTE":
            add_charge(row["charge"], move_name(move_index, "SECRET_SWORD"))
    # Kingambit's Low Kick and Kowtow Cleave are live in Pokemon GO but may be
    # missing from an older game master. Kowtow Cleave is Elite TM / Community
    # Day legacy. Raid stats: power 85, energy -50, duration 2000 ms,
    # damage window 1300-1900 ms.
    for row in templates:
        if row["pokemon_id"] != "KINGAMBIT":
            continue
        if "Low Kick" not in row["fast"]:
            row["fast"].append("Low Kick")
        if "Kowtow Cleave*" not in row["charge"] and "Kowtow Cleave" not in row["charge"]:
            row["charge"].append("Kowtow Cleave*")

    # The formless template is an older copy. The NORMAL form is the current one.
    # Zacian and Zamazenta's formless rows are the same older copy: identical
    # stats and moves to Hero, with a stale Steel typing. Keep Hero.
    has_normal = {row["pokemon_id"] for row in templates if row["suffix"] == "NORMAL"}
    has_hero = {
        row["pokemon_id"]
        for row in templates
        if row["suffix"] == "HERO" and row["pokemon_id"] in {"ZACIAN", "ZAMAZENTA"}
    }
    templates = [
        row
        for row in templates
        if not (row["suffix"] is None and row["pokemon_id"] in has_normal | has_hero)
    ]

    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in templates:
        grouped[row["pokemon_id"]].append(row)

    pokemon_rows = []
    mega_rows = []
    for pokemon_id, forms in grouped.items():
        signatures: dict[tuple, list[dict]] = defaultdict(list)
        for form in forms:
            key = (form["type1"], form["type2"], form["stats"], tuple(form["fast"]), tuple(form["charge"]))
            signatures[key].append(form)
        def charge_set(form: dict) -> set[str]:
            return {name.rstrip("*+") for name in form["charge"]}

        def fast_set(form: dict) -> set[str]:
            return {name.rstrip("*+") for name in form["fast"]}

        # Drop an unfinished forme that only has Struggle when the real forme
        # of the same typing has a movepool. Wormadam's placeholder is one.
        kept = {}
        for key, forms_in_sig in signatures.items():
            charges = charge_set(forms_in_sig[0])
            if charges == {"Struggle"}:
                type1, type2 = key[0], key[1]
                richer = any(
                    charge_set(other[0]) - {"Struggle"}
                    and other_key[0] == type1
                    and other_key[1] == type2
                    for other_key, other in signatures.items()
                    if other_key != key
                )
                if richer:
                    continue
            kept[key] = forms_in_sig
        # Drop a base forme whose moves are a subset of a styled forme and
        # which is missing the style's second type. Urshifu's empty base is one.
        final_sigs = {}
        for key, forms_in_sig in kept.items():
            fast, charge = fast_set(forms_in_sig[0]), charge_set(forms_in_sig[0])
            type1, type2 = key[0], key[1]
            covered = False
            if not type2:
                for other_key, other in kept.items():
                    if other_key == key or other_key[0] != type1 or not other_key[1]:
                        continue
                    if fast < fast_set(other[0]) and charge <= charge_set(other[0]):
                        covered = True
                        break
                    if fast <= fast_set(other[0]) and charge < charge_set(other[0]):
                        covered = True
                        break
            if not covered:
                final_sigs[key] = forms_in_sig
        signatures = final_sigs

        evolving_profiles = {
            (form["type1"], form["type2"], form["stats"])
            for forms_in_sig in signatures.values()
            for form in forms_in_sig
            if form["evolves"]
        }

        several = len(signatures) > 1
        category = class_by_species.get(pokemon_id, "regular")
        for forms_in_sig in signatures.values():
            representative = choose_suffix({form["suffix"] for form in forms_in_sig})
            # Prefer a template whose suffix is the representative, so mega
            # overrides come from the standard forme rather than an alias.
            chosen = next(
                (
                    form
                    for form in forms_in_sig
                    if form["suffix"] == representative
                    or (representative == "NORMAL" and form["suffix"] in (None, "NORMAL"))
                ),
                forms_in_sig[0],
            )
            name = pokemon_display_name(
                locale, pokemon_id, chosen["dex"], representative, several
            )
            if pokemon_id == "KELDEO" and representative == "RESOLUTE":
                name = "Keldeo (Resolute Form)"
            elif pokemon_id == "KELDEO":
                name = "Keldeo"
            profile = (chosen["type1"], chosen["type2"], chosen["stats"])
            evolves = any(form["evolves"] for form in forms_in_sig) or profile in evolving_profiles
            suffixes = [form["suffix"] for form in forms_in_sig]
            released = released_label(chosen["dex"])
            pokemon_rows.append(
                {
                    "dex": chosen["dex"],
                    "pokemon_name": name,
                    "type1": chosen["type1"],
                    "type2": chosen["type2"],
                    "attack": chosen["stats"][0],
                    "stamina": chosen["stats"][1],
                    "defense": chosen["stats"][2],
                    "fast_moves": ", ".join(chosen["fast"]),
                    "charge_moves": ", ".join(chosen["charge"]),
                    "raid_tier": raid_tier(category, evolves),
                    "category": category,
                    "released": released,
                    "pokedex_number": chosen["dex"],
                    "shadow": yes_no(any(form["shadow"] for form in forms_in_sig)),
                    "dynamax": yes_no(any(form_can_dynamax(pokemon_id, suffix) for suffix in suffixes)),
                    "gigantamax": yes_no(any(form_can_gigantamax(pokemon_id, suffix) for suffix in suffixes)),
                    "raidable": raidable_label(pokemon_id, representative, category, released),
                    "sort_mega": 0,
                }
            )
            seen_megas: set[tuple] = set()
            for form in forms_in_sig:
                for evo in form["temp_evos"]:
                    evo_stats = stat_tuple(evo["stats"])
                    evo_type1 = type_name(evo.get("typeOverride1")) or chosen["type1"]
                    evo_type2 = type_name(evo.get("typeOverride2")) if evo.get("typeOverride2") else ""
                    # A single-type mega override should clear the base second type.
                    if "typeOverride1" in evo and "typeOverride2" not in evo:
                        evo_type2 = ""
                    mega_key = (evo["tempEvoId"], evo_stats, evo_type1, evo_type2)
                    if mega_key in seen_megas:
                        continue
                    seen_megas.add(mega_key)
                    charge = list(chosen["charge"])
                    plus = vm_by_pokemon.get((evo["tempEvoId"], pokemon_id))
                    plus_name = plus.name if plus else EXTRA_PLUS_ON_MEGA.get((evo["tempEvoId"], pokemon_id))
                    if plus_name and plus_name not in [part.rstrip("*") for part in charge]:
                        charge.append(plus_name)
                    mega_released = released_label(chosen["dex"])
                    mega_rows.append(
                        {
                            "dex": chosen["dex"],
                            "pokemon_name": mega_display_name(
                                locale, chosen["dex"], species_name(locale, chosen["dex"], pokemon_id), evo["tempEvoId"]
                            ),
                            "type1": evo_type1,
                            "type2": evo_type2,
                            "attack": evo_stats[0],
                            "stamina": evo_stats[1],
                            "defense": evo_stats[2],
                            "fast_moves": ", ".join(chosen["fast"]),
                            "charge_moves": ", ".join(charge),
                            "raid_tier": 4,
                            "category": "mega",
                            "released": mega_released,
                            "pokedex_number": chosen["dex"],
                            "shadow": "no",
                            "dynamax": "no",
                            "gigantamax": "no",
                            "raidable": raidable_label(pokemon_id, representative, "mega", mega_released),
                            "sort_mega": 1,
                        }
                    )

    rows = pokemon_rows + mega_rows
    by_name = {row["pokemon_name"]: row for row in rows}
    for extra in EXTRA_MEGAS:
        base = by_name.get(extra["base_name"])
        if base is None:
            raise SystemExit(f"Missing base row for {extra['mega_name']}")
        charge = [part.strip() for part in base["charge_moves"].split(",") if part.strip()]
        add_charge(charge, extra["plus"])
        rows.append(
            {
                "dex": base["dex"],
                "pokemon_name": extra["mega_name"],
                "type1": extra["type1"],
                "type2": extra["type2"],
                "attack": extra["attack"],
                "stamina": extra["stamina"],
                "defense": extra["defense"],
                "fast_moves": base["fast_moves"],
                "charge_moves": ", ".join(charge),
                "raid_tier": 4,
                "category": "mega",
                "released": base["released"],
                "pokedex_number": base["pokedex_number"],
                "shadow": "no",
                "dynamax": "no",
                "gigantamax": "no",
                "raidable": "yes" if base["released"] == "yes" else "no",
                "sort_mega": 1,
            }
        )
    for base_name, mega_name, type1, type2 in SWITCH_UNRELEASED_MEGAS:
        base = by_name.get(base_name)
        if base is None:
            raise SystemExit(f"Missing base row for {mega_name}")
        rows.append(
            {
                "dex": base["dex"],
                "pokemon_name": mega_name,
                "type1": type1,
                "type2": type2,
                "attack": base["attack"],
                "stamina": base["stamina"],
                "defense": base["defense"],
                "fast_moves": base["fast_moves"],
                "charge_moves": base["charge_moves"],
                "raid_tier": 4,
                "category": "mega",
                "released": "no",
                "pokedex_number": base["pokedex_number"],
                "shadow": "no",
                "dynamax": "no",
                "gigantamax": "no",
                "raidable": "no",
                "sort_mega": 1,
            }
        )
    names = [row["pokemon_name"] for row in rows]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise SystemExit(f"Duplicate Pokemon names: {duplicates}")
    rows.sort(key=lambda row: (row["dex"], row["sort_mega"], row["pokemon_name"]))
    return rows


# attackScalar lists defenders in this order.
TYPE_ORDER = [
    "Normal",
    "Fighting",
    "Flying",
    "Poison",
    "Ground",
    "Rock",
    "Bug",
    "Ghost",
    "Steel",
    "Fire",
    "Water",
    "Grass",
    "Electric",
    "Psychic",
    "Ice",
    "Dragon",
    "Dark",
    "Fairy",
]


def format_multiplier(value: float) -> str:
    known = (1.6, 1.0, 0.625, 0.390625)
    for target in known:
        if abs(value - target) < 1e-6:
            return "1" if target == 1.0 else str(target)
    return f"{value:.6g}"


def build_type_chart(entries: list[dict]) -> list[dict]:
    scalars: dict[str, list[float]] = {}
    for entry in entries:
        chart = entry["data"].get("typeEffective")
        if not chart:
            continue
        attack_type = type_name(chart["attackType"])
        values = chart["attackScalar"]
        if len(values) != len(TYPE_ORDER):
            raise SystemExit(f"{attack_type} has {len(values)} matchups, expected {len(TYPE_ORDER)}")
        scalars[attack_type] = [float(value) for value in values]
    missing = [attack_type for attack_type in TYPE_ORDER if attack_type not in scalars]
    if missing:
        raise SystemExit(f"Missing attacking types: {missing}")
    water_vs_fire = scalars["Water"][TYPE_ORDER.index("Fire")]
    if abs(water_vs_fire - 1.6) > 1e-6:
        raise SystemExit(f"Water vs Fire is {water_vs_fire}, expected 1.6. Type order may have changed.")
    rows = []
    for attack_type in TYPE_ORDER:
        row = {"attacker": attack_type}
        for index, defend_type in enumerate(TYPE_ORDER):
            row[defend_type] = format_multiplier(scalars[attack_type][index])
        rows.append(row)
    return rows


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def write_cp_multipliers(entries: list[dict]) -> None:
    for entry in entries:
        settings = entry["data"].get("playerLevel")
        if not settings or "cpMultiplier" not in settings:
            continue
        path = OUT / "cp_multiplier.csv"
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["level", "cp_multiplier"])
            for level, value in enumerate(settings["cpMultiplier"], start=1):
                writer.writerow([level, value])
        return
    raise SystemExit("CP multipliers were not in the game master")


def main() -> None:
    locale = load_locale(RAW / "English.txt")
    master = load_game_master(RAW / "latest.json")
    timestamp_ms = int((RAW / "timestamp.txt").read_text().strip())
    source_date = datetime.fromtimestamp(timestamp_ms / 1000, timezone.utc).date().isoformat()

    move_index, vm_by_pokemon = build_moves(master, locale)
    move_rows = unique_moves(move_index)
    # VM plus-moves are in the index under their numeric ids. unique_moves
    # already covers them. Confirm every plus move made it into the table.
    plus_names = {move.name for move in vm_by_pokemon.values()}
    table_names = {move.name for move in move_rows}
    missing = plus_names - table_names
    if missing:
        raise SystemExit(f"Plus moves missing from the move table: {sorted(missing)}")
    if "Kowtow Cleave" not in table_names:
        move_rows.append(
            Move(
                key="KOWTOW_CLEAVE",
                official_name="Kowtow Cleave",
                move_type="Dark",
                category="charge",
                power=85,
                energy=-50,
                duration=2000,
                window_start=1300,
                window_end=1900,
                vfx="",
                is_plus=False,
            )
        )
        move_rows.sort(
            key=lambda move: (move.name.replace("+", "").casefold(), move.name.count("+"), move.name)
        )

    pokemon_rows = build_pokemon(master, locale, move_index, vm_by_pokemon)
    type_rows = build_type_chart(master)

    write_csv(
        OUT / "pokemon.csv",
        [
            "pokemon_name",
            "type1",
            "type2",
            "attack",
            "stamina",
            "defense",
            "fast_moves",
            "charge_moves",
            "raid_tier",
            "category",
            "released",
            "pokedex_number",
            "shadow",
            "dynamax",
            "gigantamax",
            "raidable",
        ],
        pokemon_rows,
    )
    write_csv(
        OUT / "moves.csv",
        [
            "move_name",
            "type",
            "category",
            "power",
            "energy",
            "duration",
            "damage_window_start",
            "damage_window_end",
        ],
        [
            {
                "move_name": move.name,
                "type": move.move_type,
                "category": move.category,
                "power": move.power,
                "energy": move.energy,
                "duration": move.duration,
                "damage_window_start": move.window_start,
                "damage_window_end": move.window_end,
            }
            for move in move_rows
        ],
    )
    write_csv(
        OUT / "type_effectiveness.csv",
        ["attacker", *TYPE_ORDER],
        type_rows,
    )

    write_cp_multipliers(master)

    print(f"game master date: {source_date}")
    print(f"pokemon rows: {len(pokemon_rows)}")
    print(f"move rows: {len(move_rows)}")
    print(f"plus moves attached: {len(vm_by_pokemon)}")


if __name__ == "__main__":
    main()
