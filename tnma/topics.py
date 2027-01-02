"""Topic of every article: one of the 17 top-level IPTC Media Topics, chosen by a fine-tuned mmBERT.

The model comes from the GitHub release named in config.yaml and is kept in data/models/. Answers are kept in data/topics.db,
see backlog.py. How the model was made and tested: topic_classifier/README.md.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from .backlog import Step
from .db import get_meta, set_meta
from .text import fold

TOPICS = ["culture", "conflict", "crime", "disaster", "economy", "education", "environment", "health", "human_interest",
          "labour", "lifestyle", "politics", "religion", "science_tech", "society", "sport", "weather"]
DEFAULTS = {"min_confidence": 0.6, "minutes_per_run": 20, "skip_sections": []}
FILES = ("config.json", "model.safetensors", "tokenizer.json", "tokenizer_config.json")
WORDS, PIECES = 220, 256            # as in training
CTS = {"uig"}                       # the model reads Uyghur much better in the Common Turkic script than in Arabic letters


def settings(cfg) -> dict:
    return {**DEFAULTS, **cfg["topics"]}


# ---------- the model ----------

def model_dir(cfg, base: Path, download=True, log=print) -> Path | None:
    """Folder of the model; downloads and unpacks the release if it is not there yet."""
    c = settings(cfg)["model"]
    folder = base / "data" / "models" / c["name"]
    if all((folder / f).exists() for f in FILES):
        return folder
    if not download:
        return None
    folder.parent.mkdir(parents=True, exist_ok=True)
    part = folder.parent / (c["name"] + ".zip.part")
    if not (part.exists() and _sha256(part) == c["sha256"]):
        log(f"  Downloading the topic model: {c['url']}")
        _download(c["url"], part, log)
        if _sha256(part) != c["sha256"]:
            part.write_bytes(b"")                       # start from the beginning next time
            raise RuntimeError("the downloaded topic model is damaged or not the one named in config.yaml (wrong checksum); try again")
    tmp = folder.parent / (c["name"] + ".unpacking")
    tmp.mkdir(exist_ok=True)
    with zipfile.ZipFile(part) as z:
        names = {Path(n).name: n for n in z.namelist()}
        if not set(FILES) <= set(names):
            raise RuntimeError("the release does not hold " + ", ".join(sorted(set(FILES) - set(names))))
        for f in FILES:                                 # only the files we know, never a path from the archive
            with z.open(names[f]) as src, open(tmp / f, "wb") as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
    shutil.rmtree(folder, ignore_errors=True)
    tmp.rename(folder)
    part.unlink(missing_ok=True)
    return folder


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while block := fh.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def _download(url: str, path: Path, log=print):
    """Goes on where an interrupted download stopped."""
    have = path.stat().st_size if path.exists() else 0
    req = urllib.request.Request(url, headers={"User-Agent": "tnma", **({"Range": f"bytes={have}-"} if have else {})})
    try:
        r = urllib.request.urlopen(req, timeout=60)
    except urllib.error.HTTPError as e:
        if e.code != 416:                               # nothing left to fetch
            raise
        return
    with r, open(path, "ab" if r.status == 206 else "wb") as fh:
        done = have if r.status == 206 else 0
        total, shown = done + int(r.headers.get("Content-Length") or 0), time.time()
        while block := r.read(1 << 20):
            fh.write(block)
            done += len(block)
            if time.time() - shown > 10:
                shown = time.time()
                log(f"  {done / 1e6:,.0f} of {total / 1e6:,.0f} MB")


class Classifier:
    def __init__(self, folder: Path, device=None):
        os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
        import torch
        import transformers
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        transformers.logging.set_verbosity_error()
        transformers.logging.disable_progress_bar()
        self.torch = torch
        self.device = device or ("mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu")
        self.tok = AutoTokenizer.from_pretrained(folder)
        self.model = AutoModelForSequenceClassification.from_pretrained(folder, dtype=torch.float32, attn_implementation="sdpa").eval()
        self.names = [self.model.config.id2label[i] for i in range(self.model.config.num_labels)]
        if sorted(self.names) != sorted(TOPICS):
            raise RuntimeError("this model knows other topics than the page")
        self.model.to(self.device)

    def __call__(self, items: list[tuple]) -> list[tuple[str, float]]:
        ids = self.tok([x[0] for x in items], truncation=True, max_length=PIECES)["input_ids"]
        order, out = sorted(range(len(ids)), key=lambda i: len(ids[i])), [None] * len(ids)
        for k in range(0, len(order), 32):              # texts of similar length together
            part = order[k:k + 32]
            n = -(-len(ids[part[-1]]) // 16) * 16
            x = self.torch.full((len(part), n), self.tok.pad_token_id)
            mask = self.torch.zeros((len(part), n), dtype=self.torch.long)
            for row, i in enumerate(part):
                x[row, :len(ids[i])] = self.torch.tensor(ids[i])
                mask[row, :len(ids[i])] = 1
            with self.torch.inference_mode():
                p = self.model(input_ids=x.to(self.device), attention_mask=mask.to(self.device)).logits.float().softmax(-1).cpu()
            for i, q in zip(part, p):
                out[i] = self.names[int(q.argmax())], float(q.max())
        if self.device == "mps":
            self.torch.mps.empty_cache()
        return out


# ---------- the answers ----------

class Topics(Step):
    title, file, words = "topics", "topics.db", WORDS
    schema = "CREATE TABLE IF NOT EXISTS topics(id TEXT PRIMARY KEY, topic TEXT, confidence REAL, model TEXT)"
    wait = "Uyghur articles wait: TurkicNLP is not installed (requirements-turkicnlp.txt)"

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        c = settings(self.cfg)
        self.name, self.not_news, self.cts = c["model"]["name"], {fold(s) for s in c["skip_sections"]}, None

    def load(self):
        return Classifier(model_dir(self.cfg, self.base, log=self.log))

    def done(self):
        return {i for (i,) in self.db.execute("SELECT id FROM topics WHERE model=?", (self.name,))}

    def skip(self, r):                                  # tables and notices
        return bool(self.not_news) and fold(r.get("section") or "").replace(" ", "-") in self.not_news

    def text(self, r, text):
        if r.get("language") not in CTS:
            return text
        if self.cts is None:
            try:
                from .cts import Converter
                self.cts = Converter()
            except ImportError:
                self.cts = False
        return self.cts(text, r["language"]) if self.cts else None

    def save(self, rows):
        self.db.executemany("INSERT OR REPLACE INTO topics VALUES(?,?,?,?)",
                            [(i, x[0], round(x[1], 4), self.name) if x else (i, None, 0, self.name) for i, x in rows])


def apply(con, cfg, step: Topics):
    """Write the answers into the database; below `min_confidence` an article stays unclassified."""
    c, name = settings(cfg), step.name
    con.execute("CREATE TEMP TABLE IF NOT EXISTS new_topics(id TEXT PRIMARY KEY, topic TEXT, conf REAL)")
    con.execute("DELETE FROM new_topics")
    con.executemany("INSERT INTO new_topics VALUES(?,?,?)", step.db.execute("SELECT id,topic,confidence FROM topics WHERE model=?", (name,)))
    changed = get_meta(con, "topic_model") != name      # other topics than before: nothing old may stay
    if changed:
        con.execute("UPDATE articles SET topic=NULL, topic_src=NULL, topic_conf=NULL")
    con.execute("""UPDATE articles SET topic_src='model', topic_conf=n.conf, topic=CASE WHEN n.conf>=? THEN n.topic END
                   FROM new_topics n WHERE n.id=articles.id AND (topic_src IS NULL OR topic_src!='story' OR topic_conf IS NULL)""", (c["min_confidence"],))
    if changed:
        con.execute("""UPDATE stories SET topic=(SELECT topic FROM articles WHERE story=stories.id AND topic IS NOT NULL
                       GROUP BY topic ORDER BY COUNT(*) DESC, topic LIMIT 1)""")
    set_meta(con, "topic_model", name)
    set_meta(con, "topic_missing", step.missing_on_page())
    con.commit()


def run(con, cfg, base: Path, log=print, load=None):
    """The step in ./run.sh. The page is made even if the model cannot be used; its articles then wait for the next run."""
    step = Topics(con, cfg, base, log, load)
    try:
        step.work(settings(cfg)["minutes_per_run"])
    except ImportError:
        log("  PyTorch is not installed. Run ./classify.sh once.")
    except Exception as e:  # noqa: BLE001 - no network, no GPU memory, ...
        log(f"  New articles stay without a topic for now: {type(e).__name__}: {e}")
    apply(con, cfg, step)
    n, k, m = con.execute("SELECT COUNT(*),SUM(topic IS NOT NULL),SUM(topic_src IS NULL) FROM articles").fetchone()
    log(f"  {k or 0:,} of {n:,} articles have a topic" + (f", {m:,} are not classified yet" if m else ""))


def quality() -> dict:
    """Result on the test set of topic_classifier/, by language: [tested, right, shown, right when shown]"""
    return json.loads((Path(__file__).parent / "topic_quality.json").read_text(encoding="utf-8"))["languages"]
