const TYPES = [
  "Normal", "Fighting", "Flying", "Poison", "Ground", "Rock", "Bug", "Ghost",
  "Steel", "Fire", "Water", "Grass", "Electric", "Psychic", "Ice", "Dragon",
  "Dark", "Fairy",
];
const DATA_AS_OF = "December 12, 2026";
const KIND_VALUES = ["regular", "shadow", "mega", "legendary", "mythical", "ultra beast"];
let syncingFilters = false;
let writingUrl = false;

function parseCsv(text) {
  const rows = [];
  let row = [];
  let cell = "";
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"' && text[i + 1] === '"') {
        cell += '"';
        i++;
      } else if (ch === '"') {
        quoted = false;
      } else {
        cell += ch;
      }
    } else if (ch === '"') {
      quoted = true;
    } else if (ch === ",") {
      row.push(cell);
      cell = "";
    } else if (ch === "\n") {
      row.push(cell);
      rows.push(row);
      row = [];
      cell = "";
    } else if (ch !== "\r") {
      cell += ch;
    }
  }
  if (cell || row.length) {
    row.push(cell);
    rows.push(row);
  }
  const header = rows.shift();
  return rows.filter((item) => item.length === header.length).map((item) => {
    const obj = {};
    header.forEach((name, index) => {
      obj[name] = item[index];
    });
    return obj;
  });
}

function selected(name) {
  return [...document.querySelectorAll(`input[name="${name}"]:checked`)].map((el) => el.value);
}

const ADVENTURE_MOVES = new Set([
  "Behemoth Blade",
  "Behemoth Bash",
  "Freeze Shock",
  "Ice Burn",
  "Sunsteel Strike",
  "Moongeist Beam",
  "Roar of Time",
  "Spacial Rend",
  "Dynamax Cannon",
]);
const EXCLUDED_ATTACKERS = new Set([
  "Darmanitan (Zen Mode)",
  "Darmanitan (Galarian Zen)",
  "Eternatus (Eternamax)",
  "Aegislash",
  "Aegislash (Blade Forme)",
]);
function filters() {
  const legacy = selected("legacy");
  const minimum = document.getElementById("min-points").value;
  return {
    kinds: selected("kind"),
    legacy: legacy.includes("yes") ? ["yes", "no"] : ["no"],
    plus: selected("plus").includes("yes"),
    adventure: selected("adventure").includes("yes"),
    sameType: document.getElementById("same-type").checked,
    oneMoveset: document.getElementById("one-moveset").checked,
    overallRank: document.getElementById("overall-rank").value,
    minPoints: minimum === "" ? null : Number(minimum),
  };
}

function attackerFilters() {
  const state = filters();
  return {
    kinds: state.kinds,
    legacy: state.legacy,
    plus: state.plus,
    adventure: state.adventure,
    sameType: state.sameType,
    oneMoveset: false,
  };
}

function setNamedChecks(name, values) {
  document.querySelectorAll(`input[name="${name}"]`).forEach((el) => {
    el.checked = values.includes(el.value);
  });
}

function syncMainToAttacker() {
  setNamedChecks("attacker-kind", selected("kind"));
  document.getElementById("attacker-legacy").checked = selected("legacy").includes("yes");
  document.getElementById("attacker-same-type").checked = document.getElementById("same-type").checked;
  setNamedChecks("attacker-plus", selected("plus"));
  setNamedChecks("attacker-adventure", selected("adventure"));
}

function syncAttackerToMain() {
  setNamedChecks("kind", selected("attacker-kind"));
  const legacy = document.querySelector('input[name="legacy"]');
  if (legacy) legacy.checked = document.getElementById("attacker-legacy").checked;
  document.getElementById("same-type").checked = document.getElementById("attacker-same-type").checked;
  setNamedChecks("plus", selected("attacker-plus"));
  setNamedChecks("adventure", selected("attacker-adventure"));
}

function writeUrlState() {
  if (writingUrl) return;
  const state = filters();
  const params = new URLSearchParams();
  const boss = document.getElementById("boss-select").value;
  const type = document.getElementById("type-select").value;
  if (boss) params.set("boss", boss);
  if (type) params.set("type", type);
  if (attackerChoice.label) params.set("attacker", attackerChoice.label);
  params.set("kinds", state.kinds.join(","));
  params.set("legacy", state.legacy.includes("yes") ? "1" : "0");
  params.set("plus", state.plus ? "1" : "0");
  params.set("adventure", state.adventure ? "1" : "0");
  params.set("sameType", state.sameType ? "1" : "0");
  params.set("oneMoveset", state.oneMoveset ? "1" : "0");
  params.set("rank", state.overallRank);
  if (state.minPoints !== null && !Number.isNaN(state.minPoints)) params.set("min", String(state.minPoints));
  const url = `${location.pathname}?${params.toString()}`;
  history.replaceState(null, "", url);
}

function readUrlState() {
  const params = new URLSearchParams(location.search);
  if (![...params.keys()].length) return;
  if (params.has("kinds")) {
    const kinds = params.get("kinds").split(",").filter((value) => KIND_VALUES.includes(value));
    setNamedChecks("kind", kinds);
  }
  if (params.has("legacy")) {
    const legacy = document.querySelector('input[name="legacy"]');
    if (legacy) legacy.checked = params.get("legacy") === "1";
  }
  if (params.has("plus")) setNamedChecks("plus", params.get("plus") === "1" ? ["yes"] : []);
  if (params.has("adventure")) setNamedChecks("adventure", params.get("adventure") === "1" ? ["yes"] : []);
  if (params.has("sameType")) document.getElementById("same-type").checked = params.get("sameType") === "1";
  if (params.has("oneMoveset")) document.getElementById("one-moveset").checked = params.get("oneMoveset") === "1";
  if (params.has("rank")) {
    const rank = params.get("rank");
    if (["type-dps", "boss-dps", "boss"].includes(rank)) document.getElementById("overall-rank").value = rank;
  }
  if (params.has("min")) document.getElementById("min-points").value = params.get("min");
  syncMainToAttacker();
  return {
    boss: params.get("boss"),
    type: params.get("type"),
    attacker: params.get("attacker"),
  };
}

function refreshAll() {
  buildAttackerRows(attackerFilters());
  render();
  renderAttackerTable();
  writeUrlState();
}

function isPlusMove(move) {
  return Boolean(move) && move.includes("+");
}

function usesPlus(row) {
  return isPlusMove(row["fast move"]) || isPlusMove(row["charge move"]);
}

function usesAdventure(row) {
  return ADVENTURE_MOVES.has(row["fast move"]) || ADVENTURE_MOVES.has(row["charge move"]);
}

function categoryOf(row) {
  return speciesByName[row["pokemon name"]]?.category || "regular";
}

function filterCategoryOf(row) {
  return speciesByName[row["pokemon name"]]?.filterCategory || "regular";
}

function matchesKind(row, kinds) {
  // Form and category are AND filters: a shadow legendary needs both Shadow
  // and Legendary checked; a mega legendary needs Mega and Legendary; etc.
  if (row.form === "shadow" && !kinds.includes("shadow")) return false;
  if (row.form === "mega" && !kinds.includes("mega")) return false;
  if (row.form === "regular" && !kinds.includes("regular")) return false;
  return kinds.includes(filterCategoryOf(row));
}

