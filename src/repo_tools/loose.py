"""JSON and TOML whose shape nothing checks, such as a project's manifests and lock files, read as
typed values. Code that reads one asks for each part as the type it needs it to be, and a part
that isn't that type reads as empty, so a manifest in an unexpected shape counts as saying
nothing, rather than failing.
"""

import msgspec


def json_value(text: str | bytes) -> object:
    """The value the JSON text holds. Raises ValueError when it isn't JSON."""
    return msgspec.json.decode(text, type=object)


def toml_table(text: str) -> dict[str, object]:
    """The table the TOML text holds. Raises ValueError when it isn't TOML."""
    return msgspec.toml.decode(text, type=dict[str, object])


def table(value: object) -> dict[str, object]:
    """The value, when it's a table, else an empty one."""
    found = as_table(value)
    return {} if found is None else found


def as_table(value: object) -> dict[str, object] | None:
    """The value, when it's a table, else None."""
    try:
        return msgspec.convert(value, type=dict[str, object])
    except msgspec.ValidationError:
        return None


def as_strings(value: object) -> list[str] | None:
    """The value, when it's an array of strings, else None."""
    try:
        return msgspec.convert(value, type=list[str])
    except msgspec.ValidationError:
        return None


def array(value: object) -> list[object]:
    """The value, when it's an array, else an empty one."""
    try:
        return msgspec.convert(value, type=list[object])
    except msgspec.ValidationError:
        return []


def dig(value: object, *keys: str) -> object:
    """The value at keys in nested tables, or None where one isn't there or isn't a table."""
    for key in keys:
        value = table(value).get(key)
    return value
