"""python3 -m pytest hf_datasets/tests      (no network: a small Wayback Machine runs on this computer)"""
import gzip
import http.server
import json
import os
import subprocess
import sys
import threading
import time
import unicodedata

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tests"))
import download_articles as d  # noqa: E402
import fingerprints  # noqa: E402

TITLE = "Тоқаев Анкараға барды"
BODY = ("Қазақстан Президенті Қасым-Жомарт Тоқаев «Ақорда» резиденциясында кездесу өткізді. А. Жұманов та сол жерде болды, — деп хабарлады Хабар агенттігі. "
        "Кездесуде Саха (Якутия) Республикасы туралы да айтылды! Келесі жиын 2027 жылы Анкарада өтеді деп күтілуде.")
TEXT = TITLE + "\n" + BODY
NAMES = [("PER", "Қасым-Жомарт Тоқаев"), ("PER", "А. Жұманов"), ("LOC", "Саха (Якутия)"), ("LOC", "Анкарада")]


def row(text=TEXT, i="a", url="https://news.example/1", wayback=None, **more):
    p, t = fingerprints.prints(text, [d.letters(text)[0]])
    at = d.letters(text)[1]
    spots = [(y, text.index(n), text.index(n) + len(n)) for y, n in NAMES if n in text]
    ents = [{"type": y, "name": None, "wikidata": None, "mentions": [fingerprints.in_letters(at, a, b)]} for y, a, b in spots]
    return dict({"id": i, "lang": "kaz", "date_crawled": "2026-12-30", "url": url, "wayback_url": wayback, "text_sha256": d.checksum(text), "title_letters": t, "fingerprints": p,
                 "entities": ents, "unsure": [fingerprints.in_letters(at, text.index("Хабар"), text.index("Хабар") + 5)] if "Хабар" in text else []}, **more)


def page(title=TITLE, body=BODY):
    """A news page with menus, inline tags, entities and other articles"""
    b = body.replace("Қасым-Жомарт Тоқаев", "<a href='/t'><b>Қасым-Жомарт</b>&nbsp;Тоқаев</a>").replace("«", "&laquo;").replace("»", "&raquo;").replace("! ", "!</p><div class=ad>Жарнама</div><p>")
    return """<!DOCTYPE html><html><head><meta charset="utf-8"><title>{t} | Сайт</title><style>p{{color:red}}</style><script>var x = "<p>жоқ</p>";</script></head>
    <body><nav><ul><li>Басты бет<li>Саясат</ul></nav><h1>{t}</h1><div>30 желтоқсан<br>Оқылды: 15</div><p>{b}</p><aside><h3>Тағы оқыңыз</h3><p>Тоқаев Анкараға барады ма?</p></aside>
    <footer>© 2026</footer></body></html>""".format(t=title, b=b)


def texts_of(x):
    return [m["text"] for e in x["entities"] for m in e["mentions"]]


