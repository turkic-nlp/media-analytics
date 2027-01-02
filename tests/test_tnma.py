"""Run with:  .venv/bin/python -m pip install pytest && .venv/bin/python -m pytest"""
import json
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
import pytest  # noqa: E402
import yaml  # noqa: E402

from tnma import db, export, ingest, names, stories, topics  # noqa: E402
from tnma.countries import countries, mentioned  # noqa: E402
from tnma.text import fold, tokens  # noqa: E402


def test_one_spelling_across_scripts():
    assert fold("Қазақстан") == fold("Qazaqstan") == "kazakstan"
    assert fold("İstanbul") == "istanbul"
    assert tokens("Trump'ın sözü", "tur")[0] == ("trump", 1)


def test_countries_in_several_languages():
    assert mentioned("Мемлекет басшысы Тоқаевтың Қытайға сапары", "kaz") == {"China"}
    assert mentioned("Çin ile ABD görüştü", "tur") == {"China", "United States"}
    assert mentioned("خىتاي ۋە تۈركىيە", "uig") == {"China", "Türkiye"}
    assert mentioned("Rusiye Ukrayinağa ücüm etti", "crh") == {"Russia", "Ukraine"}
    assert mentioned("Törkiyä häm AQŞ kileşü imzaladı", "tat") == {"Türkiye", "United States"}
    assert "China" not in mentioned("Çınar ağacı ve Çingiz", "aze")
    assert "Cuba" not in mentioned("Кубанычбек Кубатов", "kir")
    assert "United States" not in mentioned("Güney Amerika ülkeleri", "tur")


def test_day_prefers_published_then_url_then_crawl():
    r = {"date_scraped": "2026-12-20T10:00:00", "url": "https://x.org/2026/12/18/a/"}
    assert ingest.pick_day({**r, "date_published": "2026-12-19T01:00:00Z"}) == ("2026-12-19", "published")
    assert ingest.pick_day({**r, "date_published": "2027-12-19"}) == ("2026-12-18", "url")
    assert ingest.pick_day({"date_scraped": "2026-12-20", "url": "https://x.org/a"}) == ("2026-12-20", "crawled")


def _article(i, lang, title, text, **k):
    return {"id": f"id{i}", "url": f"https://example.org/{i}", "title": title, "content": text, "language": lang,
            "date_scraped": "2026-12-20T10:00:00", "date_published": "2026-12-20T08:00:00", "category": None, **k}


class FakeModel:
    """Topic from a word in the text; unsure about everything else."""
    seen = []

    def __call__(self, items):
        texts = [x[0] for x in items]
        FakeModel.seen += texts
        return [("sport", .9) if "Galatasaray" in t else ("economy", .8) if "faiz" in t else ("disaster", .9) if "Fransa" in t else ("culture", .2)
                for t in texts]


class FakeNames:
    """Finds France and the company Safran, whatever the script."""
    known = {"Frans": ("Q142", 2, "LOC", "France", "country"), "Франц": ("Q142", 1, "LOC", "France", "country"),
             "Safran": ("Q1", 1, "ORG", "Safran", "aerospace company"), "Galatasaray": ("Q2", 1, "ORG", "", "", "Galatasaray'ın")}
    seen = []

    def __call__(self, items):
        FakeNames.seen += [x[0] for x in items]
        return [[(*v[:5], (*v, "")[5]) for k, v in self.known.items() if k in t] for t, _ in items]


