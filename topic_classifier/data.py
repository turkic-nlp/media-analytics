"""The training data: https://huggingface.co/datasets/turkicnlp/turkic-news-topics with the texts that its script rebuilds from the Wayback Machine,
and which of them are used in which script.

    ./train.sh data         downloads it into data/turkic-news-topics/
"""
import collections
import gzip
import hashlib
import json
import os
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))            # tnma/
DATA = Path(os.environ.get("TOPIC_DATA") or HERE / "data")
SPLITS = ("train", "dev", "test")
TOPICS = json.loads((HERE / "topics.json").read_text(encoding="utf-8"))
IDS = [t["id"] for t in TOPICS]
WORDS = 220
CAP = 250           # news per language and topic, so that Turkish economy and sport do not take over
MIX = (("native", .5), ("cts", .3), ("other", .2))


def files():
    return [(s, DATA / "turkic-news-topics" / "text" / (s + ".jsonl")) for s in SPLITS]


def texts():
    """Articles and SIB-200 sentences, with title and the first 220 words in all scripts:
    {"id", "split", "lang", "sib": number of the sentence or None, "label_source", "topic", "second", "text": {"native" | "cts" | "Cyrl" | "Latn": text}}"""
    path = DATA / "scripts.jsonl.gz"
    for _, f in files():
        if not f.exists():
            sys.exit("{} is missing. Run: ./train.sh data".format(f))
    if not path.exists() or path.stat().st_mtime < max(f.stat().st_mtime for _, f in files()):
        from tnma.cts import Converter, all_scripts
        print("Writing the texts in all scripts ...", flush=True)
        converter, part = Converter(), path.with_suffix(".part")
        with gzip.open(part, "wt", encoding="utf-8") as out:
            for split, f in files():
                with open(f, encoding="utf-8") as fh:
                    for r in map(json.loads, fh):
                        if (r["lang"], r["script"]) == ("aze", "Cyrl"):         # three Russian articles
                            continue
                        text = " ".join(r["text"].replace("\n", " \n ").split(" ")[:WORDS]).replace(" \n ", "\n")
                        out.write(json.dumps({"id": r["id"], "split": split, "lang": r["lang"], "sib": r.get("sib_index"), "label_source": r["label_source"], "topic": r["topic"],
                                              "second": r["second_topic"], "text": {"native": text, **dict(all_scripts(converter, text, r["lang"], r["script"]))}},
                                             ensure_ascii=False) + "\n")
        os.replace(part, path)
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh]


def training_rows(rows):
    """(news, SIB-200 sentences by number). LLM labels are preferred to site labels where a topic has more than CAP."""
    news, sib = collections.defaultdict(list), collections.defaultdict(list)
    for r in rows:
        if r["split"] == "train":
            if r["sib"] is None:
                news[r["lang"], r["topic"]].append(r)
            else:
                sib[r["sib"]].append(r)
    out = []
    for k in sorted(news):
        out += sorted(news[k], key=lambda r: (r["label_source"] == "site", hashlib.sha1(r["id"].encode()).hexdigest()))[:CAP]
    return out, [sib[k] for k in sorted(sib)]


def version(r, rng):
    """The text of r as published, in CTS, or in a random other script."""
    v = r["text"]
    x, other = rng.random(), [k for k in ("Cyrl", "Latn") if k in v]
    for name, share in MIX:
        if x < share:
            return v["native"] if name == "native" else v.get("cts", v["native"]) if name == "cts" else v[rng.choice(other)] if other \
                else v.get(rng.choice(["native", "cts"]), v["native"])
        x -= share
    return v["native"]


def epoch(news, sib, seed):
    """[(text, topic number)] of one epoch: every article once, every SIB-200 sentence once in one of its languages."""
    rng = random.Random(seed)
    out = [(version(r, rng), IDS.index(r["topic"])) for r in news]
    for g in sib:
        r = rng.choice(g)
        out.append((version(r, rng), IDS.index(r["topic"])))
    rng.shuffle(out)
    return out


def tests(rows, split):
    """[(row, name of the script, text)]"""
    return [(r, k, t) for r in rows if r["split"] == split for k, t in r["text"].items()]
