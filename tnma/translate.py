"""English headlines, translated on this computer with two models:

NLLB-200 (Meta, CC BY-NC 4.0) for the languages it knows, MADLAD-400 (Google, Apache 2.0) for all others.

Every headline is translated once and kept in data/translations.db, so later runs only do new ones and an
interrupted run continues where it stopped. The page gets en-<day>.js, en.js (stories) and en-info.js,
built like the CTS files: 0 = no translation, the page then shows the original.

    ./translate.sh                 everything that is missing (the first run downloads the models)
    ./translate.sh --minutes 60    stop after an hour
    ./translate.sh --sample 20     20 headlines per language to judge the quality -> data/translation_sample.tsv
    ./translate.sh --status        what is done
    ./translate.sh --redo kjh      forget the translations of a language, e.g. after changing the model
"""
from __future__ import annotations

import argparse
import hashlib
import html
import os
import re
import sqlite3
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

import yaml

from .countries import countries, mentioned
from .export import LANGS, _read, _write

BASE = Path(__file__).resolve().parent.parent
DEFAULTS = {
    "nllb": "OpenNMT/nllb-200-distilled-1.3B-ct2-int8",
    "madlad": "Nextcloud-AI/madlad400-3b-mt-ct2-int8@aa32bbdeba7880eff2096ec044cb155a340a9400",
    "database": "data/translations.db",
    "minutes_per_run": 60,
    "skip_languages": [],
}
# what NLLB was trained on: language and script -> its code. Anything else goes to MADLAD.
NLLB = {
    ("tur", "Latn"): "tur_Latn", ("aze", "Latn"): "azj_Latn", ("azb", "Arab"): "azb_Arab", ("kaz", "Cyrl"): "kaz_Cyrl",
    ("kir", "Cyrl"): "kir_Cyrl", ("uzb", "Latn"): "uzn_Latn", ("tat", "Cyrl"): "tat_Cyrl", ("bak", "Cyrl"): "bak_Cyrl",
    ("tuk", "Latn"): "tuk_Latn", ("uig", "Arab"): "uig_Arab", ("crh", "Latn"): "crh_Latn",
}
CODE = {name: code for code, name in reversed(LANGS.items())}      # "Kazakh" -> "kaz"
CODE["Azerbaijani"] = "aze"
_SCRIPTS = {"Arab": r"[\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]", "Cyrl": r"[\u0400-\u052f]",
            "Latn": r"[A-Za-z\u00c0-\u024f\u1e00-\u1eff]"}


# ---------------------------------------------------------------- text

def script_of(text: str) -> str | None:
    n = {s: len(re.findall(p, text)) for s, p in _SCRIPTS.items()}
    best = max(n, key=n.get)
    return best if n[best] >= 3 else None


_UZ = dict(zip("абвгдёжзийклмнопрстуфхцчшъьэюяўғқҳ",
               "a b v g d yo j z i y k l m n o p r s t u f x ts ch sh ' _ e yu ya o' g' q h".replace("_", "").split(" ")))


def uzbek_1995(text: str) -> str:
    """Uzbek in the Latin spelling NLLB learned (o' g' sh ch), from Cyrillic or from the new letters ö ğ ş ç."""
    def cyr(m):
        c, i = m.group(), m.start()
        low = c.lower()
        if low == "е":
            before = text[i - 1].lower() if i else ""
            out = "ye" if not before.isalpha() or before in "аеёиоуэюяўъь" else "e"
        else:
            out = _UZ.get(low, c)
        if c.isupper():
            nxt = text[i + 1:i + 2]
            out = out.upper() if nxt.isupper() else out[:1].upper() + out[1:]
        return out
    text = re.sub(r"[\u0400-\u052f]", cyr, text)
    for a, b in (("ö", "o'"), ("Ö", "O'"), ("ğ", "g'"), ("Ğ", "G'"), ("ş", "sh"), ("Ş", "Sh"), ("ç", "ch"), ("Ç", "Ch")):
        text = text.replace(a, b)
    return re.sub(r"[ʻʼ‘’`]", "'", text)