def test_whole_pipeline(tmp_path):
    fire_tr = "Fransa'nın Vernon kentinde Safran şirketinin fabrikasında yangın çıktı, 47 işçi tahliye edildi. Belediye Başkanı Duchesne açıklama yaptı ve olay yerine 120 itfaiyeci gönderildi dedi."
    fire_kz = "Францияның Вернон қаласында Safran компаниясының зауытында өрт шығып, 47 жұмысшы эвакуацияланды. Қала әкімі Дюшен мәлімдеме жасап, оқиға орнына 120 өрт сөндіруші жіберілді деді бүгін таңертең."
    other = ["Galatasaray derbide Fenerbahçe karşısında iki golle kazandı ve taraftarlar kutlama yaptı stadyum çevresinde bütün gece boyunca sürdü sevinç",
             "Merkez Bankası faiz kararını açıkladı piyasalarda dolar kuru geriledi uzmanlar enflasyon beklentilerini yeniden değerlendirdi bugün Ankara'da toplantı sonrası"]
    arts = {("turkey", "a_tr"): [_article(1, "tur", "Fransa'da fabrikada yangın | A Haber", fire_tr),
                                 _article(3, "tur", "Derbi", other[0], category="sports", section="spor")],
            ("turkey", "b_tr"): [_article(2, "tur", "Safran fabrikasında yangın", fire_tr + " Yaralı yok."),
                                 _article(4, "tur", "Faiz kararı", other[1], category="economy", section="ekonomi")],
            ("kazakhstan", "c_kz"): [_article(5, "kaz", "Safran зауытында өрт", fire_kz)]}
    for (reg, src), rs in arts.items():
        d = tmp_path / "in" / reg / "raw" / src
        d.mkdir(parents=True)
        (d / "2026-12-20.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rs) + "\nnot json\n")
    cfg = yaml.safe_load((BASE / "config.yaml").read_text())
    cfg.update(input_dir="in", source_config_dir="none", database="d/a.db", site_dir="site")
    cfg["stories"].update(min_evidence=-99, min_shared_names=3)      # five articles: nothing can be "rare"
    con = db.connect(tmp_path / cfg["database"])
    quiet = lambda *_: None  # noqa: E731
    assert ingest.run(con, cfg, tmp_path, quiet) == 5
    assert ingest.run(con, cfg, tmp_path, quiet) == 0             # unchanged files are skipped
    cfg["names"].update(min_articles=2)
    topics.run(con, cfg, tmp_path, quiet, load=FakeModel)
    names.run(con, cfg, tmp_path, quiet, load=FakeNames)
    stories.run(con, cfg, quiet)
    export.run(con, cfg, tmp_path, quiet)
    row = dict(con.execute("SELECT id, story FROM articles"))
    assert row["id1"] and row["id1"] == row["id2"] and row["id3"] is None and row["id4"] is None
    assert con.execute("SELECT dup_of FROM articles WHERE id='id2'").fetchone()[0] == "id1"
    assert dict(con.execute("SELECT id, topic FROM articles"))["id3"] == "sport"
    out = {p.name for p in (tmp_path / "site" / "data").iterdir()}
    assert {"meta.js", "daily.js", "pairs.js", "entities.js", "stories.js", "articles-2026-12-20.js"} == out
    meta = export._read(tmp_path / "site/data/meta.js")
    at = {e[2]: i for i, e in enumerate(meta["entities"])}
    assert meta["entities"][at["Q142"]][:2] == ["France", "countries"] and meta["iso"][str(at["Q142"])] == "250"
    assert meta["entities"][-1] == ["Safran", "organisations", "Q1", "aerospace company"] and "Q2" not in at       # Q2: one article only
    rows = export._read(tmp_path / "site/data/entities.js")
    assert sorted((e, n) for _, e, _, n in rows if e == at["Q1"]) == [(at["Q1"], 1), (at["Q1"], 2)]                # by region
    assert all(set(x[10]) == {at["Q142"], at["Q1"]} for x in export._read(tmp_path / "site/data/stories.js"))
    js = (tmp_path / "site/data/articles-2026-12-20.js").read_text()
    assert "itfaiyeci" not in js                                     # no article text on the page
    f = tmp_path / "in/turkey/raw/a_tr/2026-12-20.jsonl"             # an article deleted from the crawl
    f.write_text("\n".join(x for x in f.read_text().splitlines() if '"id3"' not in x) + "\n")
    ingest.run(con, cfg, tmp_path, quiet)
    assert {r[0] for r in con.execute("SELECT id FROM articles")} == {"id1", "id2", "id4", "id5"}
    assert "itfaiyeci" not in (tmp_path / "d/a.db").read_bytes().decode("utf-8", "ignore")


def _crawl(tmp_path, arts, region="turkey", source="a_tr", day="2026-12-20"):
    d = tmp_path / "in" / region / "raw" / source
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{day}.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in arts) + "\n")
    cfg = yaml.safe_load((BASE / "config.yaml").read_text())
    cfg.update(input_dir="in", source_config_dir="none", database="d/a.db", site_dir="site")
    con = db.connect(tmp_path / cfg["database"])
    ingest.run(con, cfg, tmp_path, lambda *_: None)
    return con, cfg


