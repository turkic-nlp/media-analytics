"""Headlines in the Common Turkic script (CTS), converted with TurkicNLP.

Works on the data files of the page: every articles-<day>.js gets a cts-<day>.js with one entry per
article (0 = the same as the original), and cts.js holds the story headlines. The page loads
them only when a visitor switches to CTS."""
from __future__ import annotations

import re
from importlib.metadata import version
from pathlib import Path

from turkicnlp.scripts import Script
from turkicnlp.scripts.transliterator import Transliterator

from .export import LANGS, _read, _write

CODE = {name: code for code, name in reversed(LANGS.items())}      # "Kazakh" -> "kaz"
CODE["Azerbaijani"] = "aze"
_ARAB, _CYRL, _LATN = r"[\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]", r"[\u0400-\u052f]", r"[A-Za-z\u00c0-\u024f\u1e00-\u1eff]"
_NOT_UYGHUR = re.compile(r"[ةعأإحصضطظثذ]")      # letters of Arabic that Uyghur does not use
_UYGHUR = re.compile(r"[ەېۆۈۋڭ]")
_VARIANTS = str.maketrans("ӊӉ", "ңҢ")           # second code point for the same letter


class Converter:
    def __init__(self):
        self.cache = {}

    def _step(self, text, lang, script):
        key = lang, script
        if key not in self.cache:
            try:
                self.cache[key] = Transliterator(lang, script, Script.COMMON_TURKIC)
            except (ValueError, KeyError):      # no table for this language and script
                self.cache[key] = None
        t = self.cache[key]
        return t.transliterate(text) if t else text

    def __call__(self, text: str, lang: str) -> str:
        S = Script
        n = {S.PERSO_ARABIC: len(re.findall(_ARAB, text)), S.CYRILLIC: len(re.findall(_CYRL, text)),
             S.LATIN: len(re.findall(_LATN, text))}
        script = max(n, key=n.get)
        if not n[script] or text.startswith(("http://", "https://")):
            return text
        if lang == "uig" and (script == S.LATIN or script == S.PERSO_ARABIC
                              and _NOT_UYGHUR.search(text) and not _UYGHUR.search(text)):
            return text                          # English, Turkish or Arabic article on a Uyghur site
        if lang in ("aze", "az", "azb"):
            lang = "azb" if script == S.PERSO_ARABIC else "aze"
        out = self._step(text.translate(_VARIANTS), lang, script)
        for rest, chars in ((S.CYRILLIC, _CYRL), (S.PERSO_ARABIC, _ARAB)):       # words in another script
            if rest != script and re.search(chars, out):
                out = re.sub(chars + r"+(?:[\s-]+" + chars + "+)*", lambda m: self._step(m.group(), lang, rest), out)
        return out


_SCRIPTS = {"Latn": Script.LATIN, "Cyrl": Script.CYRILLIC, "Arab": Script.PERSO_ARABIC}
_TABLES = {"azb": "aze", **{x: x for x in ("aze", "uzb", "tuk", "kaa", "crh", "kaz", "tat", "uig")}}


def all_scripts(converter: Converter, text: str, lang: str, script: str):
    """("cts" | "Cyrl" | "Latn", text) in every other script that TurkicNLP can write. Only for training (ner_linker/, topic_classifier/)."""
    seen = {text}
    for target in ("cts", "Cyrl", "Latn"):
        if target == "cts":
            new = converter(text, lang)
        elif target == script or lang not in _TABLES or (lang, target) == ("tat", "Cyrl"):      # this table leaves q, ğ and ñ as they are
            continue
        else:
            key = _TABLES[lang], script, target
            if key not in converter.cache:
                try:
                    converter.cache[key] = Transliterator(key[0], _SCRIPTS[script], _SCRIPTS[target])
                except (ValueError, KeyError):
                    converter.cache[key] = None
            new = converter.cache[key].transliterate(text) if converter.cache[key] else text
        if new not in seen:
            seen.add(new)
            yield target, new


def run(cfg, base: Path, log=print):
    data = base / cfg["site_dir"] / "data"
    meta = _read(data / "meta.js")
    conv = Converter()
    langs = [CODE.get(s[3], s[3]) for s in meta["sources"]]
    done = same = 0
    parts = [(f"articles-{d}", f"cts-{d}") for d in meta["articleDays"]]
    if (data / "archive.js").exists():
        parts += [(f"archive-{m}", f"cts-archive-{m}") for m in _read(data / "archive.js")["files"]]
    made = {new for _, new in parts}
    for name, new in parts:
        out = []
        for a in _read(data / f"{name}.js"):
            t = conv(a[0], langs[a[3]])
            out.append(0 if t == a[0] else t)
        done, same = done + len(out), same + out.count(0)
        _write(data / f"{new}.js", new, out)
    stories = {}
    for s in _read(data / "stories.js"):
        t = conv(s[1], s[2])
        if t != s[1]:
            stories[s[0]] = t
    for f in data.glob("cts-*.js"):
        if f.stem not in made:
            f.unlink(missing_ok=True)
    # last: the page trusts the files only if this matches meta.js
    _write(data / "cts.js", "cts", {"generated": meta["generated"], "stories": stories})
    log(f"  {done:,} headlines, {same:,} already the same, TurkicNLP {version('turkicnlp')}")
