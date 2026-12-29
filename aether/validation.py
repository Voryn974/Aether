"""Strict fields shared by the desktop request handlers."""


def field(obj, name, maxlen=256):
    val = obj.get(name)
    if not isinstance(val, str) or not val.strip() or len(val) > maxlen:
        raise ValueError(f"Invalid or missing {name}.")
    return val.strip()


def flag(obj, name):
    value = obj.get(name)
    if not isinstance(value, bool):
        raise ValueError(f"Expected a switch for {name}.")
    return value
