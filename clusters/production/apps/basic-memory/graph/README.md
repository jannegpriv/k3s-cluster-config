# Memory graph

A 3D view of the Basic Memory notes at `https://minne.k3s.nu`: one node per
note, links between notes, statistics, and full-text search. Read-only. It does
not touch the Basic Memory deployment or its data.

## Parts

| Part | What it does |
|---|---|
| `basic-memory-graph` (Deployment) | Serves `index.html` and the latest `graph.json` (`serve.py`, Python standard library). Keeps the data in memory only. |
| `basic-memory-graph-generator` (CronJob, every 10 minutes) | Mounts the memory volume read-only, runs `extract.py --text` and uploads the result with `push.py`. |
| `basic-memory-graph-areas` (SOPS secret) | Display names for the folders, as `areas.json`. Encrypted because the names describe private matters. Optional. |
| `ingress.yaml` | Certificate, Authelia forward-auth middleware and the IngressRoute. |

The generator is a short job and not a long-running pod on purpose. The memory
volume is `ReadWriteOnce`; a pod that kept it mounted could stop Basic Memory
from starting on another node. The job follows the Basic Memory pod with
`podAffinity`, like the backup job, and exits after a few seconds.

## What is exposed

`graph.json` holds the full text of every note, so that the page can search it.
Nothing of it is in Git. Access goes through Authelia (`*.k3s.nu` is
`two_factor`). The NetworkPolicy lets only Traefik reach the page port (8080)
and only the generator reach the upload port (8081); the generator itself may
only talk to the graph server and DNS.

## Reaching it

`minne.k3s.nu` has no public DNS record. Add it to `/etc/hosts` next to
`memory.k3s.nu`, with the same address. Authelia redirects to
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

## Testing locally

```bash
PAGE_FILE=index.html READ_PORT=18080 UPLOAD_PORT=18081 python3 serve.py &
MEMORY_ROOT=/path/to/markdown UPLOAD_URL=http://localhost:18081/graph.json python3 push.py
open http://localhost:18080/
```
