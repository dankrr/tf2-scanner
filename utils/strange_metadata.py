"""Local TF2 score-type labels and cache normalization.

User-applied Strange Parts use score-type IDs, not tool item defindexes.
Reference: https://docs.rs/tf2-enum/latest/tf2_enum/enum.StrangePart.html
"""
import json
import re

PART_NAMES = {
    10: "Scouts Killed", 11: "Snipers Killed", 12: "Soldiers Killed",
    13: "Demomen Killed", 14: "Heavies Killed", 15: "Pyros Killed",
    16: "Spies Killed", 17: "Engineers Killed", 18: "Medics Killed",
    19: "Buildings Destroyed", 20: "Projectiles Reflected", 21: "Headshot Kills",
    22: "Airborne Enemy Kills", 23: "Gib Kills", 27: "Kills Under a Full Moon",
    28: "Dominations", 30: "Revenges", 31: "Posthumous Kills",
    32: "Teammates Extinguished", 33: "Critical Kills",
    34: "Kills While Explosive-Jumping", 36: "Sappers Removed",
    37: "Cloaked Spies Killed", 38: "Medics Killed That Have Full ÜberCharge",
    39: "Robots Destroyed", 40: "Giant Robots Destroyed",
    44: "Kills While Low Health", 45: "Kills During Halloween",
    46: "Robots Killed During Halloween", 47: "Defender Kills",
    48: "Submerged Enemy Kills", 49: "Kills While Invuln ÜberCharged",
    61: "Tanks Destroyed", 62: "Long-Distance Kills",
    67: "Kills During Victory Time", 68: "Robot Scouts Destroyed",
    74: "Robot Spies Destroyed", 77: "Taunt Kills",
    78: "Unusual-Wearing Player Kills", 79: "Burning Player Kills",
    80: "Killstreaks Ended", 81: "Freezecam Taunt Appearances",
    82: "Damage Dealt", 83: "Fires Survived", 84: "Allied Healing Done",
    85: "Point Blank Kills", 87: "Kills", 88: "Full Health Kills",
    89: "Taunting Player Kills", 93: "Not Crit nor MiniCrit Kills",
    94: "Player Hits", 95: "Assists",
}
BASE_SCORE_NAMES = {0: "Kills", 1: "Übers", 2: "Kill Assists", 64: "Points Scored"}


def _score_id(raw):
    match = re.fullmatch(r"(?:sp)?([0-9]{1,4})", str(raw), re.I)
    return int(match.group(1)) if match else None


def normalize_part_names(data):
    """Accept name-to-spID, ID-to-name and structured local schema payloads."""
    if isinstance(data, dict) and isinstance(data.get("value"), (dict, list)):
        data = data["value"]
    if isinstance(data, dict):
        entries = data.items()
    elif isinstance(data, list):
        entries = ((None, value) for value in data)
    else:
        return {}
    result = {}
    for key, value in entries:
        if isinstance(value, dict):
            idx = _score_id(value.get("score_type", value.get("id", key)))
            name = value.get("name") or value.get("type_name")
            if not name and _score_id(key) is None:
                name = key
        elif _score_id(key) is not None:
            idx, name = _score_id(key), value
        else:
            idx, name = _score_id(value), key
        if idx is None or not isinstance(name, str):
            continue
        name = re.sub(r"^Strange Part:\s*", "", name.strip(), flags=re.I)
        if name and _score_id(name) is None:
            result[str(idx)] = name
    return result


def load_part_names(*paths):
    names = {}
    for path in paths:
        try:
            names.update(normalize_part_names(json.loads(path.read_text(encoding="utf-8"))))
        except (OSError, ValueError, TypeError):
            continue
    return names
