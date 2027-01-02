"""Build the two files for the release: the name model and the linker with its knowledge base. TurkicNLP downloads them.

    ./train.sh package 0.2.0

data/release/turkic-news-ner-mmbert-v0.2.0.zip   the trained model, as it is
data/release/turkic-news-linker-v0.2.0.zip       kb.sqlite, and the linker as plain numbers (linker.npz, linker.json)
data/release/SHA256SUMS, NOTES.md                checksums (they also stand in TurkicNLP: turkicnlp/entities/files.py) and the text of the release page
Building again can give other checksums, even from the same data. So build once per version, then upload with ./release.sh
"""
import argparse
import hashlib
import json
import os
import sys
import zipfile

from data import DATA, SPLITS, articles

OUT = os.path.join(DATA, "release")
MODEL = os.path.join(DATA, "models", "mmbert-base")
LINKER = os.path.join(DATA, "linker")
LANGS = {"alt": "Altai", "azb": "Iranian Azerbaijani", "aze": "Azerbaijani", "bak": "Bashkir", "chv": "Chuvash", "crh": "Crimean Tatar", "gag": "Gagauz", "kaa": "Karakalpak",
         "kaz": "Kazakh", "kir": "Kyrgyz", "kjh": "Khakas", "krc": "Karachay-Balkar", "kum": "Kumyk", "nog": "Nogai", "sah": "Sakha", "tat": "Tatar", "tuk": "Turkmen",
         "tur": "Turkish", "tyv": "Tuvan", "uig": "Uyghur", "uzb": "Uzbek"}
MIT = """This model was made by further training of mmBERT (https://huggingface.co/jhu-clsp/mmBERT-base) by Marc Marone, Orion Weller, William Fleshman,
Eugene Yang, Dawn Lawrie and Benjamin Van Durme ("mmBERT: A Modern Multilingual Encoder with Annealed Language Learning", arXiv 2509.06888).
mmBERT is published under the MIT License:

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS
FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY,
WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
"""
USE = """## Use

```python
import turkicnlp

nlp = turkicnlp.Pipeline("kaz", processors=["ner", "nel"])
for e in nlp("Тоқаев Анкараға барды.").entities:
    print(e.text, e.type, e.wikidata, e.name)
```

TurkicNLP downloads the files itself: https://github.com/turkic-nlp/turkicnlp
"""


