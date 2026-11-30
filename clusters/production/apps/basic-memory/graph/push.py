"""Run extract.py over the memory volume and upload the result to the graph server."""
import os
import subprocess
import sys
import urllib.request

ROOT = os.environ.get("MEMORY_ROOT", "/data/memory")
URL = os.environ.get("UPLOAD_URL", "http://basic-memory-graph-upload:8081/graph.json")
HERE = os.path.dirname(os.path.abspath(__file__))

doc = subprocess.run(
    [sys.executable, os.path.join(HERE, "extract.py"), ROOT, "--text"],
    check=True, stdout=subprocess.PIPE,
).stdout
request = urllib.request.Request(URL, data=doc, method="PUT",
                                 headers={"Content-Type": "application/json"})
with urllib.request.urlopen(request, timeout=60) as response:
    print("uploaded %d bytes, HTTP %d" % (len(doc), response.status), flush=True)
