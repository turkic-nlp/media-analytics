"""Group articles about the same event, also across languages, and find near-copies.

Same language:     cosine similarity of word stems.
Across languages:  cosine similarity of capitalised words, linked names (names.py) and numbers only. Folded
                   to one alphabet these are nearly the same in every language; ordinary words are not.
Both steps use average linkage, so one loosely related article cannot chain two stories together.
"""
from __future__ import annotations

import heapq
import json
import math
import re
import zlib
from collections import Counter, defaultdict
from datetime import date, timedelta

import numpy as np
from scipy import sparse

_YEAR = re.compile(r"(19|20)\d\d")


def _matrix(docs, idf, vocab):
    r, c, v = [], [], []
    for i, d in enumerate(docs):
        for t, w in d.items():
            j = vocab.get(t)
            if j is not None:
                r.append(i); c.append(j); v.append(w * idf(i, t))
    M = sparse.csr_matrix((v, (r, c)), shape=(len(docs), len(vocab)), dtype=np.float32)
    n = np.sqrt(np.asarray(M.multiply(M).sum(1)).ravel()); n[n == 0] = 1
    return sparse.diags(1 / n).dot(M).tocsr().astype(np.float32)


def _pairs(M, day, gap, floor):
    """(i, j, cosine) for i<j at most `gap` days apart; rows are sorted by day."""
    n = M.shape[0]
    start = np.searchsorted(day, day - gap)
    for a in range(0, n, 1000):
        b = min(n, a + 1000)
        lo = start[a]
        S = (M[a:b] @ M[lo:b].T).tocoo()
        k = S.data >= floor
        for i, j, s in zip(S.row[k] + a, S.col[k] + lo, S.data[k]):
            if j < i and j >= start[i]:
                yield int(j), int(i), float(s)


def _link(n, edges):
    """Average linkage on a sparse graph: merge while the mean score between groups is >= 1."""
    nb = [dict() for _ in range(n)]
    for i, j, s in edges:
        nb[i][j] = s; nb[j][i] = s
    size, alive, parent = [1] * n, [True] * n, list(range(n))
    heap = [(-s, i, j) for i in range(n) for j, s in nb[i].items() if i < j and s >= 1]
    heapq.heapify(heap)
    while heap:
        neg, i, j = heapq.heappop(heap)
        if not (alive[i] and alive[j]) or j not in nb[i] or \
                abs(nb[i][j] / (size[i] * size[j]) + neg) > 1e-9:
            continue
        if len(nb[i]) < len(nb[j]):
            i, j = j, i
        alive[j] = False; parent[j] = i
        for k, s in nb[j].items():
            if k != i:
                nb[i][k] = nb[i].get(k, 0) + s
                nb[k][i] = nb[i][k]
            nb[k].pop(j, None)
        size[i] += size[j]; nb[j] = {}
        for k, s in nb[i].items():
            avg = s / (size[i] * size[k])
            if avg >= 1:
                heapq.heappush(heap, (-avg, i, k))

    def root(x):
        while parent[x] != x:
            x = parent[x]
        return x
    return [root(i) for i in range(n)]


def _across_languages(mono, names, day, lang, dfn, langs_of, n, p):
    """Join single-language groups that report the same event in different languages.

    A group is described by the names and numbers its articles agree on. Two groups are linked if
    those are similar AND they share enough rare ones: a shared country alone proves nothing.
    """
    mono.sort(key=lambda m: day[m[0]])
    prof = []
    for m in mono:
        c, w = Counter(), Counter()
        for i in m:
            c.update(names[i].keys()); w.update(names[i])
        need = max(1, len(m) / 3)
        prof.append({t: w[t] / len(m) for t in c if c[t] >= need and len(langs_of[t]) > 1 and dfn[t] < 0.1 * n})
    df = Counter(t for d in prof for t in d)
    vocab = {t: k for k, t in enumerate(df)}
    N = _matrix(prof, lambda i, t: math.log(n / dfn[t]), vocab)
    rare = {t: math.log(n / dfn[t]) - 3.5 for t in vocab if t[0] != "@" and math.log(n / dfn[t]) > 3.5}
    first = np.array([day[m[0]] for m in mono]); last = np.array([day[m[-1]] for m in mono])
    cross, gap, edges = p["cross_language"], p["max_gap_days"], []
    # groups can last long, so compare by start day with some slack and check the real gap below
    for i, j, s in _pairs(N, first, gap + 7, cross * 0.6):
        if lang[mono[i][0]] == lang[mono[j][0]] or first[j] - last[i] > gap:
            continue
        both = [t for t in prof[i] if t in rare and t in prof[j]]
        if len(both) >= p["min_shared_names"] and sum(rare[t] for t in both) >= p["min_evidence"]:
            # two groups of several articles each are described more reliably than two single articles
            big = min(len(mono[i]), len(mono[j])) >= 3
            edges.append((i, j, s / (cross * (0.7 if big else 1))))
    root = _link(len(mono), edges)
    out = defaultdict(list)
    for k, m in enumerate(mono):
        out[root[k]].extend(m)
    return [sorted(m) for m in out.values()]


