"""Audit the five reported 1936 starts against KR land and air production orders."""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KINDS = ("engine", "artillery", "tank", "air")


def read(path):
    return re.sub(r"#.*", "", path.read_text(encoding="utf-8-sig"))


def blocks(text, key):
    for m in re.finditer(r"\b" + key + r"\s*=\s*\{", text):
        depth = 1
        for brace in re.finditer("[{}]", text[m.end() :]):
            depth += 1 if brace[0] == "{" else -1
            if depth == 0:
                yield text[m.end() : m.end() + brace.start()]
                break
        else:
            raise ValueError(key)


def field(block, key, default=None):
    match = re.search(r"\b" + key + r'\s*=\s*("[^"]*"|[\w.]+)', block)
    return match[1].strip('"') if match else default


def variants(kr, tag):
    result = {}
    for path in sorted(kr.glob("common/scripted_effects/" + tag + "*.txt")) + sorted(
        kr.glob("history/countries/" + tag + "*.txt")
    ):
        for b in blocks(read(path), "create_equipment_variant"):
            for modules in blocks(b, "modules"):
                result.setdefault((field(b, "type"), field(b, "name")), set()).add(
                    tuple(re.findall(r"=\s*(\w+)", modules))
                )
    return result


def demand(kr, krai, tag, costs, verbose):
    designs = variants(kr, tag)
    # Land and air DLC branches are independent. Calculate demand
    # separately for the mutually exclusive production orders.
    groups = {
        k: Counter() for k in ("common", "nsb", "legacy", "air_bba", "air_legacy")
    }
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
            base = re.sub(
                r"_plane_(cas|naval_bomber)_airframe_", "_plane_airframe_", typ
            )
            if base in ("artillery_equipment_1", "anti_air_equipment_1"):
                base = base[:-2]
            if base not in costs and base not in (
                "infantry_equipment_1",
                "support_equipment_1",
            ):
                raise ValueError((tag, base))
            per = Counter(costs.get(base, {}))
            if name and ("_chassis_" in typ or "_airframe_" in typ):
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


def opening_counts(states, nsb, bba):
    # Read the small, fixed subset of Clausewitz used in the opening effect.
    remaining = {}
    for state in states:
        remaining[int(field(state, "id"))] = Counter(
            {kind: int(field(state, kind + "_assembly", 0)) for kind in KINDS}
        )
    script = read(ROOT / "common/scripted_effects/zz_sk_opening_capacity.txt")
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
                    assert remaining[sid][kind] >= 0, (sid, kind)
        else:
            raise ValueError(line)
    assert not active
    return remaining


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kr", type=Path)
    parser.add_argument("--krai", type=Path)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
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
    states = [read(p) for p in (ROOT / "history/states").glob("*.txt")]
    failed = False
    tags = ("GER", "RUS", "FRA", "POL", "LIT")
    orders = {tag: demand(args.kr, args.krai, tag, costs, args.verbose) for tag in tags}
    for nsb, bba in [(True, True), (True, False), (False, True), (False, False)]:
        counts = opening_counts(states, nsb, bba)
        print(f"NSB={nsb} BBA={bba}   demand/supply (engine, artillery, tank, air)")
        for tag, groups in orders.items():
            needs = (
                groups["common"]
                + groups["nsb" if nsb else "legacy"]
                + groups["air_bba" if bba else "air_legacy"]
            )
            row = []
            for kind in KINDS:
                count = sum(
                    counts[int(field(s, "id"))][kind]
                    for s in states
                    if field(s, "owner") == tag
                )
                capacity = int(field(tech, kind + "_production_capacity"))
                need = needs[kind + "_production"]
                row.append(f"{need}/{count * capacity}")
                failed |= count * capacity < need or (count - 1) * capacity >= need
            print(tag, *row)
    raise SystemExit(int(failed))


if __name__ == "__main__":
    main()
