"""python -m tnma [run|rebuild|classify|cts|status]"""
from __future__ import annotations

import argparse
import os
import time
from pathlib import Path

import yaml

from . import db, embeddings, export, ingest, names, stories, topics, translate

BASE = Path(__file__).resolve().parent.parent


def purge(con, cfg):
    """Drop word stems of articles that have left the story window."""
    n = con.execute("DELETE FROM terms WHERE id IN (SELECT id FROM articles WHERE day<date((SELECT MAX(day) FROM articles),?))",
                    (f"-{cfg['stories']['window_days'] + 5} days",)).rowcount
    con.commit()
    if n > 10000:
        con.execute("VACUUM")


def classify(con, cfg, minutes, status):
    """Topics, names and embeddings of all articles that have none yet, the days on the page first (./classify.sh)."""
    steps = [topics.Topics(con, cfg, BASE), names.Names(con, cfg, BASE), embeddings.Embeddings(con, cfg, BASE)]
    if status:
        for s in steps:
            s.status()
        return
    end = time.time() + 60 * minutes if minutes else None
    for k, s in enumerate(steps):
        print(f"{s.title.capitalize()} ...", flush=True)
        try:
            left = s.work((end - time.time()) / 60 / (len(steps) - k) if end else None)     # an equal share of the time for each
        except KeyboardInterrupt:
            print("\nStopped. Everything so far is kept; ./classify.sh goes on from here.")
            os._exit(130)
        print(f"  {left:,} articles on the page still have no {s.title}" if left else "  All articles on the page are done", flush=True)


def convert(cfg, base):
    from . import cts           # needs the turkicnlp package, everything else runs without it
    cts.run(cfg, base)


def main():
    ap = argparse.ArgumentParser(prog="tnma", description=__doc__)
    ap.add_argument("command", nargs="?", default="run", choices=["run", "rebuild", "classify", "cts", "status"])
    ap.add_argument("--config", default=str(BASE / "config.yaml"))
    ap.add_argument("--database", help="overrides the config")
    ap.add_argument("--site-dir", help="overrides the config")
    ap.add_argument("--minutes", type=float, help="classify: stop after so many minutes")
    ap.add_argument("--status", action="store_true", help="classify: only show how much is done")
    a = ap.parse_args()
    cfg = yaml.safe_load(Path(a.config).read_text(encoding="utf-8"))
    cfg["database"] = a.database or cfg["database"]
    cfg["site_dir"] = a.site_dir or cfg["site_dir"]
    if a.command == "cts":
        convert(cfg, BASE)
        return
    path = BASE / cfg["database"]
    if a.command == "rebuild":
        for suffix in ("", "-journal", "-wal", "-shm"):
            Path(str(path) + suffix).unlink(missing_ok=True)
    con = db.connect(path)
    if a.command == "classify":
        classify(con, cfg, a.minutes, a.status)
        return
    if a.command == "status":
        for label, q in [("articles", "SELECT COUNT(*) FROM articles"), ("with topic", "SELECT COUNT(topic) FROM articles"),
                         ("with names", "SELECT COUNT(DISTINCT id) FROM mentions"),
                         ("stories", "SELECT COUNT(*) FROM stories"), ("newest day", "SELECT MAX(day) FROM articles")]:
            print(f"{label:12} {con.execute(q).fetchone()[0]}")
        return

    t0 = time.time()

    def step(name, fn, *args):
        print(f"{name} ...", flush=True)
        r = fn(*args)
        print(f"  [{time.time() - t0:.0f}s]", flush=True)
        return r

    n = step("1/9 Reading new articles", ingest.run, con, cfg, BASE)
    print(f"  {n:,} new articles")
    step("2/9 Topics", topics.run, con, cfg, BASE)
    step("3/9 Names", names.run, con, cfg, BASE)
    vectors = step("4/9 Embeddings for the stories", embeddings.run, con, cfg, BASE)
    step("5/9 Stories and near-copies", stories.run, con, cfg, print, vectors)
    step("6/9 Writing the page data", export.run, con, cfg, BASE)
    try:
        step("7/9 Headlines in the Common Turkic script", convert, cfg, BASE)
    except Exception as e:      # the page works without it, so never stop a run for this
        print(f"  Skipped, the page will offer the original scripts only: {type(e).__name__}: {e}")
    try:
        step("8/9 English headlines", translate.in_run, cfg, BASE)
    except Exception as e:
        print(f"  Skipped, new headlines have no English version yet: {type(e).__name__}: {e}")
    step("9/9 Tidying the database", purge, con, cfg)
    con.close()


if __name__ == "__main__":
    main()
