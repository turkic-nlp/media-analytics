# Turkic News Media Analytics

Reads the articles collected by the scraper and builds a static web page that shows

- **World map**: which countries the media of each region write about, and where the news comes from
- **Stories**: the same event reported in different countries, languages and scripts, on a timeline and side by side
- **Topics**: 12 topics, by region and period
- **Names**: how much attention people, countries, institutions and clubs get, where, and who is named together
- **Articles**: headline search that ignores spelling and script ("Tokayev" also finds "Тоқаев")

Headlines can be switched to the Common Turkic script (CTS), converted with [TurkicNLP](https://github.com/turkic-nlp/turkicnlp).

Everything runs on an ordinary computer without a GPU, model downloads or paid services.

## Use

```bash
./run.sh            # process new articles, refresh the page (first run: about 5 minutes, then under 1)
./run.sh serve      # open the page at http://localhost:8765
./run.sh suggest    # frequent names that entities.yaml does not cover yet
./run.sh retrain    # train the topic model now instead of weekly
./run.sh cts        # only convert the headlines to the Common Turkic script again
./run.sh rebuild    # start over with an empty database
./run.sh status
```

`site/index.html` also opens by double-click. The scraper
expects this folder next to its own (`news-scraper/`); its `run_all.sh` calls `./run.sh` and `./publish.sh` after every crawl.

## Files

| | |
|---|---|
| `config.yaml` | input folder, thresholds, periods |
| `entities.yaml` | the names to track; after a change, the next run searches all articles again |
| `labels/labels.tsv` | articles labelled with a topic (`id<TAB>topic`), used for training and for the quality figures |
| `tnma/` | the steps: `ingest` → `topics` → `stories` → `export` |
| `data/analytics.db` | SQLite database of processed articles (generated, not in git) |
| `site/` | the page (no libraries, no external requests); `site/data/` is generated, not in git |
| `requirements-cts.txt` | the TurkicNLP version used for CTS; raise the number to use a newer release |
| `site/map.js` | country shapes and region positions, built once by `tools/make_map.js` from Natural Earth |

To use it without the scraper repository, point `input_dir` at any folder laid out as
`<region>/raw/<source>/<date>.jsonl(.gz)` with the fields `id, url, title, content, language,
date_published, date_scraped` and optionally `section, category, wayback_url`.

## How it works

1. **Ingest** reads new or changed files, drops sentences that repeat across a source (menus, promos), and maps
   all scripts to one alphabet. For articles without a title, the first sentence is used.
2. **Topics**: the site's own section if it is a clear topic, else a logistic-regression classifier on word stems.
   Below `min_confidence` an article stays unclassified, unless the rest of its story has a clear topic.
3. **Stories**: average-linkage clustering within each language, then groups are matched across languages by the
   rare names and numbers they share. Near-copies (agency text) are marked.
4. **Export** writes compact daily counts and headlines. The page computes filters, shares, trends and search itself.

5. **CTS** converts the finished headlines. English, Turkish and Arabic articles on Uyghur sites stay as they are.
   `publish.sh` repeats this step if its result is missing or older than the page data.

The database and the page contain no article text: titles (or a first sentence of up to 110 characters), links,
archive links and results. Word stems of recent articles are kept in the database for clustering, not on the page.

A country added to `entities.yaml` also needs its ISO number in `COUNTRY_ISO` (`tnma/export.py`) to appear on the
map, and a new region needs a position in `tools/make_map.js`. The tests check both.

## Quality and limits

- Topics: see the table on the page's About tab; it is recomputed at every training. The labels were made by an AI
  model reading headline and opening lines, not by native speakers. More labels help most for Sakha, Tuvan, Uyghur,
  Khakas and Chuvash.
- Stories: in a sample of 32 cross-language groups, 29 were right. It misses events that share few names.
- Counts reflect what was crawled, not everything published. Compare shares.
- Tone (positive/negative) is not measured.

## Database

`articles` (one row per article: title, links, source, day, topic, story, near-copy of), `stories`, `mentions`
(article, entity, count), `sources`. Example:

```sql
SELECT region, COUNT(*) FROM mentions JOIN articles USING(id)
WHERE entity='Cuba' AND day>='2026-12-24' GROUP BY region ORDER BY 2 DESC;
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
.venv/bin/python -m pip install pytest && .venv/bin/python -m pytest tests
```
