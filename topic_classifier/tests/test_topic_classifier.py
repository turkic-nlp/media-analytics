""".venv/bin/python -m pytest topic_classifier/tests"""
import json
import random
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
pytest.importorskip("turkicnlp")
sys.path.insert(0, str(HERE))
for _name in ("data", "scores", "package"):         # the name linker has modules with the same names
    sys.modules.pop(_name, None)
import data  # noqa: E402
import results  # noqa: E402


@pytest.fixture
def rows(tmp_path, monkeypatch):
    monkeypatch.setattr(data, "DATA", tmp_path)
    monkeypatch.setattr(data, "CAP", 2)
    folder = tmp_path / "turkic-news-topics" / "text"
    folder.mkdir(parents=True)
    base = {"script": "Cyrl", "lang": "kaz", "topic": "sport", "second_topic": None, "label_source": "llm_2of2"}
    train = [dict(base, id=str(i), text="Қазақ футболы\n" + "сөз " * 300, label_source=["site", "llm_2of2", "llm_2of3"][i]) for i in range(3)]
    train += [dict(base, id="s-" + x, lang=x, source="sib200", sib_index=7, text="Бір сөйлем") for x in ("kaz", "kir")] + [dict(base, id="r", lang="aze", text="Русский текст")]
    for s, r in (("train", train), ("dev", []), ("test", train[:1])):
        (folder / (s + ".jsonl")).write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in r), encoding="utf-8")
    return data.texts()


def test_training_texts(rows):
    assert len(rows) == 6 and "r" not in {r["id"] for r in rows}                  # the Russian article is left out
    assert rows[0]["text"]["native"].startswith("Қазақ футболы\nсөз") and len(rows[0]["text"]["native"].split()) <= data.WORDS
    assert rows[0]["text"]["cts"].startswith("Qazaq futbolı\nsöz")
    news, sib = data.training_rows(rows)
    assert {r["id"] for r in news} == {"1", "2"} and [len(g) for g in sib] == [2]   # at most CAP, LLM labels first
    one = data.epoch(news, sib, 1)
    assert len(one) == 3 and {y for _, y in one} == {data.IDS.index("sport")} and one == data.epoch(news, sib, 1)
    assert {k for _, k, _ in data.tests(rows, "test")} >= {"native", "cts"}


def test_share_of_the_scripts():
    r, rng = {"text": {"native": "n", "cts": "c", "Latn": "l"}}, random.Random(1)
    got = [data.version(r, rng) for _ in range(4000)]
    assert abs(got.count("n") / 4000 - .5) < .03 and abs(got.count("c") / 4000 - .3) < .03 and abs(got.count("l") / 4000 - .2) < .03


def test_results():
    row = lambda i, t, sib=None: {"id": i, "lang": "kaz", "topic": t, "second": None, "sib": sib}  # noqa: E731
    tested = [(row("a", "sport"), "native", ""), (row("a", "sport"), "cts", ""), (row("b", "health"), "native", ""), (row("s", "crime", 3), "native", "")]
    x = results.score(tested, ["sport", "health", "sport", "crime"])
    assert x["news"]["native"]["acc"] == .5 and x["changed"] == 1 and x["sib"]["acc"] == 1


def test_topics_are_those_of_the_page():
    sys.path.insert(0, str(HERE.parent))
    from tnma.topics import TOPICS
    assert sorted(data.IDS) == sorted(TOPICS)
