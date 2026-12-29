# Estimating a meal offline

Choose a food example, then edit the amount or type a short description. Review the serving, preparation and nutrient values before logging. The built-in estimator uses local arithmetic and 109 food records. It needs no model, account or internet connection. Calculating an estimate does not save a meal. Logging the result creates a planner entry.

Try any of these descriptions.

- `6 oz of chicken breast`
- `I ate 2 eggs and half a banana`
- `1/2 cup oats + 1 apple + 2 tbsp peanut butter`
- `1½ cups cooked rice and 100 g tofu`

Supply a quantity for every food. Use kilograms, grams, ounces by weight or pounds. For foods with a measured household portion, you can also use cups, tablespoons, teaspoons, fluid ounces, milliliters or item counts. A slice of bread, a medium apple and a large egg each have their own edible weight. The sample list shows a supported portion for each record.

A description can contain up to 12 foods and 1,000 characters. Each portion must weigh between 0.1 g and 5 kg. If any food, portion or preparation is unknown, the estimator asks for clarification and returns no partial meal. For a brand, recipe or missing item, use the package label or enter the ingredients separately.

## How to read a result

`6 oz of chicken breast` defaults to cooked, roasted, skinless and boneless meat. The result shows 170.1 g, approximately **281 kcal, 52.8 g protein, 0 g carbohydrate and 6.1 g fat**. The source is USDA FoodData Central (FDC) 171477. At the same weight, `raw chicken breast` uses FDC 171077 and gives 204 kcal. `Grilled chicken breast` uses FDC 171534 and gives 257 kcal. Use the description that matches when you weighed the food.

Plain rice defaults to cooked long-grain white rice. Specify dry rice if weighed before cooking. Oats default to dry rolled or quick oats, and oatmeal means cooked with water. Whole eggs default to raw edible weight, with large eggs as the count default. Preparation details and the source ID travel with each result. Oil, sauces, toppings and drinks need their own amounts.

These are reference estimates. Water loss, brand, cut, recipe, cup packing and portion size can change the values substantially. Weighing the edible portion and checking the label are useful when precision matters. The app does not infer allergies, set intake targets or prescribe a diet.

## Data and calculations

The numeric records come from the U.S. Department of Agriculture, Agricultural Research Service, Beltsville Human Nutrition Research Center, [FoodData Central](https://fdc.nal.usda.gov/), consulted December 29, 2026. USDA publishes the data in the public domain under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). Aether uses the final April 2018 [Standard Reference Legacy release](https://fdc.nal.usda.gov/data-documentation/), with selected records from the [official CSV download](https://fdc.nal.usda.gov/download-datasets/). The catalog is fixed for this version.

To check a record, look up its FDC ID in FoodData Central or in the [SR Legacy archive](https://fdc.nal.usda.gov/fdc-datasets/FoodData_Central_sr_legacy_food_csv_2018-04.zip). Match `fdc_id` across these tables.

| Table | What to look for |
| --- | --- |
| `food.csv` | Food description and preparation |
| `food_nutrient.csv` | Nutrient IDs 1008 (energy in kcal), 1003 (protein), 1005 (total carbohydrate by difference), 1004 (total fat). Each amount is per 100 g. |
| `food_portion.csv` | The selected serving description and edible weight. Divide `gram_weight` by `amount` to get one portion. |

Aether scales each USDA nutrient by the unrounded edible weight divided by 100. It rounds once per item, to whole kilocalories and tenths of a gram. It uses USDA's reported energy directly. Displayed macronutrients may yield a different total if you multiply by standard energy factors.

US customary weights and volumes follow [NIST conversions](https://www.nist.gov/system/files/documents/2023/02/09/2023%20NIST%20Handbook%20130_1.pdf#page=109). One pound is 16 ounces or 453.59237 g. One cup is 8 fluid ounces, approximately 236.59 mL. When USDA gives a specific spoon weight, Aether uses that value. Otherwise it estimates from the food's cup weight, using 16 tablespoons or 48 teaspoons per cup. A teaspoon can also be estimated from a third of the listed tablespoon. The estimate uses the preparation in the note, such as chopped vegetables or sliced fruit.

The reference CSV archive used for verification had SHA-256 `b80817294b8850530aaedf2e515c02593b1824f763a0ff356e5c2081643e6fd0`. All 436 nutrient values and 218 selected portion weights were checked against the archive during development. Run `python -m unittest tests.test_nutrition` to check units, examples, aliases, invalid input and local-only behavior.
