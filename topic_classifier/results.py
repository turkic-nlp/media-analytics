"""Scores of all finished runs: ./train.sh results [--languages]"""
import collections
import glob
import json
import os
import sys

from data import DATA, IDS

OUT = os.path.join(DATA, "results")


def f1(pairs):
    """macro F1 over the topics that occur"""
    tp, fp, fn = collections.Counter(), collections.Counter(), collections.Counter()
    for gold, pred in pairs:
        if gold == pred:
            tp[gold] += 1
        else:
            fp[pred] += 1
            fn[gold] += 1
    x = [2 * tp[t] / (2 * tp[t] + fp[t] + fn[t]) for t in IDS if tp[t] + fn[t]]
    return sum(x) / len(x)


def score(tested, pred):
    """tested: data.tests(...), pred: topic ids in the same order"""
    news, sib, versions = collections.defaultdict(list), [], collections.defaultdict(dict)
    for (r, k, _), p in zip(tested, pred):
        if r["sib"] is not None:
            if k == "native":
                sib.append((r["topic"], p))
            continue
        news[k].append((r, p))
        versions[r["id"]][k] = p
    out = {"news": {}}
    for k, x in news.items():
        lang = collections.defaultdict(list)
        for r, p in x:
            lang[r["lang"]].append(p == r["topic"])
        out["news"][k] = {"n": len(x), "acc": sum(p == r["topic"] for r, p in x) / len(x), "f1": f1([(r["topic"], p) for r, p in x]),
                          "either": sum(p in (r["topic"], r["second"]) for r, p in x) / len(x),
                          "lang": {a: sum(b) / len(b) for a, b in sorted(lang.items())}}
    pairs = [(v["native"], p) for v in versions.values() if "native" in v for k, p in v.items() if k != "native"]
    out["changed"] = sum(a != b for a, b in pairs) / len(pairs) if pairs else None
    if sib:
        out["sib"] = {"n": len(sib), "acc": sum(a == b for a, b in sib) / len(sib), "f1": f1(sib)}
    return out


def save(name, info, res):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name + ".json"), "w", encoding="utf-8") as fh:
        json.dump(dict(info, **res), fh, indent=1)


def main():
    runs = [(os.path.basename(p)[:-5], json.load(open(p, encoding="utf-8"))) for p in sorted(glob.glob(os.path.join(OUT, "*.json")))]
    if not runs:
        sys.exit("No results yet.")
    head = ["F1", "right", "or 2nd", "langs", "weakest"]
    print("News test set. F1: mean over topics; right: main topic; or 2nd: also counts the second topic; langs: mean over languages;")
    print("changed: another topic than for the original when only the script changes.\n")
    print("{:30}{:9}".format("model", "script") + "".join("{:>9}".format(h) for h in head) + "{:>9}{:>9}".format("changed", "SIB"))
    for name, r in runs:
        for k in ("native", "cts", "Cyrl", "Latn"):
            if k in r["news"]:
                x = r["news"][k]
                low = min(x["lang"], key=x["lang"].get)
                first = k == next(iter(r["news"]))
                print("{:30}{:9}".format(name if first else "", k) + "".join("{:>9.1%}".format(v) for v in (
                    x["f1"], x["acc"], x["either"], sum(x["lang"].values()) / len(x["lang"]))) + "{:>9}".format("{} {:.0%}".format(low, x["lang"][low]))
                    + ("{:>9}{:>9}".format("-" if r["changed"] is None else "{:.1%}".format(r["changed"]), "{:.1%}".format(r["sib"]["acc"])) if first else ""))
    if "--languages" in sys.argv:
        print("\nRight per language, original script\n{:10}".format("") + "".join("{:>24}".format(n[-22:]) for n, _ in runs))
        for lang in sorted(next(iter(runs[0][1]["news"].values()))["lang"]):
            print("{:10}".format(lang) + "".join("{:>24.0%}".format(next(iter(r["news"].values()))["lang"][lang]) for _, r in runs))


if __name__ == "__main__":
    main()
