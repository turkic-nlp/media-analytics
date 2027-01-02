#!/usr/bin/env python3
"""Rebuild this dataset with its texts: download the articles from the Wayback Machine and put the annotations back.

    python download_articles.py                       # everything that is archived today; stop with Ctrl-C, start again to go on
    python download_articles.py --limit 50            # a quick test
    python download_articles.py --lang kaz,kir        # some languages
    python download_articles.py --known-only          # only articles with a snapshot link, no search for the others

Needs Python 3.9 or newer and nothing else. Run it in the folder of the dataset (git clone), or anywhere with
--repo turkicnlp/turkic-ner (or turkicnlp/turkic-news-topics); then the annotations are downloaded first.

Result: text/train.jsonl, text/dev.jsonl and text/test.jsonl, with the text and the annotations at the right places. Load them with
datasets.load_dataset("json", data_files={"train": "text/train.jsonl", ...}). They are written at the end, also after Ctrl-C.

How it works. The dataset does not contain the texts, only a fingerprint (hash) of every sentence. The script opens the snapshot of an
article, looks for the sentences with these fingerprints and joins them. So the text is the annotated one, whatever else is on the page. If
the article was changed, the changed sentences are missing; an article counts if at least 90 % of its letters are found (--min-share).
Articles without a snapshot link are looked up in the Wayback Machine, because more of them are archived over time. Everything
downloaded is kept in wayback_cache.sqlite and not requested again; use the same file for both datasets (--cache), they share articles.

The Wayback Machine is a free service and blocks fast clients for a while, so the script sends 12 requests per minute.
"""
import argparse
import collections
import gzip
import hashlib
import html
import json
import os
import re
import signal
import socket
import sqlite3
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zlib
from html.parser import HTMLParser

SPLITS = ("train", "dev", "test")
ARCHIVE = "https://web.archive.org/web/"
AGENT = "Mozilla/5.0 (compatible; turkicnlp-datasets/1.0; +https://huggingface.co/turkicnlp)"
OPENING, CLOSING, EITHER = set("«„‟([{<¿¡#№$€£₺₸+-–—•@"), set(".,;:!?…»)]}>%؟،؛۔"), set("\"'“”‘’")

# ----------------------------------------------------------------------------- letters and fingerprints


def letters(text):
    """Letters and digits of a text in lower case, and the place of each one. Spaces, punctuation and accents written as separate
    characters do not count, so the result is the same however the page was formatted. The text must be in NFC."""
    out, at = [], []
    for i, ch in enumerate(text):
        if ch.isalnum():
            for c in ch.lower():
                if c.isalnum():
                    out.append(c)
                    at.append(i)
    return "".join(out), at


def fingerprint(s):
    return hashlib.blake2b(s.encode("utf-8"), digest_size=8).hexdigest()


def checksum(text):
    return hashlib.sha256(" ".join(text.split()).encode("utf-8")).hexdigest()[:16]


def parse_fingerprints(s):
    return [(int(n), h) for n, h in (x.split(":") for x in s.split())]


class Source:
    """One text in which sentences are searched"""

    def __init__(self, text):
        self.text = text
        self.letters, self.at = letters(text)
        at = self.at
        self.starts = [i for i in range(len(at)) if not i or at[i] - at[i - 1] > 1]       # first letters of words

    def has(self, i, n, h):
        return i + n <= len(self.letters) and fingerprint(self.letters[i:i + n]) == h

    def search(self, wanted, everywhere=False):
        """{(length, fingerprint): [places]}"""
        by, out = collections.defaultdict(set), collections.defaultdict(list)
        for n, h in wanted:
            by[n].add(h)
        for n, hs in by.items():
            for i in range(len(self.letters)) if everywhere else self.starts:
                if i + n > len(self.letters):
                    break
                f = fingerprint(self.letters[i:i + n])
                if f in hs:
                    out[n, f].append(i)
        return out


