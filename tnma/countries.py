"""The countries of countries.yaml: their Wikidata numbers, their shapes on the map, and a search for them in headlines.

The names on the page come from names.py. This search is only for checking translated headlines: a translation must not mention
a country that the original does not have (translate.py).
"""
from __future__ import annotations

from collections import defaultdict
from functools import cache
from pathlib import Path

import yaml

from .text import tokens

FILE = Path(__file__).resolve().parent.parent / "countries.yaml"
MAX_SUFFIX = 9
# "South America", "Latin America" are not the United States
_NOT_AFTER = {"United States": ("guney", "latin", "orta", "jenubi", "simali", "kuzey", "ontus", "soltu",
                                "janub", "simol", "tustu", "tundu", "konya", "tonya", "yujna", "severn", "merke")}


@cache
def countries() -> dict[str, dict]:
    """{name: {"id": Wikidata number, "map": ISO number, "words": [...]}}"""
    return yaml.safe_load(FILE.read_text(encoding="utf-8"))


@cache
def _rules() -> dict[str, list]:
    first = defaultdict(list)           # first 3 letters -> rules
    for name, c in countries().items():
        for a in c.get("words", ()):
            langs, sep, rest = str(a).partition(":")
            if not sep:
                langs, rest = "", str(a)
            langs = tuple(langs.split(",")) if langs else ()
            acro, exact = rest.endswith("$"), rest.startswith("=")
            words = [t for t, _ in tokens(rest.strip("$="), langs[0] if langs else "")]
            if words:
                first[words[0][:3]].append((tuple(words), langs, acro, exact, name))
    return first


def _word_ok(tok, cap, w, acro, exact):
    if acro:
        return tok == w and cap == 2
    if exact:
        return tok == w
    return tok.startswith(w) and len(tok) - len(w) <= MAX_SUFFIX


def mentioned(text: str, lang: str) -> set[str]:
    """Names of the countries in a text."""
    toks, out = tokens(text, lang), set()
    for i, (t, cap) in enumerate(toks):
        if not cap:
            continue
        for words, langs, acro, exact, name in _rules().get(t[:3], ()):
            if name in out or (langs and lang not in langs) or i + len(words) > len(toks) or not _word_ok(t, cap, words[0], acro, exact):
                continue
            # later words of a phrase may be lower-case in some languages
            if all(toks[i + k][0].startswith(w) and len(toks[i + k][0]) - len(w) <= MAX_SUFFIX for k, w in enumerate(words) if k):
                if not (name in _NOT_AFTER and i and toks[i - 1][0].startswith(_NOT_AFTER[name])):
                    out.add(name)
    return out
