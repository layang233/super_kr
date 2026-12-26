"""Regression checks that do not require Steam, KR, or an installed game."""

import unittest
from collections import Counter
from itertools import product

from check_opening_capacity import (
    KINDS,
    ROOT,
    blocks,
    field,
    load_states,
    opening_counts,
    read,
)


class OpeningCapacityTests(unittest.TestCase):
    def test_dlc_combinations_are_independent(self):
        # Values are factory counts in engine, artillery, tank and air order.
        expected = {
            (True, True): [(4, 2, 4, 8), (4, 2, 4, 6), (3, 2, 3, 6)],
            (True, False): [(1, 2, 4, 5), (2, 2, 4, 3), (1, 2, 3, 3)],
            (False, True): [(3, 2, 2, 8), (4, 1, 2, 6), (3, 1, 2, 6)],
            (False, False): [(1, 2, 2, 5), (1, 1, 2, 3), (1, 1, 2, 3)],
        }
        tags = ("GER", "RUS", "FRA", "POL", "LIT")
        owners, baseline = load_states(ROOT / "history/states", tags)
        script = read(ROOT / "common/scripted_effects/zz_sk_opening_capacity.txt")
        for flags in product((False, True), repeat=2):
            with self.subTest(flags=flags):
                counts = opening_counts(baseline, script, *flags)
                by_tag = {tag: Counter() for tag in tags}
                for sid, levels in counts.items():
                    by_tag[owners[sid]].update(levels)
                actual = [tuple(by_tag[tag][kind] for kind in KINDS) for tag in tags]
                self.assertEqual(actual, expected[flags] + [(0, 1, 0, 0)] * 2)

    def test_excess_removal_fails_even_with_optimized_python(self):
        script = """zz_sk_adjust_opening_capacity = {
        51 = { remove_building = { type = engine_assembly level = 2 } }
        }"""
        with self.assertRaisesRegex(ValueError, "Excess removal"):
            opening_counts({51: {"engine": 1}}, script, True, True)

    def test_resource_bindings(self):
        loc = ROOT / "common/scripted_localisation"
        definitions = {
            field(b, "name"): b
            for path in loc.glob("zz_sk*.txt")
            for b in blocks(read(path), "defined_text")
        }
        for kind in (*KINDS, "capital"):
            key = "shipyard_capital" if kind == "capital" else kind + "_production"
            for name, bound, op in [
                (f"SK{kind.title()}Supply", "min", "add_to"),
                (f"Get{kind.title()}ProductionConsumed", "max", "subtract_from"),
            ]:
                with self.subTest(name=name):
                    trigger = next(blocks(definitions[name], "trigger"))
                    self.assertEqual(
                        trigger.split(),
                        f"""
                    set_temp_variable = {{ t = resource@{key} }}
                    clamp_temp_variable = {{ var = t {bound} = 0 }}
                    {op}_temp_variable = {{ t = resource_consumed@{key} }}
                    """.split(),
                    )

    def test_daily_coal_has_one_owner(self):
        resources = read(ROOT / "common/scripted_effects/zz_sk_bice_resources.txt")
        daily = next(blocks(resources, "update_resource_conversion_daily"))
        conversion = next(blocks(resources, "update_resource_conversion"))
        self.assertEqual(daily.count("update_resource_conversion = yes"), 1)
        self.assertNotIn("update_train_coal_use", daily)
        self.assertEqual(conversion.count("update_train_coal_use = yes"), 1)


if __name__ == "__main__":
    unittest.main()
