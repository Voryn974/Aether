"""A fixed grammar for small local models drafting recipes."""


def meal_schema():
    properties = {
        "name": {"type": "string", "maxLength": 100},
        **{key: {"type": "number"} for key in ("kcal", "protein", "carbs", "fat")},
        "ingredients": {
            "type": "array",
            "minItems": 1,
            "maxItems": 7,
            "items": {"type": "string", "maxLength": 100},
        },
        "instructions": {"type": "string", "maxLength": 350},
    }
    meal = {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {"items": {"type": "array", "minItems": 1, "maxItems": 21, "items": meal}},
        "required": ["items"],
        "additionalProperties": False,
    }
