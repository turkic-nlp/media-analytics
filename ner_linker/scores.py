"""Scores of the name models and of the linker: ./train.sh results [--languages]"""
import collections
import glob
import json
import os
import sys

from turkicnlp.entities.linker import TYPES

from data import DATA

OUT = os.path.join(DATA, "results")


def prf(c):
    p, r = c["tp"] / c["pred"] if c["pred"] else 0, c["tp"] / c["gold"] if c["gold"] else 0
    return {"p": p, "r": r, "f1": 2 * p * r / (p + r) if p + r else 0, "n": c["gold"]}


def score(rows):
    """rows: [(group, language, gold spans, unsure places, predicted spans)] -> scores per group, by type and language.
    A predicted name that touches an unsure place and is not in the gold is not counted."""
    c = collections.defaultdict(collections.Counter)
    for group, lang, gold, unsure, pred in rows:
        g = {tuple(x) for x in gold}
        for x in pred:
            ok = tuple(x) in g
            if not ok and any(a < x[1] and x[0] < b for a, b in unsure):
                continue
            for k in ("all", x[2], lang):
                c[group, k]["pred"] += 1
                c[group, k]["tp"] += ok
        for x in g:
            for k in ("all", x[2], lang):
                c[group, k]["gold"] += 1
    out = collections.defaultdict(dict)
    for (group, k), v in c.items():
        out[group][k] = prf(v)
    return dict(out)


def save(name, info, res):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name + ".json"), "w", encoding="utf-8") as fh:
        json.dump(dict(info, scores=res), fh, indent=1)


def main():
    runs = [(os.path.basename(p)[:-5], json.load(open(p, encoding="utf-8"))) for p in sorted(glob.glob(os.path.join(OUT, "*.json")))]
    names, linker = [x for x in runs if x[0] not in ("linker", "together")], [x for x in runs if x[0] == "linker"]
    if not runs:
        sys.exit("No results yet.")
    if names:
        print("Names, test articles: F1 with exact borders and type. native: as published, cts: Common Turkic script.")
        print()
        print("{:28}{:12}{:>7}{:>7}{:>7}".format("model", "script", "prec.", "recall", "F1") + "".join("{:>7}".format(t) for t in TYPES) + "{:>12}".format("weakest"))
        for name, r in names:
            for i, (g, x) in enumerate(r["scores"].items()):
                lang = {k: v["f1"] for k, v in x.items() if k not in TYPES + ("all",) and v["n"] >= 20}
                low = min(lang, key=lang.get) if len(lang) > 1 else None
                print("{:28}{:12}{:>7.1%}{:>7.1%}{:>7.1%}".format(name if not i else "", g, x["all"]["p"], x["all"]["r"], x["all"]["f1"])
                      + "".join("{:>7}".format("{:.0%}".format(x[t]["f1"]) if t in x and x[t]["n"] else "-") for t in TYPES) + "{:>12}".format("{} {:.0%}".format(low, lang[low]) if low else ""))
        if "--languages" in sys.argv:
            print("\nF1 per language, original script\n{:10}".format("") + "".join("{:>28}".format(n[-26:]) for n, _ in names))
            for lang in sorted({k for _, r in names for k in r["scores"].get("native", {}) if k not in TYPES + ("all",)}):
                print("{:10}".format(lang) + "".join("{:>28}".format("{:.1%}".format(r["scores"].get("native", {}).get(lang, {"f1": 0})["f1"])) for _, r in names))
    for _, r in linker:
        print("\nLinks, test articles ({:,} names)\n{:28}{:>9}{:>12}{:>12}{:>12}".format(r["n"], "", "right", "link right", "found", "none right"))
        for k, x in r["scores"].items():
            if "--languages" in sys.argv or len(k) > 3:
                print("{:28}{:>9.1%}{:>12.1%}{:>12.1%}{:>12.1%}".format(k, x["right"], x["precision"], x["recall"], x["none"]))
        print("right: same decision as the annotation; link right: of the links made; found: of the links there are; none right: names without an entry left without one")


if __name__ == "__main__":
    main()
