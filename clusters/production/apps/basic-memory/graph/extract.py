"""Turn the Basic Memory Markdown files into the JSON that the graph page reads.

Usage: extract.py [ROOT] [--text] > graph.json
       extract.py [ROOT | graph.json] --similar [--threshold=0.8] [--members] [--dormant] [--json]
Reads only; ROOT defaults to /data/memory.

--similar lists groups of notes that are much alike in content, to find
duplicates. It reads the notes folder, or a graph.json made with --text.
    --threshold=X  likeness that joins two notes, 0 to 1 (default 0.8)
    --members      show every member of a group, not only the first five
    --dormant      also show groups without any active note
    --json         print JSON and not text
"""
import datetime
import json
import os
import re
import sys

import similar

OBS = re.compile(r"^\s*[-*]\s+\[([^\]\[]{1,40})\]\s+\S")
LINK = re.compile(r"\[\[([^\]\|#]+)")
REL = re.compile(r"^\s*[-*]\s+([a-z_åäö]+)\s+\[\[")
DATE = re.compile(r"(?<!\d)(20\d\d-[01]\d-[0-3]\d)(?!\d)")
# A note counts as active this many days after its latest change, counted from
# the newest change in the whole memory, not from today.
ACTIVE_DAYS = 30


def front(text):
    """Split a note into its frontmatter (a dict) and its body."""
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    fm, key = {}, None
    for line in text[3:end].splitlines():
        m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if m:
            key, val = m.group(1), m.group(2).strip()
            if val.startswith("[") and val.endswith("]"):
                fm[key] = [v.strip().strip("'\"") for v in val[1:-1].split(",") if v.strip()]
            elif val == "":
                fm[key] = []
            else:
                fm[key] = val.strip("'\"")
        elif key and re.match(r"^\s*-\s+", line) and isinstance(fm.get(key), list):
            fm[key].append(re.sub(r"^\s*-\s+", "", line).strip().strip("'\""))
    return fm, text[end + 4:]


def read_note(path, root, with_text):
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    fm, body = front(text)
    cats, links, rels = {}, [], 0
    for line in body.splitlines():
        m = OBS.match(line)
        if m:
            c = m.group(1).strip().lower()
            cats[c] = cats.get(c, 0) + 1
        if REL.match(line):
            rels += 1
        links += [x.strip() for x in LINK.findall(line)]
    tags = fm.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    note = {
        "path": os.path.relpath(path, root), "title": fm.get("title") or os.path.basename(path)[:-3],
        "type": fm.get("type") or "note", "tags": tags,
        "permalink": fm.get("permalink") or "",
        "bytes": len(body.encode("utf-8")), "words": len(body.split()),
        "lines": body.count("\n"), "sections": len(re.findall(r"(?m)^#{2,3}\s", body)),
        "obs": cats, "links": links, "rels": rels,
        "updated": datetime.datetime.fromtimestamp(os.stat(path).st_mtime).strftime("%Y-%m-%d"),
        "verified_at": str(fm.get("verified_at") or "")[:10],
        # Every date written in the note, frontmatter included; derive() picks the first one.
        "_dates": sorted(set(DATE.findall(text))),
        # The text that the likeness between notes is counted on; derive() uses it and drops it.
        "_key": similar.key_text(fm.get("title") or os.path.basename(path)[:-3], tags, body),
    }
    if with_text:
        note["text"] = body.strip()
    return note


def derive(notes):
    """Add the fields that depend on the whole memory: first, state, unref and sim.

    first: the notes have no creation date, so it is the earliest date written
        in the note, kept inside the life of the memory (from the oldest change
        of any note up to the note's own latest change). Approximate.
    state: "active" when the note has an open todo or was changed within
        ACTIVE_DAYS of the newest change in the memory, else "dormant".
    unref: True when no other note links to this one.
    sim: the most alike notes as [[index in the list, likeness], ...], counted
        on the words of title, tags and first paragraph (see similar.py).
    """
    if not notes:
        return notes
    oldest = min(n["updated"] for n in notes)
    newest = max(n["updated"] for n in notes)
    limit = (datetime.date.fromisoformat(newest) - datetime.timedelta(days=ACTIVE_DAYS)).isoformat()
    by_title = {n["title"]: n for n in notes}
    linked = set()
    for n in notes:
        for title in n["links"]:
            target = by_title.get(title)
            if target is not None and target is not n:
                linked.add(target["path"])
    for n in notes:
        dates = [d for d in n.pop("_dates", []) if oldest <= d <= n["updated"]]
        n["first"] = dates[0] if dates else n["updated"]
        n["state"] = "active" if n["obs"].get("todo", 0) > 0 or n["updated"] >= limit else "dormant"
        n["unref"] = n["path"] not in linked
    alike = similar.neighbours([n.pop("_key", n["title"]) for n in notes], [n["state"] == "active" for n in notes])
    for n, row in zip(notes, alike):
        n["sim"] = row
    return notes


