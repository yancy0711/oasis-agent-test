"""Display names for places and administrative units."""

import re
import unicodedata

from anyascii import anyascii
from pypinyin import lazy_pinyin


def latin_place_name(local: str, *alternatives: object, mandarin: bool = False) -> str | None:
    """Prefer a published Latin name, then generate a readable offline fallback."""
    local = local.strip()
    for alternative in alternatives:
        if isinstance(alternative, str):
            name = alternative.strip()
            if name and name.casefold() != local.casefold() and any(
                unicodedata.name(char, "").startswith("LATIN ") for char in name
            ) and all(
                not char.isalpha() or unicodedata.name(char, "").startswith("LATIN ") for char in name
            ):
                return name
    if not local or local.isascii():
        return None
    if mandarin:
        name = " ".join(lazy_pinyin(local)).title()
        name = re.sub(r"\s+([,，])\s*", ", ", name)
        name = anyascii(name)
    else:
        name = anyascii(local)
    return name if name and name.casefold() != local.casefold() else None