function passesGroups(row, state) {
  if (!matchesKind(row, state.kinds)) return false;
  if (!state.plus && usesPlus(row)) return false;
  if (!state.adventure && usesAdventure(row)) return false;
  return true;
}

function passesAttacker(row, state) {
  if (!state.legacy.includes(row["legacy move"])) return false;
  if (state.sameType && row["same type moves"] !== "yes") return false;
  return passesGroups(row, state);
}

function passes(row, state) {
  if (!state.legacy.includes(row["legacy move"])) return false;
  if (state.sameType && row["same type moves"] !== "yes") return false;
  return passesGroups(row, state);
}

function passesBoss(row, state) {
  return passes(row, state);
}

function passesTypeBase(row, state) {
  if (!state.legacy.includes(row["legacy move"])) return false;
  return passesGroups(row, state);
}

function entryKey(row, oneMoveset) {
  if (oneMoveset) return `${row["pokemon name"]}|${row.form}`;
  return `${row["pokemon name"]}|${row.form}|${row["fast move"]}|${row["charge move"]}`;
}

function collapse(rows, scoreOf, oneMoveset) {
  if (!oneMoveset) return rows.slice();
  const best = new Map();
  for (const row of rows) {
    const key = entryKey(row, true);
    const current = best.get(key);
    if (!current || scoreOf(row) > scoreOf(current)) best.set(key, row);
  }
  return [...best.values()];
}

function wonEveryTarget(row, targets) {
  return targets.every((name) => Number(row[`wins ${name}`]) > 0 && Number(row[`dps ${name}`]) > 0);
}

function collapseType(rows, scoreOf, oneMoveset, attackType, sameType, targets) {
  const usable = rows.filter((row) => {
    const usesType = row["charge type"] === attackType || row["fast type"] === attackType;
    if (!usesType) return false;
    if (sameType && row["same type moves"] !== "yes") return false;
    return wonEveryTarget(row, targets);
  });
  if (!oneMoveset) return usable;
  const best = new Map();
  for (const row of usable) {
    const key = entryKey(row, true);
    const current = best.get(key);
    if (!current || scoreOf(row) > scoreOf(current)) best.set(key, row);
  }
  return [...best.values()];
}

function pointsFor(index, count) {
  const width = Math.max(1, Math.ceil(count * 0.04));
  const band = Math.floor(index / width);
  return Math.max(0, 10 - 2 * band);
}

function pokemonKey(row) {
  return `${row["pokemon name"]}|${row.form}`;
}

function assignBossPoints(rows, scoreOf) {
  const ranked = rows.slice().sort((a, b) => {
    const diff = scoreOf(b) - scoreOf(a);
    if (diff) return diff;
    return a["pokemon name"].localeCompare(b["pokemon name"]);
  });
  if (!ranked.length) return [];

  const result = ranked.map((row, index) => ({
    row,
    rank: index + 1,
    score: scoreOf(row),
    points: 0,
  }));
  result[0].points = 10;

  // Anchors are recomputed from the filtered field on every pass.
  // Each tier below 10 starts from a virtual floor at 97% of the previous
  // reference. Scorers above that floor keep the tier virtual. If the band is
  // empty, the next anchoring Pokémon locks a real anchor at their score so
  // 10/8/6/4/2 still appear. Filters can flip the same tier back to virtual
  // when someone re-enters the band. Only each Pokémon's best moveset may lock.
  const leader = result[0].score;
  const seenPokemon = new Set([pokemonKey(result[0].row)]);
  const tiers = [
    { points: 8, floor: leader * 0.97, anchor: null, claimed: false },
    { points: 6, floor: null, anchor: null, claimed: false },
    { points: 4, floor: null, anchor: null, claimed: false },
    { points: 2, floor: null, anchor: null, claimed: false },
  ];

  function ensureFloor(tierIndex) {
    const tier = tiers[tierIndex];
    if (tier.floor !== null) return true;
    const prev = tiers[tierIndex - 1];
    if (prev.anchor !== null) {
      tier.floor = prev.anchor * 0.97;
      return true;
    }
    if (prev.claimed && prev.floor !== null) {
      tier.floor = prev.floor * 0.97;
      return true;
    }
    return false;
  }

  for (let i = 1; i < result.length; i++) {
    const s = result[i].score;
    const key = pokemonKey(result[i].row);
    const canAnchor = !seenPokemon.has(key);
    if (canAnchor) seenPokemon.add(key);

    const t8 = tiers[0];
    if (t8.anchor === null) {
      result[i].points = 8;
      t8.claimed = true;
      if (s <= t8.floor && canAnchor) {
        t8.anchor = s;
        tiers[1].floor = s * 0.97;
      }
      continue;
    }
    if (s >= t8.anchor) {
      result[i].points = 8;
      continue;
    }

    let placed = false;
    for (let t = 1; t < tiers.length; t++) {
      const tier = tiers[t];
      if (!ensureFloor(t)) break;

      if (tier.anchor !== null) {
        if (s >= tier.anchor) {
          result[i].points = tier.points;
          placed = true;
          break;
        }
        continue;
      }

      if (s > tier.floor) {
        result[i].points = tier.points;
        tier.claimed = true;
        placed = true;
        break;
      }

      if (!tier.claimed) {
        result[i].points = tier.points;
        if (canAnchor) {
          tier.anchor = s;
          tier.claimed = true;
          if (t + 1 < tiers.length) tiers[t + 1].floor = s * 0.97;
        }
        placed = true;
        break;
      }
    }

    if (!placed) result[i].points = 0;
  }

  return result;
}

function assignPoints(rows, scoreOf) {
  const ranked = rows.slice().sort((a, b) => {
    const diff = scoreOf(b) - scoreOf(a);
    if (diff) return diff;
    return a["pokemon name"].localeCompare(b["pokemon name"]);
  });
  const points = new Array(ranked.length).fill(0);
  let start = 0;
  while (start < ranked.length) {
    let end = start + 1;
    while (end < ranked.length && scoreOf(ranked[end]) === scoreOf(ranked[start])) end++;
    const value = pointsFor(start, ranked.length);
    for (let i = start; i < end; i++) points[i] = value;
    start = end;
  }
  return ranked.map((row, index) => ({ row, rank: index + 1, points: points[index], score: scoreOf(row) }));
}

function typePointsFor(score) {
  const shown = Number(score.toFixed(2));
  if (shown > 24) return 10;
  if (shown >= 23) return 8;
  if (shown >= 22) return 6;
  if (shown >= 21) return 4;
  if (shown >= 20) return 2;
  return 0;
}

function assignTypePoints(rows, scoreOf) {
  const ranked = rows.slice().sort((a, b) => {
    const diff = scoreOf(b) - scoreOf(a);
    if (diff) return diff;
    return a["pokemon name"].localeCompare(b["pokemon name"]);
  });
  return ranked.map((row, index) => {
    const score = scoreOf(row);
    return { row, rank: index + 1, points: typePointsFor(score), score };
  });
}

