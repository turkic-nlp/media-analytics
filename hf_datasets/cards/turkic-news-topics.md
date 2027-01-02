---
pretty_name: Turkic News Topics
license: cc-by-sa-4.0
language: [alt, azb, az, ba, cv, crh, gag, kaa, kk, ky, kjh, krc, kum, nog, sah, tt, tk, tr, tyv, ug, uz]
task_categories: [text-classification]
task_ids: [topic-classification]
multilinguality: [multilingual]
annotations_creators: [machine-generated, found]
source_datasets: [original, extended|other-sib-200]
size_categories: [10K<n<100K]
tags: [topic-classification, iptc, news, turkic, low-resource]
configs:
- config_name: news
  default: true
  data_files:
  - {split: train, path: data/train.jsonl.gz}
  - {split: dev, path: data/dev.jsonl.gz}
  - {split: test, path: data/test.jsonl.gz}
- config_name: sib200
  data_files:
  - {split: train, path: data/sib200_train.jsonl.gz}
  - {split: dev, path: data/sib200_dev.jsonl.gz}
  - {split: test, path: data/sib200_test.jsonl.gz}
---

# Turkic News Topics

Topics of **{articles} news articles in 21 Turkic language codes** and of {sib} sentences of SIB-200 in 11 of them. The labels are the 17 top-level
[IPTC Media Topics](https://iptc.org/standards/media-topics/). The articles come from {sources} websites, in Latin, Cyrillic and Perso-Arabic script.

**The labels were made by large language models or taken from the sections of the websites; they were not checked by people.** See [Quality](#quality).

**The texts of the news articles are not in this dataset**, because they belong to the news sites. A script rebuilds them from the Wayback Machine:

```bash
git clone https://huggingface.co/datasets/turkicnlp/turkic-news-topics
cd turkic-news-topics
python download_articles.py --limit 50      # a quick test, about 5 minutes
python download_articles.py                 # everything that is archived today; Ctrl-C stops, the same command goes on
```

You get `text/train.jsonl`, `text/dev.jsonl` and `text/test.jsonl` with texts and labels, the SIB-200 sentences included (`source` is `sib200`). On {built}, {snapshots} of the
{articles} articles ({snapshot_share}) had a known snapshot; the script also looks for the others, and more are archived over time. At the 12 requests per minute that the Wayback Machine
tolerates, all known snapshots take about {hours} hours; `--lang kaz,kir` or `--split test` takes only a part. Python 3.9 or newer is enough, no packages are needed.

```python
from datasets import load_dataset

data = load_dataset("json", data_files={{s: f"text/{{s}}.jsonl" for s in ("train", "dev", "test")}})
sentences = load_dataset("turkicnlp/turkic-news-topics", "sib200")      # with texts, without the script
```

## Size

| | news articles | with snapshot | SIB-200 |
|---|---:|---:|---:|
{split_table}

| topic | train | dev | test | IPTC name |
|---|---:|---:|---:|---|
{topic_table}

| language | code | train | dev | test | labels from sections | with snapshot | SIB-200 |
|---|---|---:|---:|---:|---:|---:|---:|
{language_table}

## Fields

| field | |
|---|---|
| `id` | the same id as in [turkic-ner](https://huggingface.co/datasets/turkicnlp/turkic-ner), which has names and Wikidata links for 11,409 of these articles in the same split |
| `lang`, `script` | ISO 639-3 code; `Latn`, `Cyrl` or `Arab` |
| `source`, `region`, `url` | website (see `sources.tsv`), region, address |
| `date`, `date_crawled` | day of publication, as far as known; day on which we read the article |
| `wayback_url` | snapshot in the Wayback Machine, or null |
| `topic` | main topic; the 17 ids are explained in `topics.json` |
| `second_topic` | another topic of the article, or null |
| `scope` | `domestic`, `foreign` or `mixed`, seen from the region of the website; only for articles labelled by models |
| `label_source` | `site`: section of the website; `llm_2of2`: two models agreed; `llm_2of3`, `llm_3of3`: a third model was asked |
| `votes` | topic that each model gave |
| `n_words` | words of the text: title and the first 300 words, up to the end of a sentence, as the models read it |
| `fingerprints`, `title_letters`, `text_sha256` | for the script: length and hash of every sentence, letters of the title, checksum of the text |

`sib200` has `text`, the same labels, `sib_category` (the original class) and `sib_index` (number of the sentence; the same in all languages).

## How it was made

1. **Articles** from a daily crawl of news sites. Left out: copies, texts under 25 words, other languages, notices and price tables.
2. **Labels:** `deepseek-v4.1-flash` and `gemma-4-31b-it` read each article; where they differed, `qwen3.8-27b` decided. {site} articles have their topic from a section of the website that
   is reliable for it ("Spor", "İqtisadiyyat"); nearly all of them are Turkish or Azerbaijani, and they are only in train.
3. **SIB-200:** its seven classes do not fit the 17 topics, so each sentence got a new label from its Turkish and English version, the same one for all 11 languages. Sentences without a fitting topic,
   such as plain geography, are left out.
4. **Split:** dev and test have up to 100 and 150 articles per language, with the mix of topics of that language. Articles of one story, texts of one website with the same beginning, and translations of one sentence
   are never in different splits. SIB-200 keeps its own split.

Prompts and code: [media-analytics/topic_classifier](https://github.com/turkic-nlp/media-analytics/tree/main/topic_classifier).

## Quality

- The first two models agreed on 86 % of the articles that models labelled.
- In a sample of 154 labels from website sections, about 9 in 10 fitted; politics was the weakest.
- No speakers have checked the labels. That models agree does not prove that they are right. Corrections are very welcome in the Community tab.

mmBERT-base trained on this dataset gives the main topic of 80.9 % of the news test articles (mean F1 over the topics 78.1), and one of the two topics of 90.9 %. On the SIB-200 test part mean F1 is 72.9.

## Things to know

- **Your copy depends on the day you build it.** Give that day and the number of articles when you report results, and compare models on the same copy.
- Report news and SIB-200 separately: one has articles, the other single sentences, many of them not news.
- Iranian Azerbaijani (`azb`) is mostly in Latin script here.
- The script finds the sentences by their hashes, whatever else is on the page. Changed sentences are left out. An article counts if at least 90 % of its letters are found; `share_found` and `exact` say how well it was rebuilt.
- Removal: if an article of yours should not be listed, write in the Community tab.

## Licence

[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), because it contains sentences of SIB-200 and FLORES-200, which have this licence. The news articles are not part of the dataset and stay under the rights of
their publishers.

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

Please cite SIB-200 as well if you use that part: Adelani et al., *SIB-200: A Simple, Inclusive, and Big Evaluation Dataset for Topic Classification in 200+ Languages and Dialects*, EACL 2024.