def test_topics_are_kept_and_replaced_with_a_new_model(tmp_path):
    con, cfg = _crawl(tmp_path, [_article(1, "tur", "Derbi", "Galatasaray kazandı bugün stadyumda büyük sevinç vardı"),
                                 _article(2, "tur", "Başka", "Hiçbir konuya benzemeyen uzun bir yazı burada duruyor"),
                                 _article(3, "tur", "Namaz", "Galatasaray Ankara namaz vakitleri imsak güneş öğle ikindi", section="Namaz Vakitleri")])
    quiet = lambda *_: None  # noqa: E731
    con.execute("UPDATE articles SET topic='world', topic_src='site'")             # from the classifier before
    FakeModel.seen = []
    topics.run(con, cfg, tmp_path, quiet, load=FakeModel)
    get = lambda: con.execute("SELECT topic,topic_src,topic_conf FROM articles ORDER BY id").fetchall()  # noqa: E731
    assert get() == [("sport", "model", .9), (None, "model", .2), (None, "model", 0)]
    assert FakeModel.seen[0].startswith("Derbi\nGalatasaray kazandı") and len(FakeModel.seen) == 2        # the prayer times were not asked
    topics.run(con, cfg, tmp_path, quiet, load=lambda: 1 / 0)                       # nothing missing: the model is not even loaded
    assert db.get_meta(con, "topic_missing") == "0"
    cfg["topics"]["model"]["name"] = "newer"

    def broken():
        raise RuntimeError("no network")
    topics.run(con, cfg, tmp_path, quiet, load=broken)                              # never stops the page, never shows old topics as new ones
    assert {t for t, _, _ in get()} == {None} and db.get_meta(con, "topic_missing") == "3"


def test_names_are_kept_and_read_again_by_a_new_model(tmp_path, monkeypatch):
    con, cfg = _crawl(tmp_path, [_article(1, "tur", "Derbi", "Galatasaray kazandı bugün stadyumda büyük sevinç vardı"),
                                 _article(2, "tur", "Başka", "Hiçbir isim geçmeyen uzun bir yazı burada duruyor")])
    quiet = lambda *_: None  # noqa: E731
    monkeypatch.setattr(names, "version", lambda cfg: "one")
    con.execute("INSERT INTO mentions VALUES('id1','Türkiye',1)")                     # from the list of names before
    names.run(con, cfg, tmp_path, quiet, load=FakeNames)
    get = lambda: con.execute("SELECT id,entity FROM mentions").fetchall()  # noqa: E731
    assert get() == [("id1", "Q2")]
    assert con.execute("SELECT * FROM entities").fetchall() == [("Q2", "Galatasaray'ın", "ORG", "")]                # no name in the knowledge base
    names.run(con, cfg, tmp_path, quiet, load=lambda: 1 / 0)                        # nothing missing: the models are not even loaded
    assert db.get_meta(con, "names_missing") == "0" and db.get_meta(con, "names_model") == "one"
    monkeypatch.setattr(names, "version", lambda cfg: "two")

    def broken():
        raise RuntimeError("no network")
    names.run(con, cfg, tmp_path, quiet, load=broken)                               # never stops the page; the old answers stay meanwhile
    assert get() == [("id1", "Q2")] and db.get_meta(con, "names_missing") == "2"
    monkeypatch.setattr(FakeNames, "known", {})
    names.run(con, cfg, tmp_path, quiet, load=FakeNames)
    assert get() == [] and db.get_meta(con, "names_missing") == "0"