def read(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as fh:
        return json.load(fh)


def pct(x):
    return "{:.1f}".format(100 * x)


def numbers():
    """{split: (articles, names)}"""
    return {s: tuple(map(sum, zip(*((1, sum(len(e["mentions"]) for e in r["entities"])) for r in articles(s))))) for s in SPLITS}


def ner_readme(version):
    r, count = read("results/mmbert-base.json")["scores"], numbers()
    n, c = r["native"], r["cts"]
    return """# turkic-news-ner-mmbert v{}

Finds the names in news texts in 21 Turkic language codes: PER (people), LOC (places), ORG (institutions, parties, companies, media, teams), EVENT, MISC (works,
products, laws, awards). mmBERT-base with a token classification layer, trained in the original scripts, in the Common Turkic script (CTS) and, for Turkmen,
Uzbek and Uyghur, in Cyrillic as well.

{}
## Training data

The dataset is public: https://huggingface.co/datasets/turkicnlp/turkic-ner (annotations, links and a script that rebuilds the texts from the Wayback Machine).
It was trained with {:,} names in {:,} articles (title and first 100 to 160 words); {:,} other articles were for development and {:,} for tests.
The names were marked by three large language models; two of three had to agree on borders and type. Endings belong to the name; titles, offices, peoples, languages and dates are no names.

## Results

F1 with exact borders and type on the test articles, which were **marked by the same models, not by people**:

| | original script | CTS |
|---|---:|---:|
{}

By language, original script:

| | F1 | | F1 | | F1 |
|---|---:|---|---:|---|---:|
{}

## Limits

- Organisations, events and works are found less reliably than people and places.
- "Government", "parliament" and other general words are left out on purpose.
- News language only; other kinds of text were not tested.

## Licence

Apache-2.0 for our work; mmBERT, on which it is based, has the MIT licence (LICENSE-mmBERT.txt). Code: https://github.com/turkic-nlp/media-analytics
""".format(version, USE, count["train"][1], count["train"][0], count["dev"][0], count["test"][0], "\n".join("| {} | {} | {} |".format(a, pct(n[k]["f1"]), pct(c[k]["f1"])) for a, k in
           (("all", "all"), ("PER", "PER"), ("LOC", "LOC"), ("ORG", "ORG"), ("EVENT", "EVENT"), ("MISC", "MISC"))), by_language(n))


def by_language(s):
    x = ["{} | {}".format(LANGS[k], pct(s[k]["f1"])) for k in sorted((k for k in s if k in LANGS), key=lambda k: -s[k]["f1"])]
    return "\n".join("| " + " | ".join(x[i:i + 3]) + " |" for i in range(0, len(x), 3))


def linker_readme(version, kb):
    t = read("results/together.json")
    s = t["scores"]
    return """# turkic-news-linker v{}

Links names in texts in 21 Turkic language codes to Wikidata, so that "Тоқаевтың", "Tokayev" and "Toqayev" count as one person.

- `kb.sqlite`: {:,} entities with the folded forms of {:,} names, from TurkicLex ({}). Folded: the same for all scripts.
- `linker.npz`, `linker.json`: the trained linker. It judges the candidates of a name by how the name was found, how well known the entity is, whether type and
  country fit, and what the name meant in annotated news articles. Plain numbers, no pickle.

{}
## Results

Name model and linker together on {:,} news articles that were **annotated by three large language models, not by people**. Which entities is an article about?

| | links that are right | entities found | F1 |
|---|---:|---:|---:|
{}

## Training data

{:,} names, counted once per article, from https://huggingface.co/datasets/turkicnlp/turkic-ner. Three large language models chose the
entity from up to 8 candidates of TurkicLex; two had to agree. For daily use the linker also remembers the names of the development and test articles.

## Limits

- Only entities with an entry in {}.
- It can take a city for the province of the same name, or a street for a village.
- The type of an entity comes from its one-line description and is sometimes wrong.

## Licence

CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/). Derived from TurkicLex (https://github.com/turkic-nlp/turkic-lex), CC BY-SA 4.0, which takes the
entities from Wikidata (CC0), Wikipedia (CC BY-SA 4.0) and GeoNames (CC BY 4.0). Changes: names folded to one form, types worked out from the descriptions,
items that a news article does not name left out. Code: https://github.com/turkic-nlp/media-analytics
""".format(version, *kb, USE, t["articles"], "\n".join("| {} | {} | {} | {} |".format(k, pct(s[k]["right"]), pct(s[k]["found"]), pct(s[k]["f1"])) for k in
           ("all", "PER", "LOC", "ORG", "EVENT", "MISC")), read("results/linker.json")["train"], kb[2])


def config():
    """transformers 4 reads the rotation of the positions under other names than version 5, which wrote the file; without them it takes a wrong value"""
    with open(os.path.join(MODEL, "config.json"), encoding="utf-8") as fh:
        c = json.load(fh)
    r = c["rope_parameters"]
    return json.dumps(dict(c, global_rope_theta=r["full_attention"]["rope_theta"], local_rope_theta=r["sliding_attention"]["rope_theta"]), indent=2)


def write(path, files, texts):
    """files: {name: path}, texts: {name: content}. Same date for all files; the knowledge base and the model are large, so they are read in pieces"""
    with zipfile.ZipFile(path + ".part", "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for name, source in list(files.items()) + list(texts.items()):
            i = zipfile.ZipInfo(name, (2027, 1, 1, 0, 0, 0))
            i.compress_type, i.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            if name in texts:
                z.writestr(i, source)
                continue
            i.file_size = os.path.getsize(source)
            with open(source, "rb") as fh, z.open(i, "w") as out:
                while x := fh.read(1 << 22):
                    out.write(x)
    os.replace(path + ".part", path)
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while x := fh.read(1 << 22):
            h.update(x)
    print("{}  {}  ({:.0f} MB)".format(h.hexdigest(), os.path.basename(path), os.path.getsize(path) / 1e6), flush=True)
    return h.hexdigest()


def main():
    import sqlite3
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("version", help="for example 0.2.0")
    ap.add_argument("--only", choices=["ner", "linker"], help="build one of the two; the other one must be there")
    ap.add_argument("--replace", action="store_true", help="build again although the file is there; only as long as it was never uploaded")
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    names = {"ner": "turkic-news-ner-mmbert-v{}.zip".format(a.version), "linker": "turkic-news-linker-v{}.zip".format(a.version)}
    for k, n in names.items():
        if os.path.exists(os.path.join(OUT, n)) and a.only in (None, k) and not a.replace:
            sys.exit("{} is there already. A published file must not change: take a new version number. If it was never uploaded: --replace".format(n))
    sums = os.path.join(OUT, "SHA256SUMS")
    old = dict(reversed(x.split()) for x in open(sums, encoding="utf-8")) if os.path.exists(sums) else {}
    if a.only != "linker":
        old[names["ner"]] = write(os.path.join(OUT, names["ner"]), {f: os.path.join(MODEL, f) for f in ("model.safetensors", "tokenizer.json", "tokenizer_config.json")},
                                  {"config.json": config(), "README.md": ner_readme(a.version), "LICENSE-mmBERT.txt": MIT})
    if a.only != "ner":
        con = sqlite3.connect("file:{}?mode=ro".format(os.path.realpath(os.path.join(LINKER, "kb.sqlite"))), uri=True)
        kb = [con.execute(s).fetchone()[0] for s in ("SELECT count(*) FROM entity", "SELECT sum(names) FROM entity", "SELECT v FROM meta WHERE k='turkiclex'")]
        con.close()
        with open(os.path.join(LINKER, "linker.json"), encoding="utf-8") as fh:
            info = dict(json.load(fh), version=a.version)
        old[names["linker"]] = write(os.path.join(OUT, names["linker"]), {f: os.path.join(LINKER, f) for f in ("kb.sqlite", "linker.npz")},
                                     {"linker.json": json.dumps(info, indent=1, ensure_ascii=False), "README.md": linker_readme(a.version, kb)})
    with open(sums, "w", encoding="utf-8") as fh:
        fh.writelines("{}  {}\n".format(old[n], n) for n in names.values() if n in old)
    s, t = read("results/mmbert-base.json")["scores"]["native"]["all"], read("results/together.json")["scores"]["all"]
    with open(os.path.join(OUT, "NOTES.md"), "w", encoding="utf-8") as fh:
        fh.write("""Models that find names in Turkic news and link them to Wikidata, for 21 language codes. [TurkicNLP](https://github.com/turkic-nlp/turkicnlp) downloads them by itself:
`turkicnlp.Pipeline("kaz", processors=["ner", "nel"])`.

| file | | licence |
|---|---|---|
| `{}` | name model (mmBERT-base), F1 {} % on our test articles | Apache-2.0, mmBERT: MIT |
| `{}` | knowledge base from TurkicLex and the linker; {} % of the links are right, {} % of the entities are found | CC BY-SA 4.0 |

The test articles were annotated by language models, not by people. Details and limits: README.md in each file.
""".format(names["ner"], pct(s["f1"]), names["linker"], pct(t["right"]), pct(t["found"])))


if __name__ == "__main__":
    main()