def find(prints, texts):
    """Where each sentence stands: [(number of the text, first letter) or None]. Texts are tried in their order."""
    found = [None] * len(prints)
    for t, text in enumerate(texts):
        left = [k for k in range(len(prints)) if found[k] is None]
        if not left or not text:
            continue
        src = Source(text)
        places = None
        for everywhere in (False, True):
            left = [k for k in left if found[k] is None]
            if not left or everywhere and (len(src.letters) > 300000 or len({prints[k][0] for k in left}) > 12):
                break
            places = None
            cursor = 0
            for k in range(len(prints)):
                n, h = prints[k]
                if found[k] is not None:
                    if found[k][0] == t:
                        cursor = found[k][1] + n
                    continue
                if src.has(cursor, n, h):                       # goes on where the last sentence ended
                    found[k] = (t, cursor)
                else:
                    if places is None:
                        places = src.search([prints[j] for j in left], everywhere)
                    p = places.get((n, h))
                    if not p:
                        continue
                    found[k] = (t, next((i for i in p if i >= cursor), p[0]))
                cursor = found[k][1] + n
    return found


def assemble(prints, found, texts, title_letters):
    """(text, {old letter number: new letter number} as a list of (old start, new start, length), place of every letter in the text)"""
    srcs = {t: letters(texts[t])[1] for t in {f[0] for f in found if f}}
    runs, old = [], 0
    for (n, _), f in zip(prints, found):
        if f:
            title = old < title_letters
            last = runs[-1] if runs else None
            if last and last["t"] == f[0] and last["end"] == f[1] and last["title"] == title:
                last["end"] += n
            else:
                runs.append({"t": f[0], "start": f[1], "end": f[1] + n, "title": title})
        old += n
    text = ""
    for r in runs:
        whole, at = texts[r["t"]], srcs[r["t"]]
        a, b = at[r["start"]], at[r["end"] - 1] + 1
        # punctuation that belongs to the sentence; a quotation mark does if there is no letter on its other side
        while a > 0 and (whole[a - 1] in OPENING or whole[a - 1] in EITHER and (a < 2 or whole[a - 2].isspace() or whole[a - 2] in OPENING)):
            a -= 1
        while b < len(whole) and (whole[b] in CLOSING or unicodedata.category(whole[b]) in ("Mn", "Me") or
                                  whole[b] in EITHER and (b + 1 >= len(whole) or whole[b + 1].isspace() or whole[b + 1] in CLOSING)):
            b += 1
        part = " ".join(whole[a:b].split())
        text += ("\n" if r["title"] is False and text and runs[0]["title"] and "\n" not in text else " " if text else "") + part
    moved, old, new = [], 0, 0
    for (n, _), f in zip(prints, found):
        if f:
            moved.append((old, new, n))
            new += n
        old += n
    return text, moved, letters(text)[1]


def place(moved, at, start, end, text):
    """Characters of a name, given by its letters in the annotated text; None if a part of it was not found"""
    new = []
    for old, to, n in moved:
        if old < end and start < old + n:
            new.append((max(start, old) - old + to, min(end, old + n) - old + to))
    if not new or sum(b - a for a, b in new) != end - start or new[-1][1] - new[0][0] != end - start:
        return None
    a, b = at[new[0][0]], at[new[-1][1] - 1] + 1
    while b < len(text) and unicodedata.category(text[b]) in ("Mn", "Me"):
        b += 1
    if text[a:b].count("(") == text[a:b].count(")") + 1 and text[b:b + 1] == ")":         # Саха (Якутия)
        b += 1
    return [a, b]


