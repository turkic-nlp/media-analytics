"""Turn the named entities of TurkicLex into a lookup database: data/kb.sqlite.

    python build_kb.py --turkiclex ~/Downloads/turkiclex-2026-12-23       # needs about 5 minutes and 2 GB of disk space

Only needed for a new release of TurkicLex. Without data/kb.sqlite the linker is trained with the one that TurkicNLP downloads.

entity(qid, type, name, descr, langs, names, geo)   one row per Wikidata item that a news article could name
name(h, qid, langs)                                 h = number of the folded name (turkicnlp/entities/names.py), langs = bits of LANG_BITS
Items without a name of their own (Wikimedia pages, numbers, species, stars, surnames) are left out. Type: see kbtypes.py.
"""
import argparse
import collections
import gzip
import multiprocessing as mp
import os
import re
import shutil
import sqlite3
import struct
import subprocess
import sys
import time

from turkicnlp.entities.linker import _BITS as LANG_BITS
from turkicnlp.entities.names import key, key_hash

import kbtypes
from data import DATA

KB = str(DATA / "kb.sqlite")
# language codes of TurkicLex -> those of the toolkit
LANG3 = {"tt": "tat", "kk": "kaz", "az": "aze", "azb": "azb", "uz": "uzb", "ug": "uig", "kaa": "kaa", "ba": "bak", "crh": "crh", "ota": "ota", "tk": "tuk",
         "ky": "kir", "tr": "tur", "krc": "krc", "cv": "chv", "gag": "gag", "alt": "alt", "sah": "sah", "tyv": "tyv", "kjh": "kjh", "kum": "kum", "nog": "nog",
         "en": "eng", "ru": "rus", "mul": "mul"}
TYPES = ["PER", "LOC", "ORG", "EVENT", "MISC", "OTHER"]
PARTS = 64
DESCR = re.compile(rb'entity/Q(\d+)> <[^>]*description> "((?:[^"\\]|\\.)*)"@(\w+) ')
LABEL = re.compile(rb'entity/Q(\d+)> <[^>]*#label> "((?:[^"\\]|\\.)*)"@([\w-]+) ')
GEO = re.compile(rb'entity/Q(\d+)> <[^>]*> <https://sws.geonames.org/(\d+)')
ESC = re.compile(r"\\(?:u([0-9A-Fa-f]{4})|U([0-9A-Fa-f]{8})|(.))")
_type = None            # one byte per Wikidata number; filled in the first pass, read by the workers of the second


def text(b):
    s = b.decode("utf-8", "replace")
    return ESC.sub(lambda m: chr(int(m[1] or m[2], 16)) if m[1] or m[2] else {"n": " ", "t": " ", "r": " "}.get(m[3], m[3]), s) if "\\" in s else s


def blocks(path, want):
    """Whole lines in pieces of 16 MB, only those that hold `want`."""
    tool = shutil.which("gzip")
    p = subprocess.Popen([tool, "-dc", path], stdout=subprocess.PIPE) if tool else None
    fh = p.stdout if p else gzip.open(path)
    rest = b""
    while True:
        x = fh.read(16 << 20)
        if not x:
            break
        x = rest + x
        k = x.rfind(b"\n") + 1
        rest = x[k:]
        if want in x:
            yield x[:k]
    if rest:
        yield rest
    if p and p.wait():
        sys.exit("Cannot read " + path)


def read_descr(b):
    out = []
    for q, d, lang in DESCR.findall(b):
        if lang == b"en":
            d = text(d)
            t = kbtypes.type_en(d)
            out.append((int(q), 1, TYPES.index(t) + 1 if t else 0, d if t else ""))
        elif lang in (b"ru", b"tr"):
            d = text(d)
            t = kbtypes.type_other(d)
            out.append((int(q), 0, TYPES.index(t) + 1 if t else 0, d if t else ""))
    return out


def read_label(b):
    parts, names, count = collections.defaultdict(bytearray), [], []
    for q, s, tag in LABEL.findall(b):
        q = int(q)
        if q >= len(_type) or not _type[q]:
            continue
        lang = LANG3.get(tag.split(b"-")[0].decode())
        if not lang:
            continue
        s = text(s)
        bit = LANG_BITS[lang]
        k = key(s, lang)
        if not k or len(k) > 120:
            continue
        n = key_hash(k)
        parts[n >> 57] += struct.pack("<QII", n, q, bit)
        count.append((q, bit))
        if lang in ("eng", "rus", "tur", "mul"):
            names.append((q, lang, s))
    return dict(parts), names, count


