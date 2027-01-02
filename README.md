# Turkic News Media Analytics

Reads the articles collected by the scraper and builds a static web page that shows

- **World map**: which countries the media of each region write about, and where the news comes from
- **Stories**: the same event reported in different countries, languages and scripts, on a timeline and side by side
- **Topics**: the 17 main IPTC topics, by region and period
- **Names**: how much attention people, countries, places, organisations, events and works get, where, and who is named together
- **Articles**: headline search that ignores spelling and script ("Tokayev" also finds "Тоқаев"); the archive lists everything ever collected, by month

Three trained models do the reading, all on this computer: a [topic classifier](topic_classifier/); the name recognition and entity linking of
[TurkicNLP](https://github.com/turkic-nlp/turkicnlp) (`ner` and `nel`), which connects every name to its Wikidata entry, whatever its language, script and ending; and
[LaBSE](https://huggingface.co/setu4993/LaBSE), which recognises the same event in another language.

Headlines can be switched to the Common Turkic script (CTS), converted with TurkicNLP,
and to English, translated with NLLB-200 and MADLAD-400.

Everything runs on an ordinary computer without paid services. Topics, names, stories and English headlines need model downloads; the models for
the first three use the GPU of a Mac (or an NVIDIA one) if there is one.

## Use

```bash
./run.sh            # process new articles, refresh the page
./run.sh serve      # open the page at http://localhost:8765
./run.sh cts        # only convert the headlines to the Common Turkic script again
./run.sh rebuild    # start over with an empty database
./run.sh status
```

The first time, or after a new model: `./classify.sh`, see below.

`site/index.html` also opens by double-click. The scraper
expects this folder next to its own (`news-scraper/`); its `run_all.sh` calls `./run.sh` and `./publish.sh` after every crawl.

## Files

| | |
|---|---|
| `config.yaml` | input folder, thresholds, periods |
| `countries.yaml` | the countries of the map: Wikidata number, shape, and spellings for checking translations |
| `tnma/` | the steps: `ingest` → `topics` → `names` → `embeddings` → `stories` → `export` → `cts` → `translate`; `backlog.py` is shared by topics, names and embeddings |
| `tnma/story_model.json` | how much texts, entities and days count when stories are joined across languages |
| `classify.sh` | topics and names for all articles, embeddings for the recent ones |
| `topic_classifier/`, `ner_linker/` | training of the models, from the datasets on Hugging Face; the page does not need these folders |
| `story_matching/` | makes `tnma/story_model.json` from a test set of 65 events; the page does not need it |
| `hf_datasets/` | the two published datasets: dataset cards, download script, refresh and upload |
| `data/topics.db`, `data/names.db`, `data/embeddings.db` | the answers of the models (generated, not in git) |
| `data/analytics.db` | SQLite database of processed articles (generated, not in git) |
| `site/` | the page (no libraries, no external requests); `site/data/` is generated, not in git |
| `requirements-turkicnlp.txt` | the TurkicNLP version used for CTS and names; raise the number to use a newer release |
| `requirements-models.txt` | PyTorch and transformers, installed by `classify.sh` and the training |
| `tnma/translate.py`, `translate.sh` | English headlines; `requirements-translate.txt` is only installed for them |
| `site/map.js` | country shapes and region positions, built once by `tools/make_map.js` from Natural Earth |

To use it without the scraper repository, point `input_dir` at any folder laid out as
`<region>/raw/<source>/<date>.jsonl(.gz)` with the fields `id, url, title, content, language,
date_published, date_scraped` and optionally `section, category, wayback_url`.

## Topics, names and embeddings

```bash
./classify.sh               # everything that is missing, the days on the page first; stop with Ctrl+C, start again to continue
./classify.sh --minutes 30  # stop after half an hour
./classify.sh --status      # what is done
```

The first call installs PyTorch and downloads the models: topics from the [release](https://github.com/turkic-nlp/media-analytics/releases) named in `config.yaml` into `data/models/`
(570 MB), names and links through TurkicNLP into `~/.turkicnlp/models/` (770 MB), LaBSE from Hugging Face into `~/.cache/huggingface` (1.9 GB). Afterwards `./run.sh` reads new articles by itself. If that fails,
the page is still made and the articles wait for the next run.

**New topic model:** change `name`, `url` and `sha256` under `topics:` in `config.yaml` and replace `tnma/topic_quality.json` (`topic_classifier/train.sh package` makes both), then
`./classify.sh`. **New name models** come with a new version of TurkicNLP: raise the number in `requirements-turkicnlp.txt`, then `./classify.sh`.
**New embedding model:** see [story_matching/](story_matching/).
`run_all.sh` does not publish a page with new models until somebody has published it once with `./publish.sh`.

**Which names are shown:** the page has all countries of `countries.yaml` and up to 1,500 other names that at least 20 articles of two sources mention in 120 days (`names:` in
`config.yaml`). Names without a Wikidata entry are not stored, because many of them are private persons. News agencies that sign all their articles are not counted there.

## Published datasets

[turkic-ner](https://huggingface.co/datasets/turkicnlp/turkic-ner) and [turkic-news-topics](https://huggingface.co/datasets/turkicnlp/turkic-news-topics) hold labels, links and sentence
fingerprints, no article texts. `download_articles.py` in each of them rebuilds the texts from the Wayback Machine. `hf_datasets/upload.sh --refresh` adds the newest snapshot links to both and
uploads them.

## English headlines

```bash
./translate.sh --sample 20   # 20 headlines per language, to judge the quality first: data/translation_sample.tsv
./translate.sh               # everything without a translation; stop with Ctrl+C, start again to continue
./translate.sh --status      # what is done, by language
```

The first call downloads the two models (4.4 GB, kept in `~/.cache/huggingface`) in a compact format for
[CTranslate2](https://github.com/OpenNMT/CTranslate2). They run one after the other; the larger one needs about 3.5 GB of memory.

- **NLLB-200** (1.3B, Meta): Turkish, Azerbaijani, South Azerbaijani, Kazakh, Kyrgyz, Uzbek, Tatar, Bashkir, Crimean Tatar,
  Turkmen, Uyghur. License CC BY-NC 4.0: **non-commercial use only**.
- **MADLAD-400** (3B, Google, Apache 2.0): Karakalpak, Karachay-Balkar, Khakas, Chuvash, Tuvan, Nogai, Gagauz, Sakha, Kumyk,
  Altai, and headlines in a script that NLLB does not know for the language.

Each headline is translated once and kept in `data/translations.db`; `./run.sh rebuild` does not touch it. After the first
`./translate.sh`, every `./run.sh` translates new headlines for at most `minutes_per_run` (`config.yaml`), newest first.
Results that loop, stay untranslated, or mention numbers or countries the original does not have are thrown away and the
page shows the original. Languages listed in `skip_languages` are not translated: at the moment Khakas, Tuvan, Nogai,
Kumyk, Chuvash and Sakha, where MADLAD invented too many headlines. The page offers English only if there are translations.

## How it works

1. **Ingest** reads new or changed files, drops sentences that repeat across a source (menus, promos), and maps
   all scripts to one alphabet. For articles without a title, the first sentence is used.
2. **Topics**: a fine-tuned mmBERT reads the title and the opening lines (256 word pieces); Uyghur is converted to CTS first.
   The sections of the sites are not used, except to leave out prayer times, official notices and the like. Below `min_confidence` an article stays unclassified, unless the rest of its story has a clear topic.
3. **Names**: TurkicNLP finds the names in the title and the first 250 words with another mmBERT and links them to Wikidata with a knowledge base from
   [TurkicLex](https://github.com/turkic-nlp/turkic-lex).
4. **Embeddings**: LaBSE turns the title and the opening lines (256 word pieces, in the original script) into one vector. Only for the last `window_days` of the stories; older vectors are dropped.
5. **Stories**: average-linkage clustering of word stems within each language. Groups in different languages are then joined if they probably report the same event: similar vectors, shared linked
   entities, few days between them (`same_event` in `config.yaml`). Articles without a vector are matched by the rare names and numbers they share. Near-copies (agency text) are marked.
6. **Export** writes compact daily counts and headlines: a file per day for the last `article_days`, a file per month for everything before (the archive). The page computes filters, shares, trends and search itself.
7. **CTS** converts the finished headlines. English, Turkish and Arabic articles on Uyghur sites stay as they are.
   `publish.sh` repeats this step if its result is missing or older than the page data.

The database and the page contain no article text: titles (or a first sentence of up to 110 characters), links,
archive links and results. Word stems of recent articles are kept in the database for clustering, not on the page.

A new region needs a position in `tools/make_map.js`; the tests check it.

## Quality and limits

- Topics: see the table on the page's About tab (test set of `topic_classifier/`). The labels were made by AI models, not by
  native speakers. Weakest: Uyghur, Tuvan, Sakha and Karachay-Balkar.
- Names: in a test on 2,654 articles, 92 % of the links were right and 83 % of the entities were found; people and places are better than organisations, events and works.
  The test articles were annotated by AI models as well.
- Stories: on 65 events of three days, 96 % of the links between languages were right and 76 % were found ([details](story_matching/)). Related events are sometimes joined, such as a speech and the
  reactions to it.
- Counts reflect what was crawled, not everything published. Compare shares.
- Tone (positive/negative) is not measured.

## Database

`articles` (one row per article: title, links, source, day, topic, story, near-copy of), `stories`, `mentions`
(article, Wikidata number, count), `entities` (Wikidata number, name, type, description), `sources`. Example:

```sql
SELECT region, COUNT(*) FROM mentions JOIN articles USING(id)
WHERE entity='Q241' AND day>='2026-12-24' GROUP BY region ORDER BY 2 DESC;
```

## Publishing

`./publish.sh` uploads `site/` to GitHub Pages: it replaces the `gh-pages` branch of the repository named under
`publish:` in `config.yaml`. `run_all.sh` calls it after every successful analytics run, at most every 30 minutes.
Leave `repository` empty to switch it off.

The code lives on the `main` branch of the same repository; `publish.sh` never touches it.

Once: create the public repository, run `./publish.sh`, then choose **Settings → Pages → Deploy from a
branch → gh-pages, / (root)** on GitHub. Git must be able to push over SSH without asking for a password.

Each upload is a single commit that overwrites the last one, so the branch stays small. The script stops if the
branch contains anything other than this page.

## Tests

```bash
.venv/bin/python -m pip install pytest && .venv/bin/python -m pytest
```
