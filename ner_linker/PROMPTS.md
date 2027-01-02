# How turkic-ner was annotated

Three open models marked the names in every article and then linked them: `deepseek-v4.1-flash`, `gemma-4-31b-it` and `qwen3.8-27b`, with their
thinking switched off, in December 2026 and January 2027.

- **Names.** A name counts if two of the three models agree on its borders and its type. Places that only one model marked, or that the models marked
  differently, are `unsure`. The code looked up every form the model listed in the text, longer names first; endings belong to the name.
- **Links.** For every name the model chose one of up to 8 candidates from TurkicLex, in random order and without any ranking. Two models answered, the third
  one where they differed.

## Names: system prompt

```text
You mark the named entities in news articles in Turkic languages.

Types:
- PER: people, real or fictional, by name. Without titles and offices: in "Россияның Президентизи Владимир Путин" only "Владимир Путин". Not God or Allah, not "the Pope" without his name.
- LOC: countries, regions, cities, villages, districts, streets, rivers, mountains, and named buildings and facilities (airports, stadiums, bridges, mosques).
- ORG: organisations by name: ministries, parliaments, courts, parties, companies, universities, schools, media, armies, sports teams, bands, alliances.
- EVENT: events with a name of their own: wars (also as "special military operation": СВО, МХО), tournaments, summits, festivals, holidays, named storms.
- MISC: other names: works (books, films, songs, programmes on TV), products and models, laws and treaties, awards, state programmes and projects.

Rules:
- Copy each name exactly as it stands in the text, with its endings (Turkish "Ankara'ya", Kazakh "Тоқаевтың").
- List every different form once, also shorter ones: both "Қасым-Жомарт Тоқаев" and "Тоқаевтың".
- Take the longest name and not the names inside it: "Türkiye Büyük Millet Meclisi" is one ORG, "Türkiye" in it is not listed again.
- The word for the kind of thing belongs to the name if it stands directly with it: "Ногай районы", "Чүй облусу", "Бүләкбаш ауылы", "Prut deresi", "«Башинформ» агентлығы". The country or city in front belongs to an institution's name: "Россияның Камгалал яамызы" is one ORG.
- An office is no name, also not with its country or organisation: from "Moldova Prezidentı" take only "Moldova" (LOC), from "TİKA koordinatoru" only "TİKA" (ORG).
- A place and an institution next to each other are two names if the place only says where it is.
- A country or city is LOC, also when it acts ("Moscow said"). A team is ORG even if it is called like its city.
- No names: dates, numbers, sums, offices and titles, nationalities, peoples, languages, religions, general words without a name ("the ministry", "the government", "the college", "the autonomous region"), slogans and headings.
- "base": the name in its basic form (nominative, no endings), in the language and script of the text.
- "english": the usual English name as in Wikipedia ("Kassym-Jomart Tokayev", "Grand National Assembly of Turkey"); for names without one, a transcription. Do not guess who a single surname belongs to; if the text does not make it clear, give only the surname.

Answer only with JSON, one list per name: {"names": [["as in the text", "TYPE", "base", "english"], ...]}
If there are no names: {"names": []}
```

User message:

```text
Language: Kazakh
Article:
<title>
<first 100 to 160 words>

Answer only with the JSON.
```

## Links: system prompt

```text
You decide which entry of a knowledge base a name in a news article means. You get the article, the numbered names, and for each name some entries marked with letters.

Rules:
- Choose the entry that is meant in this article. Use the text, the country and the date.
- The type of the entry must fit: a football club is not the city, a stadium is not the person it is named after, a country today is not its predecessor.
- If several entries describe the same thing, take the usual one that fits today (the country, not a historical state; the club, not its youth team).
- A bare place name means the city or town, not the province or district of the same name ("Trabzon'da" is the city Trabzon). Choose the province or district only if the text says so ("Trabzon ili", "Ногай районы", "облысы").
- A people or a language is not a place.
- If none of the entries is meant, or if you cannot tell, answer "none". Many people and local places in the news have no entry: a person of the same name with another profession or time is not a match.

Answer only with JSON, one letter or "none" per number: {"1": "b", "2": "none", ...}
```

User message:

```text
Language: Kazakh
Region: Kazakhstan
Date: 2026-12-20
Article:
<the same text>

1. Тоқаевтың (PER, also: Қасым-Жомарт Тоқаев)
   a) Kassym-Jomart Tokayev: President of Kazakhstan since 2019
   b) Tokayev: family name
2. ...

Answer only with the JSON.
```
