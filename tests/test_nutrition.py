"""Regression cases for local, deterministic USDA portion estimates."""

import json
import unittest
from decimal import ROUND_HALF_UP, Decimal
from unittest.mock import patch

from aether.nutrition import _BY_NAME, _CATALOG, estimate, foods


class NutritionTests(unittest.TestCase):
    def test_chicken_example_and_distinct_preparations(self):
        expected = {
            "name": "Chicken breast",
            "serving": "6 oz (170.1 g)",
            "kcal": 281,
            "protein": 52.8,
            "carbs": 0.0,
            "fat": 6.1,
            "source": "USDA FDC 171477",
            "note": "Cooked boneless, skinless breast, roasted. Cups are diced.",
        }
        for line in (
            "6 oz of chicken breast",
            "6oz cooked chicken breast",
            "6-ounce roasted chicken breast",
            "I ate six ounces of chicken breast.",
            "I’ve just eaten 6 oz. of boneless skinless chicken breast for lunch.",
        ):
            with self.subTest(line=line):
                self.assertEqual(estimate(line), [expected])
        raw, grilled = estimate("6 oz of raw chicken breast and 6 oz grilled chicken breast")
        self.assertEqual((raw["kcal"], raw["source"]), (204, "USDA FDC 171077"))
        self.assertEqual((grilled["kcal"], grilled["source"]), (257, "USDA FDC 171534"))

    def test_common_meals_and_portions(self):
        table = [
            ("1 cup rice", 205, "158 g"),
            ("1 cup of uncooked rice", 675, "185 g"),
            ("1/2 cup oats", 153, "40.5 g"),
            ("half a cup of oatmeal", 83, "117 g"),
            ("2 large eggs", 143, "100 g"),
            ("2 hard-boiled eggs", 155, "100 g"),
            ("1 medium apple", 95, "182 g"),
            ("a large banana", 121, "136 g"),
            ("half an avocado", 161, "100.5 g"),
            ("1 tbsp of olive oil", 119, "13.5 g"),
            ("1 tsp olive oil", 40, "4.5 g"),
            ("2 tablespoons peanut butter", 191, "32 g"),
            ("1 can of tuna", 142, "165 g"),
            ("2 slices of whole-wheat bread", 161, "64 g"),
            ("1 cup 2% milk", 122, "244 g"),
            ("250 mL water", 0, "250 g"),
        ]
        for text, kcal, grams in table:
            with self.subTest(text=text):
                (row,) = estimate(text)
                self.assertEqual(row["kcal"], kcal)
                self.assertIn(grams, row["serving"])

    def test_water_volumes_and_mixed_food_records(self):
        for text, ml in (
            ("8 oz of water", 237),
            ("water 16 floz", 473),
            ("water: 250ml", 250),
            ("1/2 cup of water", 118),
            ("½ cup tap water", 118),
            ("I drank two cups of water", 473),
            ("one and a half litres of drinking water", 1500),
            ("Drank 1 L water", 1000),
        ):
            with self.subTest(text=text):
                (drink,) = estimate(text)
                self.assertEqual(drink["waterMl"], ml)
                self.assertEqual(drink["kcal"], 0)
        food, drink = estimate("6 oz of chicken breast and 8 oz of water")
        self.assertNotIn("waterMl", food)
        self.assertEqual((food["kcal"], drink["waterMl"]), (281, 237))
        food, drink = estimate("Ate 3 oz salmon and drank 1/2 cup of water")
        self.assertEqual(food, estimate("3 oz salmon")[0])
        self.assertEqual(drink["waterMl"], 118)
        for text in ("I drank two glasses of water", "0 oz water", "12 litres of water"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                estimate(text)

    def test_mass_fluid_units_and_fractions(self):
        def totals(line):
            (item,) = estimate(line)
            return tuple(item[k] for k in ("kcal", "protein", "carbs", "fat"))

        self.assertEqual(totals("4 oz salmon"), totals("¼ lb salmon"))
        self.assertEqual(totals("250 grams of tofu"), totals(".25 kg tofu"))
        self.assertEqual(totals("8 fl. oz. of milk"), totals("1 cup milk"))
        self.assertEqual(totals("8 fluid ounces milk"), totals("1 cup milk"))
        self.assertNotEqual(totals("8 oz milk"), totals("1 cup milk"))
        for text in (
            "1½ cups rice",
            "1-1/2 cups rice",
            "1 1/2 cups rice",
            "one and a half cups rice",
            "3/2 cups rice",
        ):
            with self.subTest(text=text):
                self.assertEqual(totals(text), totals("1.5 cups rice"))

    def test_longer_descriptions_are_ordered_and_preserve_all_items(self):
        rows = estimate("For breakfast, I had an apple and half a banana, two eggs + ½ cup oats.")
        self.assertEqual([r["name"] for r in rows], ["Apple", "Banana", "Egg", "Oats"])
        self.assertEqual([r["kcal"] for r in rows], [95, 53, 143, 153])
        self.assertEqual(estimate("1 apple + 1 apple"), estimate("1 apple") * 2)
        self.assertEqual(
            estimate("a banana, an apple, and 2 eggs"),
            rows_from_singles("1 banana", "1 apple", "2 eggs"),
        )
        self.assertEqual(
            estimate("120 g tofu\n1 cup brown rice"),
            rows_from_singles("120 g tofu", "1 cup brown rice"),
        )

    def test_reject_incomplete_or_unknown_food_without_echo_or_partial_result(self):
        for line in (
            "apple",
            "a chicken breast",
            "100 g cheese",
            "6 oz chicken",
            "1 bowl rice",
            "1 cup grilled chicken breast",
            "1 pizza",
            "1 egg with bacon",
            "1 apple and ",
            "1/0 cup oats",
            "-2 bananas",
            "0 apples",
            "100000 apples",
            "4-6 oz of chicken breast",
            "1 9/2 cups rice",
            "0.01 g sugar",
            "5.1 kg rice",
            "2 teaspoons of unknown seasoning",
            "1 egg + + 1 egg",
            "I didn't eat an egg",
            "1 apple with skin and peanut butter",
            "1 kg chicken breast and mystery food",
            "1 apple, 2 cheese slices",
            "1 apple and 4 oz of fried chicken breast",
            "1 NaN banana",
            "a" * 1001,
            None,
            1,
            [],
            {},
            "",
            " ",
            "one and a half",
            "1",
        ):
            with self.subTest(line=line):
                with self.assertRaises(ValueError):
                    estimate(line)
        with self.assertRaisesRegex(ValueError, "Item 2") as context:
            estimate("1 apple + 100 g private_user_input")
        self.assertNotIn("private_user_input", str(context.exception))

    def test_list_and_length_bounds(self):
        dozen = " + ".join(["1 apple"] * 12)
        self.assertEqual(len(estimate(dozen)), 12)
        with self.assertRaises(ValueError):
            estimate(dozen + " + 1 apple")
        self.assertEqual(estimate("1 egg".ljust(1000)), estimate("1 egg"))
        with self.assertRaises(ValueError):
            estimate("1 egg".ljust(1001))

    def test_examples_are_editable_valid_and_unique(self):
        samples = foods()
        self.assertEqual(len(samples), len(set(samples)))
        self.assertEqual(len(samples), len(_CATALOG))
        self.assertGreaterEqual(len(samples), 100)
        for text, food in zip(samples, _CATALOG, strict=True):
            with self.subTest(text=text):
                (row,) = estimate(text)
                self.assertEqual(row["source"], f"USDA FDC {food.fdc_id}")
                self.assertEqual(row["name"], food.name)
                self.assertTrue(row["serving"] and row["note"])
                self.assertIs(type(row["kcal"]), int)
                for name in ("protein", "carbs", "fat"):
                    self.assertIs(type(row[name]), float)
                    self.assertGreaterEqual(row[name], 0)
                json.dumps(row, allow_nan=False)
        samples.clear()
        self.assertTrue(foods())

    def test_all_names_and_measures_resolve_to_the_right_record(self):
        for name, food in _BY_NAME.items():
            with self.subTest(name=name):
                (row,) = estimate("100 g " + name)
                self.assertEqual(row["source"], f"USDA FDC {food.fdc_id}")
                self.assertEqual(row["kcal"], food.nutrients[0])
                for field, value in zip(
                    ("protein", "carbs", "fat"), food.nutrients[1:], strict=True
                ):
                    expected = Decimal(str(value)).quantize(Decimal(".1"), rounding=ROUND_HALF_UP)
                    self.assertEqual(row[field], float(expected))
        for food in _CATALOG:
            for portion, grams in food.grams.items():
                with self.subTest(food=food.name, portion=portion):
                    unit = "" if portion == "each" else portion + " "
                    (row,) = estimate(f"1 {unit}{food.name}")
                    (weighed,) = estimate(f"{grams} g {food.name}")
                    for field in ("kcal", "protein", "carbs", "fat", "source"):
                        self.assertEqual(row[field], weighed[field])

    def test_offline_without_files_or_sockets(self):
        with (
            patch("builtins.open", side_effect=AssertionError("unexpected disk access")),
            patch("socket.socket", side_effect=AssertionError("unexpected socket access")),
        ):
            self.assertEqual(estimate(foods()[0])[0]["kcal"], 281)


def rows_from_singles(*entries):
    return [estimate(line)[0] for line in entries]
