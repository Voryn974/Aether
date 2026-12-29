# Reading a nutrition label

Aether Full can turn English nutrition label text into a draft. The parser uses the text from local optical character recognition (OCR) or a pasted label. It runs without network access, credentials or a language model. It does not save text, images or food entries.

## Getting a reliable draft

1. Include the serving size, column headings, calories or energy, total fat, total carbohydrate and protein. For a photo, keep the label flat, straight and evenly lit.
2. If a table has several columns, crop to one column with its heading or paste just that column. Keep each nutrient on its own line, including units. Preserve the difference between **per serving** and **per 100 g** or **per 100 ml**.
3. Compare each field to the package before logging it. Check decimal points, zeros, serving sizes, percentages and whether the portion refers to a prepared or dry food. Correct the text and retry or enter unclear values manually.

For example, this short label describes one portion.

```text
4 servings per container
Serving size 1 bar (40 g)
Calories 160
Total Fat 6g 8%
Saturated Fat 2g 10%
Total Carbohydrate 22g 8%
Total Sugars 5g
Protein 4g
```

The draft contains 160 kcal, 6 g of fat, 22 g of carbohydrate and 4 g of protein for one bar. The package contains four servings. The parser does not multiply the values by four.

## Reading rules and limits

- US **Calories** and explicit **kcal** are accepted. Decimal calories round to a whole number. Kilojoules alone leave the calorie field blank. A clearly ordered kJ/kcal pair can supply its kcal value.
- Macronutrients use grams. Daily percentages, sugars, fibre, saturated fat and trans fat cannot supply missing totals. The parser never estimates a total from its components.
- For clearly labelled dual columns, the parser prefers the serving column. The number of values in each row must match the column count. Inconsistent rows, conflicting readings and limits such as `<1 g` stay blank. Printed zeros are retained.
- A single **per 100 g** or **per 100 ml** heading sets the reference amount. A serving-size statement elsewhere on that label does not rescale the nutrients. Without a reference heading the default is a serving, and an unknown portion needs confirmation.
- Common OCR substitutions in words and mixed digit strings may be corrected with a warning. Letter-only guesses, complex layouts, clipped headings and unusual units may require manual entry. A clean-looking draft can still contain recognition errors.

## Implementation

`aether.label_parser.parse_label(text)` accepts up to 16,000 characters. The returned dictionary includes the display portion in `serving`, the optional number of servings per package in `servings`, the reference in `basis` (`serving`, `100g` or `100ml`), plus `kcal`, `protein`, `carbs`, `fat` and a list of `warnings`. Missing nutrient values are `None`. The UI should keep these fields empty until reviewed. An unknown portion uses an empty string. Oversized or non-text input raises `ValueError`.

Run `python -m unittest tests.test_label_parser` to check the parser independently of the OCR engine.
