"""The training data: https://huggingface.co/datasets/turkicnlp/turkic-ner with the texts that its script rebuilds from the Wayback Machine.

    ./train.sh data         downloads it into data/turkic-ner/
"""
import gzip
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))            # tnma/
DATA = Path(os.environ.get("NER_DATA") or HERE / "data")
SPLITS = ("train", "dev", "test")
APOS = "'’‘ʻʼ`´′"
_WORD = re.compile(r"[^\W_]+(?:[" + APOS + r"][^\W_]+)*[" + APOS + r"]?")


def texts():
    return [DATA / "turkic-ner" / "text" / (s + ".jsonl") for s in SPLITS]


def articles(split=None):
    """{"id", "split", "lang", "script", "text", "entities", "unsure"}; an entity has "type", "wikidata", "name_en", "link" and "mentions" with "start" and "end"."""
    for s, path in zip(SPLITS, texts()):
        if split in (None, s):
            if not path.exists():
                sys.exit("{} is missing. Run: ./train.sh data".format(path))
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    yield dict(json.loads(line), split=s)


def spans(r):
    """[[start, end, type]] of all names of an article"""
    return sorted([m["start"], m["end"], e["type"]] for e in r["entities"] for m in e["mentions"])


def move(old, new, places):
    """Places (start, end, ...) of old text in the converted text, or None if the words do not correspond."""
    a, b = list(_WORD.finditer(old)), list(_WORD.finditer(new))
    if len(a) != len(b):
        return None
    out = []
    for s, e, *rest in places:
        k = [i for i, m in enumerate(a) if m.start() < e and m.end() > s]
        if not k:
            continue
        i, j = b[k[0]].start(), b[k[-1]].end()
        while j > i and new[j - 1] in APOS and old[min(e, len(old)) - 1] not in APOS:       # a closing quotation mark, not a letter
            j -= 1
        out.append([i, j, *rest])
    return out


def in_all_scripts():
    """{"id", "split", "lang", "text": {"native" | "cts" | "Cyrl" | "Latn": [text, spans, unsure]}} of every article. Kept in data/scripts.jsonl.gz."""
    path = DATA / "scripts.jsonl.gz"
    list(articles("train"))                     # stops here if nothing is downloaded
    if not path.exists() or path.stat().st_mtime < max(x.stat().st_mtime for x in texts()):
        from tnma.cts import Converter, all_scripts
        print("Writing the texts in all scripts ...", flush=True)
        converter, part = Converter(), path.with_suffix(".part")
        with gzip.open(part, "wt", encoding="utf-8") as out:
            for r in articles():
                v = {"native": [r["text"], spans(r), r["unsure"]]}
                for k, t in all_scripts(converter, r["text"], r["lang"], r["script"]):
                    names, unsure = move(r["text"], t, v["native"][1]), move(r["text"], t, r["unsure"])
                    if names is not None:
                        v[k] = [t, names, unsure]
                out.write(json.dumps({"id": r["id"], "split": r["split"], "lang": r["lang"], "text": v}, ensure_ascii=False) + "\n")
        os.replace(part, path)
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh]
