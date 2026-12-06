"""How alike two notes are, counted on words. Standard library only, no language model.

Each note is reduced to a short text that characterises it (see key_text). The
words get TF-IDF weights, and the likeness of two notes is the cosine between
their weight vectors: 1 for the same words in the same proportions, 0 for no
word in common.
"""
import math
import re

# Each note keeps at most this many neighbours, none below this likeness.
TOP = 12
FLOOR = 0.2
# A word in more than this share of the notes says too little to compare on.
COMMON_SHARE = 0.1

WORD = re.compile(r"[0-9A-Za-zÀ-ÖØ-öø-ÿ_]+")
# The parts of an identifier: "VäderKollen" gives "Väder" and "Kollen", "K3sCluster" gives "K3s" and "Cluster".
PART = re.compile(r"[A-ZÀ-ÖØ-Þ]+(?![a-zß-öø-ÿ])\d*|[A-ZÀ-ÖØ-Þ]?[a-zß-öø-ÿ]+\d*|\d+")
STOP = set("""
och att det som en är av för på med den till inte har de ett om men var sig så kan man
vid från eller ska när nu också här där alla efter utan mot under över mellan inom genom
bara även mer mycket denna detta dessa sin sitt sina han hon vi ni jag du mig dig oss
vara blir blev varit hade skulle kunde finns får fick ger gör göra görs används använda
samt dock dvs tex via per enligt mm osv ej än då ju väl nog redan sedan alltid aldrig
the a an and or of to in on for with is are was be as at by it this that from not
""".split())


def tokens(text):
    """The words of a text, lower case. An identifier is kept whole and split at its capital letters."""
    out = []
    for raw in WORD.findall(text):
        whole = raw.lower()
        words = [whole]
        parts = [p.lower() for piece in raw.split("_") for p in PART.findall(piece)]
        if len(parts) > 1:
            words += parts
        for w in words:
            # Numbers and dates say nothing about the subject.
            if len(w) > 1 and not w.isdigit() and w not in STOP:
                out.append(w)
    return out


def key_text(title, tags, body):
    """The text that characterises a note: its title, its tags and its first paragraph.

    By the conventions of this memory the first paragraph after the heading is a
    short summary of the note.
    """
    first = ""
    for block in re.split(r"\n\s*\n", body):
        lines = [line for line in block.strip().splitlines() if line.strip() and not line.lstrip().startswith("#")]
        if lines:
            first = " ".join(lines)
            break
    return "%s\n%s\n%s" % (title, " ".join(tags), first)


def vectors(texts):
    """One normalised TF-IDF vector per text, as {word: weight}, and the number of texts per word.

    weight = (1 + ln(count in the text)) * ln(number of texts / texts with the word).
    A word found in a single text is dropped: it cannot make two texts alike.
    """
    counts = []
    for text in texts:
        c = {}
        for w in tokens(text):
            c[w] = c.get(w, 0) + 1
        counts.append(c)
    df = {}
    for c in counts:
        for w in c:
            df[w] = df.get(w, 0) + 1
    n = len(texts)
    vecs = []
    for c in counts:
        v = {w: (1 + math.log(k)) * math.log(n / df[w]) for w, k in c.items() if df[w] > 1}
        norm = math.sqrt(sum(x * x for x in v.values()))
        vecs.append({w: x / norm for w, x in v.items()} if norm else {})
    return vecs, df


def likeness(vecs, df):
    """The likeness of every pair that shares a word, as {(i, j): cosine} with i < j.

    Goes through an inverted index, so only pairs with a shared word are visited.
    A word in more than COMMON_SHARE of the texts is skipped in the sum. It still
    counts in the length of the vectors, so texts made of common words score low.
    """
    limit = COMMON_SHARE * len(vecs)
    index = {}
    for i, v in enumerate(vecs):
        for w, x in v.items():
            if df[w] <= limit:
                index.setdefault(w, []).append((i, x))
    pairs = {}
    for posting in index.values():
        for a in range(len(posting)):
            i, x = posting[a]
            for b in range(a + 1, len(posting)):
                j, y = posting[b]
                pairs[(i, j)] = pairs.get((i, j), 0.0) + x * y
    return pairs


def neighbours(texts, active=None, top=TOP, floor=FLOOR):
    """For each text, its most alike texts as [[index, likeness], ...], best first.

    On equal likeness an active note comes first, then the lower index.
    """
    vecs, df = vectors(texts)
    active = active or [False] * len(texts)
    out = [[] for _ in texts]
    for (i, j), s in likeness(vecs, df).items():
        if s >= floor:
            out[i].append((j, s))
            out[j].append((i, s))
    return [
        [[j, round(s, 3)] for j, s in sorted(row, key=lambda p: (-round(p[1], 3), not active[p[0]], p[0]))[:top]]
        for row in out
    ]


# Notes at least this alike are listed together by "extract.py --similar".
GROUP_AT = 0.8


def groups(texts, threshold=GROUP_AT):
    """Groups of texts that are joined by a likeness of at least threshold.

    Two texts are in one group when a chain of such pairs leads from one to the
    other (union-find). Returns [{"members": [index, ...], "low": x, "high": y}],
    where low and high are the lowest and highest likeness between any two
    members, the largest group first. A chain can join two members that are
    themselves less alike than the threshold, so low can be below it.
    """
    vecs, df = vectors(texts)
    pairs = likeness(vecs, df)
    parent = list(range(len(texts)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for (i, j), s in pairs.items():
        if s >= threshold:
            parent[find(j)] = find(i)
    by_root = {}
    for i in range(len(texts)):
        by_root.setdefault(find(i), []).append(i)
    out = []
    for members in by_root.values():
        if len(members) < 2:
            continue
        scores = [pairs.get((a, b), 0.0) for k, a in enumerate(members) for b in members[k + 1:]]
        out.append({"members": members, "low": round(min(scores), 3), "high": round(max(scores), 3)})
    return sorted(out, key=lambda g: (-len(g["members"]), -g["high"], g["members"][0]))