def test_an_agency_that_signs_every_article_is_not_news(tmp_path):
    arts = [_article(i, "tur", f"Safran {i}", f"Fransa'da {i}. gün geçti ve herkes evine döndü akşam") for i in range(40)]
    con, cfg = _crawl(tmp_path, arts)
    names.run(con, cfg, tmp_path, lambda *_: None, load=FakeNames)
    assert {e for (e,) in con.execute("SELECT DISTINCT entity FROM mentions")} == {"Q142"}


def test_language_codes_of_the_toolkit():
    assert names.language({"language": "az"}, "آزربایجان") == "azb" and names.language({"language": "az"}, "Azərbaycan") == "aze"
    assert names.language({"language": "bak", "source_id": "kyzyl_tan"}, "Өфө") == "tat" and names.language({"language": "sah"}, "Саха") == "sah"


def test_names_from_turkicnlp():
    """With the real models, if they are on this computer (./classify.sh downloads them)."""
    pytest.importorskip("torch")
    registry = pytest.importorskip("turkicnlp.resources.registry")
    from turkicnlp.entities.files import ARCHIVES
    if not all((registry.ModelRegistry.default_dir() / "multilingual" / a.name / f).exists() for a in ARCHIVES.values() for f in a.files):
        pytest.skip("the models are not here")
    got = names.Finder()([("Тоқаев Анкараға барды. Тоқаевтың сапары басталды.", {"language": "kaz"}), ("Bugün hava güzel.", {"language": "tur"})])
    assert {(x[0], x[1], x[2]) for x in got[0]} == {("Q200881", 2, "PER"), ("Q3640", 1, "LOC")} and got[1] == []


def test_quality_figures_belong_to_the_settings():
    q = json.loads((BASE / "tnma/topic_quality.json").read_text())
    c = yaml.safe_load((BASE / "config.yaml").read_text())["topics"]
    assert (q["model"], q["min_confidence"]) == (c["model"]["name"], c["min_confidence"])
    assert sum(v[0] for k, v in q["languages"].items() if k != "all") == q["languages"]["all"][0]


def test_a_story_lends_its_topic_only_until_the_article_has_its_own(tmp_path):
    con, cfg = _crawl(tmp_path, [_article(1, "tur", "Derbi", "Galatasaray kazandı bugün stadyumda büyük sevinç vardı")])
    con.execute("UPDATE articles SET topic='politics', topic_src='story', topic_conf=NULL")
    db.set_meta(con, "topic_model", cfg["topics"]["model"]["name"])
    topics.run(con, cfg, tmp_path, lambda *_: None, load=FakeModel)
    assert con.execute("SELECT topic,topic_src FROM articles").fetchone() == ("sport", "model")


def test_uyghur_reaches_the_model_in_the_common_turkic_script(tmp_path):
    pytest.importorskip("turkicnlp", reason="pip install --no-deps -r requirements-turkicnlp.txt")
    text = "شىنجاڭ ئۇيغۇر ئاپتونوم رايونىدا يېڭى مەكتەپ ئېچىلدى ۋە ئوقۇغۇچىلار خۇشال بولدى"
    con, cfg = _crawl(tmp_path, [_article(1, "uig", "مەكتەپ", text)], "uyghur", "u")
    FakeModel.seen = []
    topics.run(con, cfg, tmp_path, lambda *_: None, load=FakeModel)
    assert FakeModel.seen[0].startswith("mektep\nşincañ uyğur")


