"""Pack a trained model for a release, and measure it the way the page uses it.

    ./train.sh package topic-model-v0.2.0

data/release/turkic-news-topics-mmbert-v0.2.0.zip    the model; upload it to a release topic-model-v0.2.0 of media-analytics
../tnma/topic_quality.json                           its results on the test articles, for the About tab of the page
Printed at the end: the lines for ../config.yaml. Then run ../classify.sh.
"""
import argparse
import collections
import json
import re
import sys
import zipfile
from pathlib import Path

from data import DATA, HERE, texts


def main():
    import yaml
    from tnma.topics import CTS, FILES, Classifier, _sha256, settings
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name", help="name of the release, for example topic-model-v0.2.0")
    ap.add_argument("--model", default=str(DATA / "models" / "mmbert-base"))
    ap.add_argument("--quality", default=str(HERE.parent / "tnma" / "topic_quality.json"))
    ap.add_argument("--limit", type=int, help="only so many test articles, for a quick check of the script")
    a = ap.parse_args()
    version = re.fullmatch(r"topic-model-(v\d+\.\d+\.\d+)", a.name) or sys.exit("The name must look like topic-model-v0.2.0")
    with open(HERE.parent / "config.yaml", encoding="utf-8") as fh:
        config = yaml.safe_load(fh)
    least, repo = settings(config)["min_confidence"], config["publish"]["repository"] or "turkic-nlp/media-analytics"
    path = DATA / "release" / "turkic-news-topics-mmbert-{}.zip".format(version[1])
    if path.exists():
        sys.exit("{} is there already. A published file must not change: take a new version number.".format(path))
    rows = [r for r in texts() if r["split"] == "test" and r["sib"] is None][:a.limit]
    print("Testing with {:,} articles ...".format(len(rows)), flush=True)
    got = Classifier(a.model)([(r["text"].get("cts", r["text"]["native"]) if r["lang"] in CTS else r["text"]["native"],) for r in rows])
    n = collections.defaultdict(lambda: [0, 0, 0, 0])       # tested, right, shown on the page, right when shown
    for r, (topic, p) in zip(rows, got):
        for k in ("all", r["lang"]):
            for i, x in enumerate((True, topic == r["topic"], p >= least, topic == r["topic"] and p >= least)):
                n[k][i] += x
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in FILES:
            z.write(Path(a.model) / f, f)
    part.replace(path)
    with open(a.quality, "w", encoding="utf-8") as fh:
        json.dump({"model": a.name, "min_confidence": least, "languages": {k: n[k] for k in sorted(n)}}, fh, indent=1)
        fh.write("\n")
    print("{:,} of {:,} right, of those shown {:,} of {:,}\n\nconfig.yaml, topics: model:\n    name: {}\n    url: https://github.com/{}/releases/download/{}/{}\n    sha256: {}".format(
        n["all"][1], n["all"][0], n["all"][3], n["all"][2], a.name, repo, a.name, path.name, _sha256(path)))


if __name__ == "__main__":
    main()
