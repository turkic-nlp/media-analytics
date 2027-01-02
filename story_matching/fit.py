"""Make tnma/story_model.json: how likely do two articles in different languages report the same event?

    ../.venv/bin/python fit.py            # fit on events.tsv and write the file
    ../.venv/bin/python fit.py --test     # only show how good it is

Needed after another embedding model (config.yaml, embeddings: model) or after changes in events.tsv. Logistic regression on the features of
tnma/stories.py: similarity of the texts, shared entities, days between. The articles of events.tsv are read again from the crawled files for
their vectors, which stay in data/story_test.db.

The test: fitted on the articles of 25-26 December, judged on those of 30 December, and the other way round, grouped as on the page.
"""
import argparse
import collections
import csv
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(BASE))
from tnma import db, embeddings, stories  # noqa: E402

CUTS = (.3, .4, .5, .6)


def events(path=HERE / "events.tsv"):
    """[{"set", "id", "lang", "event", "story"}], see README.md"""
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


class TestArticles(embeddings.Embeddings):
    """The step of the page, but for the articles of events.tsv"""
    file = "story_test.db"
    wanted = ()

    def missing(self, since_=""):
        return set(self.wanted) - self.done()


def load(con, cfg, base=BASE, model=None):
    """Features of all pairs and what they are. Entities are counted in all articles of the last window_days before the newest test article"""
    days = dict(con.execute("SELECT id,day FROM articles"))
    gold = [g for g in events() if g["id"] in days]
    step = TestArticles(con, cfg, base, load=model)
    step.wanted = [g["id"] for g in gold]
    step.work()
    vec = step.vectors()
    gold = [g for g in gold if g["id"] in vec]
    last = max(days[g["id"]] for g in gold)
    window = con.execute("SELECT id FROM articles WHERE day BETWEEN date(?,?) AND ? AND words>=20", (last, "-{} days".format(cfg["stories"]["window_days"]), last)).fetchall()
    window = {i for (i,) in window} | {g["id"] for g in gold}
    df, docs = collections.Counter(), collections.defaultdict(dict)
    mine = {g["id"] for g in gold}
    for i, e, n in con.execute("SELECT id,entity,n FROM mentions"):
        if i in window:
            df[e] += 1
        if i in mine:
            docs[i][e] = 1 + np.log(n)
    V = np.stack([vec[g["id"]] for g in gold]).astype(np.float32)
    f = stories.Features([docs[g["id"]] for g in gold], V, [date.fromisoformat(days[g["id"]]).toordinal() for g in gold], df, len(window))
    X = f(slice(None), slice(None))
    part, lang = np.array([g["set"] for g in gold]), np.array([g["lang"] for g in gold])
    ev = np.array([g["set"] + g["event"] if g["event"] else "" for g in gold])
    larger = [set(g["story"].split(", ")) - {""} for g in gold]
    same = (ev[:, None] == ev) & (ev != "")
    together = part[:, None] == part                    # pairs of different sets are four or five days apart: never the same event, but often the same story
    related = np.array([["*" in a | b or bool(a & b) for b in larger] for a in larger]) & ~same & together
    return X, same, related, together, np.triu(lang[:, None] != lang, 1), part, lang, ev


def fit(X, y, on):
    from sklearn.linear_model import LogisticRegression
    x = X[on].astype(float)                             # few "same" among a million pairs: with the usual precision the fit stops far too early
    mean, scale = x.mean(0), x.std(0) + 1e-9
    m = LogisticRegression(max_iter=10000, tol=1e-8).fit((x - mean) / scale, y[on])
    w = m.coef_[0] / scale
    return {"weights": {k: round(float(v), 4) for k, v in zip(stories.Features.NAMES, w)}, "intercept": round(float(m.intercept_[0] - w @ mean), 4)}


def test(X, same, related, together, pair, part, lang, ev):
    """{cut: numbers} with the grouping of the page"""
    p = np.zeros(pair.shape)
    for s in sorted(set(part)):
        mine, other = (part[:, None] == s) & (part == s), (part[:, None] != s) & (part != s)
        m = fit(X, same, pair & ~related & (other | ~together))
        p[pair & mine] = stories.probability(X[pair & mine], m)
    counts, out = pair & together & ~related, {}
    for cut in CUTS:
        root = np.array(stories._link(len(p), [(int(i), int(j), p[i, j] / cut) for i, j in zip(*np.nonzero(p >= .02))]))
        joined = root[:, None] == root
        hit = int((joined & counts & same).sum())
        whole = [joined[pair & same & (ev == e)].mean() for e in sorted(set(ev) - {""})]
        out[cut] = {"right": round(hit / max(1, int((joined & counts).sum())), 3), "found": round(hit / int((counts & same).sum()), 3),
                    "related joined": int((joined & pair & related).sum()), "events complete": int(sum(w == 1 for w in whole)), "events missed": int(sum(w == 0 for w in whole)), "events": len(whole)}
    return out


def main():
    import yaml
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--test", action="store_true", help="do not write tnma/story_model.json")
    a = ap.parse_args()
    cfg = yaml.safe_load((BASE / "config.yaml").read_text(encoding="utf-8"))
    data = load(db.connect(BASE / cfg["database"]), cfg)
    X, same, related, together, pair = data[:5]
    got = test(*data)
    print("same_event   right   found   related joined   events complete / missed")
    for cut, r in got.items():
        print("{:<10}{:>8.1%}{:>8.1%}{:>17}{:>12} / {} of {}".format(cut, r["right"], r["found"], r["related joined"], r["events complete"], r["events missed"], r["events"]))
    if a.test:
        return
    name = embeddings.settings(cfg)["model"]
    m = {"name": "{}-{}".format(name.split("/")[-1].split("@")[0], date.today()), "embedding": name, **fit(X, same, pair & ~related), "test": {str(k): v for k, v in got.items()}}
    (BASE / "tnma" / "story_model.json").write_text(json.dumps(m, indent=1) + "\n", encoding="utf-8")
    print("\ntnma/story_model.json:", m["weights"], m["intercept"])


if __name__ == "__main__":
    main()
