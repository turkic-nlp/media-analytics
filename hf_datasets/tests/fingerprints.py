"""How the published fingerprints were made. Only the tests need it: the datasets are finished."""
import bisect
import re

import download_articles as d

SENTENCE = re.compile(r"(?<=[.!?…։؟])\s+|\n+")
SHORT = 24              # letters; a shorter sentence is joined with the next one, so that its fingerprint is not ambiguous


def prints(text, pages):
    """(fingerprints, number of letters of the title). text: title, line break, body. pages: letters of the article as it was crawled, and of
    its title. A sentence that is not in one piece there (something between was left out) is divided."""
    low, at = d.letters(text)
    cut = text.find("\n")
    title = sum(1 for i in at if i < cut) if cut >= 0 else 0
    inside = lambda a, b: any(low[a:b] in p for p in pages)  # noqa: E731
    marks = {0, title, len(low)}
    k = 0
    for m in SENTENCE.finditer(text):
        while k < len(at) and at[k] < m.end():
            k += 1
        marks.add(k)
    marks = sorted(marks)
    units = []
    words = [i for i in range(len(at)) if not i or at[i] - at[i - 1] > 1] + [len(at)]
    for a, b in zip(marks, marks[1:]):
        while a < b:
            if inside(a, b):
                units.append([a, b])
                break
            ends = [w for w in words if a < w < b and inside(a, w)]
            if not ends:                                    # not in the crawled file at all: cannot happen with our own data
                units.append([a, b])
                break
            # the longest piece; being inside is monotone, so the last one is the longest
            units.append([a, ends[-1]])
            a = ends[-1]
    out = []
    for u in units:
        if out and (out[-1][1] - out[-1][0] < SHORT or u[1] - u[0] < SHORT) and u[0] != title and inside(out[-1][0], u[1]):
            out[-1][1] = u[1]
        else:
            out.append(u)
    return " ".join("{}:{}".format(b - a, d.fingerprint(low[a:b])) for a, b in out), title


def in_letters(at, start, end):
    """Place of a name counted in letters"""
    a, b = bisect.bisect_left(at, start), bisect.bisect_left(at, end)
    return [a, b]
