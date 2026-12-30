"""Find the entities of entities.yaml in folded tokens (see that file for the notation)."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path

import yaml

from .text import fold, tokens

MAX_SUFFIX = 9
_FEMININE = re.compile(r"[eo]va")
# "South America", "Latin America" are not the United States
_NOT_AFTER = {"United States": ("guney", "latin", "orta", "jenubi", "simali", "kuzey", "ontus", "soltu",
                                "janub", "simol", "tustu", "tundu", "konya", "tonya", "yujna", "severn", "merke")}


class Entities:
    def __init__(self, path: Path):
        self.types: dict[str, str] = {}
        self.names: list[str] = []
        self._first = defaultdict(list)     # first 3 letters -> rules
        for typ, group in yaml.safe_load(path.read_text(encoding="utf-8")).items():
            for name, aliases in group.items():
                self.types[name] = typ
                self.names.append(name)
                for a in aliases:
                    langs, sep, rest = str(a).partition(":")
                    if not sep:
                        langs, rest = "", str(a)
                    langs = tuple(langs.split(",")) if langs else ()
                    acro, exact = rest.endswith("$"), rest.startswith("=")
                    rest = rest.strip("$=")
                    words = [t for t, _ in tokens(rest, langs[0] if langs else "")]
                    if words:
                        self._first[words[0][:3]].append((tuple(words), langs, acro, exact, name))

    @staticmethod
    def _word_ok(tok, cap, w, acro, exact):
        if acro:
            return tok == w and cap == 2 or (tok == w and cap == 1 and len(w) <= 1)
        if not cap:
            return False
        if exact:
            return tok == w
        return tok.startswith(w) and len(tok) - len(w) <= MAX_SUFFIX

    def find(self, toks, lang: str) -> dict[str, int]:
        out: Counter = Counter()
        n = len(toks)
        for i, (t, cap) in enumerate(toks):
            if not cap:
                continue
            hit = set()
            for words, langs, acro, exact, name in self._first.get(t[:3], ()):
                if name in hit or (langs and lang not in langs) or i + len(words) > n:
                    continue
                if not self._word_ok(t, cap, words[0], acro, exact):
                    continue
                # later words of a phrase may be lower-case in some languages
                if all(toks[i + k][0].startswith(w) and len(toks[i + k][0]) - len(w) <= MAX_SUFFIX
                       for k, w in enumerate(words) if k):
                    if name in _NOT_AFTER and i and toks[i - 1][0].startswith(_NOT_AFTER[name]):
                        continue
                    if self.types[name] == "people" and _FEMININE.search(t):
                        continue            # "Mirziyoyeva", "Lavrova": someone else
                    hit.add(name)
            for name in hit:
                out[name] += 1
        return dict(out)
