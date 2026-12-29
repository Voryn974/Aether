"""Nutrition label draft extraction. All fixtures are synthetic text."""

import json
import unittest

from aether.label_parser import parse_label

US = """Nutrition Facts
About 8 servings per container
Serving size 2/3 cup (55 g)
Amount per serving
Calories 230
% Daily Value*
Total Fat 8g 10%
Saturated Fat 1g 5%
Trans Fat 0g
Cholesterol 0mg 0%
Sodium 160mg 7%
Total Carbohydrate 37g 13%
Dietary Fiber 4g 14%
Total Sugars 12g
Includes 10g Added Sugars 20%
Protein 3g
*Percent daily values are based on a 2,000 calorie diet.
"""

UK = """Nutrition information
Typical values per 100g per portion (30g)
Energy 1600 kJ / 380 kcal 480 kJ / 114 kcal
Fat 9.0g 2.7g
of which saturates 2g 0.6g
Carbohydrates 67g 20g
of which sugars 11g 3g
Fibre 6g 1.8g
Protein 8g 2.4g
Salt 0.04g 0.01g
Reference intake of an average adult (8400 kJ / 2000 kcal)
"""


def nutrients(text):
    row = parse_label(text)
    return tuple(row[name] for name in ("kcal", "protein", "carbs", "fat"))


