"""Bring both datasets up to date before an upload: links of new snapshots in the Wayback Machine, and the numbers in the dataset cards.

    python3 refresh.py          # a minute; only needs PyYAML

Input and output: out/turkic-ner and out/turkic-news-topics (./upload.sh downloads them if they are missing), and the files of ../../news-scraper,
where the archiver writes the links. Nothing else changes: ids, splits, labels and fingerprints stay as they were published.
"""
import collections
import datetime
import glob
import gzip
import io
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NEWS = os.path.join(HERE, "..", "..", "news-scraper")
OUT = os.path.join(HERE, "out")
SPLITS = ("train", "dev", "test")
TOPICS = os.path.join(HERE, "..", "topic_classifier", "topics.json")
LANGS = {"alt": "Altai", "azb": "Iranian Azerbaijani", "aze": "Azerbaijani", "bak": "Bashkir", "chv": "Chuvash", "crh": "Crimean Tatar", "gag": "Gagauz", "kaa": "Karakalpak",
         "kaz": "Kazakh", "kir": "Kyrgyz", "kjh": "Khakas", "krc": "Karachay-Balkar", "kum": "Kumyk", "nog": "Nogai", "sah": "Sakha", "tat": "Tatar", "tuk": "Turkmen",
         "tur": "Turkish", "tyv": "Tuvan", "uig": "Uyghur", "uzb": "Uzbek"}


def load(path):
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            yield json.loads(line)


