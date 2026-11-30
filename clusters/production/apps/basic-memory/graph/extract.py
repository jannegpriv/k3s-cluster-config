"""Turn the Basic Memory Markdown files into the JSON that the graph page reads.

Usage: extract.py [ROOT] [--text] > graph.json
Reads only; ROOT defaults to /data/memory.
"""
import json, os, re, sys, datetime
ROOT = sys.argv[1] if len(sys.argv) > 1 else "/data/memory"
# --text adds the note bodies, for full-text search in the page.
# Without it only metadata leaves the volume.
WITH_TEXT = "--text" in sys.argv
OBS = re.compile(r"^\s*[-*]\s+\[([^\]\[]{1,40})\]\s+\S")
LINK = re.compile(r"\[\[([^\]\|#]+)")
REL = re.compile(r"^\s*[-*]\s+([a-z_åäö]+)\s+\[\[")
def front(text):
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
notes = []
for d, _, files in os.walk(ROOT):
    for f in sorted(files):
        if not f.endswith(".md"):
            continue
        p = os.path.join(d, f)
        text = open(p, encoding="utf-8", errors="replace").read()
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
        st = os.stat(p)
        notes.append({
            "path": os.path.relpath(p, ROOT), "title": fm.get("title") or f[:-3],
            "type": fm.get("type") or "note", "tags": tags,
            "permalink": fm.get("permalink") or "",
            "bytes": len(body.encode("utf-8")), "words": len(body.split()),
            "lines": body.count("\n"), "sections": len(re.findall(r"(?m)^#{2,3}\s", body)),
            "obs": cats, "links": links, "rels": rels,
            "updated": datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d"),
            "verified_at": str(fm.get("verified_at") or "")[:10],
        })
        if WITH_TEXT:
            notes[-1]["text"] = body.strip()
out = {"generated": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "notes": notes}
# Optional display names for the areas, e.g. {"some_folder": "Nice name"}.
AREAS = os.environ.get("GRAPH_AREAS_FILE", "")
if AREAS and os.path.exists(AREAS):
    out["areas"] = json.load(open(AREAS, encoding="utf-8"))
json.dump(out, sys.stdout, ensure_ascii=False)