def route(title: str, lang: str):
    """(model, NLLB code or None, text to translate); None if there is nothing to translate."""
    script = script_of(title)
    if not script or title.startswith(("http://", "https://")):
        return None
    text = re.sub(r"\s+", " ", title.translate(str.maketrans("ӊӉ", "ңҢ"))).strip()[:300]
    if lang in ("az", "aze", "azb"):
        lang = "azb" if script == "Arab" else "aze"
    if lang == "uzb":
        text, script = uzbek_1995(text), "Latn"
    if script == "Cyrl" and not re.search("[әөүіҙҫҡғқңһӑӗҥӱӧҷҳўј]", text.lower()) and re.search(r"\b(в|во|на|для|из|и|с|по|об?|от)\b", text.lower()):
        return "nllb", "rus_Cyrl", text          # some sites also publish in Russian
    code = NLLB.get((lang, script))
    return ("nllb" if code else "madlad"), code, text


_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}


def _numbers(text: str) -> set[str]:
    """Numbers as digits without separators and final zeros, so that 1,8 million = 1.8 million and 5 000 = 5,000."""
    runs = re.findall(r"\d+", text)
    out = set(runs) | {re.sub(r"\D", "", x) for x in re.findall(r"\d+(?:[.,\s\u00a0]\d+)+", text)}
    for r in re.findall(r"\b[IVXLC]+\b", text):
        v = [_ROMAN[c] for c in r]
        out.add(str(sum(-a if a < b else a for a, b in zip(v, v[1:] + [0]))))
    return {x.lstrip("0").rstrip("0") for x in out}


_COUNTRY = {n: re.compile(r"\b(?:" + p + r")\b") for n, p in {
    **{n: re.escape(n) for n, c in countries().items() if c.get("words")}, "Türkiye": "Türkiye|Turkey", "United States": "United States|USA?|U\\.S\\.|America",
    "United Kingdom": "United Kingdom|UK|Britain", "Myanmar": "Myanmar|Burma", "Czechia": "Czechia|Czech Republic",
    "United Arab Emirates": "United Arab Emirates|UAE"}.items()}
# a translation may name the country the site is from: "head of government" -> "Prime Minister of Kazakhstan"
HOME = {"tur": ["Türkiye"], "kaz": ["Kazakhstan"], "kir": ["Kyrgyzstan"], "uzb": ["Uzbekistan"], "kaa": ["Uzbekistan"],
        "tuk": ["Turkmenistan"], "aze": ["Azerbaijan"], "uig": ["China"], "gag": ["Moldova"], "crh": ["Ukraine"]}
# names that the models get wrong again and again: (language, in the original, wrong English, right English)
FIXES = [("uig", "شەرقىي تۈركىستان", r"East(?:ern)? Turk(?:ey|istan)", "East Turkestan"),
         ("uig", "شىنجاڭ", r"Shandong", "Xinjiang"),
         ("gag", "Gagauz", r"Georgia|Vojvodina", "Gagauzia"),
         ("crh", "[Qq]ırımtatar", r"(?:ethnic )?Kurds", "Crimean Tatars"),
         ("krc", "къарачай-малкъар", r"Kazakh", "Karachay-Balkar")]


def usable(source: str, out: str, lang: str = "", named=None) -> bool:
    """False for typical failures of the models: loops, no English, and things the headline does not mention."""
    words = out.lower().split()
    letters = [c for c in out if c.isalpha()]
    if not letters or len(out) > 3 * len(source) + 40:
        return False
    if sum(c < "\u0250" for c in letters) < .8 * len(letters):
        return False
    grams = Counter(zip(words, words[1:], words[2:]))
    runs = Counter(words)
    if max(grams.values(), default=0) >= 3 or len(words) > 8 and max(runs.values()) > len(words) / 2:
        return False
    if re.search(r"\((?:PDF|in [A-Z]\w+)\)|IMDb|Wikipedia|[ɑ-ʯığşƏəÄäÖöÜü]\w*[ığşəäöü]\w*[ığşəäöü]", out):
        return False
    known = _numbers(source)                    # invented numbers; small ones may be words in the original
    for m in re.findall(r"\d+(?:[.,\s]\d+)*", out):
        parts = re.findall(r"\d+", m)
        if max(map(int, parts)) > 12 and re.sub(r"\D", "", m).strip("0") not in known and not all(p.strip("0") in known for p in parts):
            return False
    if named is not None:                       # invented countries
        there = {*named(source, lang), *HOME.get(lang, ())}
        if any(n not in there and p.search(out) for n, p in _COUNTRY.items()):
            return False
    return True


