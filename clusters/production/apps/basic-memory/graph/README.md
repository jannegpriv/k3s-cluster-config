# Memory graph

A 3D view of the Basic Memory notes at `https://minne.k3s.nu`: one node per
note, links between notes, statistics, and full-text search. Read-only. It does
not touch the Basic Memory deployment or its data.

## Parts

| Part | What it does |
|---|---|
| `basic-memory-graph` (Deployment) | Serves `index.html` and the latest `graph.json` (`serve.py`, Python standard library). Keeps the data in memory only. |
| `basic-memory-graph-generator` (CronJob, every 10 minutes) | Mounts the memory volume read-only, runs `extract.py --text` and uploads the result with `push.py`. Does nothing when the notes are unchanged (see below). |
| `basic-memory-graph-areas` (SOPS secret) | Display names for the folders, as `areas.json`. Encrypted because the names describe private matters. Optional. |
| `ingress.yaml` | Certificate, Authelia forward-auth middleware and the IngressRoute. |

The generator is a short job and not a long-running pod on purpose. The memory
volume is `ReadWriteOnce`; a pod that kept it mounted could stop Basic Memory
from starting on another node. The job follows the Basic Memory pod with
`podAffinity`, like the backup job, and exits after a few seconds.

## What the page shows

- **Dela upp efter / Staplar visar / Nodstorlek:** what the colours, the bars
  and the node sizes stand for. A click on a bar hides or shows that group.
- **Status:** `Aktiv` (an open `[todo]`, or changed within 30 days of the newest
  change in the memory), `Vilande` (the rest) and `Orefererad` (no other note
  links to it).
- **Period:** notes changed, or first dated, within 1, 7, 30 or 90 days of the
  newest change.
- **Layout:** `Efter länkar`, or `Efter innehåll`, which pulls notes with alike
  content together. Likeness is counted on words (TF-IDF and cosine over
  title, tags and first paragraph, `similar.py`), not by a language model.
- **Search:** every term must match; hits are listed by note type and then by
  number of matches.
- A pulsing ring marks notes changed within 3 days of the newest change.
- The `?` buttons explain each control in the page itself.

`extract.py` derives the fields behind this (`state`, `unref`, `first`, `sim`)
on every run; the note files are never changed.

## Unchanged notes are not uploaded again

`push.py` makes a fingerprint from the number of note files, their newest
change time and total size, and the content of the scripts and the area names.
The server keeps the fingerprint of its data (`GET /fingerprint` on the upload
port). When they are equal the job stops there, so `generated` in the data
changes only when the notes or the code did, and the page rebuilds its graph
only then.

## Finding duplicates

```bash
# Groups of notes that are at least 80 % alike, from the notes folder or a graph.json made with --text
python3 extract.py /path/to/markdown --similar
python3 extract.py graph.json --similar --threshold=0.5 --members --dormant --json
```

Each group is labelled `troliga dubbletter` (all in one area), `möjligen
relaterade` (several areas whose time spans overlap) or `bara lika`.
`--members` shows every member, `--dormant` also groups without an active note.

## What is exposed

`graph.json` holds the full text of every note, so that the page can search it.
Nothing of it is in Git. Access goes through Authelia (`*.k3s.nu` is
`two_factor`). The NetworkPolicy lets only Traefik reach the page port (8080)
and only the generator reach the upload port (8081); the generator itself may
only talk to the graph server and DNS.

## Reaching it

`minne.k3s.nu` points at the cluster's Tailscale address, so it is reachable
only from the tailnet. Authelia redirects to
`https://auth.k3s.nu` for the login.

## Operating

```bash
# Generate now instead of waiting for the next run
kubectl -n basic-memory create job --from=cronjob/basic-memory-graph-generator graph-now

# When the data was generated
kubectl -n basic-memory logs deploy/basic-memory-graph --tail=5
```

After a restart of the server the page shows "Kunde inte läsa graph.json"
until the generator has run again (at most 10 minutes).

To change a display name, decrypt `areas.secret.sops.yaml` in the cluster,
edit `areas.json` (folder name to display name), and encrypt it again with
`sops -e -i`.

## Tests

```bash
python3 -m unittest discover -s tests   # extract.py, similar.py, push.py, serve.py
node tests/page_test.js                 # the page, headless, with made-up notes
```

## Testing locally

```bash
PAGE_FILE=index.html READ_PORT=18080 UPLOAD_PORT=18081 python3 serve.py &
MEMORY_ROOT=/path/to/markdown UPLOAD_URL=http://localhost:18081/graph.json python3 push.py
open http://localhost:18080/
```
