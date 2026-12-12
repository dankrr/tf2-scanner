"""Normalize the real AutoBot grade API envelopes and legacy cache shapes."""
import re

GRADES = ("Civilian Grade", "Freelance Grade", "Mercenary Grade",
          "Commando Grade", "Assassin Grade", "Elite Grade")


def unwrap_grades(data):
    for _ in range(3):
        if not isinstance(data, dict):
            break
        if data.get("success") is False:
            return {}
        inner = data.get("items", data.get("value"))
        if not isinstance(inner, (dict, list)):
            break
        data = inner
    return data


def grade_by_defindex(data):
    raw = unwrap_grades(data)
    if isinstance(raw, dict):
        entries = raw.items()
    elif isinstance(raw, list):
        entries = ((None, entry) for entry in raw)
    else:
        return {}
    out = {}
    for key, value in entries:
        if isinstance(value, dict):
            idx = value.get("defindex", value.get("id", key))
            grade = value.get("grade") or value.get("name") or value.get("value")
        else:
            idx, grade = key, value
        if str(idx).isdigit() and isinstance(grade, str) and grade.strip():
            out[int(idx)] = grade.strip()
    return out


def collection_paintkit_grades(data):
    """v1 is grade -> internal item name -> defindex.

    Paintkit N is the identity used by the collection definitions, not the
    defindex of the weapon on which a paintkit was redeemed.
    """
    raw = unwrap_grades(data)
    if not isinstance(raw, dict):
        return {}
    out, conflicts = {}, set()
    for label, members in raw.items():
        grade = next((g for g in GRADES if g.casefold() == str(label).strip().casefold()), None)
        if not grade or not isinstance(members, dict):
            continue
        for name in members:
            match = re.fullmatch(r"Paintkit\s+(\d+)", str(name).strip(), re.I)
            if not match:
                continue
            idx = int(match.group(1))
            if idx in out and out[idx] != grade:
                conflicts.add(idx)
            out[idx] = grade
    return {idx: grade for idx, grade in out.items() if idx not in conflicts}
