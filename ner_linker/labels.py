"""Words, labels and parts of a text. How a text is divided and read comes from TurkicNLP, so training and use are the same."""

from turkicnlp.entities.linker import TYPES
from turkicnlp.processors.mmbert_ner import _WORD as WORD, _decode, _windows

LABELS = ["O"] + [p + t for t in TYPES for p in ("B-", "I-")]
ALSO = {"tuk": ("Cyrl", "Latn"), "uzb": ("Cyrl", "Latn")}          # also in the other one of these two scripts
SOMETIMES = {"uig": "Cyrl"}                                         # also in this script, for a random half of the articles, drawn anew for every epoch


def script_plan(rows, rng):
    """{article: scripts it is read in during one epoch}: always the original and CTS (where CTS is different; Turkish is the same in both),
    and the scripts above. Every epoch has the same number of texts."""
    plan = {r["id"]: ["native"] + [k for k in ("cts",) + ALSO.get(r["lang"], ()) if k in r["text"] and r["lang"] != "tur"] for r in rows}
    for lang, k in SOMETIMES.items():
        have = [r["id"] for r in rows if r["lang"] == lang and k in r["text"]]
        for i in rng.sample(have, len(have) // 2):
            plan[i].append(k)
    return plan


def word_labels(text, spans, unsure=()):
    """[(start, end, label number or -100)] for every word; -100 = the annotating models did not agree, skip it"""
    out = []
    for m in WORD.finditer(text):
        s, e = m.span()
        y = 0
        for a, b, t in spans:
            if a < e and s < b:
                y = LABELS.index(("B-" if s <= a or not WORD.search(text, a, s) else "I-") + t)
                break
        else:
            if any(a < e and s < b for a, b in unsure):
                y = -100
        out.append((s, e, y))
    return out


def windows(tokenizer, text, words, max_len):
    """Parts of at most max_len word pieces: [(word pieces, [(index of the first piece, number of the word)])]"""
    return _windows(tokenizer.encode(text), text, [w[:2] for w in words], max_len)


def piece_labels(n, first, words):
    """Label per word piece for training: the first piece of a word has its label, all others are skipped"""
    y = [None] * n
    for i, k in first:
        if y[i] is None:
            y[i] = words[k][2]
    return [-100 if v is None else v for v in y]


def labels_of(words, first, y):
    """Label per word from the labels per piece"""
    out, before = [0] * len(words), None
    for i, k in first:
        out[k] = y[i] + 1 if i == before and LABELS[y[i]][0] == "B" else y[i]       # the second word of a piece goes on with its name
        before = i
    return out


def decode(words, labels):
    """[(start, end, type)] from one label number per word"""
    return _decode([w[:2] for w in words], [LABELS[y] if y >= 0 else "O" for y in labels])
