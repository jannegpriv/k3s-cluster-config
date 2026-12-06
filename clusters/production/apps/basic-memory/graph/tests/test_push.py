"""Tests for push.py and the upload side of serve.py. Run: python3 -m unittest discover -s tests"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
GRAPH = os.path.dirname(HERE)
sys.path.insert(0, GRAPH)
import push  # noqa: E402


def write(path, text, changed):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    os.utime(path, (changed, changed))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FingerprintTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.dir.name, "memory")
        write(os.path.join(self.root, "a", "One.md"), "# One\n\nfirst\n", 1000)
        write(os.path.join(self.root, "a", "Two.md"), "# Two\n\nsecond\n", 2000)
        self.code = os.path.join(self.dir.name, "code.py")
        write(self.code, "x = 1\n", 1000)
        self.mark = push.fingerprint(self.root, [self.code])

    def tearDown(self):
        self.dir.cleanup()

    def again(self):
        return push.fingerprint(self.root, [self.code, "", os.path.join(self.dir.name, "missing")])

    def test_same_notes_same_fingerprint(self):
        self.assertEqual(self.again(), self.mark, "an empty or missing code file changes nothing")
        write(os.path.join(self.root, "a", "notes.txt"), "not a note", 9000)
        self.assertEqual(self.again(), self.mark, "only .md files count")

    def test_changed_note(self):
        write(os.path.join(self.root, "a", "Two.md"), "# Two\n\nsecond\n", 3000)
        self.assertNotEqual(self.again(), self.mark)

    def test_changed_older_note_of_other_size(self):
        # The newest time and the count stay; the total size tells.
        write(os.path.join(self.root, "a", "One.md"), "# One\n\nfirst and more\n", 1500)
        self.assertNotEqual(self.again(), self.mark)

    def test_added_and_removed_note(self):
        write(os.path.join(self.root, "b", "Three.md"), "# Three\n", 500)
        self.assertNotEqual(self.again(), self.mark)
        os.remove(os.path.join(self.root, "b", "Three.md"))
        self.assertEqual(self.again(), self.mark)
        os.remove(os.path.join(self.root, "a", "One.md"))
        self.assertNotEqual(self.again(), self.mark)

    def test_changed_code(self):
        write(self.code, "x = 2\n", 1000)
        self.assertNotEqual(self.again(), self.mark)


class UploadTest(unittest.TestCase):
    """push.py against a real serve.py on local ports."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.dir.name, "memory")
        write(os.path.join(self.root, "a", "One.md"), "---\ntitle: One\n---\n\n# One\n\nfirst\n", 1000)
        page = os.path.join(self.dir.name, "index.html")
        write(page, "<!doctype html>", 1000)
        self.read, self.upload = free_port(), free_port()
        self.server = self.start(page)

    def start(self, page):
        env = dict(os.environ, PAGE_FILE=page, READ_PORT=str(self.read), UPLOAD_PORT=str(self.upload))
        server = subprocess.Popen([sys.executable, os.path.join(GRAPH, "serve.py")], env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                self.get(self.upload, "/healthz")
                return server
            except OSError:
                time.sleep(0.05)
        server.kill()
        self.fail("serve.py did not start")

    def tearDown(self):
        self.server.kill()
        self.server.wait()
        self.dir.cleanup()

    def get(self, port, path):
        with urllib.request.urlopen("http://127.0.0.1:%d%s" % (port, path), timeout=5) as r:
            return r.read().decode()

    def push(self):
        env = dict(os.environ, MEMORY_ROOT=self.root, UPLOAD_URL="http://127.0.0.1:%d/graph.json" % self.upload)
        env.pop("GRAPH_AREAS_FILE", None)
        return subprocess.run([sys.executable, os.path.join(GRAPH, "push.py")], env=env, check=True,
                              capture_output=True, text=True).stdout

    def test_uploads_only_when_the_notes_changed(self):
        self.assertEqual(self.get(self.upload, "/fingerprint").strip(), "", "no data yet")
        self.assertIn("uploaded", self.push())
        mark = self.get(self.upload, "/fingerprint").strip()
        self.assertRegex(mark, "^[0-9a-f]{32}$")
        first = json.loads(self.get(self.read, "/graph.json"))
        self.assertEqual([n["title"] for n in first["notes"]], ["One"])

        self.assertIn("unchanged", self.push())
        self.assertEqual(self.get(self.upload, "/fingerprint").strip(), mark)

        write(os.path.join(self.root, "a", "Two.md"), "# Two\n", 2000)
        self.assertIn("uploaded", self.push())
        self.assertNotEqual(self.get(self.upload, "/fingerprint").strip(), mark)
        self.assertEqual(len(json.loads(self.get(self.read, "/graph.json"))["notes"]), 2)

    def test_the_fingerprint_is_not_on_the_read_port(self):
        self.push()
        with self.assertRaises(urllib.error.HTTPError):
            self.get(self.read, "/fingerprint")

    def test_uploads_again_after_a_server_restart(self):
        self.push()
        self.server.kill()
        self.server.wait()
        self.server = self.start(os.path.join(self.dir.name, "index.html"))
        self.assertIn("uploaded", self.push())

    def test_an_odd_fingerprint_header_is_not_stored(self):
        body = json.dumps({"generated": "x", "notes": []}).encode()
        request = urllib.request.Request("http://127.0.0.1:%d/graph.json" % self.upload, data=body, method="PUT",
                                         headers={"X-Fingerprint": "not hex <script>"})
        urllib.request.urlopen(request, timeout=5).close()
        self.assertEqual(self.get(self.upload, "/fingerprint").strip(), "")


if __name__ == "__main__":
    unittest.main()
