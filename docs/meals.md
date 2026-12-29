# Meal plan

Open **Meal plan** in Aether Full. A week runs from Monday through Sunday. Use the arrows to change weeks, the date picker to jump, or **Today** to return. Four small marks on a date show which meal slots have entries. **Overview** shows all seven days and their planned calorie totals. Select any row to open that day.

## Plan a meal

1. Choose **Add meal** or **Add** alongside Breakfast, Lunch, Dinner or Snack. A slot can hold several dishes.
2. Choose a recipe or enter a name. Confirm the date, meal and number of servings, including partial servings such as `0.5`.
3. Enter calories, protein, carbohydrate and fat **for one serving**. Enter each ingredient for one serving on a separate line. You can also record preparation steps and the source.
4. Optionally select **Estimate locally**. The [offline nutrition reference](nutrition.md) supports up to 12 measured ingredients at a time. Try `40 g oats` and `1 apple` on separate lines. Review each match and choose **Use estimate** to replace the per-serving nutrition and source fields. If the reference cannot match a portion, enter the values from a label instead.
5. Choose **Also save as a recipe** to reuse your dish, then **Add to plan**. The daily nutrition panel scales each estimate by the servings you plan. Values left at zero contribute nothing to totals.

Choose **Plan with AI** for a model-assisted draft. Check the selected provider and review the resulting dishes, portions and ingredients before saving. Manual planning, recipes, the local estimate and groceries work without a model. Treat model suggestions and the four included starter recipes as examples. Check ingredients, allergens, preparation and nutrition against your needs.

## Reuse or change the plan

- Select a dish to see ingredients and preparation. **Edit or move** changes its details, date or meal slot. The trash button asks for confirmation.
- **Repeat** copies a dish to selected dates. **Copy day** copies the day's full plan. Choose a destination week within 28 days. Review the number of additions and skips. When a matching name and meal slot already exist on a destination day, the original stays in place. A batch can include up to 64 dishes and 500 KB of details.
- **Recipes** searches names and ingredients. **New recipe** creates one from scratch. **View recipe** lets you adapt a starter or edit a saved recipe. **Add to plan** opens a copy for review. Changing a recipe leaves already-planned meals untouched.

## Check groceries

**Grocery list** combines the week's ingredients. Start lines with one amount, for example `1/2 cup oats`, `1.5 tbsp chia seeds` or `100 g rice`. Aether multiplies the amount by planned servings and sums identical unit and ingredient descriptions. Use consistent spelling, capitalization and units. The list keeps cups and grams separate. A line without a clear quantity retains its wording, with a serving count when needed.

A check belongs to that week and displayed amount. Changing a quantity can cause a fresh unchecked line to appear. **Clear checks** also clears earlier quantities for that week. Review the list before shopping, especially ranges, package sizes and free-form notes.

## Record what you ate

Planning leaves your food log unchanged. Select **Log** on a dish, review the date eaten and actual servings, then choose **Add to food log**. For a future plan, the proposed date eaten is today. **Logged** opens the existing record for review and replacement. Moving or deleting a plan leaves the actual food record intact.

Aether stores saved planner entries locally. The database contains readable personal information. Protect your computer account, drive and backups. See [Security](../SECURITY.md) for storage and network boundaries.

## Desktop test

From the Full source folder, run `python -m tests.meals_smoke` with the [desktop dependencies](build.md). This uses a temporary profile and tests planning, local estimation, recipe reuse, copying, duplicate prevention, grocery checks and serving-adjusted logging.