def test_the_model_is_downloaded_once_and_checked(tmp_path):
    import hashlib
    import http.server
    import threading
    import zipfile
    z = tmp_path / "m.zip"
    with zipfile.ZipFile(z, "w") as f:
        for n in topics.FILES:
            f.writestr("folder/" + n, n * 1000)
        f.writestr("../evil", "x")
    data, asked = z.read_bytes(), []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            a = int((self.headers.get("Range") or "bytes=0-")[6:-1])
            asked.append(a)
            self.send_response(206 if a else 200)
            self.send_header("Content-Length", str(len(data) - a))
            self.end_headers()
            self.wfile.write(data[a:])

        def log_message(self, *a):
            pass
    s = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    cfg = {"topics": {"model": {"name": "m1", "url": f"http://127.0.0.1:{s.server_port}/m.zip", "sha256": hashlib.sha256(data).hexdigest()}}}
    quiet = lambda *_: None  # noqa: E731
    assert topics.model_dir(cfg, tmp_path, download=False) is None
    part = tmp_path / "data/models/m1.zip.part"
    part.parent.mkdir(parents=True)
    part.write_bytes(data[:100])                                                    # an interrupted download goes on
    d = topics.model_dir(cfg, tmp_path, log=quiet)
    assert asked == [100] and sorted(p.name for p in d.iterdir()) == sorted(topics.FILES) and not part.exists()
    assert topics.model_dir(cfg, tmp_path, log=quiet) == d and asked == [100]       # there already
    assert not list(tmp_path.rglob("evil"))
    cfg["topics"]["model"].update(name="m2", sha256="0" * 64)
    with pytest.raises(RuntimeError, match="checksum"):
        topics.model_dir(cfg, tmp_path, log=quiet)
    assert not (tmp_path / "data/models/m2").exists()


def test_every_country_is_on_the_map():
    from tnma.export import REGIONS
    root = Path(__file__).resolve().parents[1]
    text = (root / "site/map.js").read_text(encoding="utf-8")
    world = json.loads(text[text.index("{"):text.rindex("}") + 1])
    numbers = [c["map"] for c in countries().values()]
    assert len(set(numbers)) == len(numbers) == len({c["id"] for c in countries().values()})
    assert set(numbers) <= {c[0] for c in world["countries"]}
    home = (root / "site/app.js").read_text(encoding="utf-8")
    home = home[home.index("const HOME = {"):]
    assert set(re.findall(r'"(Q\d+)"', home[:home.index("};")])) <= {c["id"] for c in countries().values()}
    assert set(REGIONS) <= set(world["regions"])


def test_headlines_in_the_common_turkic_script():
    pytest.importorskip("turkicnlp", reason="pip install --no-deps -r requirements-turkicnlp.txt")
    from tnma.cts import Converter
    c = Converter()
    assert c("Қазақстанда жаңа жол", "kaz") == "Qazaqstanda caña col"
    assert c("Azərbaycan", "az") == "Azärbaycan"
    assert c("Fransa'da yangın", "tur") == "Fransa'da yangın"
    assert c("коьрди", "nog") == "kördi"
    assert c("жаӊы", "kir") == c("жаңы", "kir") == "cañı"            # two code points for one letter
    assert c("شركة صينية تبحث التعاون", "uig") == "شركة صينية تبحث التعاون"      # Arabic article, not Uyghur
    assert c("China jails writer", "uig") == "China jails writer"
    assert c("ۋەزىپىگە تەيىنلىدى", "uig") == "vezipige teyinlidi"


def _page(tmp_path, titles):
    data = tmp_path / "site/data"
    data.mkdir(parents=True)
    w = export._write
    w(data / "meta.js", "meta", {"generated": "now", "day0": "2026-12-01", "articleDays": ["2026-12-19", "2026-12-20"],
                                 "sources": [["a", "A", 0, "Kazakh"], ["b", "B", 0, "Khakas"]]})
    w(data / "articles-2026-12-19.js", "x", [[t, "u", 0, s] for t, s in titles[:1]])
    w(data / "articles-2026-12-20.js", "x", [[t, "u", 0, s] for t, s in titles[1:]])
    w(data / "stories.js", "stories", [["s1", titles[1][0], "kaz", 18, 19]])
    return data


def test_translation_routes_each_headline_to_a_model():
    from tnma.translate import route, uzbek_1995
    assert route("Қазақстанда жаңа жол", "kaz") == ("nllb", "kaz_Cyrl", "Қазақстанда жаңа жол")
    assert route("Музей паза хумартхы", "kjh")[:2] == ("madlad", None)
    assert route("آزربایجان خبری", "az")[1] == "azb_Arab" and route("Azərbaycan xəbəri", "az")[1] == "azj_Latn"
    assert route("Ўзбекистонга янги", "uzb") == ("nllb", "uzn_Latn", "O'zbekistonga yangi")
    assert uzbek_1995("Özbekiston, ТОШКЕНТ, Европа") == "O'zbekiston, TOSHKENT, Yevropa"
    assert route("https://example.org/1", "uig") is None and route("2026", "tur") is None


