"""Train the linker: which Wikidata entity does a name in an article mean? Takes about two minutes.

    python train_linker.py                  # data/linker/, scores on the test articles in data/results/linker.json
    python train_linker.py --together data/models/mmbert-base        # name model and linker together on the test articles: data/results/together.json

Candidates and features are computed by TurkicNLP (turkicnlp/entities/linker.py), so training and use are the same. New here are the memory (what
a name meant in the annotated articles), the trees that judge the candidates, and the threshold below which a name stays without an entry.
"""
import argparse
import collections
import json
import math
import re
import sqlite3
import threading

import numpy as np
from turkicnlp.entities import ENTITY_LANGUAGES, ensure_archive
from turkicnlp.entities.linker import TYPES, EntityLinker, NameGroup, _general, surroundings
from turkicnlp.entities.names import KEY_VERSION, key, stems

import scores
from data import DATA, HERE, articles

OUT = DATA / "linker"
STRICT = {"PER": .6, "MISC": .6}        # a link to a namesake is worse than none; the general threshold is at least .4
FEATURES = ["own", "off", "base form", "names", "languages", "same type", "no type", "country", "past", "name is the title", "words", "candidates", "best by rule", "rule",
            "behind best", "seen", "seen for this name", "share for this name", "part of a longer name", "acronym", "letters", "shortened", "area", "area in the text", "context",
            "best context", "place of the description in the text"] + ["type " + t for t in TYPES]


def same():
    """Decisions of our own, as the annotating models were not consistent: entity or English name -> entity, see same.tsv"""
    out = {}
    with open(HERE / "same.tsv", encoding="utf-8") as fh:
        for line in fh:
            if line.strip() and not line.startswith("#"):
                a, b = line.split("\t")[:2]
                out[int(a[1:]) if re.fullmatch(r"Q\d+", a) else key(a, "eng")] = int(b.strip()[1:])
    return out


SAME = same()


def knowledge_base():
    """Our own, if build_kb.py made one, else the one of TurkicNLP"""
    return DATA / "kb.sqlite" if (DATA / "kb.sqlite").exists() else ensure_archive("nel") / "kb.sqlite"