function addPoints(totals, ranked, oneMoveset) {
  for (const item of ranked) {
    const key = entryKey(item.row, oneMoveset);
    totals.set(key, (totals.get(key) || 0) + item.points);
  }
}

function movesetBossKey(row) {
  return entryKey(row, false);
}

function pointsForType(row, attackType, state) {
  const targets = targetsByType[attackType] || [];
  if (!targets.length) return 0;
  if (row["charge type"] !== attackType && row["fast type"] !== attackType) return 0;
  if (state.sameType && row["same type moves"] !== "yes") return 0;
  if (!wonEveryTarget(row, targets)) return 0;
  return typePointsFor(typeScore(row, targets));
}

function typeOverallPoints(row, state) {
  const fast = row["fast type"];
  const charge = row["charge type"];
  if (fast && fast === charge) return pointsForType(row, fast, state);
  return (pointsForType(row, fast, state) + pointsForType(row, charge, state)) / 2;
}

function formatPoints(value) {
  return Number.isInteger(value) ? String(value) : value.toFixed(1);
}

function typeOverallRows(state) {
  const scored = typeRows.filter((row) => passesTypeBase(row, state)).map((row) => ({
    row,
    points: typeOverallPoints(row, state),
    highest: highestTypeDps(row, state),
  })).filter((item) => item.highest !== null);
  if (!state.oneMoveset) return scored;
  const best = new Map();
  for (const item of scored) {
    const key = entryKey(item.row, true);
    const current = best.get(key);
    if (!current || item.points > current.points || (item.points === current.points && item.highest > current.highest)) {
      best.set(key, item);
    }
  }
  return [...best.values()];
}

function highestTypeDps(row, state) {
  let best = null;
  for (const type of TYPES) {
    const targets = targetsByType[type] || [];
    if (!targets.length) continue;
    if (row["charge type"] !== type && row["fast type"] !== type) continue;
    if (state.sameType && row["same type moves"] !== "yes") continue;
    if (!wonEveryTarget(row, targets)) continue;
    const score = typeScore(row, targets);
    if (best === null || score > best) best = score;
  }
  return best;
}

function typeScore(row, targets) {
  if (!targets.length) return null;
  return targets.reduce((sum, name) => sum + Number(row[`dps ${name}`]), 0) / targets.length;
}

function displayName(row) {
  if (row.form === "shadow") return `Shadow ${row["pokemon name"]}`;
  return row["pokemon name"];
}

const TYPE_ICON_PATHS = {
  normal: "M12 4.5a7.5 7.5 0 1 1 0 15 7.5 7.5 0 0 1 0-15Zm0 3.2a4.3 4.3 0 1 0 0 8.6 4.3 4.3 0 0 0 0-8.6Z",
  fighting: "M8.2 4.8 6.4 8.1l2.1 1.2-1.4 3.8 3.2 1.1.9-3.2 2.4 1.5 1.7-3.1-2.6-1.1 1.1-3.4-3.4-.8-.9 3.1-1.3-.4Z",
  flying: "M4.5 15.5c3.2-1.2 5.4-3.6 6.6-7.1 1.4 2.6 3.5 4.6 6.4 5.8-2.7.7-5 .4-7-.9-.4 2.5-1.8 4.4-4.2 5.7 0-1.4-.5-2.5-1.8-3.5Z",
  poison: "M12 3.8c-2.2 2.4-4.8 4-4.8 7.2a4.8 4.8 0 1 0 9.6 0c0-3.2-2.6-4.8-4.8-7.2Zm0 6.4a2.2 2.2 0 1 1 0 4.4 2.2 2.2 0 0 1 0-4.4Z",
  ground: "M3.8 16.2 7.2 8.5h3.1l1.5 3.4h2.2l1.4-3.4h3.1l3.3 7.7h-3.2l-1.5-3.5h-2.1L13.5 16.2H10l-1.5-3.5H6.5L5 16.2H3.8Z",
  rock: "M7.2 5.2h6.1l3.5 4.1-2.4 7.2H8.1L4.2 10.8 7.2 5.2Zm1.5 2.1-1.7 3.2 1.5 3.7h4.2l1.7-4.1-2-2.8H8.7Z",
  bug: "M12 4.2 9.4 7.1 7 6.4l.8 2.6-2.2 1.7 2.7.6-.2 2.8 2.4-1.5L12 15.2l1.5-2.6 2.4 1.5-.2-2.8 2.7-.6-2.2-1.7.8-2.6-2.4.7L12 4.2Z",
  ghost: "M7.2 5.8c0-2.4 2-4 4.8-4s4.8 1.6 4.8 4v8.4c0 1.3-.7 1.6-1.5.8L13.8 13l-1.8 2.2L10.2 13 8.7 15c-.8.8-1.5.5-1.5-.8V5.8Zm2.2 1.3a1.2 1.2 0 1 0 0 2.4 1.2 1.2 0 0 0 0-2.4Zm5.2 0a1.2 1.2 0 1 0 0 2.4 1.2 1.2 0 0 0 0-2.4Z",
  steel: "M12 3.5 18.5 12 12 20.5 5.5 12 12 3.5Zm0 3.2L8.4 12 12 16.8 15.6 12 12 6.7Z",
  fire: "M12.2 3.6c.2 2.3 1.7 3.5 3.4 5.1 1.5 1.4 2.6 3.1 2.6 5.1A6.1 6.1 0 0 1 12 20.2a6.1 6.1 0 0 1-6.2-6.4c0-2.6 1.4-4.3 3.1-5.9.4 2.2 1.5 3.2 2.8 4.1-.2-1.8.2-3.7 1.5-5.4 0 1.3.5 2.3 1.4 3.1-.4-1.5-.6-2.9-.4-4.1Z",
  water: "M12 3.8c3.8 4.2 5.8 7 5.8 9.5a5.8 5.8 0 1 1-11.6 0c0-2.5 2-5.3 5.8-9.5Zm0 7.2a2.8 2.8 0 0 0-2.7 2.9c0 1.4.9 2.3 2.1 2.3.5 0 .9-.2 1.2-.5-.1-.4-.2-.8-.2-1.2A3.8 3.8 0 0 1 12 11Z",
  grass: "M12 3.5c4.8 0 7.8 2.4 8.2 6.4-2.8-.2-5.1.4-6.9 2.1 1.9.1 3.5.8 4.7 2.2-2.2.1-3.9.8-5.1 2.3C11.4 19.8 9 20.5 6 20.2c.7-3.1 1.9-5.4 3.8-6.9-1.8-.1-3.4-.8-4.7-2.1C7.4 10.9 9.5 10 12 9.8c-.9-1.6-1.4-3.4-1.3-5.4.4-.5.8-.7 1.3-.9Z",
  electric: "M13.6 3.5 7.2 13.1h4.1l-1.5 7.4 7.2-11.2h-4.2l1.8-5.8Z",
  psychic: "M12 4.2a5.2 5.2 0 0 1 4.9 7.1A5.2 5.2 0 1 1 12 4.2Zm0 2.1a3.1 3.1 0 1 0 0 6.2 3.1 3.1 0 0 0 0-6.2Zm0 1.7a1.4 1.4 0 1 1 0 2.8 1.4 1.4 0 0 1 0-2.8Z",
  ice: "M12 3.4v3.3l2.6-1.5 1 1.8-2.6 1.5 2.6 1.5-1 1.8-2.6-1.5V14l2.6 1.5-1 1.8-2.6-1.5v3.3h-2v-3.3l-2.6 1.5-1-1.8L9 14v-3.2L6.4 9.3l1-1.8 2.6 1.5V3.4h2Zm0 5.8L9.9 12 12 13.2 14.1 12 12 9.2Z",
  dragon: "M12 3.6c2.8 1.6 4.8 2.2 6.6 2.1-.4 2.6-1.7 4.4-3.5 5.7 1.9.5 3.3 1.6 4.1 3.3-2.4.7-4.3.4-6 .2V19h-2.4v-4.1c-1.7.2-3.6.5-6-.2.8-1.7 2.2-2.8 4.1-3.3-1.8-1.3-3.1-3.1-3.5-5.7 1.8.1 3.8-.5 6.6-2.1Z",
  dark: "M12 3.6a8.4 8.4 0 1 0 0 16.8c2.1 0 4-.7 5.5-2a6.8 6.8 0 0 1-9.1-9.9A8.3 8.3 0 0 1 12 3.6Z",
  fairy: "M12 3.5 13.4 9H19l-4.4 3.3L16.2 18 12 14.8 7.8 18l1.6-5.7L5 9h5.6L12 3.5Z",
};

