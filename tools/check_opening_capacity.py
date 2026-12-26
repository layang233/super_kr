"""Audit the five reported 1936 starts against KR land and air production orders."""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

BRACES = re.compile("[{}]")
ROOT = Path(__file__).resolve().parents[1]
KINDS = ("engine", "artillery", "tank", "air")


def read(path):
    return re.sub(r"#.*", "", path.read_text(encoding="utf-8-sig"))


def blocks(text, key):
    for m in re.finditer(r"\b" + key + r"\s*=\s*\{", text):
        depth = 1
        for brace in BRACES.finditer(text, m.end()):
            depth += 1 if brace[0] == "{" else -1
            if depth == 0:
                yield text[m.end() : brace.start()]
                break
        else:
            raise ValueError(key)


def field(block, key, default=None):
    match = re.search(r"\b" + key + r'\s*=\s*("[^"]*"|[\w.]+)', block)
    return match[1].strip('"') if match else default


def variants(kr, tag, wanted):
    result = {}
    for path in sorted(kr.glob("common/scripted_effects/" + tag + "*.txt")) + sorted(
        kr.glob("history/countries/" + tag + "*.txt")
    ):
        for b in blocks(read(path), "create_equipment_variant"):
            key = (field(b, "type"), field(b, "name"))
            if key not in wanted:
                continue
            for modules in blocks(b, "modules"):
                result.setdefault(key, set()).add(
                    tuple(re.findall(r"=\s*(\w+)", modules))
                )
    return result


def demand(kr, krai, tag, costs, verbose):
    # Land and air DLC branches are independent. Calculate demand
    # separately for the mutually exclusive production orders.
    groups = {
        k: Counter() for k in ("common", "nsb", "legacy", "air_bba", "air_legacy")
    }
    orders = []
    for suffix in ("", "_air_bba", "_air_legacy"):
        rel = Path("history/units") / (tag + suffix + ".txt")
        path = krai / rel if krai and (krai / rel).exists() else kr / rel
        for order in blocks(read(path), "add_equipment_production"):
            eq = next(blocks(order, "equipment"))
            typ, name = field(eq, "type"), field(eq, "version_name")
            n = int(field(order, "requested_factories", "1"))
            group = suffix.lstrip("_") or "common"
            if "_tank_chassis_" in typ:
                group = "nsb"
            elif "_tank_equipment_" in typ:
                group = "legacy"
            orders.append((group, typ, name, n))
    wanted = {
        (typ, name)
        for _, typ, name, _ in orders
        if name and ("_chassis_" in typ or "_airframe_" in typ)
    }
    designs = variants(kr, tag, wanted) if wanted else {}
    for group, typ, name, n in orders:
        base = re.sub(r"_plane_(cas|naval_bomber)_airframe_", "_plane_airframe_", typ)
        if base in ("artillery_equipment_1", "anti_air_equipment_1"):
            base = base[:-2]
        if base not in costs and base not in (
            "infantry_equipment_1",
            "support_equipment_1",
        ):
            raise ValueError((tag, base))
        per = Counter(costs.get(base, {}))
        if (typ, name) in wanted:
            candidates = designs.get((typ, name))
            if not candidates:
                raise ValueError((tag, typ, name))
            extra = Counter()
            for modules in candidates:
                extra |= sum(
                    (Counter(costs.get(mod, {})) for mod in modules), Counter()
                )
            per.update(extra)
        if verbose:
            print(tag, group, typ, name, n, dict(per))
        groups[group].update({k: v * n for k, v in per.items()})
    return groups


def load_states(folder, tags):
    """Index relevant states once. Keep the history baseline immutable across DLC runs."""
    owners = {}
    baseline = {}
    for path in folder.glob("*.txt"):
        text = read(path)
        if "_assembly" not in text:
            continue
        tag = field(text, "owner")
        if tag not in tags:
            continue
        sid = int(field(text, "id"))
        if sid in owners:
            raise ValueError(f"Duplicate assembly state {sid}")
        owners[sid] = tag
        baseline[sid] = {
            kind: int(field(text, kind + "_assembly", 0)) for kind in KINDS
        }
    return owners, baseline


def opening_counts(baseline, script, nsb, bba):
    # Read the small, fixed subset of Clausewitz used in the opening effect.
    remaining = {sid: levels.copy() for sid, levels in baseline.items()}
    active = [True]
    previous = {}
    for raw in script.splitlines():
        line = raw.strip()
        if not line or line.startswith("zz_sk_"):
            continue
        if line.startswith(("if =", "else_if =")):
            active.append(
                active[-1]
                and (not line.startswith("else") or not previous[len(active)])
            )
        elif line.startswith("limit ="):
            flag = re.fullmatch(r"limit = \{ has_dlc_(nsb|bba) = no \}", line)[1]
            active[-1] &= not {"nsb": nsb, "bba": bba}[flag]
            previous[len(active) - 1] = active[-1]
        elif line == "}":
            active.pop()
        elif "remove_building" in line or line[0].isdigit():
            if line[0].isdigit():
                sid = int(line.split()[0])
                if line.endswith("{"):
                    active.append(active[-1])
            if active[-1]:
                for removal in blocks(line, "remove_building"):
                    kind = field(removal, "type").removesuffix("_assembly")
                    remaining[sid][kind] -= int(field(removal, "level"))
                    if remaining[sid][kind] < 0:
                        raise ValueError(f"Excess removal: {sid} {kind}")
        else:
            raise ValueError(line)
    if active:
        raise ValueError("Unclosed opening effect")
    return remaining


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kr", type=Path)
    parser.add_argument("--krai", type=Path)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    if args.krai and not (args.krai / "history/units").is_dir():
        parser.error(
            "--krai must point to a KRAI installation containing history/units"
        )
    recipes = json.loads((ROOT / "tools/assembly_cost_recipes.json").read_text())
    costs = {
        key: spec["pseudo"]
        for entries in recipes.values()
        for key, spec in entries.items()
    }
    tech = next(
        blocks(
            read(ROOT / "common/technologies/zz_sk_assembly_tech.txt"),
            "zz_sk_building_tech",
        )
    )
    capacities = {
        kind: int(field(tech, kind + "_production_capacity")) for kind in KINDS
    }
    script = read(ROOT / "common/scripted_effects/zz_sk_opening_capacity.txt")
    failed = False
    tags = ("GER", "RUS", "FRA", "POL", "LIT")
    owners, baseline = load_states(ROOT / "history/states", tags)
    orders = {tag: demand(args.kr, args.krai, tag, costs, args.verbose) for tag in tags}
    for nsb, bba in [(True, True), (True, False), (False, True), (False, False)]:
        totals = {tag: Counter() for tag in tags}
        for sid, levels in opening_counts(baseline, script, nsb, bba).items():
            totals[owners[sid]].update(levels)
        print(f"NSB={nsb} BBA={bba}   demand/supply (engine, artillery, tank, air)")
        for tag, groups in orders.items():
            needs = (
                groups["common"]
                + groups["nsb" if nsb else "legacy"]
                + groups["air_bba" if bba else "air_legacy"]
            )
            row = []
            for kind in KINDS:
                count = totals[tag][kind]
                capacity = capacities[kind]
                need = needs[kind + "_production"]
                row.append(f"{need}/{count * capacity}")
                failed |= count * capacity < need or (count - 1) * capacity >= need
            print(tag, *row)
    raise SystemExit(int(failed))


if __name__ == "__main__":
    main()