def write(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as raw, gzip.GzipFile("", "wb", 9, raw, mtime=0) as gz, io.TextIOWrapper(gz, encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def sources(rows):
    """One line per news site"""
    import yaml
    conf = {}
    for f in glob.glob(os.path.join(NEWS, "config", "sources", "*.yaml")):
        with open(f, encoding="utf-8") as fh:
            for s in (yaml.safe_load(fh) or {}).get("sources") or []:
                conf[s["id"]] = s
    n, k, lang = collections.Counter(r["source"] for r in rows), collections.Counter(r["source"] for r in rows if r["wayback_url"]), {r["source"]: r["lang"] for r in rows}
    site = {r["source"]: "/".join(r["url"].split("/")[:3]) for r in rows}
    lines = ["source\tname\thomepage\tlang\tarticles\twith_snapshot"]
    for s, c in sorted(n.items(), key=lambda x: (lang[x[0]], -x[1])):
        lines.append("\t".join(str(x) for x in (s, conf.get(s, {}).get("name", s), site[s], lang[s], c, k[s])))
    return "\n".join(lines) + "\n"


def card(name, s, n_sources):
    """The dataset card with the numbers of this build"""
    n = lambda x: "{:,}".format(x)  # noqa: E731
    total, snaps = sum(s["articles"].values()), sum(s["snapshots"].values())
    line = lambda *x: "| " + " | ".join(n(v) if isinstance(v, int) else str(v) for v in x) + " |"  # noqa: E731
    split = [(k, s["articles"][k], s["snapshots"][k], (s.get("names") or s.get("sib200"))[k]) for k in SPLITS]
    v = {"articles": n(total), "snapshots": n(snaps), "snapshot_share": "{:.0%}".format(snaps / total), "sources": n_sources, "hours": round(snaps / 12 / 60),
         "built": datetime.date.today().strftime("%-d %B %Y"), "split_table": "\n".join(line(*x) for x in split + [("**all**", *(sum(x[i] for x in split) for i in (1, 2, 3)))])}
    langs = sorted(s["languages"].items(), key=lambda x: LANGS[x[0]])
    if name == "turkic-ner":
        types, links = s["types"].most_common(), s["links"].most_common()
        v.update(names=n(sum(s["names"].values())), linked_share="{:.0%}".format(s["links"]["linked"] / sum(s["links"].values())), entities=n(s["entities"]),
                 type_table="\n".join(line(*(types[i] if i < len(types) else ("", "")), "", *(links[i] if i < len(links) else ("", ""))) for i in range(max(len(types), len(links)))),
                 language_table="\n".join(line(LANGS[k], "`{}`".format(k), x["train"], x["dev"], x["test"], x["names"], x["snapshots"]) for k, x in langs))
    else:
        with open(TOPICS, encoding="utf-8") as fh:
            iptc = {t["id"]: t["iptc"] for t in json.load(fh)}
        v.update(sib=n(sum(s["sib200"].values())), site=n(s["labels"]["site"]),
                 topic_table="\n".join(line("`{}`".format(t), x["train"], x["dev"], x["test"], iptc[t]) for t, x in sorted(s["topics"].items(), key=lambda y: -sum(y[1].values()))),
                 language_table="\n".join(line(LANGS[k], "`{}`".format(k), x["train"], x["dev"], x["test"], x["site"], x["snapshots"], x["sib200"]) for k, x in langs))
    with open(os.path.join(HERE, "cards", name + ".md"), encoding="utf-8") as fh:
        head, rest = fh.read().split("\n---\n", 1)
    with open(os.path.join(OUT, name, "README.md"), "w", encoding="utf-8") as fh:
        fh.write(head + "\n---\n" + rest.format(**v))


def snapshots(ids):
    """{article: newest known link} from the files of the scraper"""
    got = {}
    for f in glob.glob(os.path.join(NEWS, "data", "*", "raw", "*", "*.jsonl*")):
        if not os.path.basename(f).startswith(".tmp-"):
            with (gzip.open if f.endswith(".gz") else open)(f, "rt", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if r.get("wayback_url") and r.get("id") in ids:
                        got[r["id"]] = r["wayback_url"]
    return got


def numbers(rows, sib):
    """The figures for the card of one dataset"""
    every = [r for s in SPLITS for r in rows[s]]
    per_language = {x: {**{s: sum(r["lang"] == x for r in rows[s]) for s in SPLITS}, "snapshots": sum(r["lang"] == x and bool(r["wayback_url"]) for r in every)} for x in LANGS}
    out = {"articles": {s: len(rows[s]) for s in SPLITS}, "snapshots": {s: sum(bool(r["wayback_url"]) for r in rows[s]) for s in SPLITS}, "languages": per_language}
    if sib is None:
        names = [(r["lang"], e) for r in every for e in r["entities"] for _ in e["mentions"]]
        per = collections.Counter(x for x, _ in names)
        for x in LANGS:
            per_language[x]["names"] = per[x]
        out.update(names={s: sum(len(e["mentions"]) for r in rows[s] for e in r["entities"]) for s in SPLITS}, types=collections.Counter(e["type"] for _, e in names),
                   links=collections.Counter(e["link"] for _, e in names), entities=len({e["wikidata"] for _, e in names if e["wikidata"]}))
    else:
        for x in LANGS:
            per_language[x].update(site=sum(r["lang"] == x and r["label_source"] == "site" for r in every), sib200=sum(r["lang"] == x for s in SPLITS for r in sib[s]))
        out.update(sib200={s: len(sib[s]) for s in SPLITS}, labels=collections.Counter(r["label_source"] for r in every),
                   topics={t: {s: sum(r["topic"] == t for r in rows[s]) for s in SPLITS} for t in sorted({r["topic"] for r in every})})
    return out


def main():
    data = {}
    for name in ("turkic-ner", "turkic-news-topics"):
        folder = os.path.join(OUT, name, "data")
        if not os.path.exists(os.path.join(folder, "train.jsonl.gz")):
            sys.exit("{} is missing. Run: ./upload.sh --refresh".format(folder))
        data[name] = {s: list(load(os.path.join(folder, s + ".jsonl.gz"))) for s in SPLITS}
    links = snapshots({r["id"] for d in data.values() for s in SPLITS for r in d[s]})
    for name, rows in data.items():
        folder, new = os.path.join(OUT, name), 0
        for s in SPLITS:
            for r in rows[s]:
                new += not r["wayback_url"] and r["id"] in links
                r["wayback_url"] = r["wayback_url"] or links.get(r["id"])
            write(os.path.join(folder, "data", s + ".jsonl.gz"), rows[s])
        every = [r for s in SPLITS for r in rows[s]]
        sib = None if name == "turkic-ner" else {s: list(load(os.path.join(folder, "data", "sib200_{}.jsonl.gz".format(s)))) for s in SPLITS}
        with open(os.path.join(folder, "sources.tsv"), "w", encoding="utf-8") as fh:
            fh.write(sources(every))
        shutil.copyfile(os.path.join(HERE, "download_articles.py"), os.path.join(folder, "download_articles.py"))
        if sib:
            shutil.copyfile(TOPICS, os.path.join(folder, "topics.json"))
        card(name, numbers(rows, sib), len({r["source"] for r in every}))
        print("{}: {:,} new links, {:,} of {:,} articles have one".format(name, new, sum(bool(r["wayback_url"]) for r in every), len(every)))
    # for the archiver of the scraper: articles without a snapshot, first those with names, test and dev before train
    with open(os.path.join(OUT, "archive_first.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(dict.fromkeys(r["id"] for d in data.values() for s in ("test", "dev", "train") for r in d[s] if not r["wayback_url"])) + "\n")


if __name__ == "__main__":
    main()
