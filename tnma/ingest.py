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
        return pub, "published"
    m = _URL_DATE.search(r.get("url") or "")
    if m:
        try:
            d = date(*map(int, m.groups())).isoformat()
            if d <= limit:
                return d, "url"
        except ValueError:
            pass
    return scraped, "crawled"


def make_terms(title: str, body: str, lang: str, words: int) -> tuple[dict, list]:
    """{stem: [count, capitalised count]} with the title counted three times,
    plus the token list for entity matching."""
    toks = tokens(title, lang)
    btoks = tokens(body, lang)[:words]
    c: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for t, cap in toks:
        if len(t) > 2 or t.isdigit():
            e = c[stem(t)]; e[0] += 3; e[1] += 3 * (cap > 0)
    for t, cap in btoks:
        if len(t) > 2 or t.isdigit():
            e = c[stem(t)]; e[0] += 1; e[1] += (cap > 0)
    return dict(c), toks + [("|", 0)] + btoks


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


def run(con, cfg, base: Path, entities, log=print) -> int:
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
                    con.execute("UPDATE articles SET wayback=?, site_section=?, site_category=? WHERE id=?",
                                (r.get("wayback_url"), r.get("section"), r.get("category"), r["id"]))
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
            terms, toks = make_terms(title, body, lang, words)
            con.execute("INSERT INTO articles(id,url,wayback,title,title_src,lang,region,source,day,day_src,scraped,"
                        "words,site_section,site_category) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (r["id"], r.get("url"), r.get("wayback_url"), title or r.get("url"), tsrc, lang, region, source, day, dsrc,
                         (r.get("date_scraped") or "")[:19], len(body.split()), r.get("section"), r.get("category")))
            con.execute("INSERT OR REPLACE INTO terms VALUES(?,?)",
                        (r["id"], zlib.compress(json.dumps(terms, separators=(",", ":")).encode())))
            con.executemany("INSERT OR REPLACE INTO mentions VALUES(?,?,?)",
                            [(r["id"], e, n) for e, n in entities.find(toks, lang).items()])
        con.execute("INSERT INTO sources(id,name,region,lang) VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                    "region=excluded.region, lang=excluded.lang", (source, source, region, new[0].get("language")))
        con.commit()
        added += len(new)
    return added


def rescan_entities(con, cfg, base: Path, entities, log=print):
    """entities.yaml changed: find the names again in all articles already in the database."""
    root = (base / cfg["input_dir"]).resolve()
    have = {r[0] for r in con.execute("SELECT id FROM articles")}
    con.execute("DELETE FROM mentions")
    boiler = defaultdict(set)
    for s, h in con.execute("SELECT source,h FROM boilerplate WHERE n>=?", (BOILER_MIN,)):
        boiler[s].add(h)
    for p in article_files(root):
        b = boiler[p.parts[-2]]
        try:
            for r in read(p):
                if r["id"] not in have:
                    continue
                lang = r.get("language") or ""
                body = " ".join(s for s in sentences(r["content"]) if _h(s) not in b)
                toks = tokens(clean(r.get("title") or ""), lang) + [("|", 0)] + tokens(body, lang)[:cfg["text"]["words"]]
                con.executemany("INSERT OR REPLACE INTO mentions VALUES(?,?,?)",
                                [(r["id"], e, n) for e, n in entities.find(toks, lang).items()])
        except (OSError, EOFError, zlib.error) as e:
            log(f"  unreadable: {p.name} ({e})")
    con.commit()


def suggest(cfg, base: Path, entities, files=400, top=60, log=print):
    """Frequent capitalised word pairs that entities.yaml does not cover yet."""
    root = (base / cfg["input_dir"]).resolve()
    recent = sorted(article_files(root), key=lambda p: p.stat().st_mtime)[-files:]
    seen, langs, example = Counter(), defaultdict(set), {}
    word = re.compile(r"[^\W\d_]+")
    for p in recent:
        for r in read(p):
            text = clean(r["content"][:1500]); lang = r.get("language") or ""
            ws = [m.group() for m in word.finditer(text)]
            pairs = {}
            for a, b in zip(ws, ws[1:]):
                if len(a) > 2 and len(b) > 2 and a[0].isupper() and b[0].isupper() and not a.isupper():
                    if not entities.find(tokens(f"{a} {b}", lang), lang):
                        pairs[fold(a, lang)[:7], fold(b, lang)[:5]] = f"{a} {b}"
            for k, ex in pairs.items():
                seen[k] += 1; langs[k].add(lang); example.setdefault(k, ex)
    for k, n in sorted(seen.items(), key=lambda x: (-len(langs[x[0]]) * x[1]))[:top]:
        log(f"{n:6}  {len(langs[k]):2} languages  {example[k]}")