class LabelTests(unittest.TestCase):
    def test_us_single_column(self):
        actual = parse_label(US)
        self.assertEqual(
            actual,
            {
                "serving": "2/3 cup (55 g)",
                "servings": 8,
                "basis": "serving",
                "kcal": 230,
                "protein": 3,
                "carbs": 37,
                "fat": 8,
                "warnings": [],
            },
        )
        self.assertIs(type(actual["kcal"]), int)
        self.assertEqual(json.loads(json.dumps(actual, allow_nan=False)), actual)

    def test_serving_measure_and_count(self):
        for line, n in [
            ("Servings per container: About 2.5", 2.5),
            ("Servings per pack\n4", 4),
            ("3\nportions per box", 3),
            ("Contains 6 portions", 6),
            ("2½ servings per bag", 2.5),
            ("Servings per container: unknown", None),
            ("1/0 servings per package", None),
        ]:
            with self.subTest(line=line):
                row = parse_label(line + "\nServing size\n1½ cups (210 g)\nCalories 120")
                self.assertEqual(
                    (row["serving"], row["servings"], row["kcal"]), ("1 1/2 cups (210 g)", n, 120)
                )

    def test_uk_dual_columns(self):
        row = parse_label(UK)
        self.assertEqual(nutrients(UK), (114, 2.4, 20, 2.7))
        self.assertEqual((row["serving"], row["basis"]), ("30g", "serving"))
        self.assertTrue(any("columns" in x for x in row["warnings"]))
        # Broken OCR may drop a value from just one row. Do not shift columns.
        self.assertEqual(nutrients(UK.replace("8g 2.4g", "8g")), (114, None, 20, 2.7))

    def test_serving_first(self):
        self.assertEqual(
            nutrients(
                "Per serving Per container\nCalories 120 360\nFat 4g 12g\nCarbs 15g 45g\nProtein 6g 18g"
            ),
            (120, 6, 15, 4),
        )
        self.assertEqual(
            nutrients("Per 40g Per 100g\nEnergy 620kJ 1550kJ\n148kcal 370kcal\nFat 1g 2.5g"),
            (148, None, None, 1),
        )

    def test_uk_single_column(self):
        label = """Typical values 100 ml
Energy: 222 kJ / 53 kcal
Fat 2,4g
- of which saturates 1.5g
Carbohydrate 5,2g
- of which sugars 4.9g
Protein 3.5g
Salt 0.1g"""
        self.assertEqual(nutrients(label), (53, 3.5, 5.2, 2.4))
        self.assertEqual(parse_label(label)["basis"], "100ml")
        self.assertEqual(parse_label(label)["serving"], "100 ml")
        label = """Per 100g
Energy (kJ/kcal) 1445/340
Fat (g) 0,5
Carbohydrate (g) 65
Protein (g) 16,2"""
        self.assertEqual(nutrients(label), (340, 16.2, 65, 0.5))
        self.assertEqual(parse_label(label)["serving"], "100 g")
        self.assertEqual(parse_label(label)["basis"], "100g")

    def test_declared_zeros_and_limits(self):
        self.assertEqual(nutrients("Calories 0\nFat 0 g\nProtein 0g\nCarbs 0g"), (0, 0, 0, 0))
        for limit in ("< 1 g", "≤0.5g", "less than 1g", "trace", "-2g", "1–3g", "up to 2g", "½ g"):
            with self.subTest(limit=limit):
                self.assertIsNone(parse_label("Protein " + limit)["protein"])
        self.assertIsNone(parse_label("Calories <5")["kcal"])

    def test_misleading_subitems(self):
        for text in (
            "Calories from Fat 60",
            "Saturated Fat 3g",
            "Saturated\nFat 3g",
            "Monounsaturated Fat 2g",
            "poly-unsaturated fat 1g",
            "Trans Fat 0g",
            "Sat. Fat 4 g",
            "Dietary fiber 8g",
            "Sugars 12g",
            "Net carbs 8g",
            "Includes 3g Added Sugars",
            "2,000 calories a day",
            "Vitamin C 12 mg",
            "Protein 3%",
            "Carbs 50mg",
            "Fat 55%",
            "Energy 800 kJ",
        ):
            with self.subTest(text=text):
                self.assertEqual(nutrients(text), (None,) * 4)
        self.assertEqual(
            nutrients("Fat 4g\nTotal Fat 8g\nTotal Carbs 19g\nCarbs 33g"), (None, None, 19, 8)
        )

    def test_kcal_energy_units(self):
        for line in (
            "Energy 400kJ/96kcal",
            "96 kcal",
            "kcal 96",
            "96 Calories",
            "Calories: 96",
            "Calories 96 Calories from fat 10",
            "Energy 400 kJ\n96 kcal",
            "Energy (kcal/kJ) 96 / 400",
            "Energy 400/96 kJ/kcal",
        ):
            with self.subTest(line=line):
                self.assertEqual(parse_label(line)["kcal"], 96)
        self.assertEqual(parse_label("Calories 1,200")["kcal"], 1200)
        self.assertEqual(parse_label("Energy 32.5 kcal")["kcal"], 33)
        self.assertTrue(any("kilojoules" in x for x in parse_label("Energy 560kJ")["warnings"]))
        self.assertIsNone(parse_label("Energy 560")["kcal"])

    def test_bounded_ocr_repairs(self):
        label = "CaIories 2OO\nTotaI Fat 1Og15%\nT0tal Carb0hydrate 5.5g 2%\nProte1n l0g"
        self.assertEqual(nutrients(label), (200, 10, 5.5, 10))
        self.assertTrue(any("OCR" in x for x in parse_label(label)["warnings"]))
        self.assertEqual(nutrients("Calories O\nFat Og\nProtein Ig"), (None,) * 4)

    def test_pasted_or_wrapped_rows(self):
        self.assertEqual(
            nutrients("Calories 230, Total Fat 8g, Total Carbs 37g, Protein 3g"), (230, 3, 37, 8)
        )
        self.assertEqual(
            nutrients("Calories\n230\nTotal Fat\n8g\nCarbs\n37 g\nProtein\n3 grams"),
            (230, 3, 37, 8),
        )

    def test_unclear_columns_and_conflicts(self):
        for text in (
            "Calories 150 190\nProtein 3g 7g",
            "Calories 20\nCalories 200",
            "Per 100g\nCalories 20\nPer serving\nProtein 4g",
            "Per container\nCalories 85",
            "Per 100ml per 100g\nProtein 2g 3g",
            "Per 25g Per 60g\nFat 1g 2g",
        ):
            with self.subTest(text=text):
                self.assertEqual(nutrients(text), (None,) * 4)
                self.assertTrue(parse_label(text)["warnings"])
        self.assertEqual(parse_label("Calories 140\nCalories 140")["kcal"], 140)
        self.assertEqual(nutrients("Per 100g\nProtein 1200g\nEnergy 5000 kcal"), (None,) * 4)

    def test_empty_unknown_and_malformed_text(self):
        for text in (
            "",
            "\n",
            "Not a label",
            "Fat 1,234,5g",
            "Fat " + "9" * 15000 + " g",
            "Serving Size <script>",
            "<script>code</script>",
            "." * 16000,
        ):
            with self.subTest(length=len(text)):
                self.assertEqual(nutrients(text), (None,) * 4)
                draft = parse_label(text)
                self.assertEqual(draft["serving"], "")
                self.assertTrue(draft["warnings"])
                self.assertNotIn("<script>", json.dumps(draft))
        for bad in (None, 42, b"invalid", "a" * 16001):
            with self.assertRaises(ValueError):
                parse_label(bad)


if __name__ == "__main__":
    unittest.main()
