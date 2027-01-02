""".venv/bin/python -m pytest ner_linker/tests"""
import gzip
import json
import random
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
pytest.importorskip("turkicnlp.entities", reason="needs TurkicNLP 0.7.0 or newer")
sys.path.insert(0, str(HERE))
for _name in ("data", "scores", "package"):         # the topic classifier has modules with the same names
    sys.modules.pop(_name, None)
import data  # noqa: E402
import labels  # noqa: E402
import scores  # noqa: E402
import train_linker  # noqa: E402
from kbtypes import type_en  # noqa: E402

TEXT = "Қасым-Жомарт Тоқаев Анкараға барды. Тоқаевтың сапары туралы Хабар жазды."


def article(**more):
    at = lambda s: {"start": TEXT.index(s), "end": TEXT.index(s) + len(s), "text": s}  # noqa: E731
    return dict({"id": "a", "lang": "kaz", "script": "Cyrl", "text": TEXT, "unsure": [[TEXT.index("Хабар"), TEXT.index("Хабар") + 5]], "entities": [
        {"type": "PER", "name_en": "Kassym-Jomart Tokayev", "wikidata": "Q200881", "link": "linked", "mentions": [at("Қасым-Жомарт Тоқаев"), at("Тоқаевтың")]},
        {"type": "LOC", "name_en": "Ankara", "wikidata": "Q3640", "link": "linked", "mentions": [at("Анкараға")]}]}, **more)


@pytest.fixture
def dataset(tmp_path, monkeypatch):
    monkeypatch.setattr(data, "DATA", tmp_path)
    folder = tmp_path / "turkic-ner" / "text"
    folder.mkdir(parents=True)
    for s in data.SPLITS:
        (folder / (s + ".jsonl")).write_text(json.dumps(article(id=s), ensure_ascii=False) + "\n", encoding="utf-8")


def test_articles_in_all_scripts(dataset):
    rows = data.in_all_scripts()
    assert [r["split"] for r in rows] == ["train", "dev", "test"]
    for k, (text, spans, unsure) in rows[0]["text"].items():
        got = [text[s:e] for s, e, _ in spans]
        assert got == {"native": ["Қасым-Жомарт Тоқаев", "Анкараға", "Тоқаевтың"], "cts": ["Qasım-Comart Toqaev", "Ankarağa", "Toqaevtıñ"]}.get(k, got), k
        assert [t for *_, t in spans] == ["PER", "LOC", "PER"] and len(unsure) == 1
    assert {"native", "cts"} <= set(rows[0]["text"])


def test_places_move_with_the_script():
    old, new = "«Ақ Орда» мен Oʻzbekiston.", "«Aq Orda» men Özbekiston."
    assert [new[s:e] for s, e, _ in data.move(old, new, [[1, 8, "LOC"], [14, 25, "LOC"]])] == ["Aq Orda", "Özbekiston"]


def test_labels_and_back():
    text = "Ақ Орда, АҚШ А.Б.Токаев"
    spans = [(0, 7, "LOC"), (9, 12, "LOC"), (13, 23, "PER")]
    w = labels.word_labels(text, spans)
    first = [(0, 0), (1, 1), (2, 2), (3, 3), (3, 4), (4, 5)]                # "А.Б" in one piece
    assert labels.decode(w, labels.labels_of(w, first, labels.piece_labels(5, first, w))) == spans
    assert [y for *_, y in labels.word_labels("бір екі", [], [(0, 3)])] == [-100, 0]


def test_scripts_per_epoch():
    rows = [{"id": "t", "lang": "tur", "text": {"native": 1}}, {"id": "k", "lang": "kaz", "text": {"native": 1, "cts": 1, "Latn": 1}},
            {"id": "z", "lang": "uzb", "text": {"native": 1, "cts": 1, "Cyrl": 1}}, {"id": "c", "lang": "uzb", "text": {"native": 1, "cts": 1, "Latn": 1}}]
    rows += [{"id": "u%d" % i, "lang": "uig", "text": {"native": 1, "cts": 1, "Cyrl": 1, "Latn": 1}} for i in range(10)]
    a, b = (labels.script_plan(rows, random.Random(x)) for x in (1, 2))
    assert a["t"] == ["native"] and a["k"] == ["native", "cts"] and a["z"] == ["native", "cts", "Cyrl"] and a["c"] == ["native", "cts", "Latn"]
    assert all(x["u%d" % i][:2] == ["native", "cts"] for x in (a, b) for i in range(10)) and a != b
    assert sum(len(x) for x in a.values()) == sum(len(x) for x in b.values()) == 9 + 20 + 5


