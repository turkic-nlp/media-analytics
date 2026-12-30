"""Topic of every article: the site's own section where it is a clear topic, else a classifier.

Training data = articles whose site section maps to a topic (grows with every crawl)
+ labels/labels.tsv (id <tab> topic), which covers the languages whose sites have no sections.
"""
from __future__ import annotations

import json
import random
import time
import zlib
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from .db import get_meta, set_meta
from .text import fold

TOPICS = ["politics", "economy", "world", "society", "incidents", "sports", "culture",
          "science_tech", "health", "education", "lifestyle", "entertainment"]
LABEL_WEIGHT = 15


def features(blob: bytes) -> dict:
    out: dict[str, int] = {}
    for k, v in json.loads(zlib.decompress(blob)).items():
        out[k] = v[0]
        if len(k) >= 4 and not k.isdigit():         # shorter stem: more cognates across languages
            out["4_" + k[:4]] = out.get("4_" + k[:4], 0) + v[0]
    return out


def untrusted(con, cfg) -> list[str]:
    """Section names as stored, for the sections the config does not trust."""
    bad = {fold(s) for s in cfg["topics"].get("untrusted_sections", [])}
    return [s for (s,) in con.execute("SELECT DISTINCT site_section FROM articles WHERE site_section IS NOT NULL")
            if fold(s) in bad]


def _model():
    from sklearn.linear_model import LogisticRegression
    return LogisticRegression(C=2, max_iter=200, class_weight="balanced")


def train(con, cfg, labels_file: Path, log=print):
    from sklearn.feature_extraction import DictVectorizer
    from sklearn.feature_extraction.text import TfidfTransformer
    from sklearn.model_selection import KFold
    labels = {}
    if labels_file.exists():
        for line in labels_file.read_text(encoding="utf-8").splitlines():
            p = line.split("\t")
            if len(p) >= 2 and p[1] in TOPICS:
                labels[p[0]] = p[1]
    bad = set(cfg["topics"]["untrusted_sources"])
    skip = untrusted(con, cfg)
    q = ",".join("?" * len(TOPICS))
    rows = con.execute(f"SELECT a.id,source,site_category,lang FROM articles a JOIN terms USING(id) "
                       f"WHERE site_category IN ({q}) AND COALESCE(site_section,'') NOT IN ({','.join('?'*len(skip))}) "
                       f"ORDER BY a.id", [*TOPICS, *skip]).fetchall()
    random.Random(0).shuffle(rows)
    per, pick = Counter(), []
    for i, s, c, _ in rows:
        if s in bad or i in labels or per[s, c] >= cfg["topics"]["max_per_source_topic"]:
            continue
        per[s, c] += 1
        pick.append((i, c))
    hand = [(i, t) for i, t in labels.items()]
    X, y, hx, hy, hl = [], [], [], [], []
    for i, t in pick:
        X.append(features(con.execute("SELECT t FROM terms WHERE id=?", (i,)).fetchone()[0])); y.append(t)
    for i, t in hand:
        r = con.execute("SELECT t,lang FROM terms JOIN articles USING(id) WHERE id=?", (i,)).fetchone()
        if r:
            hx.append(features(r[0])); hy.append(t); hl.append(r[1])
    if len(set(y + hy)) < 2:
        log("  not enough labelled articles to train a topic model")
        return None
    dv, tf = DictVectorizer(), TfidfTransformer(sublinear_tf=True)
    M = tf.fit_transform(dv.fit_transform(X + hx)).tocsr()
    Y, n = np.array(y + hy), len(X)
    # honest quality estimate: 5-fold cross-validation on the read-and-labelled articles
    quality = {}
    if len(hx) >= 100:
        thr = cfg["topics"]["min_confidence"]
        agg = defaultdict(lambda: [0, 0, 0, 0])     # n, right, confident, confident+right
        for a, b in KFold(5, shuffle=True, random_state=1).split(hx):
            ix = np.r_[np.arange(n), n + a]
            m = _model().fit(M[ix], Y[ix], sample_weight=np.r_[np.ones(n), np.full(len(a), LABEL_WEIGHT)])
            P = m.predict_proba(M[n + b])
            for j, p in zip(b, P):
                ok, conf = m.classes_[p.argmax()] == hy[j], p.max() >= thr
                for k in (hl[j], "all"):
                    e = agg[k]; e[0] += 1; e[1] += ok; e[2] += conf; e[3] += ok and conf
        quality = {k: [int(x) for x in v] for k, v in agg.items()}
    model = _model().fit(M, Y, sample_weight=np.r_[np.ones(n), np.full(len(hx), LABEL_WEIGHT)])
    set_meta(con, "topic_quality", json.dumps(quality))
    set_meta(con, "topic_trained", int(time.time()))
    set_meta(con, "topic_training_size", json.dumps([n, len(hx)]))
    if quality:
        a = quality["all"]
        log(f"  trained on {n:,} site-labelled + {len(hx)} read articles; cross-validated: "
            f"{a[1]/a[0]:.0%} right overall, {a[3]/max(a[2],1):.0%} right for the {a[2]/a[0]:.0%} it is confident about")
    return dv, tf, model


def run(con, cfg, base: Path, new_only: bool, log=print):
    import joblib
    path = (base / cfg["database"]).parent / "topic_model.joblib"
    trained = float(get_meta(con, "topic_trained", 0) or 0)
    stale = time.time() - trained > cfg["topics"]["retrain_days"] * 86400
    bundle = None
    if path.exists() and not stale:
        try:
            bundle = joblib.load(path)
        except Exception as e:  # noqa: BLE001 - e.g. other scikit-learn version
            log(f"  retraining, saved model not usable ({e})")
    if bundle is None:
        bundle = train(con, cfg, base / "labels" / "labels.tsv", log)
        new_only = False
        if bundle:
            joblib.dump(bundle, path)
    bad = set(cfg["topics"]["untrusted_sources"])
    q = ",".join("?" * len(TOPICS))
    marks = ",".join("?" * len(bad))
    skip = untrusted(con, cfg)
    trusted = (f"site_category IN ({q}) AND source NOT IN ({marks}) "
               f"AND COALESCE(site_section,'') NOT IN ({','.join('?'*len(skip))})")
    args = [*TOPICS, *bad, *skip]
    con.execute(f"UPDATE articles SET topic=NULL, topic_src=NULL WHERE topic_src='site' AND NOT ({trusted})", args)
    con.execute(f"UPDATE articles SET topic=site_category, topic_src='site', topic_conf=1 WHERE {trusted}", args)
    if bundle:
        dv, tf, model = bundle
        cond = "AND topic_src IS NULL" if new_only else ""
        ids = [r[0] for r in con.execute(f"SELECT a.id FROM articles a JOIN terms USING(id) "
                                         f"WHERE (topic_src IS NULL OR topic_src!='site') {cond}")]
        thr = cfg["topics"]["min_confidence"]
        for k in range(0, len(ids), 4000):
            part = ids[k:k + 4000]
            t = dict(con.execute(f"SELECT id,t FROM terms WHERE id IN ({','.join('?'*len(part))})", part))
            P = model.predict_proba(tf.transform(dv.transform([features(t[i]) for i in part])))
            best = P.argmax(1)
            con.executemany("UPDATE articles SET topic=?, topic_src='model', topic_conf=? WHERE id=?",
                            [(str(model.classes_[b]) if p[b] >= thr else None, round(float(p[b]), 3), i)
                             for i, b, p in zip(part, best, P)])
        log(f"  classified {len(ids):,} articles")
    con.commit()
