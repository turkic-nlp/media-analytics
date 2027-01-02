# Topics of Turkic news: training

Trains the topic model of the page: mmBERT, fine-tuned to choose one of the 17 top-level [IPTC Media Topics](https://iptc.org/standards/media-topics/) (`topics.json`) for a news text
in 21 Turkic language codes.

To use the model, `../classify.sh` downloads it from the [releases](https://github.com/turkic-nlp/media-analytics/releases). This folder is only needed to train a new one.

## Use

```sh
./train.sh data                          # the dataset, and its texts from the Wayback Machine (many hours, can be stopped; --limit 50 for a test)
./train.sh bench                         # how long training takes here
./train.sh model                         # mmBERT base; stop with Ctrl-C, the same command goes on
./train.sh results                       # all scores (--languages for each language)
./train.sh package topic-model-v0.2.0    # the file for a release, and ../tnma/topic_quality.json
```

**Data:** [turkicnlp/turkic-news-topics](https://huggingface.co/datasets/turkicnlp/turkic-news-topics), with splits. It holds labels and no article texts; its script rebuilds the texts from the
Wayback Machine, so how many articles you get depends on the day. The SIB-200 sentences are complete. How everything was labelled: [PROMPTS.md](PROMPTS.md).

## How it works

- Per epoch every article is used once: in its original script (50 %), in the Common Turkic script (30 %) or in another script TurkicNLP can write (20 %). At most 250 articles per
  language and topic are used, labels from language models before those from site sections, and every SIB-200 sentence once in one of its languages.
- The text is the title and the first 220 words, at most 256 word pieces. Rare topics count more in the loss.
- The epoch with the best F1 on dev is kept. The test articles are scored in every script.
- mmBERT splits Uyghur in Arabic script almost into letters, so the page gives it Uyghur in CTS (68 instead of 57 % right).

## Files

| | |
|---|---|
| `data.py` | reads the dataset, writes all texts in the scripts that TurkicNLP can convert to, and chooses them for every epoch |
| `train.py`, `results.py` | fine-tuning; scores of all runs |
| `package.py` | packs the model and measures it as the page uses it |
| `data/` | dataset, models, results (not in git) |

## Results of topic-model-v0.1.0

81 % of 2,834 test articles get the topic of the label; of the 94 % that are shown on the page (confidence 60 % or more), 84 %. By language: About tab of the page. In the original scripts, mmBERT gets 80.9 %
right, XLM-R base 78.9 % and a linear classifier on character n-grams 80.0 %. The labels come from AI models and have not been checked by speakers.

## A new version

1. `./train.sh package topic-model-v0.2.0`, then make a release with this name in media-analytics and attach the file from `data/release/`.
2. Write the three printed lines into `../config.yaml`.
3. `../classify.sh` classifies all articles again. Look at the page, then publish it once with `../publish.sh`.
