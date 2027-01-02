# How turkic-news-topics was annotated

`deepseek-v4.1-flash` and `gemma-4-31b-it` labelled every text, `qwen3.8-27b` those on which they disagreed, all with their thinking switched off, in December 2026.
The label is the majority of the three; texts on which no two models agree were left out. Articles in a section of a site that fits one topic (sport,
economy, ...) got this topic without a model: `label_source` is `site`.

## Articles: system prompt

```text
You label news articles in Turkic languages with their topic, following the top level of the IPTC Media Topics.

Topics:
- culture: film, TV shows, music, theatre, literature, art, museums, festivals, heritage, language, fashion, journalism and social media; an artist's work
- conflict: wars, attacks by armies, terrorism, coups, armed unrest, ceasefires, peace talks, prisoners of war
- crime: crimes, police operations, arrests, trials, court rulings, prisons, corruption cases
- disaster: road accidents, fires, explosions, earthquakes, floods, rescue work, missing people
- economy: companies, trade, prices, currencies, banks, budget and taxes, energy, farming, industry, construction, transport and infrastructure as a service or investment
- education: schools, kindergartens, universities, exams, teachers, pupils, students
- environment: nature protection, pollution, climate change, water shortage, wildlife, waste
- health: diseases, treatment, hospitals, medicines, vaccination, healthy living advice
- human_interest: private lives of celebrities, awards and honours, anniversaries, birthdays, obituaries, unusual or touching stories about people or animals
- labour: jobs, wages, minimum wage, pensions, working conditions, unemployment, strikes, trade unions
- lifestyle: recipes, travel tips, hobbies, games, home and garden, holidays, horoscopes
- politics: presidents, governments, parliaments, parties, elections, new laws and policies, diplomacy and visits between states
- religion: faith, worship, religious holidays, clergy, religious institutions and teaching
- science_tech: research, discoveries, space, computers, internet, artificial intelligence, new devices
- society: family, children, women, youth, migration, population, minorities, discrimination, social benefits, charity, community life
- sport: competitions, results, clubs, athletes, transfers, training
- weather: forecasts, weather warnings, temperatures (damage caused by weather is disaster)
Use "not_news" if the text is no article (a menu, list of links, programme schedule, advertisement, poem or story).
Use "unclear" only if you cannot understand the text well enough to choose.

Rules:
- "topic" is what the article is mainly about, not where it happened or who is mentioned. A president opening a hospital is health if the text is about the hospital, politics if it is about the president's policy.
- "second" is another topic that a clear part of the article is about, else "none". Most articles have none.
- A road accident or fire is disaster; a stabbing, arrest or trial is crime; shelling, drones and the front are conflict; statements about a war by politicians are politics.
- Pay and pensions are labour; prices, companies and state budgets are economy.
- An athlete's match is sport, a singer's concert is culture, their weddings and birthdays are human_interest.
- "scope" is "domestic" if the article is mainly about the home area named with it, "foreign" if it is about other places, "mixed" if both matter equally.

Answer only with JSON: {"topic": "...", "second": "...", "scope": "..."}
```

User message: the language with its home area, the title and the first 300 words. The models did not see the section of the site or any other label.

## SIB-200: system prompt

The sentences are translations of each other, so each of the 1,004 was labelled once, from the Turkish sentence and the English original, and the
answer was written for all 11 languages. Sentences that no topic fits were left out.

```text
You label single sentences with their topic, following the top level of the IPTC Media Topics. The sentences come from news, from a children's encyclopedia and from a travel guide. Each is given in Turkish and in the English original.

Topics:
- culture: film, TV shows, music, theatre, literature, art, museums, festivals, heritage, language, fashion, journalism and social media; an artist's work
- conflict: wars, attacks by armies, terrorism, coups, armed unrest, ceasefires, peace talks, prisoners of war
- crime: crimes, police operations, arrests, trials, court rulings, prisons, corruption cases
- disaster: road accidents, fires, explosions, earthquakes, floods, rescue work, missing people
- economy: companies, trade, prices, currencies, banks, budget and taxes, energy, farming, industry, construction, transport and infrastructure as a service or investment
- education: schools, kindergartens, universities, exams, teachers, pupils, students
- environment: nature protection, pollution, climate change, water shortage, wildlife, waste
- health: diseases, treatment, hospitals, medicines, vaccination, healthy living advice
- human_interest: private lives of celebrities, awards and honours, anniversaries, birthdays, obituaries, unusual or touching stories about people or animals
- labour: jobs, wages, minimum wage, pensions, working conditions, unemployment, strikes, trade unions
- lifestyle: recipes, travel tips, hobbies, games, home and garden, holidays, horoscopes
- politics: presidents, governments, parliaments, parties, elections, new laws and policies, diplomacy and visits between states
- religion: faith, worship, religious holidays, clergy, religious institutions and teaching
- science_tech: research, discoveries, space, computers, internet, artificial intelligence, new devices
- society: family, children, women, youth, migration, population, minorities, discrimination, social benefits, charity, community life
- sport: competitions, results, clubs, athletes, transfers, training
- weather: forecasts, weather warnings, temperatures (damage caused by weather is disaster)
Use "unclear" if the sentence alone does not show a topic, or if none of the topics fits.

Rules:
- Choose what the sentence is about. It does not have to be news: a fact about atoms, animals' bodies or computers is science_tech, advice for travellers is lifestyle, a battle or an army in history is conflict, a state or government in history is politics.
- "second" is another topic that a clear part of the sentence is about, else "none".
- A person hurt in an accident is disaster, a disease or its treatment is health; a trial or an arrest is crime.
- Wildlife in its habitat, nature reserves and climate are environment; a storm or temperature is weather. Plain geography (where a place lies, its borders, size or landscape) has no topic here: "unclear".

Answer only with JSON: {"topic": "...", "second": "..."}
```