def main():
    global _type
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--turkiclex", required=True, help="folder of the release")
    ap.add_argument("--out", default=KB)
    ap.add_argument("--tmp", help="folder for temporary files, default: next to --out")
    ap.add_argument("--stage", choices=["1", "2", "3", "all"], default="all", help="one step at a time")
    ap.add_argument("--workers", type=int, default=min(6, os.cpu_count() or 1))
    a = ap.parse_args()
    src = os.path.join(a.turkiclex, "open", "entities.nq.gz")
    if not os.path.exists(src):
        sys.exit("There is no {}. Give the folder of the TurkicLex release with --turkiclex".format(src))
    work = a.tmp or a.out + ".tmp"
    os.makedirs(work, exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    tfile, dfile, nfile = (os.path.join(work, x) for x in ("types.bin", "descr.sqlite", "names.sqlite"))
    ctx = mp.get_context("fork")                    # the workers share the table of types
    t0 = time.time()

    def say(*x):
        print("{:5.0f} s".format(time.time() - t0), *x, flush=True)

    if a.stage in ("1", "all"):
        kinds = bytearray(200_000_000)
        for f in (dfile,):
            if os.path.exists(f):
                os.remove(f)
        con = sqlite3.connect(dfile)
        con.executescript("PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; CREATE TABLE d(qid INTEGER PRIMARY KEY, en INTEGER, t INTEGER, descr TEXT)")
        with ctx.Pool(a.workers) as pool:
            for out in pool.imap_unordered(read_descr, blocks(src, b"description")):
                con.executemany("INSERT INTO d VALUES(?,?,?,?) ON CONFLICT(qid) DO UPDATE SET en=excluded.en,t=excluded.t,descr=excluded.descr "
                                "WHERE excluded.en>d.en OR (d.en=0 AND excluded.en=0 AND (excluded.t=0 OR d.t=6 AND excluded.t<>6))", [x for x in out if x[0] < len(kinds)])
        con.commit()
        # an item without any description has type OTHER; it is found in the second pass
        for i in range(0, len(kinds), 1 << 20):
            kinds[i:i + (1 << 20)] = b"\x06" * len(kinds[i:i + (1 << 20)])
        for q, t in con.execute("SELECT qid,t FROM d"):
            kinds[q] = t
        with open(tfile, "wb") as fh:
            fh.write(kinds)
        say("types:", ", ".join("{} {:,}".format((["left out"] + TYPES)[t], n) for t, n in con.execute("SELECT t,count(*) FROM d GROUP BY t")))
        con.close()
        del kinds

    if a.stage in ("2", "all"):
        with open(tfile, "rb") as fh:
            _type = fh.read()
        if os.path.exists(nfile):
            os.remove(nfile)
        files = [open(os.path.join(work, "part{:02d}".format(i)), "wb") for i in range(PARTS)]
        con = sqlite3.connect(nfile)
        con.executescript("""PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
            CREATE TABLE n(qid INTEGER, lang TEXT, s TEXT, PRIMARY KEY(qid, lang)) WITHOUT ROWID; CREATE TABLE c(qid INTEGER PRIMARY KEY, langs INTEGER, n INTEGER)""")
        langs, num = {}, collections.Counter()
        total = 0
        with ctx.Pool(a.workers) as pool:
            for parts, names, count in pool.imap(read_label, blocks(src, b"#label>")):
                for i, x in parts.items():
                    files[i].write(x)
                con.executemany("INSERT OR IGNORE INTO n VALUES(?,?,?)", names)
                total += len(count)
                for q, bit in count:
                    langs[q] = langs.get(q, 0) | bit
                    num[q] += 1
        for f in files:
            f.close()
        con.executemany("INSERT INTO c VALUES(?,?,?)", ((q, b, num[q]) for q, b in langs.items()))
        con.commit()
        con.close()
        say("{:,} names of {:,} items".format(total, len(langs)))

    if a.stage in ("3", "all"):
        part = a.out + ".part"
        if os.path.exists(part):
            os.remove(part)
        con = sqlite3.connect(part)
        con.executescript("""PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; PRAGMA page_size=8192;
            CREATE TABLE entity(qid INTEGER PRIMARY KEY, type TEXT, name TEXT, descr TEXT, langs INTEGER, names INTEGER, geo INTEGER);
            CREATE TABLE name(h INTEGER, qid INTEGER, langs INTEGER, PRIMARY KEY(h, qid)) WITHOUT ROWID;
            CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT)""")
        con.execute("ATTACH ? AS d", (dfile,))
        con.execute("ATTACH ? AS n", (nfile,))
        con.execute("""INSERT INTO entity SELECT c.qid,
              CASE coalesce(d.t, 6) WHEN 1 THEN 'PER' WHEN 2 THEN 'LOC' WHEN 3 THEN 'ORG' WHEN 4 THEN 'EVENT' WHEN 5 THEN 'MISC' ELSE 'OTHER' END,
              coalesce((SELECT s FROM n.n x WHERE x.qid=c.qid AND lang='eng'), (SELECT s FROM n.n x WHERE x.qid=c.qid AND lang='mul'),
                       (SELECT s FROM n.n x WHERE x.qid=c.qid AND lang='tur'), (SELECT s FROM n.n x WHERE x.qid=c.qid AND lang='rus')),
              coalesce(d.descr, ''), c.langs, c.n, NULL FROM n.c c LEFT JOIN d.d d ON d.qid=c.qid ORDER BY c.qid""")
        say("entities")
        geo = os.path.join(a.turkiclex, "links", "geonames.nq.gz")
        if os.path.exists(geo):
            with gzip.open(geo) as fh:
                con.executemany("UPDATE entity SET geo=?, type=CASE type WHEN 'OTHER' THEN 'LOC' ELSE type END WHERE qid=?",
                                ((int(g), int(q)) for q, g in GEO.findall(fh.read())))
        for i in range(PARTS):
            p = os.path.join(work, "part{:02d}".format(i))
            got = {}
            with open(p, "rb") as fh:
                for n, q, bit in struct.iter_unpack("<QII", fh.read()):
                    got[n, q] = got.get((n, q), 0) | bit
            con.executemany("INSERT INTO name VALUES(?,?,?)", ((n, q, b) for (n, q), b in sorted(got.items())))
        n = con.execute("SELECT count(*) FROM name").fetchone()[0]
        con.execute("INSERT INTO meta VALUES('turkiclex',?)", (os.path.basename(os.path.normpath(a.turkiclex)),))
        con.commit()
        con.execute("DETACH d")
        con.execute("DETACH n")
        con.close()
        os.replace(part, a.out)
        say("{:,} name-entity pairs; {} ({:.0f} MB)".format(n, a.out, os.path.getsize(a.out) / 1e6))
        if a.stage == "all" and not a.tmp:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