def run(con, cfg, log=print):
    p = cfg["stories"]
    last = con.execute("SELECT MAX(day) FROM articles").fetchone()[0]
    if not last:
        return
    since = (date.fromisoformat(last) - timedelta(days=p["window_days"])).isoformat()
    rows = con.execute(
        "SELECT a.id,a.day,a.lang,a.source,a.title,a.title_src,a.words,t FROM articles a JOIN terms USING(id) "
        "WHERE day>=? AND words>=20 AND COALESCE(site_category,'') NOT IN ('notices') "
        "ORDER BY day, a.scraped, a.id", (since,)).fetchall()
    n = len(rows)
    if not n:
        return
    day = np.array([date.fromisoformat(r[1]).toordinal() for r in rows])
    lang = [r[2] for r in rows]
    ents = defaultdict(list)
    for i, e, c in con.execute("SELECT id,entity,n FROM mentions JOIN articles USING(id) WHERE day>=?", (since,)):
        ents[i].append((e, c))
    words, names = [], []
    for r in rows:
        w, nm = {}, {}
        for t, (c, cap) in json.loads(zlib.decompress(r[7])).items():
            if t.isdigit():
                if len(t) < 2 or _YEAR.fullmatch(t):
                    continue
                w[t] = nm["#" + t] = 1 + math.log(c)
            else:
                w[t] = (1 + math.log(c)) * (1.5 if cap else 1)
                if cap >= 0.8 * c and len(t) > 3:
                    nm[t] = 1 + math.log(c)
        for e, c in ents.get(r[0], ()):
            nm["@" + e] = 1.3 * (1 + math.log(c))
        words.append(w); names.append(nm)

    nl = Counter(lang)
    dfl, dfg, dfn, langs_of = Counter(), Counter(), Counter(), defaultdict(set)
    for w, nm, l in zip(words, names, lang):
        dfg.update(w.keys()); dfl.update((l, t) for t in w); dfn.update(nm.keys())
        for t in nm:
            langs_of[t].add(l)
    W = _matrix(words, lambda i, t: max(math.log(nl[lang[i]] / dfl[lang[i], t]), 0.05),
                {t: k for k, t in enumerate(t for t, c in dfg.items() if c > 1)})

    # near-copies (agency text)
    same, dup_t = p["same_language"], p["duplicate_similarity"]
    copies = defaultdict(list)
    edges = {}
    for i, j, s in _pairs(W, day, p["max_gap_days"], same * 0.5):
        if lang[i] == lang[j]:
            edges[i, j] = s / same
            if s >= dup_t:
                copies[j].append(i)
    # each near-copy points directly at the earliest article it resembles, never via a third one
    dup = list(range(n))
    for j in range(n):
        dup[j] = min((i for i in copies.get(j, ()) if dup[i] == i), default=j)
    find = dup.__getitem__
    log(f"  {n:,} articles since {since}, {len(edges):,} candidate links, "
        f"{sum(find(i) != i for i in range(n)):,} near-copies")
    reps = [i for i in range(n) if find(i) == i]
    pos = {r: k for k, r in enumerate(reps)}
    e2 = {}
    for (i, j), s in edges.items():
        a, b = pos[find(i)], pos[find(j)]
        if a != b:
            k = (a, b) if a < b else (b, a)
            e2[k] = max(e2.get(k, 0), min(s, 2.5))
    root = _link(len(reps), [(a, b, s) for (a, b), s in e2.items()])
    mono = defaultdict(list)
    for i in range(n):
        mono[root[pos[find(i)]]].append(i)
    groups = _across_languages(list(mono.values()), names, day, lang, dfn, langs_of, n, p)

    con.execute("UPDATE articles SET story=NULL, dup_of=NULL WHERE day>=?", (since,))
    con.executemany("UPDATE articles SET dup_of=? WHERE id=?",
                    [(rows[find(i)][0], rows[i][0]) for i in range(n) if find(i) != i])
    con.execute("DELETE FROM stories WHERE last_day>=?", (since,))
    k = 0
    for m in groups:
        if len(m) < 2:
            continue
        sid = "s" + format(zlib.crc32(rows[m[0]][0].encode()), "08x")
        # headline: the most central article that has a real title
        C = np.asarray(W[m].sum(0)).ravel()
        sc = W[m] @ C
        best = max(range(len(m)), key=lambda x: (rows[m[x]][5] == "title", float(sc[x])))
        con.execute("INSERT OR REPLACE INTO stories(id,title,title_lang,first_day,last_day) VALUES(?,?,?,?,?)",
                    (sid, rows[m[best]][4], lang[m[best]], rows[m[0]][1], rows[m[-1]][1]))
        con.executemany("UPDATE articles SET story=? WHERE id=?", [(sid, rows[i][0]) for i in m])
        k += 1
    con.execute("""UPDATE stories SET (articles,originals,sources,regions,languages)=
        (SELECT COUNT(*), SUM(dup_of IS NULL), COUNT(DISTINCT source), COUNT(DISTINCT region), COUNT(DISTINCT lang)
         FROM articles WHERE story=stories.id) WHERE last_day>=?""", (since,))
    # an article the classifier was unsure about takes the topic its story clearly has
    con.execute("UPDATE articles SET topic=NULL, topic_src='model' WHERE topic_src='story' AND day>=?", (since,))
    votes = defaultdict(Counter)
    for st, t in con.execute("SELECT story,topic FROM articles WHERE story IS NOT NULL AND topic IS NOT NULL AND day>=?", (since,)):
        votes[st][t] += 1
    for st, v in votes.items():
        t, c = v.most_common(1)[0]
        if c >= 2 and c >= 0.6 * sum(v.values()):
            con.execute("UPDATE articles SET topic=?, topic_src='story' WHERE story=? AND topic IS NULL", (t, st))
    con.execute("""UPDATE stories SET topic=(SELECT topic FROM articles WHERE story=stories.id AND topic IS NOT NULL
        GROUP BY topic ORDER BY COUNT(*) DESC, topic LIMIT 1) WHERE last_day>=?""", (since,))
    con.commit()
    log(f"  {k:,} stories with at least two articles")
