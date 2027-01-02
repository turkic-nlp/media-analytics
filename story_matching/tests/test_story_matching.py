""".venv/bin/python -m pytest story_matching/tests"""
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent.parent
pytest.importorskip("sklearn")
sys.path.insert(0, str(HERE))
import fit  # noqa: E402
from tnma import stories  # noqa: E402


def test_the_list_of_events():
    g, langs = fit.events(), {}
    assert len({x["id"] for x in g}) == len(g) == 1960
    for x in g:
        if x["event"]:
            assert x["story"] != "*"
            langs.setdefault((x["set"], x["event"]), set()).add(x["lang"])
    assert len(langs) == 65 and all(len(v) > 1 for v in langs.values())


def test_weights_and_test_numbers():
    """Two sets with ten events in two languages each; the texts of one event are close, all others are not"""
    n, rng = 40, np.random.default_rng(1)
    part, lang = np.repeat(["a", "b"], 20), np.tile(["kaz", "tur"], 20)
    ev = np.array(["%s%d" % (p, k // 2) for k, p in enumerate(part)])
    same, together = ev[:, None] == ev, part[:, None] == part
    text = np.where(same, .9, .2) + rng.normal(0, .05, (n, n))
    X = np.stack([text, np.zeros((n, n)), np.zeros((n, n)), np.where(together, 0, 4)], -1)
    pair, related = np.triu(lang[:, None] != lang, 1), np.zeros((n, n), bool)
    got = fit.test(X, same, related, together, pair, part, lang, ev)
    assert got[.5] == {"right": 1.0, "found": 1.0, "related joined": 0, "events complete": 20, "events missed": 0, "events": 20}
    m = fit.fit(X, same, pair)
    assert m["weights"]["text"] > 0 and m["weights"]["entities"] == 0 and set(m["weights"]) == set(stories.Features.NAMES)
    p = stories.probability(X[pair], m)
    assert p[same[pair]].min() > .5 > p[~same[pair]].max()
