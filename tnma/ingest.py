"""Read new or changed article files into the database."""
from __future__ import annotations

import gzip
import json
import re
import zlib
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from .text import clean, fold, sentences, stem, tokens

_URL_DATE = re.compile(r"/(20\d\d)[/-](\d{1,2})[/-](\d{1,2})(?=[/-])")
_SUFFIX = re.compile(r"\s+[|–—-]\s+([^|–—]{2,45})$")     # "Headline | Site name"
BOILER_MIN = 5          # a sentence seen in this many articles of a source is site furniture


def article_files(root: Path):
    for p in sorted(root.glob("*/raw/*/*.jsonl*")):
        if not p.name.startswith(".tmp-") and p.name.endswith((".jsonl", ".jsonl.gz")):
            yield p


def article_files_in(folder: Path):
    return [p for p in sorted(folder.glob("*.jsonl*"))
            if not p.name.startswith(".tmp-") and p.name.endswith((".jsonl", ".jsonl.gz"))]


def read(path: Path):
    op = gzip.open if path.suffix == ".gz" else open
    with op(path, "rt", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict) and r.get("id") and r.get("content"):
                yield r


def _h(s: str) -> int:
    return zlib.crc32(fold(s).encode())


def pick_day(r: dict) -> tuple[str, str]:
    """Publication day; else the date in the URL; else the crawl day."""
    scraped = (r.get("date_scraped") or "")[:10]
    try:
        limit = (date.fromisoformat(scraped) + timedelta(days=1)).isoformat()
    except ValueError:
        scraped, limit = "", "9999"
    pub = (r.get("date_published") or "")[:10]
    if re.fullmatch(r"20\d\d-\d\d-\d\d", pub) and pub <= limit:
        # the crawler says when it found no date: "crawled" is the crawl day,
        # "estimated" comes from the article numbers and is right to a day or so
        return pub, {"crawled": "crawled", "url": "url"}.get(r.get("date_source"), "published")
    m = _URL_DATE.search(r.get("url") or "")
    if m:
        try:
            d = date(*map(int, m.groups())).isoformat()
            if d <= limit:
                return d, "url"
        except ValueError:
            pass
    return scraped, "crawled"


def make_terms(title: str, body: str, lang: str, words: int) -> dict:
    """{stem: [count, capitalised count]} with the title counted three times."""
    c: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for t, cap in tokens(title, lang):
        if len(t) > 2 or t.isdigit():
            e = c[stem(t)]; e[0] += 3; e[1] += 3 * (cap > 0)
    for t, cap in tokens(body, lang)[:words]:
        if len(t) > 2 or t.isdigit():
            e = c[stem(t)]; e[0] += 1; e[1] += (cap > 0)
    return dict(c)


def load_source_names(con, cfg_dir: Path):
    if not cfg_dir.is_dir():
        return
    import yaml
    for f in cfg_dir.glob("*.yaml"):
        try:
            for s in (yaml.safe_load(f.read_text(encoding="utf-8")) or {}).get("sources") or []:
                con.execute("INSERT INTO sources(id,name,url) VALUES(?,?,?) ON CONFLICT(id) "
                            "DO UPDATE SET name=excluded.name, url=excluded.url",
                            (s["id"], s.get("name") or s["id"], s.get("url")))
        except Exception as e:  # noqa: BLE001 - one bad config must not stop the run
            print(f"  skipped {f.name}: {e}")


def prune(con, root: Path, known: dict, todo: list) -> dict:
    """Forget articles that were deleted from the crawled files. Only sources with
    a file that became smaller are checked, so normal runs stay fast."""
    gone = {}
    shrunk = {p.parent for p, rel, st in todo if rel in known and st.st_size < known[rel][0]}
    for folder in shrunk:
        ids = set()
        try:
            for p in article_files_in(folder):
                ids.update(r["id"] for r in read(p))
        except (OSError, EOFError, zlib.error):
            continue                            # unreadable right now: never delete on a guess
        old = [i for (i,) in con.execute("SELECT id FROM articles WHERE source=? AND region=?",
                                         (folder.parts[-1], folder.parts[-3])) if i not in ids]
        for table in ("articles", "terms", "mentions"):
            con.executemany(f"DELETE FROM {table} WHERE id=?", [(i,) for i in old])
        if old:
            gone[folder.parts[-1]] = len(old)
    con.commit()
    return gone


