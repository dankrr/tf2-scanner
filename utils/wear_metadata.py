"""TF2 exterior metadata. Texture wear uses five discrete one-based tiers."""

WEAR_LABELS = {
    1: "Factory New",
    2: "Minimal Wear",
    3: "Field-Tested",
    4: "Well-Worn",
    5: "Battle Scarred",
}


def wear_id_from_name(name):
    if not isinstance(name, str):
        return None
    normalized = "".join(c for c in name.casefold() if c.isalnum())
    for wear_id, label in WEAR_LABELS.items():
        if normalized == "".join(c for c in label.casefold() if c.isalnum()):
            return wear_id
    return None