function typeBadge(type) {
  const badge = document.createElement("span");
  badge.className = `type-badge type-${type.toLowerCase()}`;
  badge.title = type;
  badge.setAttribute("aria-label", type);
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", TYPE_ICON_PATHS[type.toLowerCase()] || TYPE_ICON_PATHS.normal);
  path.setAttribute("fill", "currentColor");
  svg.appendChild(path);
  badge.appendChild(svg);
  return badge;
}

function nameWithTypes(row) {
  const wrap = document.createElement("span");
  wrap.className = "name-with-types";
  const name = document.createElement("span");
  name.textContent = displayName(row);
  wrap.appendChild(name);
  for (const type of [row.type1, row.type2]) {
    if (!type) continue;
    wrap.appendChild(typeBadge(type));
  }
  return wrap;
}

function tdo(row) {
  const damage = Number(row["mean damage"]);
  const faints = Number(row["mean faints"]);
  if (!faints) return null;
  return damage / faints;
}

function showMove(pokemon, move) {
  if (!move) return "";
  let text = move;
  if ((isPlusMove(move) || ADVENTURE_MOVES.has(move)) && !text.includes("+")) text += "+";
  if (speciesByName[pokemon]?.legacy.has(move)) text += "*";
  return text;
}

function moveWithType(pokemon, move, type) {
  const wrap = document.createElement("span");
  wrap.className = "move-with-type";
  if (type) wrap.appendChild(typeBadge(type));
  const label = document.createElement("span");
  label.textContent = showMove(pokemon, move);
  wrap.appendChild(label);
  return wrap;
}

function fillSpeciesProfile(element, speciesName, options = {}) {
  const species = speciesByName[speciesName];
  if (!species) {
    element.hidden = true;
    element.replaceChildren();
    return;
  }
  element.hidden = false;
  element.replaceChildren();

  const name = document.createElement("span");
  name.className = "profile-name";
  name.textContent = options.shadow ? `Shadow ${speciesName}` : speciesName;
  element.appendChild(name);

  const types = document.createElement("span");
  types.className = "profile-types";
  for (const type of [species.type1, species.type2]) {
    if (!type) continue;
    const item = document.createElement("span");
    item.className = "profile-type";
    item.append(typeBadge(type), document.createTextNode(type));
    types.appendChild(item);
  }
  element.appendChild(types);

  const stats = document.createElement("span");
  stats.className = "profile-stats";
  for (const [label, value] of [
    ["ATK", species.attack],
    ["DEF", species.defense],
    ["STA", species.stamina],
  ]) {
    const item = document.createElement("span");
    const strong = document.createElement("strong");
    strong.textContent = value;
    item.append(document.createTextNode(`${label} `), strong);
    stats.appendChild(item);
  }
  element.appendChild(stats);

  if (options.note) {
    const note = document.createElement("p");
    note.className = "profile-note";
    note.textContent = options.note;
    element.appendChild(note);
  }
}

function fillTable(table, rows) {
  const body = table.querySelector("tbody");
  body.replaceChildren();
  const colCount = table.querySelectorAll("thead th").length || 1;
  if (!rows.length) {
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = colCount;
    td.className = "table-empty";
    td.textContent = "No attackers match these filters.";
    tr.appendChild(td);
    body.appendChild(tr);
    return;
  }
  for (const cells of rows) {
    const tr = document.createElement("tr");
    for (const value of cells) {
      const td = document.createElement("td");
      if (value instanceof Node) td.appendChild(value);
      else td.textContent = value;
      tr.appendChild(td);
    }
    body.appendChild(tr);
  }
}

let bossRows = [];
let typeRows = [];
let targetsByType = {};
let speciesByName = {};
let attackerRows = [];
let attackerSort = { key: "highest", dir: -1 };
let attackerChoices = [];
let attackerChoice = { name: "", shadow: false, label: "" };
let attackerMatchIndex = 0;
let bossChoices = [];
let bossChoice = "";
let bossMatchIndex = 0;

function movesetKey(row) {
  return `${row["pokemon name"]}|${row.form}|${row["fast move"]}|${row["charge move"]}`;
}

function buildAttackerRows(state) {
  const byKey = new Map();
  const ensure = (row) => {
    const key = movesetKey(row);
    if (!byKey.has(key)) {
      byKey.set(key, {
        name: row["pokemon name"],
        form: row.form,
        fast: row["fast move"],
        charge: row["charge move"],
        fastType: row["fast type"],
        chargeType: row["charge type"],
        highest: null,
        typePoints: 0,
        bossPoints: 0,
        bossBreakdown: [],
        bossDpsSum: 0,
        bossCount: 0,
      });
    }
    return byKey.get(key);
  };
  for (const row of typeRows) {
    if (!passesAttacker(row, state)) continue;
    const entry = ensure(row);
    entry.typePoints = typeOverallPoints(row, state);
    entry.highest = highestTypeDps(row, state);
  }
  const bosses = [...new Set(bossRows.map((row) => row.boss))];
  for (const boss of bosses) {
    const ranked = assignBossPoints(
      bossRows.filter((row) => row.boss === boss && passesAttacker(row, state)),
      (row) => Number(row["mean adj dps"]),
    );
    for (const item of ranked) {
      const entry = ensure(item.row);
      entry.bossPoints += item.points;
      if (item.points > 0) entry.bossBreakdown.push({ boss, points: item.points });
    }
  }
  for (const row of bossRows) {
    if (!passesAttacker(row, state)) continue;
    const entry = ensure(row);
    entry.bossDpsSum += Number(row["mean adj dps"]);
    entry.bossCount += 1;
  }
  attackerRows = [...byKey.values()]
    .filter((row) => row.typePoints > 0 || row.bossPoints > 0)
    .map((row) => ({
      ...row,
      average: row.bossCount ? row.bossDpsSum / row.bossCount : null,
      bossBreakdown: row.bossBreakdown.slice().sort((a, b) => b.points - a.points || a.boss.localeCompare(b.boss)),
    }));
}