class TestRebuild:
    def test_from_a_web_page(self):
        x, share = d.rebuild(row(), d.page_texts(page()))
        assert share == 1 and x["text"].split("\n")[0] == TITLE and x["text"] == TEXT and x["exact"]
        assert texts_of(x) == [n for _, n in NAMES]
        assert x["entities"][0]["name"] == "Қасым-Жомарт Тоқаев" and x["entities"][0]["mentions"][0]["text"] == x["text"][slice(*[x["entities"][0]["mentions"][0][k] for k in ("start", "end")])]
        assert [x["text"][a:b] for a, b in x["unsure"]] == ["Хабар"]
        assert "fingerprints" not in x

    def test_text_in_the_data_of_a_script(self):
        data = json.dumps({"title": TITLE, "html": "<p>" + BODY.replace("! ", "!</p><p>") + "</p>"})
        assert "\\u04" in data
        x, share = d.rebuild(row(), d.page_texts("<html><body><div id=app></div><script>window.__DATA__ = " + data + "</script></body></html>"))
        assert share == 1 and texts_of(x) == [n for _, n in NAMES]

    def test_changed_article(self):
        """The changed sentence is missing with its names, the others are in their right places"""
        x, share = d.rebuild(row(), d.page_texts(page(body=BODY.replace("Республикасы туралы да", "туралы"))))
        assert .5 < share < 1 and not x["exact"]
        assert texts_of(x) == ["Қасым-Жомарт Тоқаев", "А. Жұманов", "Анкарада"]
        for e in x["entities"]:
            for m in e["mentions"]:
                assert x["text"][m["start"]:m["end"]] == m["text"]

    def test_another_page(self):
        assert d.rebuild(row(), d.page_texts("<p>Бұл басқа мақала.</p>")) == (None, 0.0)
        assert d.rebuild(row(), ["", "", ""]) == (None, 0.0)

    def test_sentence_that_stands_twice(self):
        text = "Бұл сөйлем екі рет кездеседі екен. Ортада басқа ұзын сөйлем тұр. Бұл сөйлем екі рет кездеседі екен."
        x, _ = d.rebuild(row(text), ["Мәзір. " + text + " Соңы", "", ""])
        assert x["text"] == text and x["exact"]

    @pytest.mark.parametrize("text", ["İstanbul'da \"Iğdır\" konuşuldu. ÇOK GÜZEL", "شىنجاڭ ئۇيغۇر ئاپتونوم رايونى. ئۈرۈمچى شەھىرى", "Cu\u0308ndogan И\u0306 дегени эмне?"])
    def test_scripts(self, text):
        text = unicodedata.normalize("NFC", text)
        x, share = d.rebuild(row(text), d.page_texts("<p>" + text.replace('"', "&quot;") + "</p>"))
        assert share == 1 and x["text"] == text

    def test_fingerprints_do_not_contain_the_text(self):
        r = json.dumps(row(), ensure_ascii=False)
        assert not any(w in r for w in TEXT.split() if len(w) > 4)


def test_gap_in_the_crawled_text():
    """Something between two parts was left out: then the sentence is divided, so that it is found on the page"""
    content = "Бірінші бөлім осында тұр Тіркеліңіз Екінші бөлім сол жерде тұр."
    text = "Бірінші бөлім осында тұр Екінші бөлім сол жерде тұр."
    p, _ = fingerprints.prints(text, [d.letters(content)[0]])
    assert len(p.split()) == 2
    x, share = d.rebuild({"fingerprints": p, "title_letters": 0, "text_sha256": d.checksum(text)}, [content])
    assert share == 1 and x["text"] == text


@pytest.mark.parametrize("data,header,want", [("Тоқаев".encode(), "text/html", "Тоқаев"), ("Привет".encode("cp1251"), "text/html; charset=windows-1251", "Привет"),
                                              (b'<meta charset="iso-8859-9">' + "İş".encode("iso-8859-9"), "", "İş"), ("Ә".encode(), "text/html; charset=latin-1", "Ә")])
def test_encodings(data, header, want):
    assert d.decode(data, header).endswith(want)


def test_addresses():
    assert d.safe("https://сайт.рф/жаңалық?а=б#x") == "https://xn--80aswg.xn--p1ai/%D0%B6%D0%B0%D2%A3%D0%B0%D0%BB%D1%8B%D2%9B?%D0%B0=%D0%B1"
    assert d.safe("https://a.kz/%D0%B6/?p=1") == "https://a.kz/%D0%B6/?p=1"


class FakeArchive(http.server.BaseHTTPRequestHandler):
    """/web/<time>id_/<address>; answers by what stands in the address"""
    asked, busy = [], []

    def do_GET(self):
        self.asked.append(self.path)
        stamp, url = self.path[5:].split("/", 1)
        if "busy" in url and len(self.busy) < 1:
            self.busy.append(1)
            self.send_response(429)
            self.send_header("Retry-After", "0")
            self.end_headers()
            return
        if "missing" in url:
            self.send_error(404)
            return
        if not stamp.startswith("20261231101010"):
            self.send_response(302)                                 # the nearest snapshot
            self.send_header("Location", "/web/20261231101010{}/{}".format(stamp[-3:], url))
            self.end_headers()
            return
        data = page(body="Бұл мақала өшірілген.").encode() if "changed" in url else page().encode()
        self.send_response(200)
        if "packed" in url and "id_" in stamp:
            self.send_header("Content-Encoding", "br")
            data = b"\x01\x02"
        elif "gzip" in url:
            data = gzip.compress(data)
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