def clean(out: str) -> str:
    out = html.unescape(html.unescape(out)) if "&" in out else out
    out = re.sub(r"\s+", " ", out.replace("\u2047", " "))
    for a, b in ((r"\s+([.,;:!?)\]])", r"\1"), (r"(\w) ' (s|t|re|ve|ll|d|m)\b", r"\1'\2"), (r"(\w) '(s|t|re|ve|ll|d)\b", r"\1'\2"),
                 (r"([$€£]) (\d)", r"\1\2"), (r"(\d) - (\w)", r"\1-\2"), (r"(^|[\s(])(['\"]) ([^'\"]+?) \2(?=$|[\s.,;:!?)])", r"\1\2\3\2")):
        out = re.sub(a, b, out)
    return out.strip()


def fix_names(source: str, out: str, lang: str) -> str:
    for l, there, wrong, right in FIXES:
        if l == lang and re.search(there, source):
            out = re.sub(wrong, right, out)
    return out


def sentences(text: str) -> list[str]:
    """The models translate one sentence at a time and tend to drop the second."""
    parts = re.split(r"(?<=[.!?؟۔])\s+(?=[^\s\da-zа-яёәөүіңғқһ])", text)
    out = []
    for p in parts:
        if out and (len(out[-1]) < 12 or len(p) < 12):
            out[-1] += " " + p
        else:
            out.append(p)
    return out


# ---------------------------------------------------------------- models

def threads() -> int:
    try:                                        # the fast cores of a Mac
        return int(subprocess.run(["sysctl", "-n", "hw.perflevel0.physicalcpu"], capture_output=True, text=True, check=True).stdout)
    except (OSError, ValueError, subprocess.CalledProcessError):
        return max(1, (os.cpu_count() or 4) // 2)


def model_dir(name: str, download: bool) -> Path:
    """Folder of the model: a local path, or a Hugging Face name with an optional @revision."""
    if Path(name).expanduser().is_dir():
        return Path(name).expanduser()
    from huggingface_hub import snapshot_download
    repo, _, rev = name.partition("@")
    try:
        return Path(snapshot_download(repo, revision=rev or None, local_files_only=not download,
                                      allow_patterns=["*.json", "*.model", "model.bin"]))
    except Exception as e:
        if not download:
            raise
        sys.exit(f"Could not download {repo} from Hugging Face ({type(e).__name__}: {e}).\n"
                 "Check the connection and start again: finished files are kept.")


class Model:
    """items: [(text, code)] -> [English]"""
    options: dict = {}

    def __init__(self, folder: Path):
        import ctranslate2
        self.engine = ctranslate2.Translator(str(folder), device="cpu", inter_threads=1, intra_threads=threads())
        self.setup(folder)

    def __call__(self, items):
        prefix = self.prefix()
        res = self.engine.translate_batch(
            [self.encode(*x) for x in items], target_prefix=[prefix] * len(items) if prefix else None,
            batch_type="tokens", max_batch_size=1024, max_decoding_length=160, **self.options)
        return [clean(self.decode(r.hypotheses[0][len(prefix):])) for r in res]

    def prefix(self):
        return []


class Nllb(Model):
    options = {"beam_size": 4, "no_repeat_ngram_size": 4}

    def setup(self, folder):
        from tokenizers import Tokenizer
        self.tok = Tokenizer.from_file(str(folder / "tokenizer.json"))
        if self.tok.token_to_id("eng_Latn") is None:
            raise RuntimeError(f"{folder} is not an NLLB model")

    def encode(self, text, code):               # language code first, </s> last
        return [code, *self.tok.encode(text, add_special_tokens=False).tokens, "</s>"]

    def decode(self, tokens):
        return self.tok.decode([i for i in map(self.tok.token_to_id, tokens) if i is not None], skip_special_tokens=True)

    def prefix(self):
        return ["eng_Latn"]


class Madlad(Model):
    options = {"beam_size": 2, "no_repeat_ngram_size": 3, "repetition_penalty": 1.1}

    def setup(self, folder):
        from sentencepiece import SentencePieceProcessor
        self.sp = SentencePieceProcessor(model_file=str(next(folder.glob("s*piece*.model"))))
        if "<2en>" not in self.encode("test", None):
            raise RuntimeError(f"{folder} is not a MADLAD-400 translation model")

    def encode(self, text, code):               # the tag names the target language, the source is recognised
        return [*self.sp.encode(f"<2en> {text}", out_type=str), "</s>"]

    def decode(self, tokens):
        return self.sp.decode([t for t in tokens if t != "</s>"])


MODELS = {"nllb": Nllb, "madlad": Madlad}


# ---------------------------------------------------------------- what is there, what is missing

def key(title: str, lang: str) -> str:
    return hashlib.sha1(f"{lang}|{title}".encode()).hexdigest()[:20]


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=60)
    con.execute("CREATE TABLE IF NOT EXISTS translations(id TEXT PRIMARY KEY, lang TEXT, title TEXT, english TEXT, "
                "model TEXT, made TEXT DEFAULT CURRENT_TIMESTAMP) WITHOUT ROWID")    # english '' = tried, not usable
    # the first sample (31 Dec 2026) was made before the checks for invented content
    con.execute("DELETE FROM translations WHERE model IN ('nllb','madlad') AND made<'2026-12-31 09:30'")
    con.commit()
    return con