function placeBossTip(event) {
  const tip = document.getElementById("boss-tip");
  const gap = 14;
  const width = tip.offsetWidth;
  const height = tip.offsetHeight;
  let left = event.clientX + gap;
  let top = event.clientY + gap;
  if (left + width > window.innerWidth - 8) left = event.clientX - width - gap;
  if (top + height > window.innerHeight - 8) top = event.clientY - height - gap;
  tip.style.left = `${Math.max(8, left)}px`;
  tip.style.top = `${Math.max(8, top)}px`;
}

function showBossTip(event) {
  const tip = document.getElementById("boss-tip");
  const breakdown = JSON.parse(event.currentTarget.dataset.breakdown || "[]");
  tip.replaceChildren();
  if (!breakdown.length) {
    const note = document.createElement("p");
    note.textContent = "No boss points";
    tip.appendChild(note);
  } else {
    const table = document.createElement("table");
    const head = document.createElement("tr");
    for (const label of ["Boss", "Points"]) {
      const th = document.createElement("th");
      th.textContent = label;
      head.appendChild(th);
    }
    table.appendChild(head);
    for (const item of breakdown) {
      const tr = document.createElement("tr");
      const boss = document.createElement("td");
      boss.textContent = item.boss;
      const points = document.createElement("td");
      points.textContent = item.points;
      tr.append(boss, points);
      table.appendChild(tr);
    }
    tip.appendChild(table);
  }
  tip.hidden = false;
  placeBossTip(event);
}

let bossTipTimer = 0;

function hideBossTip() {
  clearTimeout(bossTipTimer);
  document.getElementById("boss-tip").hidden = true;
}

function scheduleHideBossTip() {
  clearTimeout(bossTipTimer);
  bossTipTimer = setTimeout(hideBossTip, 180);
}

function fillAttackerTable(rows) {
  hideBossTip();
  const body = document.querySelector("#attacker-table tbody");
  body.replaceChildren();
  if (!rows.length) {
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = 6;
    td.className = "table-empty";
    td.textContent = "No movesets match these filters for this Pokémon.";
    tr.appendChild(td);
    body.appendChild(tr);
    return;
  }
  for (const row of rows) {
    const tr = document.createElement("tr");
    const values = [
      moveWithType(row.name, row.fast, row.fastType),
      moveWithType(row.name, row.charge, row.chargeType),
      row.highest === null ? "" : row.highest.toFixed(2),
      formatPoints(row.typePoints),
      row.average === null ? "" : row.average.toFixed(2),
      row.bossPoints,
    ];
    values.forEach((value, index) => {
      const td = document.createElement("td");
      if (value instanceof Node) td.appendChild(value);
      else td.textContent = value;
      if (index === values.length - 1) {
        td.className = "boss-points";
        td.dataset.breakdown = JSON.stringify(row.bossBreakdown);
        td.addEventListener("mouseenter", showBossTip);
        td.addEventListener("mousemove", placeBossTip);
        td.addEventListener("mouseleave", scheduleHideBossTip);
      }
      tr.appendChild(td);
    });
    body.appendChild(tr);
  }
}

function bossMatches(query) {
  const text = query.trim().toLowerCase();
  if (!text) return bossChoices.slice(0, 40);
  return bossChoices.filter((name) => name.toLowerCase().includes(text)).slice(0, 40);
}

function showBossOptions(query) {
  const list = document.getElementById("boss-options");
  const matches = bossMatches(query);
  if (bossMatchIndex >= matches.length) bossMatchIndex = 0;
  list.replaceChildren();
  matches.forEach((name, index) => {
    const item = document.createElement("li");
    item.textContent = name;
    if (index === bossMatchIndex) item.className = "active";
    item.addEventListener("mousedown", (event) => {
      event.preventDefault();
      chooseBoss(name);
    });
    list.appendChild(item);
  });
  list.hidden = matches.length === 0;
  document.getElementById("boss-search").setAttribute("aria-expanded", list.hidden ? "false" : "true");
}

function hideBossOptions() {
  document.getElementById("boss-options").hidden = true;
  document.getElementById("boss-search").setAttribute("aria-expanded", "false");
}

function chooseBoss(name) {
  bossChoice = name;
  document.getElementById("boss-select").value = name;
  document.getElementById("boss-search").value = name;
  hideBossOptions();
  updateBossProfile();
  render();
  writeUrlState();
}

function updateBossProfile() {
  const boss = document.getElementById("boss-select").value;
  const profile = document.getElementById("boss-profile");
  if (!boss || boss === "Overall") {
    profile.hidden = true;
    profile.replaceChildren();
    return;
  }
  fillSpeciesProfile(profile, boss, {
    note: "Boss rankings average every fast and charge combination for this raid boss, including legacy, plus, and adventure-effect moves.",
  });
}

function attackerLabel(choice) {
  return choice.shadow ? `Shadow ${choice.name}` : choice.name;
}

function attackerMatches(query) {
  const text = query.trim().toLowerCase();
  if (!text) return attackerChoices.slice(0, 40);
  return attackerChoices.filter((choice) => choice.label.toLowerCase().includes(text)).slice(0, 40);
}

function showAttackerOptions(query) {
  const list = document.getElementById("attacker-options");
  const matches = attackerMatches(query);
  if (attackerMatchIndex >= matches.length) attackerMatchIndex = 0;
  list.replaceChildren();
  matches.forEach((choice, index) => {
    const item = document.createElement("li");
    item.textContent = choice.label;
    item.dataset.label = choice.label;
    if (index === attackerMatchIndex) item.className = "active";
    item.addEventListener("mousedown", (event) => {
      event.preventDefault();
      chooseAttacker(choice);
    });
    list.appendChild(item);
  });
  list.hidden = matches.length === 0;
  document.getElementById("attacker-search").setAttribute("aria-expanded", list.hidden ? "false" : "true");
}

function hideAttackerOptions() {
  document.getElementById("attacker-options").hidden = true;
  document.getElementById("attacker-search").setAttribute("aria-expanded", "false");
}

function chooseAttacker(choice) {
  attackerChoice = choice;
  document.getElementById("attacker-select").value = choice.label;
  document.getElementById("attacker-search").value = choice.label;
  hideAttackerOptions();
  renderAttackerTable();
  writeUrlState();
}

function renderAttackerTable() {
  const name = attackerChoice.label;
  fillSpeciesProfile(document.getElementById("attacker-profile"), attackerChoice.name, {
    shadow: attackerChoice.shadow,
  });
  const rows = attackerRows.filter((row) => (
    row.name === attackerChoice.name && (row.form === "shadow") === attackerChoice.shadow
  )).slice().sort((a, b) => {
    const left = a[attackerSort.key];
    const right = b[attackerSort.key];
    if (left === null && right === null) return 0;
    if (left === null) return 1;
    if (right === null) return -1;
    if (typeof left === "number" || typeof right === "number") {
      return (left - right) * attackerSort.dir;
    }
    return String(left).localeCompare(String(right)) * attackerSort.dir;
  });
  document.getElementById("attacker-summary").textContent =
    `${rows.length} movesets for ${name} with type points or boss points. Type points and boss points use the filters above this table. Click a column heading to sort.`;
  fillAttackerTable(rows);
}

