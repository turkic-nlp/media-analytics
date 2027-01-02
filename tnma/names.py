"""People, places, organisations, events and works in every article, found and linked to Wikidata by TurkicNLP.

Two components of the toolkit do the work: a fine-tuned mmBERT finds the names (`ner`), a linker with a knowledge base from
TurkicLex decides whom they mean (`nel`), so that "Тоқаевтың", "Tokayev" and "Toqayev" count as one person. Both are downloaded
once into ~/.turkicnlp/models/. Answers are kept in data/names.db, see backlog.py. How the models were made: ner_linker/README.md.

Names without a Wikidata entry are not stored: many of them are private persons.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from .backlog import Step
from .db import set_meta

DEFAULTS = {"minutes_per_run": 20, "min_articles": 20, "most": 1500, "ner_model": None, "nel_model": None}
SOURCE_LANG = {"kyzyl_tan": "tat"}                          # a Tatar newspaper in Bashkortostan
_ARABIC = re.compile("[\u0600-\u06ff]")


def settings(cfg) -> dict:
    return {**DEFAULTS, **(cfg.get("names") or {})}


def language(r: dict, text: str) -> str:
    """Language code of the toolkit."""
    lang = SOURCE_LANG.get(r.get("source_id"), r.get("language") or "")
    return ("azb" if _ARABIC.search(text) else "aze") if lang in ("az", "aze", "azb") else lang


def version(cfg) -> str:
    """Names of the two model files. A new release of TurkicNLP may bring new ones; then all articles are read again."""
    c = settings(cfg)
    try:
        from turkicnlp.entities.files import ARCHIVES
    except ImportError:
        return ""
    return "+".join(Path(c[k + "_model"]).name if c[k + "_model"] else ARCHIVES[k].name for k in ("ner", "nel"))


class Finder:
    """[(text, article)] -> for each text [(Wikidata number, how often, type, name, description, as written)]"""

    def __init__(self, ner_model=None, nel_model=None, device=None):
        os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
        import torch
        import transformers
        from turkicnlp.entities import ENTITY_LANGUAGES, EntityLinker, ensure_archive
        from turkicnlp.processors.mmbert_ner import NameModel
        transformers.logging.set_verbosity_error()
        transformers.logging.disable_progress_bar()
        self.torch, self.languages = torch, set(ENTITY_LANGUAGES)
        self.device = device or ("mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu")
        self.names = NameModel(ensure_archive("ner", ner_model), torch.device(self.device))
        self.linker = EntityLinker(ensure_archive("nel", nel_model))

    def __call__(self, items: list[tuple]) -> list[list[tuple]]:
        out = []
        for (text, r), spans in zip(items, self.names.find([x[0] for x in items], 16)):
            lang, got = language(r, text), {}
            if spans and lang in self.languages:
                type_ = {(a, b): t for a, b, t in spans}
                for place, e in self.linker.link(text, lang, spans).items():
                    form = text[place[0]:place[1]]
                    _, n, *_, old = got.get(e.wikidata, (0, 0, form))
                    got[e.wikidata] = (e.wikidata, n + 1, type_[place], e.name, e.description, min(form, old, key=len))
            out.append(list(got.values()))
        if self.device == "mps":
            self.torch.mps.empty_cache()
        return out


class Names(Step):
    title, file = "names", "names.db"
    schema = """
        CREATE TABLE IF NOT EXISTS articles(id TEXT PRIMARY KEY, model TEXT) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS mentions(id TEXT, entity TEXT, n INTEGER, type TEXT, PRIMARY KEY(id, entity)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS entities(id TEXT PRIMARY KEY, name TEXT, description TEXT) WITHOUT ROWID;"""

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.words, self.name = self.cfg["text"]["words"], version(self.cfg)

    def load(self):
        c = settings(self.cfg)
        return Finder(c["ner_model"], c["nel_model"])

    def done(self):
        return {i for (i,) in self.db.execute("SELECT id FROM articles WHERE model=? OR ?=''", (self.name, self.name))}

    def save(self, rows):
        for i, found in rows:
            self.db.execute("DELETE FROM mentions WHERE id=?", (i,))
            self.db.executemany("INSERT INTO mentions VALUES(?,?,?,?)", [(i, *x[:3]) for x in found or ()])
            for e, _, _, name, descr, form in found or ():
                if name:
                    self.db.execute("INSERT OR REPLACE INTO entities VALUES(?,?,?)", (e, name, descr))
                else:                                   # no name in the knowledge base: as the articles write it, without endings if one does
                    self.db.execute("INSERT INTO entities VALUES(?,?,?) ON CONFLICT DO UPDATE SET name=excluded.name "
                                    "WHERE LENGTH(excluded.name)<LENGTH(name)", (e, form, descr))
            self.db.execute("INSERT OR REPLACE INTO articles VALUES(?,?)", (i, self.name))


def apply(con, step: Names):
    """Copy the answers into the database of the page. Until a new model has read an article, the answer of the old one stays."""
    step.db.commit()
    con.commit()
    con.execute("ATTACH ? AS answers", (str(step.base / "data" / step.file),))
    con.execute("DELETE FROM mentions")
    con.execute("DELETE FROM entities")
    con.execute("INSERT INTO mentions SELECT m.id,m.entity,m.n FROM answers.mentions m JOIN articles a ON a.id=m.id")
    # an agency that signs every article ("Report informs ...") is not news: organisations in a third of all articles of one source
    con.execute("""DELETE FROM mentions WHERE (entity,id) IN (SELECT m.entity,a.id FROM mentions m JOIN articles a USING(id) JOIN
                   (SELECT source,entity,COUNT(*) c FROM answers.mentions JOIN articles a USING(id) WHERE type='ORG' GROUP BY 1,2) x USING(source,entity) JOIN
                   (SELECT source,COUNT(*) k FROM answers.articles JOIN articles a USING(id) GROUP BY 1) y USING(source) WHERE k>=30 AND 3*c>k)""")
    # what kind of thing it is: as most articles use the name; of several rows for one entity the last one, with the most articles, stays
    con.execute("""INSERT OR REPLACE INTO entities SELECT e.id,e.name,m.type,e.description FROM answers.entities e
                   JOIN (SELECT entity,type,COUNT(*) c FROM answers.mentions GROUP BY 1,2) m ON m.entity=e.id ORDER BY m.c""")
    set_meta(con, "names_model", step.name)
    set_meta(con, "names_missing", step.missing_on_page())
    con.commit()
    con.execute("DETACH answers")


def run(con, cfg, base: Path, log=print, load=None):
    """The step in ./run.sh. The page is made even if the models cannot be used; its articles then wait for the next run."""
    step = Names(con, cfg, base, log, load)
    try:
        step.work(settings(cfg)["minutes_per_run"])
    except ImportError as e:
        log(f"  PyTorch or TurkicNLP is not installed ({e.name}). Run ./classify.sh once.")
    except Exception as e:  # noqa: BLE001 - no network, no GPU memory, ...
        log(f"  New articles stay without names for now: {type(e).__name__}: {e}")
    apply(con, step)
    n, k = con.execute("SELECT COUNT(DISTINCT id),COUNT(DISTINCT entity) FROM mentions").fetchone()
    m = len(step.missing())
    log(f"  {k:,} people, places, organisations and events in {n:,} articles" + (f", {m:,} articles are not read yet" if m else ""))