@pytest.fixture
def archive(monkeypatch):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeArchive)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("no_proxy", "*")
    FakeArchive.asked, FakeArchive.busy = [], []
    yield "http://127.0.0.1:{}/web/".format(server.server_port)
    server.shutdown()


def test_whole_run(archive, tmp_path):
    """Download, stop, go on, and write the splits"""
    data = tmp_path / "data"
    data.mkdir()
    link = "https://web.archive.org/web/20261231101010/https://news.example/"
    rows = {"train": [row(i="known", wayback=link + "gzip"), row(i="looked up", url="https://news.example/new"), row(i="busy", wayback=link + "busy"), row(i="packed", wayback=link + "packed")],
            "dev": [row(i="none", url="https://news.example/missing")], "test": [row(i="changed", url="https://news.example/changed", wayback=link + "changed")]}
    for s, r in rows.items():
        with gzip.open(data / (s + ".jsonl.gz"), "wt", encoding="utf-8") as fh:
            fh.writelines(json.dumps(x) + "\n" for x in r)
    code = open(os.path.join(HERE, "download_articles.py"), encoding="utf-8").read().replace('ARCHIVE = "https://web.archive.org/web/"', 'ARCHIVE = "{}"'.format(archive))
    (tmp_path / "download_articles.py").write_text(code, encoding="utf-8")

    def run(*a):
        r = subprocess.run([sys.executable, "-B", "download_articles.py", "--per-minute", "6000", *a], cwd=tmp_path, capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr
        return r.stdout
    out = run("--limit", "1")
    assert "1 of 1" in out
    first = len(FakeArchive.asked)
    out = run("--conll")
    got = {s: [json.loads(x) for x in open(tmp_path / "text" / (s + ".jsonl"), encoding="utf-8")] for s in rows}
    assert sorted(x["id"] for x in got["train"]) == ["busy", "known", "looked up", "packed"] and not got["dev"] and not got["test"]
    assert all(x["text"] == TEXT and x["exact"] for x in got["train"])
    assert next(x for x in got["train"] if x["id"] == "looked up")["wayback_url"].startswith("https://web.archive.org/web/20261231101010/")
    assert "B-PER\n" in (tmp_path / "text" / "train.conll").read_text(encoding="utf-8") and "Хабар\t-" in (tmp_path / "text" / "train.conll").read_text(encoding="utf-8")
    n = len(FakeArchive.asked)
    assert n > first
    run()                                                           # everything is there: nothing is requested again
    assert len(FakeArchive.asked) == n
    assert "train" in run("--write-only", "--split", "train")


def test_connection_problems(monkeypatch):
    wb, rests = d.Wayback(6000, say=lambda x: rests.append(x)), []
    monkeypatch.setattr(time, "sleep", lambda s: None)

    def refuse(*a, **k):
        raise d.urllib.error.URLError(ConnectionRefusedError("Connection refused"))
    monkeypatch.setattr(d.urllib.request, "urlopen", refuse)
    assert wb.get("https://x")[0] == "error" and len(rests) == 6 and "60 s" in rests[0] and "900 s" in rests[-1]


@pytest.mark.skipif(not os.path.isdir(os.path.join(HERE, "out", "turkic-ner", "data")), reason="./upload.sh --refresh downloads it")
def test_what_is_published():
    """No article text and no names of private persons in the files; the same split in both datasets"""
    split = {}
    for name in ("turkic-news-topics", "turkic-ner"):
        for s in d.SPLITS:
            for r in d.load(os.path.join(HERE, "out", name), None, s + ".jsonl.gz"):
                assert "text" not in r and "title" not in r and r["url"].startswith("http") and r["fingerprints"]
                assert split.setdefault(r["id"], s) == s
                for e in r.get("entities", ()):
                    assert e["type"] != "PER" or e["wikidata"] or e["name"] is None and e["name_en"] is None
    assert len(split) == 38382