def headlines(data: Path):
    """(day, title, language) of everything on the page, newest first; story headlines before the rest of their day."""
    meta = _read(data / "meta.js")
    langs = [CODE.get(s[3], s[3]) for s in meta["sources"]]
    day0 = date.fromisoformat(meta["day0"])
    by = defaultdict(list)
    for s in _read(data / "stories.js"):
        by[(day0 + timedelta(days=s[4])).isoformat()].append((s[1], s[2]))
    for d in meta["articleDays"]:
        by[d] += [(a[0], langs[a[3]]) for a in _read(data / f"articles-{d}.js")]
    for d in sorted(by, reverse=True):
        for title, lang in by[d]:
            yield d, title, lang


def missing(con, data: Path, skip):
    """{model: [(id, title, language, code, text)]}, newest first, without what is already translated."""
    seen = {i for i, in con.execute("SELECT id FROM translations")}
    todo = {"nllb": [], "madlad": []}
    for d, title, lang in headlines(data):
        k = key(title, lang)
        if k in seen or lang in skip:
            continue
        seen.add(k)
        r = route(title, lang)
        if r:
            todo[r[0]].append((k, title, lang, r[1], r[2]))
    return todo


def work(con, name, model, todo, deadline, log=print, chunk=128):
    """Translate until done or out of time. Saved after every chunk."""
    t0, done, bad, said = time.time(), 0, 0, 0
    for i in range(0, len(todo), chunk):
        if deadline and time.time() > deadline:
            break
        part = todo[i:i + chunk]
        pieces = [(n, p, x[3]) for n, x in enumerate(part) for p in sentences(x[4])]
        done_pieces = defaultdict(list)
        for (n, _, _), e in zip(pieces, model([p[1:] for p in pieces])):
            done_pieces[n].append(e)
        rows = []
        for n, (k, title, lang, _, _) in enumerate(part):
            e = fix_names(title, " ".join(done_pieces[n]), lang)
            ok = all(done_pieces[n]) and e != title and usable(title, e, lang, mentioned)
            rows.append((k, lang, title, e if ok else "", name))
        con.executemany("INSERT OR REPLACE INTO translations(id,lang,title,english,model) VALUES(?,?,?,?,?)", rows)
        con.commit()
        done += len(part)
        bad += sum(not r[3] for r in rows)
        if time.time() - said > 30 or done == len(todo):
            said = time.time()
            left = (len(todo) - done) * (said - t0) / done
            log(f"  {name}: {done:,} of {len(todo):,}, {done / (said - t0):.1f} per second, about {left / 60:.0f} min left", flush=True)
    if bad:
        log(f"  {name}: {bad:,} results were not usable, the page keeps those originals")
    return done


