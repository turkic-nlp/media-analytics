"""Write the data files the page loads. They are .js files, not .json, so that the page also
works by double-clicking index.html (browsers block fetch() on file:// pages)."""
from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .db import get_meta
from .topics import TOPICS

REGIONS = {
    "turkey": "Türkiye", "azerbaijan": "Azerbaijan", "kazakhstan": "Kazakhstan", "uzbekistan": "Uzbekistan",
    "kyrgyzstan": "Kyrgyzstan", "turkmenistan": "Turkmenistan", "southern_azerbaijan": "South Azerbaijan (Iran)",
    "uyghur": "Uyghur", "karakalpakstan": "Karakalpakstan", "tatarstan": "Tatarstan",
    "bashkortostan": "Bashkortostan", "chuvashia": "Chuvashia", "crimea": "Crimean Tatar", "gagauzia": "Gagauzia",
    "sakha": "Sakha", "tuva": "Tuva", "khakassia": "Khakassia", "altai": "Altai", "nogai": "Nogai", "kumyk": "Kumyk",
    "karachay_balkar": "Karachay-Balkar",
}
LANGS = {"tur": "Turkish", "aze": "Azerbaijani", "az": "Azerbaijani", "azb": "Azerbaijani", "kaz": "Kazakh",
         "uzb": "Uzbek", "kir": "Kyrgyz", "tuk": "Turkmen", "uig": "Uyghur", "kaa": "Karakalpak", "tat": "Tatar",
         "bak": "Bashkir", "chv": "Chuvash", "crh": "Crimean Tatar", "gag": "Gagauz", "sah": "Sakha", "tyv": "Tuvan",
         "kjh": "Khakas", "alt": "Altai", "nog": "Nogai", "kum": "Kumyk", "krc": "Karachay-Balkar"}
_SNAP = re.compile(r"/web/(\d{14})")


def _write(path: Path, name: str, data):
    tmp = path.with_name(path.name + ".tmp")
    # "</" would end a script block if this were ever inlined
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    tmp.write_text(f"TNMA.put({json.dumps(name)},{body});\n", encoding="utf-8")
    tmp.replace(path)


def run(con, cfg, base: Path, entities, log=print):
    out = base / cfg["site_dir"] / "data"
    out.mkdir(parents=True, exist_ok=True)
    last = con.execute("SELECT MAX(day) FROM articles").fetchone()[0]
    if not last:
        log("  database is empty")
        return
    L = date.fromisoformat(last)
    c0 = (L - timedelta(days=cfg["site"]["chart_days"] - 1)).isoformat()
    a0 = (L - timedelta(days=cfg["site"]["article_days"] - 1)).isoformat()
    base_day = date.fromisoformat(c0)

    def dn(d):
        return (date.fromisoformat(d) - base_day).days

    srcs = con.execute("SELECT s.id,COALESCE(s.name,s.id),s.region,s.lang,s.url,COUNT(*) FROM sources s "
                       "JOIN articles a ON a.source=s.id GROUP BY s.id ORDER BY s.region,s.id").fetchall()
    regions = [r[0] for r in con.execute("SELECT region FROM articles GROUP BY region ORDER BY COUNT(*) DESC")]
    ri = {r: i for i, r in enumerate(regions)}
    si = {s[0]: i for i, s in enumerate(srcs)}
    ti = {t: i for i, t in enumerate(TOPICS)}
    ei = {e: i for i, e in enumerate(entities.names)}

    daily = [[dn(d), si[s], ti.get(t, -1), n] for d, s, t, n in con.execute(
        "SELECT day,source,topic,COUNT(*) FROM articles WHERE day>=? GROUP BY 1,2,3", (c0,))]
    _write(out / "daily.js", "daily", daily)
    ent = [[dn(d), ei[e], ri[r], n] for d, e, r, n in con.execute(
        "SELECT day,entity,region,COUNT(*) FROM mentions JOIN articles USING(id) WHERE day>=? GROUP BY 1,2,3", (c0,))
        if e in ei]
    _write(out / "entities.js", "entities", ent)

    reg_of, ents_of = defaultdict(dict), defaultdict(list)
    for s, r, n in con.execute("SELECT story,region,COUNT(*) FROM articles WHERE story IS NOT NULL AND day>=? GROUP BY 1,2", (a0,)):
        reg_of[s][ri[r]] = n
    for s, e, n in con.execute("SELECT story,entity,COUNT(*) c FROM mentions JOIN articles USING(id) "
                               "WHERE story IS NOT NULL AND day>=? GROUP BY 1,2 ORDER BY c DESC", (a0,)):
        if e in ei and len(ents_of[s]) < 5:
            ents_of[s].append((ei[e], n))
    st = []
    for i, t, tl, f, l, n, o, ns, nr, topic in con.execute(
            "SELECT id,title,title_lang,first_day,last_day,articles,originals,sources,regions,topic FROM stories "
            "WHERE first_day>=? AND articles>=? ORDER BY last_day DESC, articles DESC",
            (a0, cfg["site"]["story_min_articles"])):
        r = sorted(reg_of[i].items(), key=lambda x: -x[1])
        st.append([i, t, tl, dn(f), dn(l), n, o, ns, ti.get(topic, -1), [x for kv in r for x in kv],
                   [e for e, c in ents_of[i] if c >= n / 2]])
    _write(out / "stories.js", "stories", st)

    days = defaultdict(list)
    for i, d, t, u, w, s, tp, ts, story, dup, ds in con.execute(
            "SELECT id,day,title,url,wayback,source,topic,topic_src,story,dup_of,day_src FROM articles "
            "WHERE day>=? ORDER BY scraped DESC,id", (a0,)):
        m = _SNAP.search(w or "")
        days[d].append([t, u, m.group(1) if m else 0, si[s], ti.get(tp, -1), story or 0, 1 if dup else 0,
                        1 if ds == "crawled" else 0])
    for d, rows in days.items():
        _write(out / f"articles-{d}.js", f"articles-{d}", rows)
    for f in out.glob("articles-*.js"):
        if f.name[9:-3] not in days:
            f.unlink(missing_ok=True)

    q = json.loads(get_meta(con, "topic_quality", "{}"))
    tot = con.execute("SELECT COUNT(*),SUM(topic IS NOT NULL),SUM(wayback IS NOT NULL),SUM(day_src='crawled'),MIN(day) FROM articles").fetchone()
    _write(out / "meta.js", "meta", {
        "generated": datetime.now(timezone.utc).isoformat(timespec="minutes"), "day0": c0, "last": last,
        "articleDays": sorted(days), "topics": TOPICS,
        "regions": [REGIONS.get(r, r.replace("_", " ").title()) for r in regions],
        "sources": [[s[0], s[1], ri[s[2]], LANGS.get(s[3], s[3]), s[4], s[5]] for s in srcs],
        "entities": [[e, entities.types[e]] for e in entities.names],
        "langs": LANGS,
        "quality": {(LANGS.get(k, k) if k != "az" else "South Azerbaijani"): v for k, v in q.items()},
        "training": json.loads(get_meta(con, "topic_training_size", "[0,0]")),
        "minConfidence": cfg["topics"]["min_confidence"],
        "totals": {"articles": tot[0], "withTopic": tot[1], "archived": tot[2], "crawlDate": tot[3], "since": tot[4]},
    })
    size = sum(f.stat().st_size for f in out.glob("*.js"))
    log(f"  {len(st):,} stories, {sum(map(len, days.values())):,} articles, {size/1e6:.1f} MB")