function overallEntry(map, key, row) {
  let entry = map.get(key);
  if (!entry) {
    entry = {
      key,
      row,
      typeRow: null,
      bossRow: null,
      highestTypeDps: null,
      typePoints: 0,
      bossPoints: 0,
      bossDpsSum: 0,
      bossCount: 0,
    };
    map.set(key, entry);
  }
  return entry;
}

function collapseOverall(byMoveset, rankBy) {
  const best = new Map();
  for (const entry of byMoveset.values()) {
    const key = entryKey(entry.row, true);
    const current = best.get(key);
    if (!current || overallScore(entry, rankBy) > overallScore(current, rankBy)) {
      best.set(key, entry);
    }
  }
  return best;
}

function computeTotals(state) {
  const typeTotals = new Map();
  for (const item of typeOverallRows(state)) {
    const key = entryKey(item.row, state.oneMoveset);
    typeTotals.set(key, Math.max(typeTotals.get(key) || 0, item.points));
  }
  // Boss points are always per moveset against the full field, matching the
  // movesets-for-one-attacker table when the other filters match.
  const bossTotals = new Map();
  const byMoveset = new Map();
  const bosses = [...new Set(bossRows.map((row) => row.boss))];
  for (const boss of bosses) {
    const rows = bossRows.filter((row) => row.boss === boss && passesBoss(row, state));
    if (!rows.length) continue;
    const ranked = assignBossPoints(rows, (row) => Number(row["mean adj dps"]));
    addPoints(bossTotals, ranked, false);
    for (const item of ranked) {
      const key = movesetBossKey(item.row);
      const entry = overallEntry(byMoveset, key, item.row);
      entry.bossPoints += item.points;
      entry.bossDpsSum += item.score;
      entry.bossCount += 1;
      if (!entry.bossRow || item.score > Number(entry.bossRow["mean adj dps"])) entry.bossRow = item.row;
    }
  }
  for (const type of TYPES) {
    const targets = targetsByType[type] || [];
    if (!targets.length) continue;
    const rows = collapseType(
      typeRows.filter((row) => passesTypeBase(row, state)),
      (row) => typeScore(row, targets),
      false,
      type,
      state.sameType,
      targets,
    );
    if (!rows.length) continue;
    const ranked = assignTypePoints(rows, (row) => typeScore(row, targets));
    for (const item of ranked) {
      const key = movesetBossKey(item.row);
      const entry = overallEntry(byMoveset, key, item.row);
      if (entry.highestTypeDps === null || item.score > entry.highestTypeDps) {
        entry.highestTypeDps = item.score;
        entry.typeRow = item.row;
      }
    }
  }
  for (const entry of byMoveset.values()) {
    const moves = entry.typeRow || entry.bossRow || entry.row;
    entry.typePoints = typeOverallPoints(moves, state);
    if (!entry.typeRow && entry.highestTypeDps === null) {
      entry.highestTypeDps = highestTypeDps(moves, state);
      if (entry.highestTypeDps !== null) entry.typeRow = moves;
    }
  }
  const overall = state.oneMoveset ? collapseOverall(byMoveset, state.overallRank) : byMoveset;
  return { typeTotals, bossTotals, overall };
}

function combinedPoints(totals, row, oneMoveset) {
  const typeKey = entryKey(row, oneMoveset);
  const bossKey = movesetBossKey(row);
  return (totals.typeTotals.get(typeKey) || 0) + (totals.bossTotals.get(bossKey) || 0);
}

function meetsMinimum(state, points) {
  return state.minPoints === null || points >= state.minPoints;
}

function overallScore(entry, rankBy) {
  if (rankBy === "boss") return entry.bossPoints;
  if (rankBy === "boss-dps") return entry.bossCount ? entry.bossDpsSum / entry.bossCount : -1;
  return entry.highestTypeDps === null ? -1 : entry.highestTypeDps;
}

function setHeaders(table, labels) {
  const head = table.querySelector("thead tr");
  head.replaceChildren();
  for (const label of labels) {
    const th = document.createElement("th");
    th.textContent = label;
    head.appendChild(th);
  }
}