def test_scores():
    got = scores.score([("native", "kaz", [(0, 5, "PER"), (6, 9, "LOC")], [(20, 30)], [(0, 5, "PER"), (6, 9, "ORG"), (22, 25, "LOC")])])
    assert got["native"]["all"] == {"p": .5, "r": .5, "f1": .5, "n": 2}        # the unsure place is not counted


@pytest.mark.parametrize("d,t", [("Kazakh politician (born 1953)", "PER"), ("country in Central Asia", "LOC"), ("association football club", "ORG"), ("family name", None),
                                 ("1997 film by James Cameron", "MISC"), ("Prime Minister of Israel since 2022", "PER"), ("international football competition", "EVENT"),
                                 ("global international and intergovernmental organization", "ORG"), ("Turkic ethnic group", "OTHER")])
def test_types(d, t):
    assert type_en(d) == t


@pytest.fixture(scope="module")
def knowledge(tmp_path_factory):
    """A tiny TurkicLex, and the knowledge base built from it"""
    folder = tmp_path_factory.mktemp("lex")
    (folder / "open").mkdir()
    lines = []
    for q, name, descr in ((200881, "Kassym-Jomart Tokayev", "President of Kazakhstan since 2019"), (3640, "Ankara", "capital of Turkey"), (9, "Ankara", "ship"),
                           (5, "Tokayev", "family name"), (7, "parliament", "legislative body")):
        lines += ['<http://www.wikidata.org/entity/Q{}> <http://schema.org/description> "{}"@en <x> .'.format(q, descr),
                  '<http://www.wikidata.org/entity/Q{}> <http://www.w3.org/2000/01/rdf-schema#label> "{}"@en <x> .'.format(q, name)]
    lines.append('<http://www.wikidata.org/entity/Q200881> <http://www.w3.org/2000/01/rdf-schema#label> "\\u049A\\u0430\\u0441\\u044B\\u043C-Жомарт Тоқаев"@kk <x> .')
    with gzip.open(folder / "open" / "entities.nq.gz", "wt", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    subprocess.run([sys.executable, str(HERE / "build_kb.py"), "--turkiclex", str(folder), "--out", str(folder / "kb.sqlite"), "--workers", "1"], check=True, capture_output=True)
    return folder / "kb.sqlite"


def test_linker_learns(knowledge, dataset, monkeypatch, tmp_path):
    pytest.importorskip("sklearn")
    from sklearn.ensemble import HistGradientBoostingClassifier
    monkeypatch.setattr(train_linker, "knowledge_base", lambda: knowledge)
    t = train_linker.Trainer()
    assert t.name_of(200881) == "Kassym-Jomart Tokayev" and t.name_of(5) == ""                # surnames are left out
    ex = list(train_linker.examples(data.articles("train"), t))
    assert [(g.forms[0], q) for _, _, g, q in ex] == [("Қасым-Жомарт Тоқаев", 200881), ("Анкараға", 3640)]
    t.remember(ex)
    near = train_linker.surroundings(TEXT, "kaz")
    cand, x = t.question(ex[1][2], "kaz", near)
    assert {c.qid for c in cand} == {3640, 9} and x.shape == (2, len(train_linker.FEATURES))
    cand, y = t.question(ex[1][2], "kaz", near, answer=3640)        # while training, the article does not remember its own answer
    seen = train_linker.FEATURES.index("seen for this name")
    at = [c.qid for c in cand].index(3640)
    assert x[at][seen] > 0 and y[at][seen] == 0 and t._seen[3640] == 1
    model = HistGradientBoostingClassifier(max_iter=5, min_samples_leaf=1).fit(list(x) * 10, [c.qid == 3640 for c in cand] * 10)
    t.learn(model)
    assert abs(t._probabilities(x) - model.predict_proba(x)[:, 1]).max() < 1e-9             # the trees as numbers give the same
    t.save(tmp_path / "linker")
    from turkicnlp.entities import EntityLinker                     # and the toolkit can read them
    got = EntityLinker(tmp_path / "linker").link(TEXT, "kaz", data.spans(article()))
    assert got[20, 28].wikidata == "Q3640"


def test_general_words_have_no_entry(knowledge, monkeypatch):
    monkeypatch.setattr(train_linker, "knowledge_base", lambda: knowledge)
    r = article(entities=[{"type": "ORG", "name_en": "parliament", "wikidata": "Q7", "link": "linked", "mentions": [{"start": 0, "end": 5, "text": "Қасым"}]},
                          {"type": "ORG", "name_en": None, "wikidata": None, "link": "unsure", "mentions": [{"start": 0, "end": 5, "text": "Қасым"}]}])
    assert [q for *_, q in train_linker.examples([r], train_linker.Trainer())] == [None]