def build(root, with_text=False, areas_file=""):
    notes = []
    for d, _, files in os.walk(root):
        for f in sorted(files):
            if f.endswith(".md"):
                notes.append(read_note(os.path.join(d, f), root, with_text))
    out = {"generated": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "notes": derive(notes)}
    # Optional display names for the areas, e.g. {"some_folder": "Nice name"}.
    if areas_file and os.path.exists(areas_file):
        with open(areas_file, encoding="utf-8") as f:
            out["areas"] = json.load(f)
    return out


SHOWN = 5
LABELS = {"duplicates": "troliga dubbletter", "related": "möjligen relaterade", "alike": "bara lika"}


def category(path):
    """The area of a note, the same folder that the page colours by."""
    parts = path.split("/")
    if parts[0] == "projects":
        return parts[1] if len(parts) > 2 else "projects"
    return parts[0] if len(parts) > 1 else ""


def label(members):
    """What a group of alike notes probably is.

    duplicates: every member is in one category.
    related: several categories, and the time spans of the categories (first
        date to latest change of their members) all overlap each other.
    alike: several categories that were worked on at different times.
    """
    spans = {}
    for n in members:
        lo, hi = spans.get(category(n["path"]), (n["first"], n["updated"]))
        spans[category(n["path"])] = (min(lo, n["first"]), max(hi, n["updated"]))
    if len(spans) == 1:
        return "duplicates"
    if max(lo for lo, _ in spans.values()) <= min(hi for _, hi in spans.values()):
        return "related"
    return "alike"


def similar_groups(notes, threshold=similar.GROUP_AT, dormant=False):
    """Groups of much alike notes. notes must have text (build with with_text, or a graph.json made with --text)."""
    keys = [similar.key_text(n["title"], n["tags"], n.get("text", "")) for n in notes]
    out = []
    for g in similar.groups(keys, threshold):
        # Active notes first, then the latest changed.
        members = sorted((notes[i] for i in g["members"]), key=lambda n: n["path"])
        members.sort(key=lambda n: n["updated"], reverse=True)
        members.sort(key=lambda n: n["state"] != "active")
        if not dormant and members[0]["state"] != "active":
            continue
        out.append({
            "size": len(members), "low": g["low"], "high": g["high"], "label": label(members),
            "members": [{"title": n["title"], "path": n["path"], "category": category(n["path"]),
                         "state": n["state"], "first": n["first"], "updated": n["updated"]} for n in members],
        })
    return out


def similar_text(found, threshold, every=False):
    if not found:
        return "Inga grupper med likhet minst %d %%.\n" % round(threshold * 100)
    lines = []
    for g in found:
        low, high = round(g["low"] * 100), round(g["high"] * 100)
        span = "%d" % low if low == high else "%d–%d" % (low, high)
        lines.append("%d anteckningar, likhet %s %%: %s" % (g["size"], span, LABELS[g["label"]]))
        shown = g["members"] if every else g["members"][:SHOWN]
        for m in shown:
            lines.append("  %s  %s  %s  (%s)" % (
                "aktiv  " if m["state"] == "active" else "vilande", m["updated"], m["title"], m["path"]))
        if len(shown) < g["size"]:
            lines.append("  ... och %d till (--members visar alla)" % (g["size"] - len(shown)))
        lines.append("")
    return "\n".join(lines)


def load(source):
    """The notes with text, from a notes folder or from a graph.json made with --text."""
    if os.path.isfile(source):
        with open(source, encoding="utf-8") as f:
            notes = json.load(f)["notes"]
        if notes and "text" not in notes[0]:
            sys.exit("%s has no note text; make it with --text" % source)
        return notes
    return build(source, with_text=True)["notes"]


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--similar" in sys.argv:
        at = similar.GROUP_AT
        for a in sys.argv[1:]:
            if a.startswith("--threshold="):
                at = float(a.split("=", 1)[1])
        found = similar_groups(load(args[0] if args else "/data/memory"), at, "--dormant" in sys.argv)
        if "--json" in sys.argv:
            json.dump({"threshold": at, "groups": found}, sys.stdout, ensure_ascii=False, indent=1)
        else:
            sys.stdout.write(similar_text(found, at, "--members" in sys.argv))
        sys.exit(0)
    # --text adds the note bodies, for full-text search in the page.
    # Without it only metadata leaves the volume.
    json.dump(build(args[0] if args else "/data/memory", "--text" in sys.argv,
                    os.environ.get("GRAPH_AREAS_FILE", "")), sys.stdout, ensure_ascii=False)