class Trainer(EntityLinker):
    """The linker of the toolkit, before it has learned anything."""

    def __init__(self):
        self.kb = knowledge_base()
        self._db = sqlite3.connect(self.kb.resolve().as_uri() + "?mode=ro&immutable=1", uri=True, check_same_thread=False)
        self._lock, self._cache = threading.RLock(), {}
        self._same = {a: b for a, b in SAME.items() if isinstance(a, int)}
        self._strict, self._threshold = STRICT, .5
        self._meant, self._seen = {}, collections.Counter()

    def name_of(self, q):
        return next((name or "" for _, name, *_ in self._entities([q])), "")

    def remember(self, examples):
        """What the names mean: every form that the knowledge base knows"""
        for _, lang, g, q in examples:
            if q:
                self._seen[q] += 1
                for k in {k for f in g.forms for k, off in stems(key(f, lang)) if k and (not off or any(x == q for x, _ in self._find(k)))}:
                    self._meant.setdefault((lang, k), collections.Counter())[q] += 1

    def question(self, g, lang, near, answer=None):
        """(candidates, features). answer: while training, what this very article adds to the memory is taken out for the moment"""
        keys = {x for f in g.forms for x, _ in stems(key(f, lang))}
        cand = self._candidates(g, lang, keys)
        if not cand:
            return cand, None
        mine = [self._meant[lang, k] for k in keys if answer and answer in self._meant.get((lang, k), ())]
        for m in mine + [self._seen] * bool(answer):
            m[answer] -= 1
        x = self._features(g, cand, lang, keys, near)
        for m in mine + [self._seen] * bool(answer):
            m[answer] += 1
        return cand, x

    def learn(self, model):
        """The trees of scikit-learn as plain numbers, as the toolkit reads them: no pickle file, which could run any code when it is opened"""
        nodes, roots, n = [], [], 0
        for (tree,) in model._predictors:
            x = tree.nodes
            if x["is_categorical"].any():
                raise ValueError("only numbers are supported as features")
            roots.append(n)
            nodes.append((x["feature_idx"], x["num_threshold"], x["left"].astype("i4") + n, x["right"].astype("i4") + n, x["value"], x["is_leaf"]))
            n += len(x)
        feature, threshold, left, right, value, leaf = (np.concatenate(x) for x in zip(*nodes))
        own = np.arange(n)                          # a leaf leads to itself, so all trees can be walked at the same time
        self._trees = {"feature": np.where(leaf, 0, feature).astype("u1"), "threshold": np.where(leaf, 0, threshold), "left": np.where(leaf, own, left).astype("i4"),
                       "right": np.where(leaf, own, right).astype("i4"), "value": np.where(leaf, value, 0), "roots": np.array(roots, "i4")}
        self._baseline, self._depth = float(np.ravel(model._baseline_prediction)[0]), int(max(t.nodes["depth"].max() for (t,) in model._predictors))

    def save(self, folder):
        folder.mkdir(parents=True, exist_ok=True)
        meant = [(i, q, c) for i, v in enumerate(self._meant.values()) for q, c in v.items()]
        np.savez(folder / "linker.npz", **self._trees, meant_names=np.frombuffer("\n".join("\t".join(k) for k in self._meant).encode(), "u1"),
                 meant=np.array(meant, "i8"), seen=np.array(sorted(self._seen.items()), "i8"))
        with open(folder / "linker.json", "w", encoding="utf-8") as fh:
            json.dump({"version": "", "key_version": KEY_VERSION, "features": FEATURES, "baseline": self._baseline, "depth": self._depth, "threshold": self._threshold,
                       "strict": STRICT, "same": {str(a): b for a, b in self._same.items()}, "languages": sorted(ENTITY_LANGUAGES)}, fh, indent=1, ensure_ascii=False)
        link = folder / "kb.sqlite"                 # so the folder can be used as it is: Pipeline(..., nel_model=folder)
        link.unlink(missing_ok=True)
        link.symlink_to(self.kb.resolve())


def examples(rows, trainer):
    """[(article, language, names as the linker sees them, entity number or None)] of the links on which the annotating models agreed.
    General words ("parliament") count as names without an entry."""
    for r in rows:
        for e in r["entities"]:
            if e["link"] != "unsure":
                q = int(e["wikidata"][1:]) if e["wikidata"] else None
                q = SAME.get(key(e["name_en"] or "", "eng")) or SAME.get(q, q)
                forms = sorted(dict.fromkeys(m["text"] for m in e["mentions"]), key=lambda f: (-len(key(f, r["lang"]).split()), len(f)))
                yield r["id"], r["lang"], NameGroup(e["type"], forms, []), None if q and _general(trainer.name_of(q)) else q


def measure(got):
    """got: [(right entity, chosen entity)]"""
    made, there, none = [x for x in got if x[1]], [x for x in got if x[0]], [x for x in got if not x[0]]
    part = lambda a: sum(x[0] == x[1] for x in a) / len(a) if a else 0.0  # noqa: E731
    return {"right": part(got), "precision": part(made), "recall": part(there), "none": part(none), "n": len(got)}


