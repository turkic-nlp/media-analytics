"""One vector per article from a multilingual model (LaBSE): articles about the same event are close to each other in any language.

Only for the articles that stories.py groups, the last `window_days`; the vectors of older ones are dropped. The model reads the
title and the first words as they were written: in the test, converting them to the Common Turkic script first made it worse
(story_matching/README.md). Vectors are kept in data/embeddings.db, see backlog.py. The model comes from Hugging Face, once.
"""
from __future__ import annotations

import os
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from .backlog import Step
from .db import set_meta

DEFAULTS = {"model": "setu4993/LaBSE", "minutes_per_run": 20}
PIECES = 256


def settings(cfg) -> dict:
    return {**DEFAULTS, **(cfg.get("embeddings") or {})}


def since(con, cfg) -> str:
    """First day of the stories that are still worked on."""
    last = con.execute("SELECT MAX(day) FROM articles").fetchone()[0]
    return (date.fromisoformat(last) - timedelta(days=cfg["stories"]["window_days"])).isoformat() if last else ""


class Embedder:
    """[(text, article)] -> one vector of length 1 for each, as bytes (float16)"""

    def __init__(self, model: str, device=None):
        os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
        import torch
        import transformers
        from transformers import AutoModel, AutoTokenizer
        transformers.logging.set_verbosity_error()
        transformers.logging.disable_progress_bar()
        self.torch = torch
        self.device = device or ("mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu")
        self.tok = AutoTokenizer.from_pretrained(model)
        self.model = AutoModel.from_pretrained(model, dtype=torch.float32).eval().to(self.device)

    def __call__(self, items: list[tuple]) -> list[bytes]:
        torch = self.torch
        ids = self.tok([x[0] for x in items], truncation=True, max_length=PIECES)["input_ids"]
        order, out = sorted(range(len(ids)), key=lambda i: len(ids[i])), [b""] * len(ids)
        for k in range(0, len(order), 16):              # texts of similar length together
            part = order[k:k + 16]
            n = -(-len(ids[part[-1]]) // 16) * 16       # few different shapes for the Apple GPU
            x = torch.full((len(part), n), self.tok.pad_token_id)
            mask = torch.zeros((len(part), n), dtype=torch.long)
            for row, i in enumerate(part):
                x[row, :len(ids[i])], mask[row, :len(ids[i])] = torch.tensor(ids[i]), 1
            with torch.inference_mode():
                v = self.model(input_ids=x.to(self.device), attention_mask=mask.to(self.device)).pooler_output
                v = torch.nn.functional.normalize(v.float(), dim=-1).cpu().numpy()
            for i, a in zip(part, v):
                out[i] = a.astype(np.float16).tobytes()
        if self.device == "mps":
            torch.mps.empty_cache()
        return out


class Embeddings(Step):
    title, file = "embeddings", "embeddings.db"
    schema = "CREATE TABLE IF NOT EXISTS vectors(id TEXT PRIMARY KEY, model TEXT, v BLOB) WITHOUT ROWID;"

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.words, self.name = self.cfg["text"]["words"], settings(self.cfg)["model"]

    def load(self):
        return Embedder(self.name)

    def done(self):
        return {i for (i,) in self.db.execute("SELECT id FROM vectors WHERE model=?", (self.name,))}

    def save(self, rows):
        self.db.executemany("INSERT OR REPLACE INTO vectors VALUES(?,?,?)", [(i, self.name, v) for i, v in rows])

    def missing(self, since_=""):
        return super().missing(max(since_, since(self.con, self.cfg)))

    def status(self):
        n = self.con.execute("SELECT COUNT(*) FROM articles WHERE day>=?", (since(self.con, self.cfg),)).fetchone()[0]
        print(f"{self.title:8} {'for stories':12} {n - len(self.missing()):,} of {n:,} done")

    def vectors(self) -> dict[str, np.ndarray]:
        return {i: np.frombuffer(v, np.float16) for i, v in self.db.execute("SELECT id,v FROM vectors WHERE model=? AND v IS NOT NULL", (self.name,))}

    def tidy(self):
        """Drop the vectors of articles that have left the window."""
        keep = {i for (i,) in self.con.execute("SELECT id FROM articles WHERE day>=?", (since(self.con, self.cfg),))}
        old = [(i,) for (i,) in self.db.execute("SELECT id FROM vectors") if i not in keep]
        self.db.executemany("DELETE FROM vectors WHERE id=?", old)
        self.db.commit()
        if len(old) > 10000:
            self.db.execute("VACUUM")


def run(con, cfg, base: Path, log=print, load=None) -> dict[str, np.ndarray]:
    """The step in ./run.sh, returns {article: vector}. Without the model, stories.py joins new articles by their names only."""
    step = Embeddings(con, cfg, base, log, load)
    try:
        step.work(settings(cfg)["minutes_per_run"])
    except ImportError as e:
        log(f"  PyTorch or transformers is not installed ({e.name}). Run ./classify.sh once.")
    except Exception as e:  # noqa: BLE001 - no network, no GPU memory, ...
        log(f"  New articles stay without embeddings for now: {type(e).__name__}: {e}")
    step.tidy()
    m = len(step.missing())
    set_meta(con, "stories_missing", m)
    con.commit()
    got = step.vectors()
    log(f"  {len(got):,} articles have a vector" + (f", {m:,} are not read yet" if m else ""))
    return got
