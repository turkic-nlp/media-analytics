"""Write the data files the page loads. They are .js files, not .json, so that the page also
works by double-clicking index.html (browsers block fetch() on file:// pages)."""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from . import names
from .countries import countries
from .db import get_meta
from .topics import TOPICS, quality, settings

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
TYPES = {"PER": "people", "LOC": "places", "ORG": "organisations", "EVENT": "events", "MISC": "other"}
# the site name that Karachay newspapers add to their headlines
_SITE = re.compile(r"\s*[-–—|]\s*Государственное учреждение\b.*$")
_SNAP = re.compile(r"/web/(\d{14})")


def _write(path: Path, name: str, data):
    tmp = path.with_name(path.name + ".tmp")
    # "</" would end a script block if this were ever inlined
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    tmp.write_text(f"TNMA.put({json.dumps(name)},{body});\n", encoding="utf-8")
    tmp.replace(path)


def _read(path: Path):
    s = path.read_text(encoding="utf-8")
    return json.loads(s[s.index(",") + 1:s.rindex(")")])


def on_page(con, cfg, since: str) -> list[list]:
    """[name, type, Wikidata number, description] of every country and of the names that enough articles mention."""
    c = names.settings(cfg)
    land = {v["id"]: k for k, v in countries().items()}
    out = [[k, "countries", v["id"], ""] for k, v in countries().items()]
    for i, n, t, d in con.execute(
            "SELECT e.id,e.name,e.type,e.description FROM entities e JOIN (SELECT entity,COUNT(*) c,COUNT(DISTINCT source) s FROM mentions "
            "JOIN articles USING(id) WHERE day>=? GROUP BY 1) m ON m.entity=e.id WHERE c>=? AND s>1 ORDER BY c DESC,e.id LIMIT ?",
            (since, c["min_articles"], c["most"] + len(out))):
        if i not in land and len(out) < c["most"] + len(land):
            out.append([n, TYPES[t], i, d or ""])
    return out


def homepage(urls) -> str | None:
    """The website that most of these addresses belong to"""
    found = Counter("{0.scheme}://{0.netloc}/".format(urlsplit(u)) for u in urls if re.match(r"https?://[^/]", u or ""))
    return found.most_common(1)[0][0] if found else None