def main():
    from sklearn.ensemble import HistGradientBoostingClassifier
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--together", metavar="FOLDER", help="a trained name model")
    a = ap.parse_args()
    t, rows = Trainer(), {s: list(articles(s)) for s in ("train", "dev", "test")}
    ex = {s: list(examples(rows[s], t)) for s in rows}
    near = {r["id"]: surroundings(r["text"], r["lang"]) for s in rows for r in rows[s]}
    t.remember(ex["train"])
    X, y, weight = [], [], []
    for i, lang, g, q in ex["train"]:
        cand, x = t.question(g, lang, near[i], q)
        if cand and (not q or q in {c.qid for c in cand}):
            X.append(x)
            y += [c.qid == q for c in cand]
            weight += [1 / math.sqrt(len(cand))] * len(cand)
    model = HistGradientBoostingClassifier(max_iter=400, learning_rate=.05, max_leaf_nodes=48, min_samples_leaf=40, l2_regularization=3.0, random_state=1)
    t.learn(model.fit(np.concatenate(X), np.array(y), sample_weight=np.array(weight)))

    def answers(split):
        """[(language, type, right entity, most likely one, its probability, best one by the simple rule)]"""
        for i, lang, g, q in ex[split]:
            cand, x = t.question(g, lang, near[i])
            p = t._probabilities(x) if cand else [0.0]
            k = int(np.argmax(p))
            yield lang, g.type, q, cand[k].qid if cand else None, float(p[k]), cand[0].qid if cand else None
    dev = list(answers("dev"))
    sure = lambda x, least: x[3] if x[4] >= max(least, STRICT.get(x[1], 0)) else None  # noqa: E731
    t._threshold = float(max((measure([(x[2], sure(x, v)) for x in dev])["right"], -abs(v - .5), v) for v in np.arange(.4, .95, .05))[2])
    if a.together:
        return together(t, rows["test"], a.together)
    test = list(answers("test"))
    res = {"learned": measure([(x[2], sure(x, t._threshold)) for x in test]), "best known (rule)": measure([(x[2], x[5]) for x in test])}
    for lang in sorted({x[0] for x in test}):
        res[lang] = measure([(x[2], sure(x, t._threshold)) for x in test if x[0] == lang])
    # the scores are made; for the daily use the linker also remembers the names of the dev and test articles
    t.remember(ex["dev"] + ex["test"])
    t.save(OUT)
    scores.save("linker", {"n": len(test), "threshold": t._threshold, "train": len(ex["train"])}, res)
    print("{:,} names for training; threshold {:.2f}; saved in {}".format(len(ex["train"]), t._threshold, OUT))
    scores.main()


def together(t, rows, folder):
    """Counted per article: an entity is right if the annotation has it too, wherever and however often it stands. The linker knows only the training articles here."""
    import torch
    from pathlib import Path
    from turkicnlp.processors.mmbert_ner import NameModel
    device = "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"
    found = NameModel(Path(folder), torch.device(device)).find([r["text"] for r in rows], 16)
    c = collections.defaultdict(collections.Counter)
    for r, spans in zip(rows, found):
        open_ = [tuple(x) for x in r["unsure"]] + [(m["start"], m["end"]) for e in r["entities"] if e["link"] == "unsure" for m in e["mentions"]]
        gold = {q: g.type for _, _, g, q in examples([r], t) if q}
        types, got, sure = {(s, e): x for s, e, x in spans}, {}, set()
        for place, x in t.link(r["text"], r["lang"], spans).items():
            q = int(x.wikidata[1:])
            got.setdefault(q, types[place])
            if not any(s < place[1] and place[0] < e for s, e in open_):
                sure.add(q)
        got = {q: k for q, k in got.items() if q in gold or q in sure}      # not counted: places on which the annotating models disagreed
        for k in ("all", r["lang"]):
            c[k].update(pred=len(got), gold=len(gold), tp=len(set(got) & set(gold)), found=len(set(got) & set(gold)))
        for q, k in got.items():
            c[k].update(pred=1, tp=q in gold)
        for q, k in gold.items():
            c[k].update(gold=1, found=q in got)
    print("Names and links together, {:,} test articles: which entities an article is about\n{:10}{:>9}{:>9}{:>9}{:>9}".format(len(rows), "", "right", "found", "F1", "entities"))
    res = {}
    for k in ["all", *(x for x in TYPES if x in c), *sorted(x for x in c if x != "all" and x not in TYPES)]:
        p, f = c[k]["tp"] / max(1, c[k]["pred"]), c[k]["found"] / max(1, c[k]["gold"])
        res[k] = {"right": p, "found": f, "f1": 2 * p * f / (p + f) if p + f else 0, "n": c[k]["gold"]}
        print("{:10}{:>9.1%}{:>9.1%}{:>9.1%}{:>9,}".format(k, p, f, res[k]["f1"], c[k]["gold"]))
    with open(DATA / "results" / "together.json", "w", encoding="utf-8") as fh:
        json.dump({"articles": len(rows), "scores": res}, fh, indent=1)


if __name__ == "__main__":
    main()