def rebuild(row, texts):
    """The row with its text, or (None, share of the letters that were found)"""
    prints = parse_fingerprints(row["fingerprints"])
    found = find(prints, texts)
    total = sum(n for n, _ in prints)
    share = sum(n for (n, _), f in zip(prints, found) if f) / total if total else 0
    if not share:
        return None, 0.0
    text, moved, at = assemble(prints, found, texts, row["title_letters"])
    out = {k: v for k, v in row.items() if k not in ("fingerprints", "title_letters", "text_sha256", "entities", "unsure")}
    out.update(text=text, share_found=round(share, 4), exact=checksum(text) == row["text_sha256"])
    if "entities" in row:
        out["entities"] = []
        for e in row["entities"]:
            m = [p for p in (place(moved, at, a, b, text) for a, b in e["mentions"]) if p]
            if m:
                out["entities"].append(dict(e, name=e["name"] or text[m[0][0]:m[0][1]], mentions=[{"start": a, "end": b, "text": text[a:b]} for a, b in m]))
        out["unsure"] = [p for p in (place(moved, at, a, b, text) for a, b in row["unsure"]) if p]
    return out, share


# ----------------------------------------------------------------------------- text of a web page

BLOCK = set("address article aside blockquote br button caption dd div dl dt fieldset figcaption figure footer form h1 h2 h3 h4 h5 h6 header hr li main nav "
            "ol option p pre section select table tbody td tfoot th thead tr ul video iframe body title".split())


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.seen, self.head, self.scripts, self.skip, self.in_title = [], [], [], None, False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip = tag
        elif tag == "meta":
            c = dict(attrs).get("content")
            if c and len(c) > 15:
                self.head.append(c)
        elif tag in BLOCK:
            self.seen.append("\n")
        if tag == "title":
            self.in_title = True

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag in ("script", "style"):
            self.skip = None

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = None
        elif tag in BLOCK:
            self.seen.append("\n")
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.skip == "script":
            self.scripts.append(data)
        elif self.skip is None:
            (self.head if self.in_title else self.seen).append(data)


def tidy(s):
    return unicodedata.normalize("NFC", html.unescape(s))


_U = re.compile(r"\\u([0-9a-fA-F]{4})")


def script_text(s):
    """Some sites keep the article only in the data of their scripts"""
    s = _U.sub(lambda m: chr(int(m[1], 16)), s.replace("\\\\", "\\"))
    s = s.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    s = s.replace("\\n", "\n").replace("\\r", " ").replace("\\t", " ").replace('\\"', '"').replace("\\/", "/")
    s = html.unescape(s)
    s = re.sub(r"</?(?:{})\b[^>]*>".format("|".join(sorted(BLOCK))), "\n", s, flags=re.I)
    return tidy(re.sub(r"<[^<>]{0,2000}>", "", s))


def page_texts(source):
    """[visible text, title and descriptions, text in scripts] of an HTML page"""
    p = Page()
    try:
        p.feed(source)
        p.close()
    except Exception:                                   # broken HTML: what was read so far is still useful
        pass
    return [tidy("".join(p.seen)), tidy("\n".join(p.head)), script_text("\n".join(p.scripts))]


_CHARSET = re.compile(rb"charset\s*=\s*[\"']?\s*([\w-]+)", re.I)


def decode(data, header):
    """Text of a page, in the encoding that it names"""
    names = [m for m in (re.search(r"charset=([\w-]+)", header or "", re.I), ) if m]
    names = [names[0][1]] if names else []
    m = _CHARSET.search(data[:4096])
    names += [m[1].decode()] if m else []
    for n in ["utf-8"] + names:                         # wrong names are frequent, and nothing else is valid UTF-8 by chance
        try:
            return data.decode(n)
        except (LookupError, UnicodeDecodeError):
            continue
    for n in names + ["utf-8"]:
        try:
            return data.decode(n, "replace")
        except LookupError:
            continue


# ----------------------------------------------------------------------------- Wayback Machine


class Stop(Exception):
    pass