# ---------------------------------------------------------------- page data

def write(cfg, base: Path, log=print):
    """The data files of the page, from what has been translated so far."""
    c = {**DEFAULTS, **(cfg.get("translate") or {})}
    data, db = base / cfg["site_dir"] / "data", base / c["database"]
    if not db.exists():
        return False
    con = connect(db)
    skip = set(c["skip_languages"] or [])
    for _ in range(3):                          # again if a run replaced the page data in the meantime
        meta = _read(data / "meta.js")
        langs = [CODE.get(s[3], s[3]) for s in meta["sources"]]
        en = {i: e for i, l, e in con.execute("SELECT id,lang,english FROM translations WHERE english<>''") if l not in skip}
        if not en:
            return False
        n = done = 0
        for d in meta["articleDays"]:
            out = [en.get(key(a[0], langs[a[3]]), 0) for a in _read(data / f"articles-{d}.js")]
            n, done = n + len(out), done + len(out) - out.count(0)
            _write(data / f"en-{d}.js", f"en-{d}", out)
        stories = {s[0]: en[k] for s in _read(data / "stories.js") if (k := key(s[1], s[2])) in en}
        for f in data.glob("en-*.js"):
            if f.name != "en-info.js" and f.name[3:-3] not in meta["articleDays"]:
                f.unlink(missing_ok=True)
        if _read(data / "meta.js")["generated"] == meta["generated"]:
            break
    _write(data / "en.js", "en", {"generated": meta["generated"], "stories": stories})
    _write(data / "en-info.js", "en-info", {"generated": meta["generated"], "articles": n, "translated": done,
                                             "hidden": sorted({LANGS.get(l, l) for l in skip})})   # last: shows the button
    log(f"  {done:,} of {n:,} headlines have an English version")
    return True


def translate(cfg, base: Path, minutes=None, download=False, log=print, load=None):
    """Translate what is missing. minutes=None: no limit. The newest week comes first, for both models."""
    c = {**DEFAULTS, **(cfg.get("translate") or {})}
    data = base / cfg["site_dir"] / "data"
    con = connect(base / c["database"])
    todo = missing(con, data, set(c["skip_languages"] or []))
    log(f"  to translate: {len(todo['nllb']):,} with NLLB, {len(todo['madlad']):,} with MADLAD")
    load = load or (lambda name: MODELS[name](model_dir(c[name], download)))
    end = time.time() + 60 * minutes if minutes else None
    recent = {key(t, l) for d, t, l in headlines(data) if d >= _week(data)}
    rounds = [{m: [x for x in v if (x[0] in recent) == new] for m, v in todo.items()} for new in (True, False)]
    for part in rounds:
        names = [m for m in ("nllb", "madlad") if part[m]]
        for i, name in enumerate(names):
            now = time.time()
            if end and now >= end:
                break
            stop = now + (end - now) / (len(names) - i) if end else None      # an equal share of the time for each
            model = load(name)
            work(con, name, model, part[name], stop, log)
            del model


def _week(data):
    return _read(data / "meta.js")["articleDays"][-7:][0]


def ready(cfg) -> bool:
    """Has ./translate.sh been used here? Runs of ./run.sh never download the models themselves."""
    c = {**DEFAULTS, **(cfg.get("translate") or {})}
    try:
        import ctranslate2, sentencepiece, tokenizers  # noqa: F401, E401
        return all((model_dir(c[m], False) / "model.bin").exists() for m in MODELS)
    except Exception:
        return False