function render() {
  const state = filters();
  const totals = computeTotals(state);
  const boss = document.getElementById("boss-select").value;
  const type = document.getElementById("type-select").value;
  updateBossProfile();

  if (boss === "Overall") {
    const rows = [...totals.overall.values()]
      .filter((entry) => entry.bossRow && meetsMinimum(state, entry.typePoints + entry.bossPoints))
      .sort((a, b) => {
        const diff = b.bossPoints - a.bossPoints;
        if (diff) return diff;
        return displayName(a.bossRow).localeCompare(displayName(b.bossRow));
      });
    document.getElementById("boss-summary").textContent =
      `${rows.length} attackers. Overall ranks by the sum of boss points. Mean adj. DPS is the mean of that moveset's mean adj. DPS against each raid boss with a result.`;
    setHeaders(document.getElementById("boss-table"), ["Rank", "Pokémon", "Fast", "Charge", "Mean adj. DPS", "Boss total"]);
    fillTable(
      document.getElementById("boss-table"),
      rows.map((entry, index) => [
        index + 1,
        nameWithTypes(entry.bossRow),
        moveWithType(entry.bossRow["pokemon name"], entry.bossRow["fast move"], entry.bossRow["fast type"]),
        moveWithType(entry.bossRow["pokemon name"], entry.bossRow["charge move"], entry.bossRow["charge type"]),
        entry.bossCount ? (entry.bossDpsSum / entry.bossCount).toFixed(2) : "",
        entry.bossPoints,
      ]),
    );
  } else {
  const bossScored = assignBossPoints(
    bossRows.filter((row) => row.boss === boss && passesBoss(row, state)),
    (row) => Number(row["mean adj dps"]),
  );
  const bossRanked = (
    state.oneMoveset
      ? (() => {
          const best = new Map();
          for (const item of bossScored) {
            const key = entryKey(item.row, true);
            const current = best.get(key);
            if (!current || item.score > current.score) best.set(key, item);
          }
          return [...best.values()].sort(
            (a, b) => b.score - a.score || a.row["pokemon name"].localeCompare(b.row["pokemon name"]),
          );
        })()
      : bossScored
  ).filter((item) => meetsMinimum(state, combinedPoints(totals, item.row, state.oneMoveset)));
  bossRanked.forEach((item, index) => {
    item.rank = index + 1;
  });
  document.getElementById("boss-summary").textContent =
    `${bossRanked.length} attackers. The leader gets 10 points. Each lower tier uses a 97% floor from the current reference. Anchors are virtual while someone sits in that band, or real when the next Pokémon claims an empty band—filters can flip the same tier either way. Every filter still awards 10, 8, 6, 4, and 2 when the field is deep enough. Boss total adds those points across every boss.`;
  setHeaders(document.getElementById("boss-table"), ["Rank", "Pokémon", "Fast", "Charge", "Mean adj. DPS", "TDO", "Boss points", "Boss total"]);
  fillTable(
    document.getElementById("boss-table"),
    bossRanked.map((item) => {
      const damagePerFaint = tdo(item.row);
      return [
        item.rank,
        nameWithTypes(item.row),
        moveWithType(item.row["pokemon name"], item.row["fast move"], item.row["fast type"]),
        moveWithType(item.row["pokemon name"], item.row["charge move"], item.row["charge type"]),
        item.score.toFixed(2),
        damagePerFaint === null ? "" : damagePerFaint.toFixed(0),
        item.points,
        totals.bossTotals.get(movesetBossKey(item.row)) || 0,
      ];
    }),
  );
  }

  const targets = targetsByType[type] || [];
  const typeSummary = document.getElementById("type-summary");
  if (type === "Overall") {
    const rows = typeOverallRows(state)
      .map((item) => {
        const bossPoints = totals.bossTotals.get(movesetBossKey(item.row)) || 0;
        return { ...item, bossPoints, combined: item.points + bossPoints };
      })
      .filter((item) => meetsMinimum(state, item.combined))
      .sort((a, b) => {
        const diff = b.points - a.points;
        if (diff) return diff;
        const dps = (b.highest || 0) - (a.highest || 0);
        if (dps) return dps;
        return displayName(a.row).localeCompare(displayName(b.row));
      });
    typeSummary.textContent =
      `${rows.length} attackers. Overall type points average the points of the moveset's move types. Matching move types use that type's points. Highest type DPS is the best average across the type rankings.`;
    setHeaders(document.getElementById("type-table"), ["Rank", "Pokémon", "Fast", "Charge", "Highest type DPS", "Type total", "Boss total"]);
    fillTable(
      document.getElementById("type-table"),
      rows.map((item, index) => [
        index + 1,
        nameWithTypes(item.row),
        moveWithType(item.row["pokemon name"], item.row["fast move"], item.row["fast type"]),
        moveWithType(item.row["pokemon name"], item.row["charge move"], item.row["charge type"]),
        item.highest === null ? "" : item.highest.toFixed(2),
        formatPoints(item.points),
        item.bossPoints,
      ]),
    );
  } else if (!targets.length) {
    typeSummary.textContent = `${type} is not super effective against any type, so this view has no average.`;
    fillTable(document.getElementById("type-table"), []);
  } else {
    const typeRanked = assignTypePoints(
      collapseType(
        typeRows.filter((row) => passesTypeBase(row, state)),
        (row) => typeScore(row, targets),
        state.oneMoveset,
        type,
        state.sameType,
        targets,
      ),
      (row) => typeScore(row, targets),
    ).filter((item) => meetsMinimum(state, combinedPoints(totals, item.row, state.oneMoveset)));
    typeRanked.forEach((item, index) => {
      item.rank = index + 1;
    });
    typeSummary.textContent =
      `${typeRanked.length} attackers. Average DPS against ${targets.join(", ")}. Above 24 DPS is 10 points, 23 is 8, 22 is 6, 21 is 4, and 20 is 2. Type total averages the points of the moveset's move types. A moveset counts when its fast move or charge move is ${type}, whatever the Pokémon's own type, and it is left out if it failed to win against any of those types.`;
    const head = document.querySelector("#type-table thead tr");
    head.replaceChildren();
    for (const label of ["Rank", "Pokémon", "Fast", "Charge", ...targets.map((name) => `${name} DPS`), "Average DPS", "Type points", "Type total", "Boss total"]) {
      const th = document.createElement("th");
      th.textContent = label;
      head.appendChild(th);
    }
    fillTable(
      document.getElementById("type-table"),
      typeRanked.map((item) => [
        item.rank,
        nameWithTypes(item.row),
        moveWithType(item.row["pokemon name"], item.row["fast move"], item.row["fast type"]),
        moveWithType(item.row["pokemon name"], item.row["charge move"], item.row["charge type"]),
        ...targets.map((name) => Number(item.row[`dps ${name}`]).toFixed(2)),
        item.score.toFixed(2),
        item.points,
        formatPoints(typeOverallPoints(item.row, state)),
        totals.bossTotals.get(movesetBossKey(item.row)) || 0,
      ]),
    );
  }

  const overallRows = [...totals.overall.values()]
    .filter((entry) => meetsMinimum(state, overallScore(entry, state.overallRank)))
    .sort((a, b) => {
      const diff = overallScore(b, state.overallRank) - overallScore(a, state.overallRank);
      if (diff) return diff;
      return displayName(a.row).localeCompare(displayName(b.row));
    });
  const rankLabel = state.overallRank === "boss" ? "boss points" : state.overallRank === "boss-dps" ? "mean adj. DPS" : "highest type DPS";
  document.getElementById("overall-summary").textContent =
    `${overallRows.length} attackers, ranked by ${rankLabel}. Highest type DPS is the best average across the type rankings. Mean adj. DPS across bosses is the mean of that moveset's mean adj. DPS on each boss with a result. Boss points always use every moveset in the scoring pool, and match the movesets-for-one-attacker table when the other filters match.`;
  fillTable(
    document.getElementById("overall-table"),
    overallRows.map((entry, index) => {
      const shown = entry.typeRow || entry.bossRow || entry.row;
      const moves = entry.typeRow || entry.bossRow || entry.row;
      return [
        index + 1,
        nameWithTypes(shown),
        moveWithType(moves["pokemon name"], moves["fast move"], moves["fast type"]),
        moveWithType(moves["pokemon name"], moves["charge move"], moves["charge type"]),
        entry.highestTypeDps === null ? "" : entry.highestTypeDps.toFixed(2),
        formatPoints(entry.typePoints),
        entry.bossCount ? (entry.bossDpsSum / entry.bossCount).toFixed(2) : "",
        entry.bossPoints,
      ];
    }),
  );
  writeUrlState();
}