def run(con, cfg, base: Path, log=print):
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

    srcs = [list(r) for r in con.execute("SELECT s.id,COALESCE(s.name,s.id),s.region,s.lang,s.url,COUNT(*) FROM sources s "
                                         "JOIN articles a ON a.source=s.id GROUP BY s.id ORDER BY s.region,s.id")]
    for s in srcs:
        if not s[4]:                # not in the settings of the scraper any more: take the website from its articles
            s[4] = homepage(u for (u,) in con.execute("SELECT url FROM articles WHERE source=?", (s[0],)))
            if s[4] and s[1] == s[0]:
                s[1] = urlsplit(s[4]).netloc.removeprefix("www.")
    regions = [r[0] for r in con.execute("SELECT region FROM articles GROUP BY region ORDER BY COUNT(*) DESC")]
    ri = {r: i for i, r in enumerate(regions)}
    si = {s[0]: i for i, s in enumerate(srcs)}
    ti = {t: i for i, t in enumerate(TOPICS)}
    ents = on_page(con, cfg, c0)
    ei = {e[2]: i for i, e in enumerate(ents)}

    daily = [[dn(d), si[s], ti.get(t, -1), n] for d, s, t, n in con.execute(
        "SELECT day,source,topic,COUNT(*) FROM articles WHERE day>=? GROUP BY 1,2,3", (c0,))]
    _write(out / "daily.js", "daily", daily)
    ent = [[dn(d), ei[e], ri[r], n] for d, e, r, n in con.execute(
        "SELECT day,entity,region,COUNT(*) FROM mentions JOIN articles USING(id) WHERE day>=? GROUP BY 1,2,3", (c0,))
        if e in ei]
    _write(out / "entities.js", "entities", ent)

    # names that appear in the same articles, last 30 days
    p0 = (L - timedelta(days=29)).isoformat()
    pairs = [[ei[a], ei[b], n] for a, b, n in con.execute(
        "SELECT x.entity,y.entity,COUNT(*) c FROM mentions x JOIN mentions y ON x.id=y.id AND x.entity<y.entity "
        "JOIN articles a ON a.id=x.id WHERE a.day>=? GROUP BY 1,2 HAVING c>=5", (p0,)) if a in ei and b in ei]
    _write(out / "pairs.js", "pairs", pairs)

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
        st.append([i, _SITE.sub("", t or "") or t, tl, dn(f), dn(l), n, o, ns, ti.get(topic, -1), [x for kv in r for x in kv],
                   [e for e, c in ents_of[i] if c >= n / 2]])
    _write(out / "stories.js", "stories", st)

    names_in = defaultdict(list)            # Wikidata numbers, as they stay the same when other names are on the page tomorrow
    for i, e in con.execute("SELECT id,entity FROM mentions JOIN articles USING(id) WHERE day>=? ORDER BY id,entity", (a0,)):
        if e in ei:
            names_in[i].append(int(e[1:]))
    # one file per day for the period of the page, one per month for everything before it (the archive)
    days, months = defaultdict(list), defaultdict(list)
    for i, d, t, u, w, s, tp, story, dup, ds in con.execute(
            "SELECT id,day,title,url,wayback,source,topic,story,dup_of,day_src FROM articles ORDER BY day DESC,scraped DESC,id"):
        m = _SNAP.search(w or "")
        row = [_SITE.sub("", t or "") or t, u, m.group(1) if m else 0, si[s], ti.get(tp, -1), story or 0, 1 if dup else 0, 1 if ds == "crawled" else 0]
        if d >= a0:
            days[d].append(row + [names_in[i]] if i in names_in else row)
        else:
            months[d[:7]].append(row[:5] + [0] + row[6:] + [int(d[8:10])])
    for d, rows in days.items():
        _write(out / f"articles-{d}.js", f"articles-{d}", rows)
    for m, rows in months.items():
        _write(out / f"archive-{m}.js", f"archive-{m}", rows)
    for f in [*out.glob("articles-*.js"), *out.glob("archive-*.js")]:
        if f.name[9:-3] not in days and f.name[8:-3] not in months:
            f.unlink(missing_ok=True)
    # number of articles per month, source and topic, of the whole time
    every = [m for (m,) in con.execute("SELECT DISTINCT substr(day,1,7) m FROM articles ORDER BY m DESC")]
    mi = {m: k for k, m in enumerate(every)}
    _write(out / "archive.js", "archive", {"months": every, "files": sorted(months), "counts": [[mi[m], si[s], ti.get(t, -1), n] for m, s, t, n in con.execute(
        "SELECT substr(day,1,7),source,topic,COUNT(*) FROM articles GROUP BY 1,2,3")]})

    q = quality()
    tot = con.execute("SELECT COUNT(*),SUM(topic IS NOT NULL),SUM(wayback IS NOT NULL),SUM(day_src='crawled'),MIN(day) FROM articles").fetchone()
    _write(out / "meta.js", "meta", {
        "generated": datetime.now(timezone.utc).isoformat(timespec="minutes"), "day0": c0, "last": last,
        "articleDays": sorted(days), "topics": TOPICS,
        "regionIds": regions,
        "iso": {str(ei[v["id"]]): v["map"] for v in countries().values()},
        "regions": [REGIONS.get(r, r.replace("_", " ").title()) for r in regions],
        "sources": [[s[0], s[1], ri[s[2]], LANGS.get(s[3], s[3]), s[4], s[5]] for s in srcs],
        "entities": ents, "words": cfg["text"]["words"],
        "langs": LANGS,
        "quality": {(LANGS.get(k, k) if k != "azb" else "South Azerbaijani"): v for k, v in q.items()},
        "topicModel": get_meta(con, "topic_model", ""), "topicMissing": int(get_meta(con, "topic_missing", 0)),
        "namesModel": get_meta(con, "names_model", ""), "namesMissing": int(get_meta(con, "names_missing", 0)),
        "storiesModel": get_meta(con, "stories_model", ""), "storiesMissing": int(get_meta(con, "stories_missing", 0)),
        "minConfidence": settings(cfg)["min_confidence"],
        "totals": {"articles": tot[0], "withTopic": tot[1], "archived": tot[2], "crawlDate": tot[3], "since": tot[4]},
    })
    size = sum(f.stat().st_size for f in out.glob("*.js"))
    log(f"  {len(st):,} stories, {sum(map(len, days.values())):,} articles, {sum(map(len, months.values())):,} more in the archive, {size/1e6:.1f} MB")
