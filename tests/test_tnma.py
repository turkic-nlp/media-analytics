"""Run with:  .venv/bin/python -m pip install pytest && .venv/bin/python -m pytest"""
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
import pytest  # noqa: E402
import yaml  # noqa: E402

from tnma import db, export, ingest, stories, topics  # noqa: E402
from tnma.entities import Entities  # noqa: E402
from tnma.text import fold, tokens  # noqa: E402

E = Entities(BASE / "entities.yaml")


def names(s, lang):
    return set(E.find(tokens(s, lang), lang))


def test_one_spelling_across_scripts():
    assert fold("Қазақстан") == fold("Qazaqstan") == "kazakstan"
    assert fold("İstanbul") == "istanbul"
    assert tokens("Trump'ın sözü", "tur")[0] == ("trump", 1)


def test_entities_in_several_languages():
    assert names("Мемлекет басшысы Тоқаевтың Қытайға сапары", "kaz") == {"Kassym-Jomart Tokayev", "China"}
    assert names("AQSh prezidenti Donald Trampning bayonoti", "uzb") == {"United States", "Donald Trump"}
    assert names("Çin ile ABD görüştü", "tur") == {"China", "United States"}
    assert names("خىتاي ۋە تۈركىيە", "uig") == {"China", "Türkiye"}


def test_entities_false_friends():
    assert "China" not in names("Çınar ağacı ve Çingiz", "aze")
    assert "Cuba" not in names("Кубанычбек Кубатов", "kir")
    assert "Shavkat Mirziyoyev" not in names("Saida Mirziyoyeva", "uzb")
    assert "United States" not in names("Güney Amerika ülkeleri", "tur")


def test_day_prefers_published_then_url_then_crawl():
    r = {"date_scraped": "2026-12-20T10:00:00", "url": "https://x.org/2026/12/18/a/"}
    assert ingest.pick_day({**r, "date_published": "2026-12-19T01:00:00Z"}) == ("2026-12-19", "published")
    assert ingest.pick_day({**r, "date_published": "2027-12-19"}) == ("2026-12-18", "url")
    assert ingest.pick_day({"date_scraped": "2026-12-20", "url": "https://x.org/a"}) == ("2026-12-20", "crawled")


def _article(i, lang, title, text, **k):
    return {"id": f"id{i}", "url": f"https://example.org/{i}", "title": title, "content": text, "language": lang,
            "date_scraped": "2026-12-20T10:00:00", "date_published": "2026-12-20T08:00:00", "category": None, **k}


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
    assert ingest.run(con, cfg, tmp_path, E, quiet) == 5
    assert ingest.run(con, cfg, tmp_path, E, quiet) == 0             # unchanged files are skipped
    topics.run(con, cfg, tmp_path, True, quiet)
    stories.run(con, cfg, quiet)
    export.run(con, cfg, tmp_path, E, quiet)
    row = dict(con.execute("SELECT id, story FROM articles"))
    assert row["id1"] and row["id1"] == row["id2"] and row["id3"] is None and row["id4"] is None
    assert con.execute("SELECT dup_of FROM articles WHERE id='id2'").fetchone()[0] == "id1"
    assert dict(con.execute("SELECT id, topic FROM articles"))["id3"] == "sports"
    out = {p.name for p in (tmp_path / "site" / "data").iterdir()}
    assert {"meta.js", "daily.js", "pairs.js", "entities.js", "stories.js", "articles-2026-12-20.js"} == out
    js = (tmp_path / "site/data/articles-2026-12-20.js").read_text()
    assert "itfaiyeci" not in js                                     # no article text on the page
    f = tmp_path / "in/turkey/raw/a_tr/2026-12-20.jsonl"             # an article deleted from the crawl
    f.write_text("\n".join(x for x in f.read_text().splitlines() if '"id3"' not in x) + "\n")
    ingest.run(con, cfg, tmp_path, E, quiet)
    assert {r[0] for r in con.execute("SELECT id FROM articles")} == {"id1", "id2", "id4", "id5"}
    assert "itfaiyeci" not in (tmp_path / "d/a.db").read_bytes().decode("utf-8", "ignore")


def test_everything_tracked_is_on_the_map():
    from tnma.export import COUNTRY_ISO, REGIONS
    root = Path(__file__).resolve().parents[1]
    text = (root / "site/map.js").read_text(encoding="utf-8")
    world = json.loads(text[text.index("{"):text.rindex("}") + 1])
    countries = yaml.safe_load((root / "entities.yaml").read_text(encoding="utf-8"))["countries"]
    assert set(countries) == set(COUNTRY_ISO)
    assert set(COUNTRY_ISO.values()) <= {c[0] for c in world["countries"]}
    assert set(REGIONS) <= set(world["regions"])


def test_headlines_in_the_common_turkic_script():
    pytest.importorskip("turkicnlp", reason="pip install --no-deps -r requirements-cts.txt")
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
