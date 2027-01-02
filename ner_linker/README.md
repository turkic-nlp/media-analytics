# Names in Turkic news: training

Trains the two models behind the page's names, which [TurkicNLP](https://github.com/turkic-nlp/turkicnlp) has as `ner` and `nel` from version 0.7.0 on. In 21 Turkic language codes
they find people, places, organisations, events and works, and link them to Wikidata, so that "Тоқаевтың", "Tokayev" and "Toqayev" count as one person.

To use the models, install TurkicNLP. This folder is only needed to train new ones.

## Use

```sh
./train.sh data             # the dataset, and its texts from the Wayback Machine (many hours, can be stopped; --limit 50 for a test)
./train.sh linker           # the linker, about two minutes
./train.sh bench            # how long training the name model takes here
./train.sh names            # the name model, mmBERT base; stop with Ctrl-C, the same command goes on
./train.sh together         # both on the test articles
./train.sh results          # all scores (--languages for each language)
./train.sh package 0.2.0    # the two files for a release of TurkicNLP
./release.sh v0.8.0         # upload them
```

**Data:** [turkicnlp/turkic-ner](https://huggingface.co/datasets/turkicnlp/turkic-ner), with splits. It holds annotations and no texts; its script rebuilds the texts from the Wayback
Machine, so how many articles you get depends on the day. How the articles were annotated: [PROMPTS.md](PROMPTS.md).

**Try a model of your own:** `turkicnlp.Pipeline("kaz", processors=["ner", "nel"], ner_model="data/models/mmbert-base", nel_model="data/linker")`, or `ner_model` and `nel_model` in
`../config.yaml` for the page.

## Files

| | |
|---|---|
| `data.py` | reads the dataset and writes all texts in the scripts that TurkicNLP can convert to |
| `train_names.py`, `labels.py` | fine-tuning of mmBERT |
| `train_linker.py`, `same.tsv` | training of the linker; entries that count as one |
| `build_kb.py`, `kbtypes.py` | the knowledge base from a TurkicLex release; only needed for a new release |
| `scores.py`, `package.py`, `release.sh` | results; files for the release; upload |
| `data/` | dataset, models, results (not in git) |

## How it works

- **Same code in training and use.** How texts are divided, how names are folded to one key for all scripts, the candidates and the features of the linker come from
  TurkicNLP (`turkicnlp/processors/mmbert_ner.py`, `turkicnlp/entities/`).
- **Long texts** are divided at the end of a sentence into parts of at most 256 word pieces. mmBERT needs 3 to 6 pieces per word for many of these languages.
- **Scripts** (`script_plan` in `labels.py`): in every epoch each article is read in its original script and in the Common Turkic script (CTS); Turkmen and Uzbek also in
  Cyrillic (Uzbek articles published in Cyrillic: in Latin); Uyghur also in Cyrillic for a random half. Dev and test are scored in every script.
- **Unsure places**, on which the annotating models disagreed, are skipped in training and not counted in tests.
- **Linker:** gradient-boosted trees judge each candidate of the knowledge base by how the name was found, how well known the entity is, whether type and country fit, and what the
  name meant in the annotated articles. For people and works it must be surer than for places, because a link to a namesake is worse than none. General words
  ("parliament") count as names without an entry.
- **Knowledge base:** the one that TurkicNLP downloads, or `data/kb.sqlite` if you build your own: `../.venv/bin/python build_kb.py --turkiclex FOLDER` (about 5 minutes). TurkicLex has no
  classes, so the head noun of the description decides the type ("Kazakh politician" is PER).

## Results of version 0.1.0

F1 88.2 for the names (original script, exact borders), 92.2 % of the links right, 82.5 % of the entities found. All tests use articles that were annotated by language models, not by people.

On texts marked by people, whose rules for borders differ (F1 for PER, LOC and ORG; exact borders / any overlap):

| | this model | the best other model |
|---|---:|---:|
| KazNERD (Kazakh, TV news) | 76.6 / 86.6 | 94.2 / 96.6, trained on this set |
| KyrgyzNER (Kyrgyz, news) | 60.8 / 88.6 | 69.1 / 86.4, trained on this set |
| TurkishNews (newspaper) | 82.3 / 87.2 | 58.4 / 67.5 |
| TurkishWiki (Wikipedia) | 78.7 / 87.8 | 54.7 / 66.5 |
| Starlang (Turkish) | 68.3 / 81.4 | 76.1 / 86.8, trained on this set |

The linker of version 0.1.0 also knew the base forms that the annotating models gave. They are not in the dataset; without them 0.2 % fewer of its decisions are right.

## A new version

1. `./train.sh package 0.2.0`. A published file never changes, so every version needs a new number.
2. Write the new names, checksums and the release in `turkicnlp/entities/files.py` of TurkicNLP.
3. Make the release on GitHub, then `./release.sh v0.8.0`.
4. The page reads all articles again once that TurkicNLP is installed.
