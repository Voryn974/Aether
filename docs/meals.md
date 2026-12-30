# Meal plan

Open **Meal plan** in Aether Full. A week runs from Monday through Sunday. Use the arrows to change weeks, the date picker to jump, or **Today** to return. Four small marks on a date show which meal slots have entries. **Overview** shows all seven days and their planned calorie totals. Select any row to open that day.

## Build a week

1. Under **Planned nutrition**, select the sliders to set daily calorie, protein, carbohydrate and fat targets. These are the same optional goals used by **Nutrition**. Zero turns a target off. Overview compares planned totals with seven days of targets. Missing values and empty slots contribute zero.
2. Open **Preferences**. Enter allergy and avoidance terms in the first field and favorite ingredients in the second, separated by commas. Save up to 24 names per field. Clear both fields and save to remove the lists.
3. Choose **Build week**. Select dates, meal slots, servings and either saved recipes, starters or both. **Use recipes** rotates different dishes locally, prioritizing preferred ingredients and saved recipes. It skips recognized exclusions and slots for which there is no matching recipe. Existing meals stay in place.
4. For an optional model-generated draft, select **Use AI** instead. You can also choose **Plan with AI** directly to start on the selected date for one, three or seven days. See [model requests](#model-requests) before choosing a provider.
5. Select a day to see planned totals including existing dishes. Uncheck any suggestion you want to omit. Expand **Edit meal** to replace a recipe, change its name, correct per-serving ingredients and nutrient values or adjust preparation. The servings field scales the displayed totals. After changing ingredients, check the estimates again. **Estimate locally** lets you review matching foods before updating the values.
6. Choose **Review additions**. Inspect the dates, amounts and scaled ingredients. **Edit day** returns to the draft. The final **Add** button saves the selected dishes together and shows them on Calendar. Closing the proposal discards unsaved changes. If a slot has since filled or saved preferences changed, reopen the planner and review a fresh draft.
7. **Undo additions** on the success screen removes the whole unchanged batch. If a saved meal changed, correct or remove it individually instead. Logging a meal, creating a preparation event and adjusting pantry stock are separate actions.

Recipes and estimates are examples. This tool does not prescribe a diet or guarantee that a plan meets your daily targets. Avoidance reminders compare words in names, ingredients and preparation, including a short list of common English aliases. They can flag harmless terms or miss brands, hidden ingredients, translated names and cross-contact. **Check labels, allergens and safe preparation yourself.** Correct or leave out any flagged suggestion. Adding or editing a dish manually remains possible.

![Example meal review with editable portions and estimated nutrition by day](screenshots/full-meal-review.png)

### Model requests

Choose a local or cloud model, adjust effort where supported, and inspect **Review exact prompt**. Aether applies global response instructions. Both switches for including your saved preferences and nutrition goals start off. The request uses the open meal slots and any instructions you type. The planner does not add your pantry, recipe library or intake history. Cloud use requires a separate approval of the destination and outgoing text. No request is needed to use recipes.

An AI request can contain up to 21 open slots. For smaller models or incomplete responses, try a few meals at a time. Aether checks the returned list and uses the requested slots and dates. Model output stays in a draft until you review and confirm the additions. Saved avoidance terms are checked locally even when you leave prompt sharing off.

## Plan a meal

1. Choose **Add meal** or **Add** alongside Breakfast, Lunch, Dinner or Snack. A slot can hold several dishes.
2. Choose a recipe or enter a name. Confirm the date, meal and number of servings, including partial servings such as `0.5`.
3. Enter calories, protein, carbohydrate and fat **for one serving**. Enter each ingredient for one serving on a separate line. You can also record preparation steps and the source.
4. Optionally select **Estimate locally**. The [offline nutrition reference](nutrition.md) supports up to 12 measured ingredients at a time. Try `40 g oats` and `1 apple` on separate lines. Review each match and choose **Use estimate** to replace the per-serving nutrition and source fields. If the reference cannot match a portion, enter the values from a label instead.
5. Choose **Also save as a recipe** to reuse your dish, then **Add to plan**. The daily nutrition panel scales each estimate by the servings you plan. Values left at zero contribute nothing to totals.

Manual planning, starter recipes, local estimation and groceries work without a model. Starters with USDA FoodData Central IDs include the source IDs for their measured ingredients. Check the preparation and serving size when comparing values.

## Reuse or change the plan

- Select a dish to see ingredients and preparation. **Edit or move** changes its details, date or meal slot. The trash button asks for confirmation.
- **Repeat** copies a dish to selected dates. **Copy day** copies the day's full plan. Choose a destination week within 28 days. Review the number of additions and skips. When a matching name and meal slot already exist on a destination day, the original stays in place. A batch can include up to 64 dishes and 500 KB of details.
- **Recipes** searches names and ingredients. **New recipe** creates one from scratch. **View recipe** lets you adapt a starter or edit a saved recipe. **Add to plan** opens a copy for review. Changing a recipe leaves already-planned meals untouched.

## Manage pantry stock

Select **Pantry → Add stock**. For a recipe line such as `40 g rolled oats`, use the ingredient name `rolled oats`, quantity `200` and unit `g`. Enter a date if known. Use separate batches for different dates. Use **each** for counted ingredients. Review packaged amounts and free-form notes manually.

The earliest dated batches appear first. Filter for expired stock or dates within the next seven days. The grocery forecast can use a dated batch through the date entered, provided that date has not already passed. Undated quantities are used last. These dates are reminders. Check package and storage guidance before using food.

**Use** previews the remainder after a measured amount is consumed. **All** proposes removing the empty batch. Choose **Update stock** to apply it. The pencil changes an item or corrects its quantity, unit or date. The trash button asks before removing a batch.

## Check groceries

**Grocery list** combines the week's ingredients. Start lines with one amount, for example `1/2 cup oats`, `1.5 tbsp chia seeds` or `100 g rice`. Aether multiplies by planned servings and combines matching descriptions within each group of units. It can combine grams with kilograms and US cups with tablespoons, for example. It keeps weight, volume and counts separate. Use consistent names, including preparation. A line without a clear quantity retains its wording, with a serving count when needed.

Matching stock covers dishes in date order, using each available amount only once in that week’s forecast. For example, two planned 40 g servings and 50 g on hand leave 30 g to buy if the stock lasts through both dates. Fully covered ingredients appear below the shopping list. Each week is an independent forecast. Review actual quantities before planning another week.

The plus beside a measured line opens a stock form for review. Changing meals, logging food and marking purchases leave recorded quantities untouched.

A check belongs to that week and displayed amount. Changing a quantity can cause a fresh unchecked line to appear. **Clear checks** also clears earlier quantities for that week. Review the list before shopping, especially ranges, package sizes and free-form notes.

## Record what you ate

Planning leaves your food log unchanged. Select **Log** beside a dish in Meal plan or Calendar, review the date eaten and actual servings, then choose **Add to food log**. For a future plan, the proposed date eaten is today. **Logged** opens the existing record for review and replacement. Editing, moving or deleting a plan or its recipe leaves the actual food record intact. If the plan and the log differ when you open **Logged**, correcting the date or servings keeps the values you logged. Select **Use the meal plan’s current values** to replace them.

Open a dish and choose **Schedule prep** to review a separate event with the planned servings and ingredients. Edit the date, time and notes before choosing **Add to calendar**. Later plan changes leave that event intact.

Aether stores meals, stock and preferences with the other planner records. The standard local planner database is readable on disk. [Protected profiles](profiles.md) save planner records in the profile’s encrypted snapshot. Protect the device and backups. See [Security](../SECURITY.md) for storage and network boundaries.

## Desktop test

From a development checkout, run `python -m tests.meals_smoke` and `python -m tests.meal_week_smoke` with the [desktop dependencies](build.md). These use temporary profiles and simulated responses. Release downloads omit the tests.
