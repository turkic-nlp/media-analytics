---
pretty_name: Turkic NER and Entity Linking
license: cc-by-4.0
language: [alt, azb, az, ba, cv, crh, gag, kaa, kk, ky, kjh, krc, kum, nog, sah, tt, tk, tr, tyv, ug, uz]
task_categories: [token-classification]
task_ids: [named-entity-recognition]
multilinguality: [multilingual]
annotations_creators: [machine-generated]
source_datasets: [original]
size_categories: [10K<n<100K]
tags: [named-entity-recognition, entity-linking, wikidata, news, turkic, low-resource]
configs:
- config_name: default
  data_files:
  - {split: train, path: data/train.jsonl.gz}
  - {split: dev, path: data/dev.jsonl.gz}
  - {split: test, path: data/test.jsonl.gz}
---

# Turkic NER and Entity Linking

Names in **{articles} news articles in 21 Turkic language codes**: people, places, organisations, events and other names, {names} in all, {linked_share} of them linked
to {entities} different Wikidata entities. The articles are news from {sources} websites, in Latin, Cyrillic and Perso-Arabic script.

**The annotations were made by three large language models, not by people.** See [Quality](#quality).

**The texts are not in this dataset**, because they belong to the news sites. A script rebuilds them from the Wayback Machine:

```bash
git clone https://huggingface.co/datasets/turkicnlp/turkic-ner
cd turkic-ner
python download_articles.py --limit 50      # a quick test, about 5 minutes
python download_articles.py                 # everything that is archived today; Ctrl-C stops, the same command goes on
```

You get `text/train.jsonl`, `text/dev.jsonl` and `text/test.jsonl`, with the text and every name in its place. On {built}, {snapshots} of the {articles} articles
({snapshot_share}) had a known snapshot; the script also looks for the others, and more are archived over time. At the 12 requests per minute that the
Wayback Machine tolerates, all known snapshots take about {hours} hours. Python 3.9 or newer is enough, no packages are needed.

```python
from datasets import load_dataset

data = load_dataset("json", data_files={{s: f"text/{{s}}.jsonl" for s in ("train", "dev", "test")}})
a = data["train"][0]
for e in a["entities"]:
    for m in e["mentions"]:
        assert a["text"][m["start"]:m["end"]] == m["text"]
        print(m["text"], e["type"], e["wikidata"], e["wikidata_name"])
```

`--conll` also writes files with one token and its BIO label per line.

## Use it with TurkicNLP

[TurkicNLP](https://github.com/turkic-nlp/turkicnlp) has the models trained on this dataset, from version 0.7.0 on: `ner` finds the names, `nel` links them to Wikidata, in all 21 languages
([documentation](https://github.com/turkic-nlp/turkicnlp/blob/main/docs/ner-linking.md)). The script above is not needed for this.

```bash
pip install "turkicnlp>=0.7.0"
```

```python
import turkicnlp

texts = {{"kaz": "Тоқаев Анкараға барды.", "tur": "Erdoğan, Tokayev'i Ankara'da karşıladı."}}

for lang, text in texts.items():
    nlp = turkicnlp.Pipeline(lang, processors=["ner", "nel"])      # the first time, this downloads the models (770 MB, once for all languages)
    for e in nlp(text).entities:
        print(lang, e.text, e.type, e.wikidata, e.name, sep=" | ")

# kaz | Тоқаев | PER | Q200881 | Kassym-Jomart Tokayev
# kaz | Анкараға | LOC | Q3640 | Ankara
# tur | Erdoğan | PER | Q39259 | Recep Tayyip Erdoğan
# tur | Tokayev'i | PER | Q200881 | Kassym-Jomart Tokayev
# tur | Ankara'da | LOC | Q3640 | Ankara
```

The same person or place has the same number in every language and script. Names can also be looked up without a text:

```python
from turkicnlp.entities import EntityLinker

EntityLinker().lookup("Тоқаевтың", "kaz")[0].wikidata      # 'Q200881'
```

## Size

| | articles | with snapshot | names |
|---|---:|---:|---:|
{split_table}

| type | names | | link | names |
|---|---:|---|---|---:|
{type_table}

| language | code | train | dev | test | names | with snapshot |
|---|---|---:|---:|---:|---:|---:|
{language_table}

## Fields

| field | |
|---|---|
| `id` | the same id as in [turkic-news-topics](https://huggingface.co/datasets/turkicnlp/turkic-news-topics), which has the topic labels of these articles in the same split |
| `lang`, `script` | ISO 639-3 code; `Latn`, `Cyrl` or `Arab` |
| `source`, `region`, `url` | website (see `sources.tsv`), region, address |
| `date`, `date_crawled` | day of publication, as far as known; day on which we read the article |
| `wayback_url` | snapshot in the Wayback Machine, or null |
| `topic` | IPTC topic |
| `n_words` | words of the annotated text: title and the first 100 to 160 words |
| `entities` | one entry per name and article, see below |
| `unsure` | places that only one model marked, or that the models marked differently. Skip them in training and do not count them in tests |
| `fingerprints`, `title_letters`, `text_sha256` | for the script: length and hash of every sentence, letters of the title, checksum of the text |

| field of an entity | |
|---|---|
| `type` | `PER` people without titles, `LOC` countries, regions, places, streets, named buildings, `ORG` institutions, parties, companies, media, teams, `EVENT` wars, tournaments, summits, holidays, `MISC` works, products, laws, awards, programmes |
| `name`, `name_en` | first form in the text, with its ending; English name given by the models. Null for people without a Wikidata entry |
| `wikidata`, `wikidata_name` | number and English name of the entity |
| `link` | `linked`; `none fits`: none of the candidates is this entity; `no candidate`: our knowledge base has no entry with this name; `unsure`: the models did not agree |
| `mentions` | every place, `[start, end]`. In this dataset counted in letters and digits only; the script turns them into `start`, `end` and `text` |

Dates, numbers, offices, peoples, languages and general words such as "government" are not marked. The longest name counts, and endings belong to it
(*Ankara'ya*, *Тоқаевтың*).

## How it was made

1. **Articles** from a daily crawl of news sites, up to 400 for training per language, at most one per story, mixed by website and topic. The same split as the topic
   dataset: articles of one story are never in different splits.
2. **Names:** `deepseek-v4.1-flash`, `gemma-4-31b-it` and `qwen3.8-27b` marked the names in every article. A name counts if two of the three agree on its borders and
   its type.
3. **Links:** for every name up to 8 candidates from [TurkicLex](https://github.com/turkic-nlp/turkic-lex) (3.3 million entities from Wikidata). Two models chose, the third one decided where they differed.

Prompts and code: [media-analytics/ner_linker](https://github.com/turkic-nlp/media-analytics/tree/main/ner_linker).

## Quality

- Two of the models agree on 79 to 83 % of the names and on 95 % of the links.
- Against texts marked by people (150 passages each): of the names, 79 % have the same borders and type in KazNERD (Kazakh) and 62 % in KyrgyzNER (Kyrgyz), and 93 % and 91 % overlap.
  Those datasets have other rules; KyrgyzNER counts titles as a part of the name.
- No speakers have checked the other 19 languages. That models agree does not prove that they are right. Corrections are very welcome in the Community tab.

mmBERT-base trained on this dataset reaches F1 88.2 on the test part with exact borders (people 96, places 91, organisations 82, events 70, other 75). It is the NER model of
[TurkicNLP](https://github.com/turkic-nlp/turkicnlp) from version 0.7.0 on.

## Things to know

- **Your copy depends on the day you build it.** Give that day and the number of articles when you report results, and compare models on the same copy.
- The script finds the annotated sentences by their hashes, whatever else is on the page. Changed sentences are left out with their names. An article counts if at least 90 % of its letters
  are found; `share_found` and `exact` say how well it was rebuilt. In our own check with the crawled texts, 99.9 % of the names came back exactly.
- **Personal data:** the names stand in published news. People without a Wikidata entry are mostly private persons, so their names are not given here, only their places. Do not
  use the dataset to collect information about them.
- Removal: if an article of yours should not be listed, write in the Community tab.

## Licence

The annotations and metadata are under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The articles are not part of the dataset and stay under the rights of their
publishers. Wikidata is CC0.

## Citation

If you use this dataset, please cite:

```bibtex
@misc{{hakimov2026turkicnlpnlptoolkit,
      title={{TurkicNLP: An NLP Toolkit for Turkic Languages}}, 
      author={{Sherzod Hakimov}},
      year={{2026}},
      eprint={{2602.19174}},
      archivePrefix={{arXiv}},
      primaryClass={{cs.CL}},
      url={{https://arxiv.org/abs/2602.19174}}, 
}}
```
