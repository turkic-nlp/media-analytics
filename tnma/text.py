"""One comparable form for all Turkic languages and scripts.

fold()    maps Cyrillic, Latin and Uyghur Arabic spellings onto one small Latin
          alphabet, so "Токаев", "Tokayev" and "Toqayev" become near-identical.
tokens()  folded tokens plus how the word was capitalised in the text.
stem()    first five letters: a crude but well-tested stemmer for suffixing
          languages ("Trump'ın", "Трамптың" -> "tramp"/"trump").
"""
from __future__ import annotations

import re
import unicodedata

_PAIRS = {
    # Latin. Turkish/Azerbaijani c = English j; ç = ch
    "c": "j", "ç": "c", "ş": "s", "ğ": "g", "ı": "i", "ö": "o", "ü": "u", "ə": "e",
    "ä": "e", "ý": "y", "ň": "n", "ñ": "n", "ž": "j", "q": "k", "x": "h", "w": "v",
    "â": "a", "î": "i", "û": "u", "á": "a", "é": "e", "í": "i", "ó": "o", "ú": "u",
    "ń": "n", "ǵ": "g", "ê": "e", "ţ": "t", "ḥ": "h",
    # Cyrillic
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "j",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "h", "ц": "s",
    "ч": "c", "ш": "s", "щ": "s", "ъ": "", "ы": "i", "ь": "", "э": "e", "ю": "yu",
    "я": "ya", "ә": "e", "ғ": "g", "қ": "k", "ң": "n", "ө": "o", "ұ": "u", "ү": "u",
    "һ": "h", "і": "i", "җ": "j", "ҙ": "z", "ҫ": "s", "ҡ": "k", "ҕ": "g", "ҥ": "n",
    "ӱ": "u", "ӧ": "o", "ӈ": "n", "ӑ": "a", "ӗ": "e", "ӳ": "u", "ҳ": "h", "ў": "o",
    "ҷ": "j", "ј": "j", "ӣ": "i", "ӓ": "e", "ӹ": "i", "ҹ": "j", "ғ": "g", "ӌ": "j",
    # Uyghur Arabic (writes its vowels) and shared Arabic letters
    "ا": "a", "ە": "e", "ب": "b", "پ": "p", "ت": "t", "ج": "j", "چ": "c", "خ": "h",
    "د": "d", "ر": "r", "ز": "z", "ژ": "j", "س": "s", "ش": "s", "غ": "g", "ف": "f",
    "ق": "k", "ك": "k", "ک": "k", "گ": "g", "ڭ": "n", "ل": "l", "م": "m", "ن": "n",
    "ھ": "h", "ه": "h", "و": "o", "ۇ": "u", "ۆ": "o", "ۈ": "u", "ۋ": "v", "ې": "e",
    "ى": "i", "ي": "y", "ی": "i", "ئ": "", "ع": "", "ح": "h", "ص": "s", "ط": "t",
    "ث": "s", "ذ": "z", "ض": "z", "ظ": "z", "آ": "a", "أ": "a", "إ": "i", "ء": "",
}
_MAP = str.maketrans(_PAIRS)
_APOS = "'’‘ʻʼ`´′"
_UZ = re.compile(rf"([oOgG])[{_APOS}]")
_WORD = re.compile(rf"[^\W_]+(?:[{_APOS}][^\W\d_]+)?", re.UNICODE)
_SPACE = re.compile(r"\s+")


def clean(s: str) -> str:
    return _SPACE.sub(" ", unicodedata.normalize("NFC", s or "")).strip()


def fold(s: str, lang: str = "") -> str:
    s = s.replace("İ", "i").lower().replace("\u0307", "")
    if lang == "tuk":                       # Turkmen y is the vowel ı, ý the consonant
        s = s.replace("y", "ı")
    if lang in ("uzb", "kaa", "uzn"):
        s = s.replace("sh", "ş").replace("ch", "ç")
    else:                                   # foreign names in Latin script
        s = s.replace("sh", "ş")
    return s.translate(_MAP)


def tokens(s: str, lang: str = "") -> list[tuple[str, int]]:
    """[(folded word, case)], case 0 = lower, 1 = Capitalised, 2 = ALL CAPS."""
    if lang in ("uzb", "kaa", "uzn"):
        s = _UZ.sub(r"\1", s)
    out = []
    for m in _WORD.finditer(s):
        w = m.group()
        cap = 0 if not w[0].isupper() else (2 if len(w) > 1 and w[:3].isupper() and w[:2].isupper() else 1)
        if not w[0].isdigit() and w[0].lower() == w[0].upper():
            cap = 1                         # Arabic script has no capitals
        for a in _APOS:                     # Trump'ın -> Trump (suffix after a name)
            if a in w:
                head, _, tail = w.partition(a)
                w = head if len(head) > 1 and cap and lang != "uzb" else head + tail
                break
        f = fold(w, lang)
        if f:
            out.append((f, cap))
    return out


def stem(tok: str) -> str:
    return tok if tok.isdigit() else tok[:5]


_SENT = re.compile(r"(?<=[.!?…։؟])\s+|\n+|\s+-\s+(?=[-#])")


def sentences(s: str) -> list[str]:
    return [x for x in (clean(p) for p in _SENT.split(s or "")) if x]