def test_unusable_translations_are_recognised():
    from tnma.translate import clean, usable
    assert usable("Қазақстанда жаңа жол", "New road in Kazakhstan")
    assert not usable("Қазақстанда жаңа жол", "") and not usable("Қазақстанда жаңа жол", "Қазақстанда жаңа жол")
    assert not usable("Қазақстанда жаңа жол", "the road the road the road the road")
    assert clean("Erdo&apos;s  visit .") == "Erdo's visit."


def test_headlines_are_translated_once(tmp_path):
    from tnma import translate as t
    data = _page(tmp_path, [("Ескі жаңалық осында", 0), ("Қазақстанда жаңа жол", 0), ("Музей паза хумартхы", 1)])
    asked = []

    def load(name):
        def model(items):
            asked.extend((name, x[0]) for x in items)
            return ["" if "Музей" in x[0] else f"Headline {len(asked)}" for x in items]
        return model
    cfg, quiet = {"site_dir": "site", "translate": {"database": "t.db"}}, lambda *a, **k: None
    t.translate(cfg, tmp_path, load=load, log=quiet)
    assert sorted(asked) == [("madlad", "Музей паза хумартхы"), ("nllb", "Ескі жаңалық осында"), ("nllb", "Қазақстанда жаңа жол")]
    t.translate(cfg, tmp_path, load=load, log=quiet)
    assert len(asked) == 3                                          # nothing is translated twice, not even a failure
    assert t.write(cfg, tmp_path, quiet)
    new = export._read(data / "en-2026-12-20.js")
    assert new[0].startswith("Headline") and new[1] == 0            # 0: the page shows the original
    assert export._read(data / "en.js")["stories"] == {"s1": new[0]}
    assert export._read(data / "en-info.js") == {"generated": "now", "articles": 3, "translated": 2, "hidden": []}
    cfg["translate"]["skip_languages"] = ["kaz"]
    assert not t.write(cfg, tmp_path, quiet)


def test_invented_content_is_thrown_away():
    from tnma.translate import clean, fix_names, sentences, usable

    ok = lambda s, e, l: usable(s, e, l, mentioned)                                   # noqa: E731
    assert not ok("Персона: Таисия Ярцева 103 ҫул тултарнӑ", "2013-04-03. 'Taysia Yartseva turns 103'.", "chv")
    assert not ok("Дагъыстанны транспорт ва ёл хозяйство министри.", "Minister of Transportation of the Republic of Moldova.", "kum")
    assert not ok("Егор Захаров — «Хирург»", "'Sergej Zakharchenko - Surgeon' (PDF).", "sah")
    assert ok("Бишкекте 1800дөн ашуун үй-бүлөгө көмүр таратылууда", "Bishkek distributes coal to over 1,800 families", "kir")
    assert ok("Azärbaycan IX qurultayı 1,8 mln manat ayırdı", "Azerbaijan's 9th congress allocated 1.8 million manats", "aze")
    assert ok("Rusiye Ukrayinağa qarşı 70 raketalı darbe azırlay", "Russia prepares a strike with 70 missiles against Ukraine", "crh")
    assert ok("Үкімет басшысы Президентке есеп берді", "Prime Minister of Kazakhstan reports to the President", "kaz")
    assert fix_names("شەرقىي تۈركىستان", "protests in Eastern Turkey", "uig") == "protests in East Turkestan"
    assert clean("New Year ' s Eve costs $ 21.4 for a 750 - seat ' Stalin ' show") == "New Year's Eve costs $21.4 for a 750-seat 'Stalin' show"
    assert len(sentences("Дастан Сәтпаев көзге түсе ме? «Бернли» бүгін «Линкольнмен» кездеседі")) == 2
    assert sentences("Н.И. Прокопьев аатынан оскуола") == ["Н.И. Прокопьев аатынан оскуола"]
