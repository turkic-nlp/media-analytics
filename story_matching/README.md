# The same event in different languages

`tnma/stories.py` joins groups of articles in different languages when they probably report the same event. Three things count: how similar the texts are
([LaBSE](https://huggingface.co/setu4993/LaBSE), a multilingual embedding model), which linked people, places and organisations they share, and how many days lie between them. This folder makes the
weights, `tnma/story_model.json`. The page does not need the folder itself.

```sh
../classify.sh                       # first: names of all articles
../.venv/bin/python fit.py --test    # how good is it?
../.venv/bin/python fit.py           # write ../tnma/story_model.json
```

Needed after changes in `events.tsv`, or for another embedding model (`embeddings: model` in `../config.yaml`; `Embedder` in `tnma/embeddings.py` uses the pooled output as LaBSE needs it).
`same_event` in `../config.yaml` is the threshold: higher means fewer, but surer links.

## The test set: `events.tsv`

1,960 articles, 65 events that are reported in more than one language (184 articles, 220 pairs in different languages).

- **Articles**: all dated articles of 25-26 December 2026 (763) and of 30 December 2026 (1,197; of the Turkish ones 300, drawn at random), one for each group within a language. 16 languages.
- **Events**: Claude read all headlines of a set, in all languages, and grouped the articles that report the same event; where a headline was not enough, it read the beginning of the text. Then it
  looked at the pairs that other methods found similar although they were in different groups. That added two events.
- `event` is the same for articles that report the same event, and empty if no article in another language does. `story` names larger stories: two articles of one story that are not about the same
  event count neither way. `*` marks articles with several subjects, such as reviews of the year.

## Results

Of the pairs that the page joins so many are right, of the pairs that belong together so many are found:

| | right | found | events complete |
|---|---|---|---|
| names and numbers only, as before January 2027 | 99 % | 32 % | 21 of 65 |
| **with embeddings and entities** | 96 % | 76 % | 48 of 65 |

`fit.py --test` prints the numbers for weights that were fitted on other days than those they are judged on: 97 % right, 80 % found at the same threshold, for the articles of the test set alone.

Also tried, all with the same articles: TF-IDF of words, of letters and of names, alone and combined (84 to 89 average precision against 95 for LaBSE with entities); BGE-M3 (as good, but four times
slower); SONAR and multilingual E5 (worse); texts converted to the Common Turkic script first (worse). Embeddings are not used within one language: there they join everything on one subject.

## Limits

- The events were grouped by a language model, not by a person who speaks these languages.
- Three days of news and 65 events: differences of a few points mean nothing.
- Karakalpak is in three events, Iranian Azerbaijani in two, Bashkir in one; Chuvash, Crimean Tatar, Gagauz, Karachay-Balkar and Sakha share no event, and Altai, Khakas, Kumyk, Nogai and Tuvan have no
  articles.
- About half of the pairs are from TRT, which publishes the same news in many languages. They are easier than the others.