def in_run(cfg, base: Path, log=print):
    """The step in ./run.sh: translate new headlines within the time limit, then write the page data."""
    c = {**DEFAULTS, **(cfg.get("translate") or {})}
    busy, mine = base / "data/.translate.lock", False
    try:
        if not ready(cfg):
            log("  Not set up. Run ./translate.sh once for English headlines.")
        elif busy.exists() and _alive(busy):
            log("  ./translate.sh is working on it")
        elif c["minutes_per_run"]:
            busy.mkdir(parents=True, exist_ok=True)                       # ./translate.sh waits its turn meanwhile
            (busy / "pid").write_text(str(os.getpid()))
            mine = True
            translate(cfg, base, minutes=c["minutes_per_run"], log=log)
    finally:
        if mine:
            (busy / "pid").unlink(missing_ok=True)
            busy.rmdir()
        write(cfg, base, log)


def _alive(lock: Path) -> bool:
    try:
        os.kill(int((lock / "pid").read_text()), 0)
        return True
    except (OSError, ValueError):
        return False


def sample(cfg, base: Path, n: int):
    c = {**DEFAULTS, **(cfg.get("translate") or {})}
    data = base / cfg["site_dir"] / "data"
    con = connect(base / c["database"])
    pick, count = {"nllb": [], "madlad": []}, Counter()
    for d, title, lang in headlines(data):
        r = route(title, lang)
        if r and count[lang] < n and len(title) > 25 and not any(title == x[1] for x in pick[r[0]]):
            count[lang] += 1
            pick[r[0]].append((key(title, lang), title, lang, r[1], r[2]))
    have = {i for i, in con.execute("SELECT id FROM translations")}
    for name, items in pick.items():
        new = [x for x in items if x[0] not in have]
        if new:
            work(con, name, MODELS[name](model_dir(c[name], True)), new, None)
    f = base / "data/translation_sample.tsv"
    with f.open("w", encoding="utf-8-sig") as out:
        out.write("language\tmodel\toriginal\tEnglish\n")
        for name, items in pick.items():
            for k, title, lang, _, _ in sorted(items, key=lambda x: x[2]):
                en = con.execute("SELECT english FROM translations WHERE id=?", (k,)).fetchone()[0]
                out.write(f"{LANGS.get(lang, lang)}\t{name}\t{title}\t{en or '(not usable)'}\n".replace('"', "'"))
    print(f"Written: {f}")


def status(cfg, base: Path):
    c = {**DEFAULTS, **(cfg.get("translate") or {})}
    con = connect(base / c["database"])
    name = lambda l: LANGS.get(l, l)            # noqa: E731
    todo = Counter(name(x[2]) for v in missing(con, base / cfg["site_dir"] / "data", set()).values() for x in v)
    done, bad = Counter(), Counter()
    for l, a, b in con.execute("SELECT lang,SUM(english<>''),SUM(english='') FROM translations GROUP BY 1"):
        done[name(l)] += a
        bad[name(l)] += b
    print(f"{'language':20}{'done':>8}{'unusable':>10}{'missing':>9}")
    for l in sorted({*todo, *done}):
        print(f"{l:20}{done[l]:8,}{bad[l]:10,}{todo[l]:9,}")


def main():
    ap = argparse.ArgumentParser(prog="translate.sh", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--minutes", type=float)
    ap.add_argument("--sample", type=int, metavar="N")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--redo", metavar="LANG", choices=sorted(LANGS))
    ap.add_argument("--write", action="store_true", help="only write the page data again")
    ap.add_argument("--config", default=str(BASE / "config.yaml"))
    a = ap.parse_args()
    cfg = yaml.safe_load(Path(a.config).read_text(encoding="utf-8"))
    if not (BASE / cfg["site_dir"] / "data/meta.js").exists():
        sys.exit("No page data yet. Run ./run.sh first.")
    if a.status:
        return status(cfg, BASE)
    if a.write:
        write(cfg, BASE)
        return
    if a.redo:
        con = connect(BASE / {**DEFAULTS, **(cfg.get("translate") or {})}["database"])
        print(f"{con.execute('DELETE FROM translations WHERE lang=?', (a.redo,)).rowcount:,} translations removed")
        con.commit()
        return
    try:
        if a.sample:
            return sample(cfg, BASE, a.sample)
        translate(cfg, BASE, minutes=a.minutes, download=True)
    except KeyboardInterrupt:
        print("\nStopped. The next run continues here.")
    write(cfg, BASE)


if __name__ == "__main__":
    main()
