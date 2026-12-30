"""python -m tnma [run|retrain|rebuild|cts|suggest|status]"""
from __future__ import annotations

import argparse
import hashlib
import time
from pathlib import Path

import yaml

from . import db, export, ingest, stories, topics
from .entities import Entities

BASE = Path(__file__).resolve().parent.parent


def purge(con, cfg):
    """Drop word stems no longer needed: outside the story window and not topic training data."""
    marks = ",".join("?" * len(topics.TOPICS))
    f = BASE / "labels" / "labels.tsv"
    con.execute("CREATE TEMP TABLE IF NOT EXISTS keep(id TEXT PRIMARY KEY)")
    con.execute("DELETE FROM keep")
    if f.exists():
        con.executemany("INSERT OR IGNORE INTO keep VALUES(?)",
                        [(x.split("\t")[0],) for x in f.read_text(encoding="utf-8").splitlines() if x])
    con.execute(f"INSERT OR IGNORE INTO keep SELECT id FROM (SELECT id, ROW_NUMBER() OVER "
                f"(PARTITION BY source,site_category ORDER BY day DESC) k FROM articles "
                f"WHERE site_category IN ({marks})) WHERE k<=400", topics.TOPICS)
    con.execute("INSERT OR IGNORE INTO keep SELECT id FROM articles WHERE day>=date((SELECT MAX(day) FROM articles),?)",
                (f"-{cfg['stories']['window_days'] + 5} days",))
    n = con.execute("DELETE FROM terms WHERE id NOT IN (SELECT id FROM keep)").rowcount
    con.commit()
    if n > 10000:
        con.execute("VACUUM")


def convert(cfg, base):
    from . import cts           # needs the turkicnlp package, everything else runs without it
    cts.run(cfg, base)


def main():
    ap = argparse.ArgumentParser(prog="tnma", description=__doc__)
    ap.add_argument("command", nargs="?", default="run", choices=["run", "retrain", "rebuild", "cts", "suggest", "status"])
    ap.add_argument("--config", default=str(BASE / "config.yaml"))
    ap.add_argument("--database", help="overrides the config")
    ap.add_argument("--site-dir", help="overrides the config")
    a = ap.parse_args()
    cfg = yaml.safe_load(Path(a.config).read_text(encoding="utf-8"))
    cfg["database"] = a.database or cfg["database"]
    cfg["site_dir"] = a.site_dir or cfg["site_dir"]
    ents = Entities(BASE / "entities.yaml")
    if a.command == "suggest":
        ingest.suggest(cfg, BASE, ents)
        return
    if a.command == "cts":
        convert(cfg, BASE)
        return
    path = BASE / cfg["database"]
    if a.command == "rebuild":
        for suffix in ("", "-journal", "-wal", "-shm"):
            Path(str(path) + suffix).unlink(missing_ok=True)
    con = db.connect(path)
    if a.command == "status":
        for label, q in [("articles", "SELECT COUNT(*) FROM articles"), ("with topic", "SELECT COUNT(topic) FROM articles"),
                         ("stories", "SELECT COUNT(*) FROM stories"), ("newest day", "SELECT MAX(day) FROM articles")]:
            print(f"{label:12} {con.execute(q).fetchone()[0]}")
        return
    if a.command == "retrain":
        db.set_meta(con, "topic_trained", 0)

    t0 = time.time()

    def step(name, fn, *args):
        print(f"{name} ...", flush=True)
        r = fn(*args)
        print(f"  [{time.time() - t0:.0f}s]", flush=True)
        return r

    h = hashlib.sha256((BASE / "entities.yaml").read_bytes()).hexdigest()
    old = db.get_meta(con, "entities_hash")
    n = step("1/6 Reading new articles", ingest.run, con, cfg, BASE, ents)
    print(f"  {n:,} new articles")
    if old and old != h:
        step("    entities.yaml changed, searching all articles again", ingest.rescan_entities, con, cfg, BASE, ents)
    db.set_meta(con, "entities_hash", h)
    con.commit()
    step("2/6 Topics", topics.run, con, cfg, BASE, True)
    step("3/6 Stories and near-copies", stories.run, con, cfg)
    step("4/6 Writing the page data", export.run, con, cfg, BASE, ents)
    try:
        step("5/6 Headlines in the Common Turkic script", convert, cfg, BASE)
    except Exception as e:      # the page works without it, so never stop a run for this
        print(f"  Skipped, the page will offer the original scripts only: {type(e).__name__}: {e}")
    step("6/6 Tidying the database", purge, con, cfg)
    con.close()


if __name__ == "__main__":
    main()
