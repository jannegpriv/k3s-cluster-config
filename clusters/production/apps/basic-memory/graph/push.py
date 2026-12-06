"""Run extract.py over the memory volume and upload the result to the graph server.

Nothing is extracted or uploaded when the server already holds data made from
the same notes by the same code. That is seen from a cheap fingerprint: the
number of note files, their newest change time and total size, and the content
of the scripts and the area names.
"""
import hashlib
import os
import subprocess
import sys
import urllib.error
import urllib.request

ROOT = os.environ.get("MEMORY_ROOT", "/data/memory")
URL = os.environ.get("UPLOAD_URL", "http://basic-memory-graph-upload:8081/graph.json")
HERE = os.path.dirname(os.path.abspath(__file__))


def fingerprint(root, code=()):
    """A short text that changes when a note is added, removed or changed, or when a file in code changes."""
    count = newest = size = 0
    for d, _, files in os.walk(root):
        for f in files:
            if f.endswith(".md"):
                st = os.stat(os.path.join(d, f))
                count, newest, size = count + 1, max(newest, st.st_mtime_ns), size + st.st_size
    h = hashlib.sha256(("%d %d %d" % (count, newest, size)).encode())
    for path in code:
        if path and os.path.exists(path):
            with open(path, "rb") as f:
                h.update(b"\0" + f.read())
    return h.hexdigest()[:32]


def stored(url):
    """The fingerprint of the data the server holds, or "" when it has none or cannot say."""
    try:
        with urllib.request.urlopen(url.rsplit("/", 1)[0] + "/fingerprint", timeout=20) as response:
            return response.read().decode().strip()
    except (urllib.error.URLError, OSError):
        return ""


def main():
    areas = os.environ.get("GRAPH_AREAS_FILE", "")
    mark = fingerprint(ROOT, [os.path.join(HERE, name) for name in ("extract.py", "similar.py", "push.py")] + [areas])
    if stored(URL) == mark:
        print("notes unchanged, nothing uploaded", flush=True)
        return
    doc = subprocess.run(
        [sys.executable, os.path.join(HERE, "extract.py"), ROOT, "--text"],
        check=True, stdout=subprocess.PIPE,
    ).stdout
    request = urllib.request.Request(URL, data=doc, method="PUT",
                                     headers={"Content-Type": "application/json", "X-Fingerprint": mark})
    with urllib.request.urlopen(request, timeout=60) as response:
        print("uploaded %d bytes, HTTP %d" % (len(doc), response.status), flush=True)


if __name__ == "__main__":
    main()
