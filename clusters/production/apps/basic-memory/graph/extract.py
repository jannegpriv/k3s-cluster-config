"""Turn the Basic Memory Markdown files into the JSON that the graph page reads.

Usage: extract.py [ROOT] [--text] > graph.json
Reads only; ROOT defaults to /data/memory.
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


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    # --text adds the note bodies, for full-text search in the page.
    # Without it only metadata leaves the volume.
    json.dump(build(args[0] if args else "/data/memory", "--text" in sys.argv,
                    os.environ.get("GRAPH_AREAS_FILE", "")), sys.stdout, ensure_ascii=False)