class Wayback:
    def __init__(self, per_minute, say=print):
        self.gap, self.next, self.pause, self.say, self.requests = 60 / per_minute, 0.0, 60, say, 0

    def get(self, url):
        """(status, address at the end, body, content type). status: ok, none (not archived), error"""
        for attempt in range(6):
            wait = self.next - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self.next = time.monotonic() + self.gap
            self.requests += 1
            req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept-Encoding": "gzip, identity", "Accept": "text/html,*/*"})
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    data = r.read(20_000_000)
                    self.pause = 60
                    kind = (r.headers.get("Content-Encoding") or "").lower()
                    if kind not in ("", "gzip", "identity", "deflate", "none") and data[:2] != b"\x1f\x8b":
                        return "packed", r.geturl(), b"", ""
                    if data[:2] == b"\x1f\x8b":
                        data = zlib.decompressobj(47).decompress(data)
                    elif kind == "deflate":
                        try:
                            data = zlib.decompress(data)
                        except zlib.error:
                            data = zlib.decompress(data, -15)
                    return "ok", r.geturl(), data, r.headers.get("Content-Type") or ""
            except urllib.error.HTTPError as e:
                if e.code == 429 or e.code in (502, 503, 504):
                    self._rest("busy" if e.code != 429 else "asks us to slow down", e.headers.get("Retry-After"))
                    continue
                if e.code in (400, 403, 404, 410, 451):
                    return "none", url, b"", ""
                return "error", url, b"", ""
            except (urllib.error.URLError, socket.timeout, ConnectionError, zlib.error, OSError) as e:
                reason = str(getattr(e, "reason", e))
                if "refused" in reason.lower() or "reset" in reason.lower():
                    self._rest("refuses the connection")
                    continue
                if attempt >= 2:
                    return "error", url, b"", ""
                time.sleep(5)
            except Exception:                           # for example a redirect to an address that Python can't read
                return "error", url, b"", ""
        return "error", url, b"", ""

    def _rest(self, why, seconds=None):
        s = int(seconds) if str(seconds or "").isdigit() else self.pause
        self.say("  The Wayback Machine {}. Waiting {} s ...".format(why, s))
        self.pause = min(900, self.pause * 2)
        time.sleep(s)


_SNAP = re.compile(r"/web/(\d{4,14})(?:[a-z]{2}_)?/(.+)", re.S)


def safe(url):
    """Addresses with letters of other scripts, as Python needs them"""
    p = urllib.parse.urlsplit(url)
    host = p.netloc
    try:
        host.encode("ascii")
    except UnicodeEncodeError:
        host = host.encode("idna").decode()
    q = lambda s: urllib.parse.quote(s, safe="%/:=&?~#+!$,;'@()*[]")  # noqa: E731
    return urllib.parse.urlunsplit((p.scheme, host, q(p.path), q(p.query), ""))


def snapshot(wb, row):
    """(status, link to the snapshot, texts)"""
    m = _SNAP.search(row["wayback_url"] or "")
    near = row["date_crawled"].replace("-", "") + "120000"
    tries = [(m[1], m[2])] if m else []
    tries.append((near, row["url"]))
    best = ("none", None, None)
    for stamp, url in tries:
        for mode in ("id_", "if_"):                     # as archived; or as shown, if the archived form can't be read
            status, final, data, kind = wb.get(ARCHIVE + "{}{}/{}".format(stamp, mode, safe(url)))
            if status != "packed":
                break
        if status == "ok":
            f = _SNAP.search(final)
            link = "https://web.archive.org/web/{}/{}".format(f[1], f[2]) if f else row["wayback_url"]
            texts = page_texts(decode(data, kind))
            share = rebuild(row, texts)[1]
            if share >= .9:
                return "ok", link, texts
            if best[0] != "ok" or share > best[3]:
                best = ("ok", link, texts, share)
        elif best[0] == "none":
            best = (("error" if status in ("error", "packed") else "none"), None, None)
    return best[:3]


# ----------------------------------------------------------------------------- files


class Cache:
    def __init__(self, path):
        self.con = sqlite3.connect(path)
        self.con.execute("CREATE TABLE IF NOT EXISTS page(id TEXT PRIMARY KEY, status TEXT, link TEXT, checked REAL, texts BLOB)")

    def status(self):
        return {i: (s, t) for i, s, t in self.con.execute("SELECT id,status,checked FROM page")}

    def put(self, i, status, link, texts):
        blob = zlib.compress(json.dumps(texts, ensure_ascii=False).encode("utf-8", "surrogatepass"), 6) if texts else None
        self.con.execute("INSERT OR REPLACE INTO page VALUES(?,?,?,?,?)", (i, status, link, time.time(), blob))
        self.con.commit()

    def get(self, i):
        r = self.con.execute("SELECT link,texts FROM page WHERE id=? AND status='ok'", (i,)).fetchone()
        return (r[0], json.loads(zlib.decompress(r[1]))) if r else (None, None)


def load(folder, repo, name):
    path = os.path.join(folder, "data", name)
    if not os.path.exists(path):
        if not repo:
            sys.exit("There is no {}. Run this in the folder of the dataset, or give its name: --repo turkicnlp/turkic-ner".format(path))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        url = "https://huggingface.co/datasets/{}/resolve/main/data/{}".format(repo, name)
        print("Downloading", url)
        try:
            urllib.request.urlretrieve(url, path + ".part")
        except urllib.error.HTTPError as e:
            if e.code in (401, 404) and name.startswith("sib200"):
                return []
            sys.exit("{}: {}".format(url, e))
        os.replace(path + ".part", path)
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return [json.loads(x) for x in fh]


TOKEN = re.compile(r"[^\W_]+(?:['’‘ʻʼ`´′][^\W_]+)*|[^\w\s]|_")


def conll(row):
    """One token per line with its BIO label; a dash where the annotating models did not agree"""
    spans = sorted((m["start"], m["end"], e["type"]) for e in row["entities"] for m in e["mentions"])
    out = ["# id = " + row["id"], "# lang = " + row["lang"]]
    for m in TOKEN.finditer(row["text"]):
        s, e = m.span()
        hit = next((x for x in spans if x[0] < e and s < x[1]), None)
        tag = ("B-" if s <= hit[0] else "I-") + hit[2] if hit else "-" if any(a < e and s < b for a, b in row["unsure"]) else "O"
        out.append(m.group() + "\t" + tag)
    return "\n".join(out) + "\n\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", help="name of the dataset on Hugging Face, if its files are not here")
    ap.add_argument("--out", default="text", help="folder for the result (default: text)")
    ap.add_argument("--cache", default="wayback_cache.sqlite", help="file with everything that was downloaded")
    ap.add_argument("--split", help="only these parts, for example test or dev,test")
    ap.add_argument("--lang", help="only these languages, for example kaz,kir")
    ap.add_argument("--limit", type=int, help="download at most so many articles in this run")
    ap.add_argument("--minutes", type=float, help="stop after this time")
    ap.add_argument("--per-minute", type=float, default=12, help="requests per minute (default 12)")
    ap.add_argument("--known-only", action="store_true", help="do not search for snapshots of articles without a link")
    ap.add_argument("--recheck-days", type=float, default=7, help="search again for an article that was not archived after so many days (default 7)")
    ap.add_argument("--min-share", type=float, default=.9, help="an article counts if at least this part of its letters is found (default 0.9)")
    ap.add_argument("--write-only", action="store_true", help="download nothing, only write the result from the cache")
    ap.add_argument("--conll", action="store_true", help="names: also write .conll files, one token per line with BIO labels")
    a = ap.parse_args()
    here = os.path.dirname(os.path.abspath(__file__))
    folder = here if os.path.isdir(os.path.join(here, "data")) else os.getcwd()
    parts = a.split.split(",") if a.split else list(SPLITS)
    langs = set(a.lang.split(",")) if a.lang else None
    if set(parts) - set(SPLITS):
        sys.exit("--split can be train, dev and test")
    rows = {s: [r for r in load(folder, a.repo, s + ".jsonl.gz") if not langs or r["lang"] in langs] for s in parts}
    cache, wb = Cache(a.cache), Wayback(a.per_minute)
    have = cache.status()
    now = time.time()

    def due(r):
        s, t = have.get(r["id"], (None, 0))
        return s is None and (r["wayback_url"] or not a.known_only) or s == "error" or s == "none" and not a.known_only and now - t > a.recheck_days * 86400
    # known snapshots first, then the others; mixed, so that a part of the work already gives a balanced dataset
    todo = sorted((r for s in parts for r in rows[s] if due(r)), key=lambda r: (not r["wayback_url"], hashlib.md5(r["id"].encode()).digest()))
    if a.write_only:
        todo = []
    if a.limit is not None:
        todo = todo[:a.limit]
    stop = []
    if todo:
        known = sum(bool(r["wayback_url"]) for r in todo)
        print("{:,} articles to download: {:,} with a snapshot link, {:,} to look up. At {:g} requests per minute about {:.1f} hours. Ctrl-C stops and writes the result.".format(
            len(todo), known, len(todo) - known, a.per_minute, len(todo) / a.per_minute / 60), flush=True)
        signal.signal(signal.SIGINT, lambda *x: (stop.append(1), print("\nStopping after this article ...", flush=True)) if not stop else os._exit(130))
    n, t0, shown = collections.Counter(), time.monotonic(), time.monotonic()
    for k, r in enumerate(todo, 1):
        status, link, texts = snapshot(wb, r)
        cache.put(r["id"], status, link, texts)
        if status == "ok":
            share = rebuild(r, texts)[1]
            n["found" if share >= a.min_share else "changed"] += 1
            if share < a.min_share and a.limit:
                print("  {:.0%} of the text found: {}".format(share, link))
        else:
            n[status] += 1
        if time.monotonic() - shown > 30 or k == len(todo):
            shown = time.monotonic()
            print("  {:,} of {:,}: {:,} found, {:,} changed or unreadable, {:,} not archived, {:,} errors; {:.0f} min left".format(
                k, len(todo), n["found"], n["changed"], n["none"], n["error"], (len(todo) - k) * (shown - t0) / k / 60), flush=True)
        if stop or a.minutes and time.monotonic() - t0 > a.minutes * 60:
            break

    os.makedirs(a.out, exist_ok=True)
    table = collections.defaultdict(collections.Counter)
    for s in parts:
        sib = [r for r in load(folder, a.repo, "sib200_{}.jsonl.gz".format(s)) if not langs or r["lang"] in langs] if rows[s] and "entities" not in rows[s][0] else []
        path = os.path.join(a.out, s + ".jsonl")
        tags = open(os.path.join(a.out, s + ".conll"), "w", encoding="utf-8") if a.conll and rows[s] and "entities" in rows[s][0] else None
        with open(path + ".part", "w", encoding="utf-8") as fh:
            for r in rows[s]:
                table[s]["all"] += 1
                link, texts = cache.get(r["id"])
                if not texts:
                    continue
                x, share = rebuild(r, texts)
                if share < a.min_share:
                    table[s]["changed"] += 1
                    continue
                x["wayback_url"] = link
                fh.write(json.dumps(x, ensure_ascii=False) + "\n")
                table[s]["got"] += 1
                table[s]["exact"] += x["exact"]
                if tags:
                    tags.write(conll(x))
            for r in sib:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
                table[s]["sib"] += 1
        os.replace(path + ".part", path)
        if tags:
            tags.close()
    print("\n{:6}{:>10}{:>12}{:>17}{:>10}".format("", "articles", "with text", "letter for letter", "changed") + ("{:>10}".format("SIB-200") if any(t["sib"] for t in table.values()) else ""))
    for s in parts:
        t = table[s]
        print("{:6}{:>10,}{:>12,}{:>17,}{:>10,}".format(s, t["all"], t["got"], t["exact"], t["changed"]) + ("{:>10,}".format(t["sib"]) if t["sib"] else ""))
    print("Written to {}/. Run the script again later for articles that are archived by then.".format(a.out.rstrip("/")))


if __name__ == "__main__":
    main()
