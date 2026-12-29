"""Local portions and nutrient estimates. No model, network or persistence.

USDA FoodData Central, SR Legacy (April 2018, public domain). See docs/nutrition.md
for the data fields, provenance and assumptions. Each row carries its FDC ID.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from fractions import Fraction


@dataclass(frozen=True, slots=True)
class _Food:
    fdc_id: int
    # Reported energy (kcal), protein, total carbohydrate and fat (g) per 100 g.
    nutrients: tuple[int, float, float, float]
    name: str
    example: str
    note: str
    aliases: str
    grams: dict[str, float] = field(default_factory=dict)


# Numbers in the last column are edible gram weights per named portion.
# fmt: off
_CATALOG = (
    # Frequently used portions
    _Food(
        171477, (165, 31.02, 0, 3.57), "Chicken breast", "6 oz of chicken breast",
        "Cooked boneless, skinless breast, roasted. Cups are diced.",
        "chicken breasts|cooked chicken breast|cooked chicken breasts|chicken breast "
        "cooked|roast chicken breast|roasted chicken breast|baked chicken breast|boneless "
        "skinless chicken breast|skinless boneless chicken breast|skinless chicken "
        "breast|boneless chicken breast|cooked skinless chicken breast|cooked boneless "
        "skinless chicken breast|skinless chicken breasts",
        {"cup": 140},
    ),
    _Food(
        168878, (130, 2.69, 28.17, 0.28), "White rice", "1 cup rice",
        "Cooked long-grain white rice, plain.",
        "rice|cooked rice|boiled rice|rice cooked|cooked white rice|white rice cooked|boiled "
        "white rice|long grain white rice|steamed rice|steamed white rice",
        {"cup": 158},
    ),
    _Food(
        171287, (143, 12.56, 0.72, 9.51), "Egg", "2 eggs",
        "Whole eggs by raw edible weight. Count assumes large unless specified.",
        "eggs|whole egg|whole eggs|raw egg|raw eggs|fresh egg|fresh eggs",
        {"cup": 243, "each": 50, "small": 38, "medium": 44, "large": 50, "extra large": 56, "jumbo": 63},
    ),
    _Food(
        173944, (89, 1.09, 22.84, 0.33), "Banana", "1 banana",
        "Raw and peeled. Cups are sliced.",
        "bananas|peeled banana|peeled bananas|raw banana|raw bananas",
        {"cup": 150, "each": 118, "small": 101, "medium": 118, "large": 136, "extra small": 81, "extra large": 152},
    ),
    _Food(
        173904, (379, 13.15, 67.7, 6.52), "Oats", "1/2 cup oats",
        "Dry rolled or quick oats, plain.",
        "dry oats|raw oats|uncooked oats|rolled oats|quick oats|dry oatmeal|dry rolled "
        "oats|old fashioned oats|oats dry",
        {"cup": 81},
    ),
    _Food(
        171688, (52, 0.26, 13.81, 0.17), "Apple", "1 apple",
        "Raw with skin. Cups are chopped.",
        "apples|raw apple|raw apples",
        {"cup": 125, "each": 182, "small": 149, "medium": 182, "large": 223, "extra small": 101},
    ),

    # Meat, fish and eggs
    _Food(
        171077, (120, 22.5, 0, 2.62), "Raw chicken breast", "150 g raw chicken breast",
        "Raw boneless, skinless breast.",
        "raw chicken breasts|raw skinless chicken breast|raw boneless skinless chicken "
        "breast|raw skinless boneless chicken breast|chicken breast raw|uncooked chicken "
        "breast|raw boneless chicken breast|boneless skinless chicken breast raw",
    ),
    _Food(
        171534, (151, 30.54, 0, 3.17), "Grilled chicken breast", "6 oz grilled chicken breast",
        "Grilled boneless, skinless breast.",
        "grilled chicken breasts|grilled skinless chicken breast|grilled boneless skinless "
        "chicken breast|grilled skinless boneless chicken breast|chicken breast "
        "grilled|boneless skinless grilled chicken breast",
    ),
    _Food(
        172388, (179, 24.76, 0, 8.15), "Chicken thigh", "1 chicken thigh",
        "Roasted and skinless, edible meat only.",
        "chicken thighs|roasted chicken thigh|cooked chicken thigh|baked chicken thigh|cooked "
        "chicken thighs",
        {"each": 116},
    ),
    _Food(
        173627, (121, 19.66, 0, 4.12), "Raw chicken thigh", "150 g raw chicken thigh",
        "Raw and skinless, edible meat only.",
        "raw chicken thighs",
        {"each": 149},
    ),
    _Food(
        174516, (136, 29.51, 0, 1.97), "Turkey breast", "4 oz turkey breast",
        "Roasted, meat only.",
        "roasted turkey breast|cooked turkey breast",
    ),
    _Food(
        168250, (143, 26.17, 0, 3.51), "Pork tenderloin", "4 oz pork tenderloin",
        "Roasted lean meat only.",
        "roasted pork tenderloin|cooked pork tenderloin",
    ),
    _Food(
        171794, (230, 28.45, 0, 12.04), "Lean ground beef", "4 oz lean ground beef",
        "Pan-browned crumbles, 90% lean meat.",
        "90% lean ground beef|90% ground beef|90/10 ground beef|cooked lean ground "
        "beef|cooked 90/10 ground beef|cooked 90% lean ground beef",
    ),
    _Food(
        174030, (176, 20, 0, 10), "Raw lean ground beef", "4 oz raw lean ground beef",
        "Raw, 90% lean meat.",
        "raw 90% lean ground beef|raw 90% ground beef|raw 90/10 ground beef",
    ),
    _Food(
        175168, (206, 22.1, 0, 12.35), "Salmon", "4 oz salmon",
        "Farmed Atlantic salmon, cooked with dry heat.",
        "cooked salmon|grilled salmon|baked salmon|atlantic salmon|farmed salmon|cooked "
        "atlantic salmon|salmon cooked|farmed atlantic salmon",
    ),
    _Food(
        175167, (208, 20.42, 0, 13.42), "Raw salmon", "100 g raw salmon",
        "Farmed Atlantic salmon, raw.",
        "raw atlantic salmon|raw farmed salmon|salmon raw|raw farmed atlantic salmon",
    ),
    _Food(
        171998, (182, 25.44, 0, 8.13), "Wild salmon", "4 oz wild salmon",
        "Wild Atlantic salmon, cooked with dry heat.",
        "cooked wild salmon|wild atlantic salmon|baked wild salmon|grilled wild salmon",
    ),
    _Food(
        173686, (142, 19.84, 0, 6.34), "Raw wild salmon", "100 g raw wild salmon",
        "Wild Atlantic salmon, raw.",
        "raw wild atlantic salmon",
    ),
    _Food(
        175178, (84, 20.42, 0, 0.25), "Cod", "100 g cod",
        "Cooked Pacific cod.",
        "cooked cod|pacific cod|cooked pacific cod",
    ),
    _Food(
        175180, (99, 23.98, 0.2, 0.28), "Shrimp", "3 oz shrimp",
        "Cooked, edible meat only.",
        "cooked shrimp|prawns|cooked prawns",
    ),
    _Food(
        173709, (86, 19.44, 0, 0.96), "Canned tuna", "1 can of tuna",
        "Light tuna in water, drained. A can is 165 g drained.",
        "tuna|tuna in water|canned tuna in water|light tuna|drained tuna",
        {"cup": 154, "can": 165},
    ),
    _Food(
        172183, (52, 10.9, 0.73, 0.17), "Egg white", "3 egg whites",
        "Raw. Count assumes large eggs.",
        "egg whites|raw egg white|raw egg whites",
        {"cup": 243, "each": 33, "large": 33},
    ),
    _Food(
        173424, (155, 12.58, 1.12, 10.61), "Boiled egg", "2 boiled eggs",
        "Hard-boiled and shelled. Cups are chopped.",
        "boiled eggs|hard boiled egg|hard boiled eggs|hardboiled egg|hardboiled eggs",
        {"cup": 136, "each": 50, "large": 50},
    ),
    _Food(
        172186, (143, 12.51, 0.71, 9.47), "Poached egg", "1 poached egg",
        "Poached, large.",
        "poached eggs",
        {"each": 50, "large": 50},
    ),
    _Food(
        172187, (149, 9.99, 1.61, 10.98), "Scrambled egg", "2 scrambled eggs",
        "USDA prepared scrambled eggs. Cooking fat and milk vary.",
        "scrambled eggs",
        {"cup": 220, "tbsp": 13.7, "each": 61, "large": 61},
    ),
    _Food(
        173423, (196, 13.61, 0.83, 14.84), "Fried egg", "1 fried egg",
        "USDA fried egg. Cooking fat varies.",
        "fried eggs",
        {"each": 46, "large": 46},
    ),

    # Grains, bread, soy and beans
    _Food(
        173905, (71, 2.54, 12, 1.52), "Oatmeal", "1 cup oatmeal",
        "Cooked with water, plain.",
        "cooked oatmeal|cooked oats|oat porridge|oats cooked",
        {"cup": 234, "tbsp": 14.6},
    ),
    _Food(
        168877, (365, 7.13, 79.95, 0.66), "Dry white rice", "50 g dry rice",
        "Uncooked long-grain white rice.",
        "dry rice|raw rice|uncooked rice|raw white rice|uncooked white rice|rice dry|white "
        "rice dry",
        {"cup": 185},
    ),
    _Food(
        169704, (123, 2.74, 25.58, 0.97), "Brown rice", "1 cup brown rice",
        "Cooked long-grain brown rice, plain.",
        "cooked brown rice|boiled brown rice|brown rice cooked|steamed brown rice",
        {"cup": 202},
    ),
    _Food(
        169703, (367, 7.54, 76.25, 3.2), "Dry brown rice", "50 g dry brown rice",
        "Uncooked long-grain brown rice.",
        "raw brown rice|uncooked brown rice|brown rice dry",
        {"cup": 185},
    ),
    _Food(
        168917, (120, 4.4, 21.3, 1.92), "Quinoa", "1 cup quinoa",
        "Cooked, plain.",
        "cooked quinoa|boiled quinoa|quinoa cooked",
        {"cup": 185},
    ),
    _Food(
        168874, (368, 14.12, 64.16, 6.07), "Dry quinoa", "50 g dry quinoa",
        "Uncooked.",
        "uncooked quinoa|raw quinoa",
        {"cup": 170},
    ),
    _Food(
        169737, (158, 5.8, 30.86, 0.93), "Pasta", "1 cup pasta",
        "Cooked, plain. Cups assume loose spaghetti.",
        "cooked pasta|boiled pasta|spaghetti|cooked spaghetti|pasta cooked",
        {"cup": 124},
    ),
    _Food(
        169736, (371, 13.04, 74.67, 1.51), "Dry pasta", "75 g dry pasta",
        "Uncooked. Cups assume dry spaghetti.",
        "uncooked pasta|dry spaghetti|uncooked spaghetti|pasta dry",
        {"cup": 91},
    ),
    _Food(
        172688, (252, 12.45, 42.71, 3.5), "Whole wheat bread", "2 slices of whole wheat bread",
        "Plain whole-wheat bread.",
        "wholemeal bread|wheat bread|whole grain bread",
        {"slice": 32},
    ),
    _Food(
        172689, (306, 16.27, 51.16, 4.07), "Whole wheat toast", "1 slice whole wheat toast",
        "Toasted whole-wheat bread.",
        "wholemeal toast|wheat toast|toasted whole wheat bread",
        {"slice": 25},
    ),
    _Food(
        174924, (266, 8.85, 49.42, 3.33), "White bread", "2 slices of white bread",
        "Plain white bread. Each slice is 29 g.",
        "bread",
        {"slice": 29},
    ),
    _Food(
        174925, (290, 9, 54.5, 4), "White toast", "1 slice of toast",
        "Plain toasted white bread.",
        "toast|toasted white bread",
        {"slice": 22},
    ),
    _Food(
        173241, (222, 5.7, 46.6, 2.5), "Corn tortilla", "2 corn tortillas",
        "Medium, plain corn tortillas.",
        "corn tortillas",
        {"each": 26, "medium": 26},
    ),
    _Food(
        174899, (264, 10.56, 52.38, 1.32), "Bagel", "1 bagel",
        "Plain untoasted bagel.",
        "bagels|plain bagel|plain bagels",
        {"each": 99, "mini": 26, "small": 69, "medium": 105, "large": 131},
    ),
    _Food(
        172475, (144, 17.27, 2.78, 8.72), "Firm tofu", "100 g tofu",
        "Raw, firm tofu made with calcium sulfate.",
        "tofu|raw tofu|raw firm tofu",
        {"cup": 252, "block": 324},
    ),
    _Food(
        172421, (116, 9.02, 20.13, 0.38), "Lentils", "1 cup lentils",
        "Boiled and drained.",
        "cooked lentils|boiled lentils",
        {"cup": 198, "tbsp": 12.3},
    ),
    _Food(
        173735, (132, 8.86, 23.71, 0.54), "Black beans", "1/2 cup black beans",
        "Boiled and drained.",
        "cooked black beans|boiled black beans",
        {"cup": 172},
    ),
    _Food(
        173757, (164, 8.86, 27.42, 2.59), "Chickpeas", "1/2 cup chickpeas",
        "Boiled and drained.",
        "cooked chickpeas|boiled chickpeas|garbanzo beans|cooked garbanzo beans",
        {"cup": 164},
    ),
    _Food(
        175194, (127, 8.67, 22.8, 0.5), "Kidney beans", "1/2 cup kidney beans",
        "Red, boiled and drained.",
        "red kidney beans|cooked kidney beans",
        {"cup": 177, "tbsp": 11},
    ),
    _Food(
        168411, (121, 11.91, 8.91, 5.2), "Edamame", "1/2 cup edamame",
        "Shelled, cooked from frozen.",
        "cooked edamame|shelled edamame",
        {"cup": 155},
    ),

    # Fruit and vegetables
    _Food(
        167755, (52, 1.2, 11.94, 0.65), "Raspberries", "1 cup raspberries",
        "Raw.",
        "raspberry|raw raspberries",
        {"cup": 123, "each": 1.9},
    ),
    _Food(
        167762, (32, 0.67, 7.68, 0.3), "Strawberry", "1 cup strawberries",
        "Raw. Cups are whole berries.",
        "strawberries|raw strawberries",
        {"cup": 144, "each": 12, "small": 7, "medium": 12, "large": 18, "extra large": 27},
    ),
    _Food(
        167765, (30, 0.61, 7.55, 0.15), "Watermelon", "1 cup watermelon",
        "Raw. Cups are diced.",
        "diced watermelon|raw watermelon",
        {"cup": 152, "wedge": 286},
    ),
    _Food(
        168153, (61, 1.14, 14.66, 0.52), "Kiwi", "1 kiwi",
        "Green, raw. Cups are sliced.",
        "kiwis|kiwifruit|kiwi fruit",
        {"cup": 180, "each": 69},
    ),
    _Food(
        169097, (47, 0.94, 11.75, 0.12), "Orange", "1 orange",
        "Raw, peeled. Cups are sections.",
        "oranges|raw orange",
        {"cup": 180, "each": 131, "small": 96, "medium": 131, "large": 184},
    ),
    _Food(
        169118, (57, 0.36, 15.23, 0.14), "Pear", "1 pear",
        "Raw. Cups are sliced.",
        "pears|raw pear",
        {"cup": 140, "each": 178, "small": 148, "medium": 178, "large": 230},
    ),
    _Food(
        169124, (50, 0.54, 13.12, 0.12), "Pineapple", "1 cup pineapple",
        "Raw. Cups are chunks.",
        "pineapples|pineapple chunks|raw pineapple",
        {"cup": 165, "each": 905},
    ),
    _Food(
        169910, (60, 0.82, 14.98, 0.38), "Mango", "1 cup mango",
        "Raw, edible flesh. Cups are pieces.",
        "mangoes|mangos|raw mango",
        {"cup": 165, "each": 336},
    ),
    _Food(
        169928, (39, 0.91, 9.54, 0.25), "Peach", "1 peach",
        "Raw yellow peach. Cups are sliced.",
        "peaches|raw peach",
        {"cup": 154, "each": 150, "small": 130, "medium": 150, "large": 175, "extra large": 224},
    ),
    _Food(
        171705, (160, 2, 8.53, 14.66), "Avocado", "1/2 avocado",
        "Raw, edible flesh. Cups are diced.",
        "avocados|raw avocado",
        {"cup": 150, "each": 201},
    ),
    _Food(
        171711, (57, 0.74, 14.49, 0.33), "Blueberries", "1 cup blueberries",
        "Raw.",
        "blueberry|raw blueberries",
        {"cup": 148, "each": 1.36},
    ),
    _Food(
        173946, (43, 1.39, 9.61, 0.49), "Blackberries", "1 cup blackberries",
        "Raw.",
        "raw blackberries",
        {"cup": 144},
    ),
    _Food(
        174683, (69, 0.72, 18.1, 0.16), "Grapes", "1 cup grapes",
        "Raw red or green grapes.",
        "grape|red grapes|green grapes",
        {"cup": 151, "each": 4.9},
    ),
    _Food(
        168409, (15, 0.65, 3.63, 0.11), "Cucumber", "1 cup cucumber",
        "Raw with skin. Cups are sliced.",
        "cucumbers|raw cucumber|sliced cucumber",
        {"cup": 104, "each": 301},
    ),
    _Food(
        168421, (35, 2.92, 4.42, 1.49), "Kale", "1 cup kale",
        "Raw.",
        "raw kale",
        {"cup": 21},
    ),
    _Food(
        168462, (23, 2.86, 3.63, 0.39), "Spinach", "1 cup spinach",
        "Raw leaves.",
        "raw spinach|fresh spinach",
        {"cup": 30},
    ),
    _Food(
        168463, (23, 2.97, 3.75, 0.26), "Cooked spinach", "1 cup cooked spinach",
        "Boiled and drained.",
        "boiled spinach",
        {"cup": 180},
    ),
    _Food(
        168482, (86, 1.57, 20.12, 0.05), "Raw sweet potato", "100 g raw sweet potato",
        "Raw. Cups are diced.",
        "raw sweet potatoes",
        {"cup": 133, "each": 130},
    ),
    _Food(
        168483, (90, 2.01, 20.71, 0.15), "Sweet potato", "1 sweet potato",
        "Baked in skin, flesh only.",
        "sweet potatoes|baked sweet potato|baked sweet potatoes|cooked sweet potato",
        {"cup": 200, "each": 114, "small": 60, "medium": 114, "large": 180},
    ),
    _Food(
        169141, (35, 1.89, 7.88, 0.28), "Green beans", "1 cup green beans",
        "Boiled and drained.",
        "cooked green beans|boiled green beans",
        {"cup": 125},
    ),
    _Food(
        169247, (17, 1.23, 3.29, 0.3), "Romaine", "1 cup romaine",
        "Raw romaine lettuce. Cups are shredded.",
        "romaine lettuce|cos lettuce",
        {"cup": 47, "head": 626},
    ),
    _Food(
        169251, (22, 3.09, 3.26, 0.34), "Mushrooms", "1 cup mushrooms",
        "Raw white mushrooms. Cups are sliced.",
        "mushroom|white mushrooms|raw mushrooms",
        {"cup": 70, "each": 18, "small": 10, "medium": 18, "large": 23},
    ),
    _Food(
        169291, (17, 1.21, 3.11, 0.32), "Zucchini", "1 cup zucchini",
        "Raw with skin. Cups are chopped.",
        "zucchinis|courgette|courgettes|raw zucchini",
        {"cup": 124, "each": 196, "small": 118, "medium": 196, "large": 323},
    ),
    _Food(
        169967, (35, 2.38, 7.18, 0.41), "Cooked broccoli", "1 cup cooked broccoli",
        "Boiled and drained. Cups are chopped.",
        "boiled broccoli",
        {"cup": 156},
    ),
    _Food(
        169986, (25, 1.92, 4.97, 0.28), "Cauliflower", "1 cup cauliflower",
        "Raw. Cups are chopped.",
        "raw cauliflower",
        {"cup": 107, "head": 588},
    ),
    _Food(
        169999, (96, 3.41, 20.98, 1.5), "Corn", "1 cup corn",
        "Boiled yellow sweet corn. Cups are cut kernels.",
        "sweet corn|cooked corn|boiled corn",
        {"cup": 149, "ear": 103},
    ),
    _Food(
        170000, (40, 1.1, 9.34, 0.1), "Onion", "1 onion",
        "Raw. Cups are chopped.",
        "onions|raw onion|raw onions",
        {"cup": 160, "each": 110, "small": 70, "medium": 110, "large": 150},
    ),
    _Food(
        170093, (93, 2.5, 21.15, 0.13), "Baked potato", "1 baked potato",
        "Baked with skin, no toppings.",
        "potato|potatoes|baked potatoes",
        {"each": 173, "small": 138, "medium": 173, "large": 299},
    ),
    _Food(
        170108, (26, 0.99, 6.03, 0.3), "Red bell pepper", "1 red bell pepper",
        "Raw sweet pepper. Cups are chopped.",
        "red bell peppers|red pepper|red peppers",
        {"cup": 149, "tbsp": 9.3, "each": 119, "small": 74, "medium": 119, "large": 164},
    ),
    _Food(
        170379, (34, 2.82, 6.64, 0.37), "Broccoli", "1 cup broccoli",
        "Raw. Cups are chopped.",
        "raw broccoli|fresh broccoli",
        {"cup": 91, "stalk": 151},
    ),
    _Food(
        170393, (41, 0.93, 9.58, 0.24), "Carrot", "1 carrot",
        "Raw. Cups are chopped.",
        "carrots|raw carrots|raw carrot",
        {"cup": 128, "each": 61, "small": 50, "medium": 61, "large": 72},
    ),
    _Food(
        170394, (35, 0.76, 8.22, 0.18), "Cooked carrots", "1 cup cooked carrots",
        "Boiled and drained. Cups are sliced.",
        "cooked carrot|boiled carrot|boiled carrots",
        {"cup": 156, "tbsp": 9.7, "each": 46},
    ),
    _Food(
        170420, (84, 5.36, 15.63, 0.22), "Peas", "1 cup peas",
        "Green peas, boiled and drained.",
        "green peas|cooked peas|boiled peas",
        {"cup": 160},
    ),
    _Food(
        170438, (87, 1.87, 20.13, 0.1), "Boiled potato", "1 boiled potato",
        "Boiled in skin, flesh only.",
        "boiled potatoes",
        {"cup": 156, "each": 136},
    ),
    _Food(
        170457, (18, 0.88, 3.89, 0.2), "Tomato", "1 tomato",
        "Raw red tomato. Cups are chopped.",
        "tomatoes|raw tomato|raw tomatoes",
        {"cup": 180, "each": 123, "small": 91, "medium": 123, "large": 182},
    ),

    # Dairy, nuts, seeds, spreads and sweeteners
    _Food(
        171265, (61, 3.15, 4.8, 3.25), "Whole milk", "1 cup milk",
        "Whole dairy milk, 3.25% fat.",
        "milk|full fat milk|whole dairy milk",
        {"cup": 244, "tbsp": 15},
    ),
    _Food(
        171267, (50, 3.3, 4.8, 1.98), "2% milk", "1 cup 2% milk",
        "Reduced-fat dairy milk, 2% fat.",
        "2 percent milk|reduced fat milk",
        {"cup": 244},
    ),
    _Food(
        171269, (34, 3.37, 4.96, 0.08), "Skim milk", "1 cup skim milk",
        "Nonfat dairy milk.",
        "nonfat milk|skimmed milk|fat free milk|0% milk",
        {"cup": 245},
    ),
    _Food(
        173414, (403, 22.87, 3.37, 33.31), "Cheddar", "1 oz cheddar",
        "Cheddar cheese. Cups are shredded.",
        "cheddar cheese|shredded cheddar",
        {"slice": 28, "cup": 113},
    ),
    _Food(
        170845, (299, 22.17, 2.4, 22.14), "Mozzarella", "1 oz mozzarella",
        "Whole milk mozzarella. Cups are shredded.",
        "mozzarella cheese|shredded mozzarella",
        {"slice": 28.333, "cup": 112},
    ),
    _Food(
        172182, (81, 10.45, 4.76, 2.27), "Cottage cheese", "1/2 cup cottage cheese",
        "Low-fat, 2% milk fat.",
        "2% cottage cheese|low fat cottage cheese",
        {"cup": 226},
    ),
    _Food(
        170894, (59, 10.19, 3.6, 0.39), "Greek yogurt", "170 g Greek yogurt",
        "Plain nonfat Greek yogurt. A container is 170 g.",
        "plain greek yogurt|nonfat greek yogurt|non fat greek yogurt|plain nonfat greek "
        "yogurt|0% greek yogurt|greek yoghurt|plain greek yoghurt",
        {"container": 170},
    ),
    _Food(
        171284, (61, 3.47, 4.66, 3.25), "Plain yogurt", "1 cup yogurt",
        "Plain whole milk yogurt.",
        "yogurt|yoghurt|whole milk yogurt|plain yoghurt",
        {"cup": 245},
    ),
    _Food(
        171304, (97, 9, 3.98, 5), "Whole milk Greek yogurt", "170 g whole milk Greek yogurt",
        "Plain whole milk Greek yogurt.",
        "full fat greek yogurt|whole milk greek yoghurt",
    ),
    _Food(
        173410, (717, 0.85, 0.06, 81.11), "Butter", "1 tbsp butter",
        "Salted.",
        "salted butter",
        {"cup": 227, "tbsp": 14.2, "stick": 113, "pat": 5},
    ),
    _Food(
        169414, (534, 18.29, 28.88, 42.16), "Flaxseed", "1 tbsp flaxseed",
        "Whole seeds.",
        "flaxseeds|flax seeds|flax seed|whole flaxseed",
        {"cup": 168, "tbsp": 10.3, "tsp": 3.4},
    ),
    _Food(
        170162, (553, 18.22, 30.19, 43.85), "Cashews", "1 oz cashews",
        "Raw, shelled.",
        "raw cashews|cashew nuts",
    ),
    _Food(
        170187, (654, 15.23, 13.71, 65.21), "Walnuts", "1 oz walnuts",
        "English walnuts. Cups are shelled halves.",
        "english walnuts|shelled walnuts",
        {"cup": 100},
    ),
    _Food(
        170554, (486, 16.54, 42.12, 30.74), "Chia seeds", "15 g chia seeds",
        "Dried.",
        "chia seed|chia|dried chia seeds",
    ),
    _Food(
        170567, (579, 21.15, 21.55, 49.93), "Almonds", "1 oz almonds",
        "Shelled whole almonds.",
        "almond|raw almonds|whole almonds",
        {"cup": 143, "each": 1.2},
    ),
    _Food(
        171412, (892, 0, 0, 99.06), "Coconut oil", "1 tbsp coconut oil",
        "Plain coconut oil.",
        "",
        {"cup": 218, "tbsp": 13.6, "tsp": 4.5},
    ),
    _Food(
        171413, (884, 0, 0, 100), "Olive oil", "1 tbsp olive oil",
        "Pure olive oil.",
        "extra virgin olive oil|evoo",
        {"cup": 216, "tbsp": 13.5, "tsp": 4.5},
    ),
    _Food(
        172336, (884, 0, 0, 100), "Canola oil", "1 tbsp canola oil",
        "Pure canola oil.",
        "",
        {"cup": 218, "tbsp": 14, "tsp": 4.5},
    ),
    _Food(
        172470, (598, 22.21, 22.31, 51.36), "Peanut butter", "2 tbsp peanut butter",
        "Smooth, unsalted.",
        "smooth peanut butter|creamy peanut butter|pb",
        {"cup": 258, "tbsp": 16},
    ),
    _Food(
        173806, (587, 24.35, 21.26, 49.66), "Peanuts", "1 oz peanuts",
        "Dry roasted, unsalted.",
        "peanut|dry roasted peanuts",
        {"cup": 146, "each": 1},
    ),
    _Food(
        169640, (304, 0.3, 82.4, 0), "Honey", "1 tbsp honey",
        "Plain honey.",
        "",
        {"cup": 339, "tbsp": 21},
    ),
    _Food(
        169655, (387, 0, 99.98, 0), "Sugar", "1 tsp sugar",
        "Granulated white sugar.",
        "white sugar|granulated sugar",
        {"cup": 200, "tsp": 4.2},
    ),
    _Food(
        169661, (260, 0.04, 67.04, 0.06), "Maple syrup", "1 tbsp maple syrup",
        "Pure maple syrup.",
        "pure maple syrup",
        {"cup": 315, "tbsp": 20},
    ),

    # Drinks
    _Food(
        174832, (15, 0.4, 1.31, 0.96), "Almond milk", "1 cup almond milk",
        "Unsweetened, shelf stable.",
        "unsweetened almond milk",
        {"cup": 262},
    ),
    _Food(
        169098, (45, 0.7, 10.4, 0.2), "Orange juice", "1 cup orange juice",
        "Fresh, unsweetened.",
        "fresh orange juice|oj",
        {"cup": 248},
    ),
    _Food(
        171890, (1, 0.12, 0, 0.02), "Black coffee", "1 cup coffee",
        "Brewed, no milk or sweetener.",
        "coffee|brewed coffee|plain coffee",
        {"cup": 237},
    ),
    _Food(
        173227, (1, 0, 0.3, 0), "Black tea", "1 cup tea",
        "Brewed, no milk or sweetener.",
        "tea|plain tea|brewed tea",
        {"cup": 237},
    ),
    _Food(
        173647, (0, 0, 0, 0), "Water", "250 ml water",
        "Plain drinking water.",
        "tap water|drinking water",
        {"cup": 237, "ml": 1},
    ),
)
# fmt: on


def _index() -> dict[str, _Food]:
    result = {}
    for food in _CATALOG:
        for name in [food.name.lower(), *food.aliases.split("|")]:
            if name:
                if name in result:
                    raise RuntimeError("Duplicate food name in the local catalog.")
                result[name] = food
    return result


_BY_NAME = _index()
_MASS = {"g": 1, "kg": 1000, "oz": 28.349523125, "lb": 453.59237}
_VOLUME = {"cup": 1, "fl oz": 8, "tbsp": 16, "tsp": 48, "ml": 236.5882365}
_UNITS = {
    "g": "g gm gram grams gramme grammes",
    "kg": "kg kgs kilogram kilograms",
    "oz": "oz ounce ounces",
    "lb": "lb lbs pound pounds",
    "cup": "cup cups",
    "fl oz": "floz",
    "ml": "ml milliliter milliliters millilitre millilitres",
    "l": "l liter liters litre litres",
    "tbsp": "tbsp tbs tbsps tablespoon tablespoons",
    "tsp": "tsp tsps teaspoon teaspoons",
    "slice": "slice slices",
    "can": "can cans",
    "container": "container containers",
    "head": "head heads",
    "block": "block blocks",
    "wedge": "wedge wedges",
    "ear": "ear ears",
    "stalk": "stalk stalks",
    "stick": "stick sticks",
    "pat": "pat pats",
}
_SIZES = ("mini", "small", "medium", "large", "jumbo", "extra small", "extra large")
_UNIT_NAMES = {alias: key for key, names in _UNITS.items() for alias in names.split()}
_UNIT_NAMES.update({size: size for size in _SIZES})
_WORDS = {
    "a": "1",
    "an": "1",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "ten": "10",
    "eleven": "11",
    "twelve": "12",
    "half": "1/2",
    "quarter": "1/4",
}
_FRACTIONS = str.maketrans(
    {
        "½": " 1/2",
        "¼": " 1/4",
        "¾": " 3/4",
        "⅓": " 1/3",
        "⅔": " 2/3",
        "⅛": " 1/8",
        "⅜": " 3/8",
        "⅝": " 5/8",
        "⅞": " 7/8",
        "⁄": "/",
    }
)
_AMOUNT = re.compile(
    r"(?:(?:[0-9]{1,5} )?[0-9]{1,3}/[0-9]{1,3}|[0-9]{1,5}(?:\.[0-9]{1,4})?|\.[0-9]{1,4}) "
)
_PREFIX = re.compile(
    r"^(?:(?:i )?(?:just )?(?:ate|had|drank)|i(?:'ve| have) (?:just )?(?:eaten|had)|"
    r"(?:please )?(?:add|log|track))\b[ :]*"
)
_SLOTS = r"(?:breakfast|lunch|dinner|snack)"
_SPLIT = re.compile(r",\s*and\b|\band\b|\bplus\b|[,+;&]|\n+")
_MIXED_HALF = re.compile(
    r"\b([0-9]+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve) and (?:one |a )?half\b"
)


def foods() -> list[str]:
    """Return editable examples, with common portions first."""
    return [food.example for food in _CATALOG]


def _amount(text: str) -> tuple[Fraction, str, str]:
    text = re.sub(r"^(?:a|one) (?=(?:half|quarter) )", "", text)
    word, _, rest = text.partition(" ")
    if word in _WORDS:
        text = _WORDS[word] + " " + rest
    match = _AMOUNT.match(text)
    if not match:
        raise ValueError("Give a quantity first, such as 6 oz chicken breast or 2 eggs.")
    raw = match[0].strip()
    try:
        parts = [Fraction(value) for value in raw.split()]
    except ZeroDivisionError:
        raise ValueError("Use a nonzero denominator in a fraction.") from None
    if len(parts) == 2 and not 0 < parts[1] < 1:
        raise ValueError("Use a mixed number such as 1 1/2.")
    quantity = sum(parts, Fraction(0))
    if quantity <= 0:
        raise ValueError("Enter a quantity greater than zero.")
    label = text[match.end() :]
    # For example, half an apple or half of a cup of rice.
    if "/" in raw or quantity < 1:
        label = re.sub(r"^(?:of )?(?:an? )?", "", label)
    return quantity, raw, label


def _match(label: str) -> tuple[_Food, str]:
    unit = "each"
    if label not in _BY_NAME:
        label = re.sub(r"^(?:fl|fluid) (?:oz|ounces?) ", "floz ", label)
        token, _, rest = label.partition(" ")
        if token == "extra":
            size, _, rest = rest.partition(" ")
            token += " " + size
        if token in _UNIT_NAMES:
            unit = _UNIT_NAMES[token]
            label = rest.removeprefix("of ")
    if label not in _BY_NAME:
        if label in {"chicken", "beef", "fish", "meat", "cheese", "beans", "fruit"}:
            raise ValueError("Name a specific type or cut from the list, such as chicken breast.")
        raise ValueError("Choose a listed food and portion, or enter its label values manually.")
    return _BY_NAME[label], unit


def _weight(food: _Food, unit: str) -> Fraction:
    if unit in _MASS:
        return Fraction(str(_MASS[unit]))
    if unit in food.grams:
        return Fraction(str(food.grams[unit]))
    if unit == "tsp" and "tbsp" in food.grams:
        return _weight(food, "tbsp") / 3
    if unit in _VOLUME and "cup" in food.grams:
        return _weight(food, "cup") / Fraction(str(_VOLUME[unit]))
    if unit == "each":
        raise ValueError(f"Specify a weight or measured portion, such as {food.example}.")
    raise ValueError(f"That portion is unavailable. Try {food.example} or use grams.")


def _serving(food: _Food, raw: str, unit: str, amount: Fraction, grams: Fraction) -> str:
    weight = f"{float(grams):.2f}".rstrip("0").rstrip(".") + " g"
    if unit == "g":
        return weight
    if unit == "each":
        for size in _SIZES:
            if food.grams.get(size) == food.grams["each"]:
                unit = size
                break
        else:
            return f"{raw} × {food.grams['each']} g ({weight})" if amount != 1 else weight
    if (
        amount > 1
        and unit not in _SIZES
        and unit not in _MASS
        and unit not in ("fl oz", "ml", "l", "tbsp", "tsp")
    ):
        unit += "s"
    return f"{raw} {unit} ({weight})"


def _item(line: str) -> dict:
    # Accept “ate 3 oz salmon and drank two cups of water” as two measured items.
    line = _PREFIX.sub("", line)
    if line.startswith(("water ", "water:")):
        line = line[5:].lstrip(": ") + " water"
    amount, raw, label = _amount(line)
    food, unit = _match(label)
    hydration = {}
    if food.fdc_id == 173647:
        # Drinking water is a volume. Keep the nutrient row for recipe calculations
        # and include integer ml so intake can go straight to the hydration log.
        if unit == "oz":
            unit = "fl oz"
        if unit == "l":
            grams = amount * 1000
        elif unit in _VOLUME:
            grams = amount * Fraction(str(_VOLUME["ml"])) / Fraction(str(_VOLUME[unit]))
        else:
            grams = amount * _weight(food, unit)
        volume = int(grams + Fraction(1, 2))
        if not 1 <= volume <= 10000:
            raise ValueError("Choose between 1 and 10,000 ml of water.")
        hydration["waterMl"] = volume
    else:
        grams = amount * _weight(food, unit)
        if not Fraction(1, 10) <= grams <= 5000:
            raise ValueError("Use a portion between 0.1 g and 5 kg per food.")
    # Work from unrounded edible weight. Round half up once, per displayed item.
    energy, protein, carbs, fat = food.nutrients

    def macro(value):
        return int(Fraction(str(value)) * grams / 10 + Fraction(1, 2)) / 10

    return {
        "name": food.name,
        "serving": _serving(food, raw, unit, amount, grams),
        "kcal": int(energy * grams / 100 + Fraction(1, 2)),
        "protein": macro(protein),
        "carbs": macro(carbs),
        "fat": macro(fat),
        "source": f"USDA FDC {food.fdc_id}",
        "note": food.note,
        **hydration,
    }


def estimate(text: str) -> list[dict]:
    """Estimate each named portion in order, or reject the whole description."""
    if not isinstance(text, str) or len(text) > 1000 or not text.strip():
        raise ValueError("Describe your portions in 1 to 1,000 characters.")
    text = text.lower().strip().translate(_FRACTIONS).replace("’", "'")
    text = text.rstrip(".!").strip()
    text = re.sub(rf"^(?:for )?{_SLOTS}[:,] +", "", text)
    text = re.sub(rf" for (?:a )?{_SLOTS}$", "", text)
    text = _MIXED_HALF.sub(r"\1 1/2", text)
    text = re.sub(r"(?<=[0-9])(?=[a-z])|(?<=[a-z0-9])-(?=[a-z])|(?<=[0-9])-(?=[0-9]+/)", " ", text)
    text = re.sub(r"(?<=[a-z])\.(?=\s|$)", "", text)
    lines = _SPLIT.split(text)
    if len(lines) > 12 or any(not line.strip() for line in lines):
        raise ValueError("Give 1 to 12 portions separated by ‘and’ or ‘+’.")
    results = []
    for i, line in enumerate(lines, 1):
        try:
            results.append(_item(" ".join(line.split())))
        except ValueError as exc:
            if len(lines) == 1:
                raise
            raise ValueError(f"Item {i} — {exc}") from None
    return results
