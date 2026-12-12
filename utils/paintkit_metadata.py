"""Normalize upstream paintkit metadata without relying on cache orientation."""

def paintkit_map(data):
    if isinstance(data, dict) and "value" in data and isinstance(data["value"], (dict, list)):
        data = data["value"]
    result = {}
    if isinstance(data, list):
        entries = ((entry.get("id"), entry.get("name")) for entry in data if isinstance(entry, dict))
    elif isinstance(data, dict):
        entries = (
            (key, value.get("name")) if isinstance(value, dict) and str(key).isdigit()
            else (value.get("id"), value.get("name")) if isinstance(value, dict)
            else (key, value) if str(key).isdigit()
            else (value, key)
            for key, value in data.items()
        )
    else:
        return result
    for raw_id, name in entries:
        try:
            number = int(str(raw_id))
        except (TypeError, ValueError):
            continue
        if number >= 0 and isinstance(name, str) and name.strip() and not name.isdigit():
            result[number] = name.strip()
    return result


def paintkit_key(name):
    return "".join(ch for ch in str(name).casefold() if ch.isalnum())