def leave_stories(con) -> int:
    """An article whose day was corrected no longer belongs to a story of other days. Recent ones are
    grouped again by stories.py in the same run."""
    n = con.execute("UPDATE articles SET story=NULL, dup_of=NULL WHERE id IN (SELECT a.id FROM articles a "
                    "JOIN stories s ON s.id=a.story WHERE a.day<s.first_day OR a.day>s.last_day)").rowcount
    con.commit()
    return n


def run(con, cfg, base: Path, log=print) -> int:
    root = (base / cfg["input_dir"]).resolve()
    if not root.is_dir():
        raise SystemExit(f"input_dir not found: {root}")
    load_source_names(con, base / cfg.get("source_config_dir", ""))
    known = dict((p, (s, m)) for p, s, m in con.execute("SELECT path,size,mtime FROM files"))
    todo = []
    for p in article_files(root):
        st = p.stat()
        rel = str(p.relative_to(root))
        if known.get(rel) != (st.st_size, st.st_mtime):
            todo.append((p, rel, st))
    log(f"  {len(todo)} new or changed files")
    have = {r[0] for r in con.execute("SELECT id FROM articles")}
    words = cfg["text"]["words"]
    by_source = defaultdict(list)
    for t in todo:
        by_source[t[0].parent].append(t)
    added = 0
    for source, n in prune(con, root, known, todo).items():
        log(f"  {source}: {n:,} articles no longer in the crawled data, removed")
    for folder, files in by_source.items():
        region, source = folder.parts[-3], folder.parts[-1]
        new, seen = [], set()
        for p, rel, st in files:
            try:
                recs = list(read(p))
            except (OSError, EOFError, zlib.error) as e:
                log(f"  unreadable, will retry next run: {rel} ({e})")
                continue
            for r in recs:
                if r["id"] in have or r["id"] in seen:
                    con.execute("UPDATE articles SET wayback=?, site_section=?, site_category=?, day=?, day_src=? WHERE id=?",
                                (r.get("wayback_url"), r.get("section"), r.get("category"), *pick_day(r), r["id"]))
                else:
                    seen.add(r["id"]); new.append(r)
            con.execute("INSERT OR REPLACE INTO files VALUES(?,?,?)", (rel, st.st_size, st.st_mtime))
        if not new:
            con.commit()
            continue
        # sentences repeated across a source's articles are menus, promos, sidebars
        split = [sentences(r["content"]) for r in new]
        cnt = Counter()
        for r, ss in zip(new, split):
            cnt.update({_h(s) for s in ss} | ({_h(clean(r["title"]))} if r.get("title") else set()))
            m = _SUFFIX.search(clean(r.get("title") or ""))
            if m:
                cnt[_h("suffix " + m.group(1))] += 1
        con.executemany("INSERT INTO boilerplate VALUES(?,?,?) ON CONFLICT(source,h) DO UPDATE SET n=n+excluded.n",
                        [(source, h, n) for h, n in cnt.items() if n > 1 or len(new) < 200])
        boiler = {h for (h,) in con.execute("SELECT h FROM boilerplate WHERE source=? AND n>=?", (source, BOILER_MIN))}
        for r, ss in zip(new, split):
            kept = [s for s in ss if _h(s) not in boiler]
            title, tsrc = clean(r.get("title") or ""), "title"
            m = _SUFFIX.search(title)
            if m and _h("suffix " + m.group(1)) in boiler:
                title = title[:m.start()]
            if not title or _h(title) in boiler:
                first = next((s for s in kept if len(s) > 20), "")
                title, tsrc = (first if len(first) <= 110 else first[:110].rsplit(" ", 1)[0] + "…"), "text"
            body = " ".join(kept)
            if tsrc == "title":
                while body.startswith(title):
                    body = body[len(title):].strip()
            lang = r.get("language") or ""
            day, dsrc = pick_day(r)
            terms = make_terms(title, body, lang, words)
            con.execute("INSERT INTO articles(id,url,wayback,title,title_src,lang,region,source,day,day_src,scraped,"
                        "words,site_section,site_category) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (r["id"], r.get("url"), r.get("wayback_url"), title or r.get("url"), tsrc, lang, region, source, day, dsrc,
                         (r.get("date_scraped") or "")[:19], len(body.split()), r.get("section"), r.get("category")))
            con.execute("INSERT OR REPLACE INTO terms VALUES(?,?)",
                        (r["id"], zlib.compress(json.dumps(terms, separators=(",", ":")).encode())))
        con.execute("INSERT INTO sources(id,name,region,lang) VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                    "region=excluded.region, lang=excluded.lang", (source, source, region, new[0].get("language")))
        con.commit()
        added += len(new)
    leave_stories(con)
    return added
