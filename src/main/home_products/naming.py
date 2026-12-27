"""Readable names and identifiers that survive a database rebuild."""

from __future__ import annotations

import re
import unicodedata
from functools import cache

_ROMAN = re.compile(r"^(II|III|IV|VI|VII|VIII|IX|XI|XII)$")
_SMALL = {"of", "the", "at", "on", "and", "by", "in", "de"}
_BEDROOM = re.compile(r"(\d+) bedroom$", re.ASCII)


def slug(name: str) -> str:
    """The browser repeats this rule to rebuild ids, so change both together."""
    plain = re.sub(r"[\u0300-\u036f]", "", unicodedata.normalize("NFKD", name)).lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")


def unique_ids(names: list[str]) -> list[str]:
    """Slugs in input order; later collisions get -2, -3 and so on."""
    seen: set[str] = set()
    out: list[str] = []
    for name in names:
        base = candidate = slug(name) or "home"
        n = 2
        while candidate in seen:
            candidate, n = f"{base}-{n}", n + 1
        seen.add(candidate)
        out.append(candidate)
    return out


def id_exceptions(names: list[str], ids: list[str]) -> dict[str, str]:
    """The ids that cannot be rebuilt from the name, by position."""
    pairs = zip(names, ids, strict=True)
    return {str(i): ident for i, (name, ident) in enumerate(pairs) if ident != slug(name)}


def expand_ids(names: list[str], exceptions: dict[str, str]) -> list[str]:
    return [exceptions.get(str(i)) or slug(name) for i, name in enumerate(names)]


def project_words(name: str) -> list[str]:
    text = name.upper().replace("@", " AT ").replace("&", " AND ").replace("'", "")
    return re.findall(r"[^\W_]+", text)


@cache
def project_key(name: str) -> str:
    """Equal for names that differ only in case, spacing, punctuation, @ or &."""
    return "".join(project_words(name))


def differs_by_plural(a: str, b: str) -> bool:
    """True when the words match one for one except for a final S, as in GARDEN and GARDENS."""
    one, two = project_words(a), project_words(b)
    return (
        project_key(a) != project_key(b)
        and len(one) == len(two)
        and all(x == y or x + "S" == y or y + "S" == x for x, y in zip(one, two, strict=True))
    )


def _word(word: str) -> str:
    core = word.strip("()")
    if any(c.isdigit() for c in core) or _ROMAN.match(core):
        return word
    text = "-".join(p[:1].upper() + p[1:].lower() for p in word.split("-"))
    if text.startswith("("):
        text = "(" + text[1:2].upper() + text[2:]
    # D'Leedon and L'Viv, but C'wealth: HDB's abbreviation of Commonwealth.
    if re.match(r"^[DLO]'\w{2}", text):
        text = text[:2] + text[2].upper() + text[3:]
    return text


@cache
def display_name(name: str) -> str:
    name = " ".join(name.split())
    if name != name.upper():
        return name
    words = [_word(w) for w in name.split(" ")]
    return " ".join(w.lower() if i and w.lower() in _SMALL else w for i, w in enumerate(words))


@cache
def unit_type(property_type: str) -> str:
    """Short unit description for a private transaction, empty when it adds nothing."""
    text = property_type.lower().strip()
    if m := _BEDROOM.search(text):
        return f"{int(m[1])}-bedroom" if int(m[1]) else ""
    if text in {"buy", "rent", "condo", "non-landed properties"}:
        return ""
    return text.replace(" house", "").capitalize()