async function load() {
  try {
    const [bossText, typeText, targetText, pokemonText] = await Promise.all([
      fetch("../data/site/boss_attackers.csv?v=25").then((res) => res.text()),
      fetch("../data/site/type_attackers.csv?v=25").then((res) => res.text()),
      fetch("../data/site/type_targets.csv?v=25").then((res) => res.text()),
      fetch("../data/pokemon.csv?v=28").then((res) => res.text()),
    ]);
    bossRows = parseCsv(bossText).filter((row) => !EXCLUDED_ATTACKERS.has(row["pokemon name"]));
    typeRows = parseCsv(typeText).filter((row) => !EXCLUDED_ATTACKERS.has(row["pokemon name"]));
    const pokemonRows = parseCsv(pokemonText);
    const filterCategoryByDex = new Map();
    for (const row of pokemonRows) {
      if (row.category === "mega") continue;
      filterCategoryByDex.set(row.pokedex_number, row.category || "regular");
    }
    for (const row of pokemonRows) {
      const legacy = new Set();
      for (const field of ["fast_moves", "charge_moves"]) {
        for (const part of row[field].split(", ")) {
          const name = part.trim();
          if (name.endsWith("*")) legacy.add(name.slice(0, -1));
        }
      }
      const filterCategory = row.category === "mega"
        ? (filterCategoryByDex.get(row.pokedex_number) || "regular")
        : (row.category || "regular");
      speciesByName[row.pokemon_name] = {
        category: row.category,
        filterCategory,
        legacy,
        type1: row.type1,
        type2: row.type2,
        attack: row.attack,
        defense: row.defense,
        stamina: row.stamina,
      };
    }
    for (const row of parseCsv(targetText)) {
      targetsByType[row["attacker type"]] = row["super effective against"]
        ? row["super effective against"].split(", ")
        : [];
    }

    const urlState = readUrlState() || {};
    document.getElementById("data-as-of").textContent =
      `Rankings based on simulations as of ${DATA_AS_OF}.`;

    const bosses = [...new Set(bossRows.map((row) => row.boss))].sort();
    bossChoices = ["Overall", ...bosses];
    bossChoice = bosses.includes(urlState.boss) ? urlState.boss : bosses.includes("Ho-Oh") ? "Ho-Oh" : bosses[0];
    document.getElementById("boss-select").value = bossChoice;
    document.getElementById("boss-search").value = bossChoice;

    const bossSearch = document.getElementById("boss-search");
    bossSearch.addEventListener("focus", () => {
      bossSearch.select();
      bossMatchIndex = 0;
      showBossOptions(bossSearch.value);
    });
    bossSearch.addEventListener("input", () => {
      bossMatchIndex = 0;
      showBossOptions(bossSearch.value);
    });
    bossSearch.addEventListener("keydown", (event) => {
      const matches = bossMatches(bossSearch.value);
      if (event.key === "ArrowDown") {
        event.preventDefault();
        bossMatchIndex = Math.min(bossMatchIndex + 1, Math.max(0, matches.length - 1));
        showBossOptions(bossSearch.value);
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        bossMatchIndex = Math.max(bossMatchIndex - 1, 0);
        showBossOptions(bossSearch.value);
      } else if (event.key === "Enter") {
        event.preventDefault();
        const exact = bossChoices.find((name) => name.toLowerCase() === bossSearch.value.trim().toLowerCase());
        const picked = exact || matches[bossMatchIndex];
        if (picked) chooseBoss(picked);
      } else if (event.key === "Escape") {
        bossSearch.value = bossChoice;
        hideBossOptions();
      }
    });
    bossSearch.addEventListener("blur", () => {
      const typed = bossSearch.value.trim().toLowerCase();
      const exact = bossChoices.find((name) => name.toLowerCase() === typed);
      if (exact) chooseBoss(exact);
      else bossSearch.value = bossChoice;
      hideBossOptions();
    });

    const typeSelect = document.getElementById("type-select");
    const overallType = document.createElement("option");
    overallType.value = "Overall";
    overallType.textContent = "Overall";
    typeSelect.appendChild(overallType);
    for (const type of TYPES) {
      const option = document.createElement("option");
      option.value = type;
      option.textContent = type;
      typeSelect.appendChild(option);
    }
    typeSelect.value = urlState.type && (urlState.type === "Overall" || TYPES.includes(urlState.type))
      ? urlState.type
      : "Fire";

    syncMainToAttacker();
    buildAttackerRows(attackerFilters());
    const choiceMap = new Map();
    for (const row of [...typeRows, ...bossRows]) {
      const shadow = row.form === "shadow";
      const choice = { name: row["pokemon name"], shadow, label: shadow ? `Shadow ${row["pokemon name"]}` : row["pokemon name"] };
      choiceMap.set(choice.label, choice);
    }
    attackerChoices = [...choiceMap.values()].sort((a, b) => a.label.localeCompare(b.label));
    const start = attackerChoices.find((choice) => choice.label === urlState.attacker)
      || attackerChoices.find((choice) => choice.label === "Reshiram")
      || attackerChoices[0];
    if (start) {
      attackerChoice = start;
      document.getElementById("attacker-select").value = start.label;
      document.getElementById("attacker-search").value = start.label;
    }

    const attackerSearch = document.getElementById("attacker-search");
    attackerSearch.addEventListener("focus", () => {
      attackerSearch.select();
      attackerMatchIndex = 0;
      showAttackerOptions(attackerSearch.value);
    });
    attackerSearch.addEventListener("input", () => {
      attackerMatchIndex = 0;
      showAttackerOptions(attackerSearch.value);
    });
    attackerSearch.addEventListener("keydown", (event) => {
      const matches = attackerMatches(attackerSearch.value);
      if (event.key === "ArrowDown") {
        event.preventDefault();
        attackerMatchIndex = Math.min(attackerMatchIndex + 1, Math.max(0, matches.length - 1));
        showAttackerOptions(attackerSearch.value);
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        attackerMatchIndex = Math.max(attackerMatchIndex - 1, 0);
        showAttackerOptions(attackerSearch.value);
      } else if (event.key === "Enter") {
        event.preventDefault();
        const exact = attackerChoices.find((choice) => choice.label.toLowerCase() === attackerSearch.value.trim().toLowerCase());
        const picked = exact || matches[attackerMatchIndex];
        if (picked) chooseAttacker(picked);
      } else if (event.key === "Escape") {
        attackerSearch.value = attackerChoice.label;
        hideAttackerOptions();
      }
    });
    attackerSearch.addEventListener("blur", () => {
      const typed = attackerSearch.value.trim().toLowerCase();
      const exact = attackerChoices.find((choice) => choice.label.toLowerCase() === typed);
      if (exact) chooseAttacker(exact);
      else attackerSearch.value = attackerChoice.label;
      hideAttackerOptions();
    });

    document.querySelectorAll("#attacker-table th").forEach((header) => {
      header.addEventListener("click", () => {
        const key = header.dataset.sort;
        if (attackerSort.key === key) attackerSort.dir *= -1;
        else attackerSort = { key, dir: ["highest", "average", "typePoints", "bossPoints"].includes(key) ? -1 : 1 };
        renderAttackerTable();
      });
    });
    const bossTip = document.getElementById("boss-tip");
    bossTip.addEventListener("mouseenter", () => clearTimeout(bossTipTimer));
    bossTip.addEventListener("mouseleave", hideBossTip);
    document.querySelector("#attacker-table").closest(".table-wrap").addEventListener("scroll", hideBossTip);

    document.querySelectorAll("#main-filters input").forEach((el) => {
      el.addEventListener("change", () => {
        if (syncingFilters) return;
        syncingFilters = true;
        syncMainToAttacker();
        syncingFilters = false;
        refreshAll();
      });
    });
    document.querySelectorAll("#attacker-filters input").forEach((el) => {
      el.addEventListener("change", () => {
        if (syncingFilters) return;
        syncingFilters = true;
        syncAttackerToMain();
        syncingFilters = false;
        refreshAll();
      });
    });
    document.getElementById("type-select").addEventListener("change", () => {
      render();
      writeUrlState();
    });
    document.getElementById("overall-rank").addEventListener("change", () => {
      render();
      writeUrlState();
    });
    document.getElementById("min-points").addEventListener("input", () => {
      render();
      writeUrlState();
    });

    render();
    renderAttackerTable();
    writeUrlState();
    document.getElementById("loading").hidden = true;
    document.getElementById("app").hidden = false;
  } catch (error) {
    document.getElementById("loading").textContent =
      "Could not load ranking data. Check that the site is served from the project root so /data files are reachable.";
    console.error(error);
  }
}

load();
