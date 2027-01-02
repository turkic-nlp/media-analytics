"""Give every article to a model once. The topics (topics.py) and the names (names.py) work like this:

- answers are kept in a database of their own, so neither ./run.sh rebuild nor a stop loses them
- the days on the page come first, then everything older
- ./run.sh gives each model `minutes_per_run`; ./classify.sh works until nothing is missing
"""
from __future__ import annotations

import fcntl
import html
import re
import sqlite3
import time
import zlib
from collections import defaultdict
from pathlib import Path

from .ingest import BOILER_MIN, _h, article_files, read
from .text import clean, sentences

BUTTONS = re.compile("Tıkla ve ekle")


def window(con, cfg) -> str:
    """First day shown on the page."""
    return con.execute("SELECT date(MAX(day),?) FROM articles", (f"-{cfg['site']['chart_days']} days",)).fetchone()[0] or ""


def text_of(r: dict, title: str, title_src: str, boiler: set, words: int) -> str:
    """Title and first words, cleaned as the training texts were."""
    body = " ".join(s for s in sentences(BUTTONS.sub(" ", html.unescape(r["content"]))) if _h(s) not in boiler)
    title = clean(html.unescape(title or "")) if title_src == "title" else ""
    while title and body.startswith(title):
        body = body[len(title):].strip()
    return (title + "\n" if title else "") + " ".join(body.split()[:max(0, words - len(title.split()))])


class Step:
    """One model and its answers. The subclasses say what to ask and what to keep."""
    title = ""          # for messages: "topics"
    file = ""           # data/<file> holds the answers
    schema = ""
    words = 250         # words from the start of an article
    batch = 256         # articles between two saves
    wait = None         # said at the end if articles had to wait, see text()

    def __init__(self, con, cfg, base: Path, log=print, load=None):
        self.con, self.cfg, self.base, self.log = con, cfg, base, log
        self._load = load or self.load
        path = base / "data" / self.file
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=60)
        self.db.executescript(self.schema)

    # ----- for the subclasses
    def load(self):
        """The model: called with [(text, article)], gives one answer for each."""
        raise NotImplementedError

    def done(self) -> set[str]:
        """Articles that have an answer of the current model."""
        raise NotImplementedError

    def save(self, rows: list[tuple[str, object]]):
        """[(article, answer)]; None = there is nothing to ask about it."""
        raise NotImplementedError

    def skip(self, r: dict) -> bool:
        return False

    def text(self, r: dict, text: str) -> str | None:
        """What the model reads; None = this article has to wait."""
        return text

    # ----- the same for all
    def missing(self, since="") -> set[str]:
        done = self.done()
        return {i for (i,) in self.con.execute("SELECT id FROM articles WHERE day>=?", (since,)) if i not in done}

    def missing_on_page(self) -> int:
        return len(self.missing(window(self.con, self.cfg)))

    def status(self):
        for label, since in (("on the page", window(self.con, self.cfg)), ("all", "")):
            n = self.con.execute("SELECT COUNT(*) FROM articles WHERE day>=?", (since,)).fetchone()[0]
            print(f"{self.title:8} {label:12} {n - len(self.missing(since)):,} of {n:,} done")

    def work(self, minutes=None) -> int:
        """Returns how many articles on the page are still missing."""
        with open(self.base / "data" / f".{self.title}.lock", "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                self.log(f"  Another run is finding the {self.title}, this one goes on without waiting")
                return self.missing_on_page()
            todo = self.missing()
            if todo:
                self._work(todo, minutes)
        return self.missing_on_page()

    def _work(self, todo: set[str], minutes):
        t0, log, con = time.time(), self.log, self.con
        model = self._load()
        boiler = defaultdict(set)
        for s, h in con.execute("SELECT source,h FROM boilerplate WHERE n>=?", (BOILER_MIN,)):
            boiler[s].add(h)
        first = self.missing(window(con, self.cfg))
        log(f"  {len(todo):,} articles without {self.title}" + (f", {len(first):,} of them on the page" if len(first) < len(todo) else "")
            + f" ({getattr(model, 'device', 'test')})")
        files = sorted(article_files((self.base / self.cfg["input_dir"]).resolve()), key=lambda p: p.name, reverse=True)    # newest crawl first
        n, start, shown, batch, unread, waiting, gone = 0, time.time(), time.time(), [], False, False, set()

        def flush():
            nonlocal n, shown
            if not batch:
                return
            self.save(list(zip([i for i, *_ in batch], model([x[1:] for x in batch]))))
            self.db.commit()
            n += len(batch)
            batch.clear()
            if time.time() - shown > 20:
                shown, left = time.time(), len(todo) - n
                log(f"  {n:,} done, {left:,} to go, about {(shown - start) / n * left / 60:.0f} min")

        for wanted in (first, todo - first):
            for p in files:
                if not wanted:
                    break
                try:
                    rows = [r for r in read(p) if r["id"] in wanted]
                except (OSError, EOFError, zlib.error) as e:
                    unread = True
                    log(f"  unreadable, will retry next run: {p.name} ({e})")
                    continue
                for r in rows:
                    if r["id"] not in wanted:
                        continue
                    wanted.discard(r["id"])
                    if self.skip(r):
                        self.save([(r["id"], None)])
                        n += 1
                        continue
                    title, src = con.execute("SELECT title,title_src FROM articles WHERE id=?", (r["id"],)).fetchone()
                    text = self.text(r, text_of(r, title, src, boiler[p.parts[-2]], self.words))
                    if text is None:
                        waiting = True
                        continue
                    batch.append((r["id"], text, r))
                    if len(batch) >= self.batch:
                        flush()
                        if minutes is not None and time.time() - t0 > minutes * 60:
                            log(f"  Time limit reached, {n:,} done; the rest follows in the next run")
                            return
            flush()
            gone |= wanted
        if gone and not unread:                         # the text is not in the crawled files any more: do not look for it every time
            self.save([(i, None) for i in gone])
        self.db.commit()
        if waiting and self.wait:
            log("  " + self.wait)
        log(f"  {n:,} articles in {(time.time() - start) / 60:.1f} min")
