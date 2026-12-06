"""Tests for extract.py. Run: python3 -m unittest discover -s tests"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import extract  # noqa: E402
from similar import FLOOR as similar_floor  # noqa: E402


def day(text):
    return time.mktime(time.strptime(text + " 12:00", "%Y-%m-%d %H:%M"))


class Memory:
    """A temporary folder of made-up notes with chosen change dates."""

    def __init__(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = self.dir.name

    def note(self, path, changed, body, front=""):
        full = os.path.join(self.root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        title = os.path.basename(path)[:-3]
        with open(full, "w", encoding="utf-8") as f:
            f.write("---\ntitle: %s\ntype: note\ntags:\n- a\n%s---\n\n# %s\n\n%s\n" % (title, front, title, body))
        os.utime(full, (day(changed), day(changed)))

    def build(self, **kw):
        return {n["title"]: n for n in extract.build(self.root, **kw)["notes"]}


class DeriveTest(unittest.TestCase):
    def setUp(self):
        m = self.m = Memory()
        m.note("projects/x/Old.md", "2026-09-19", "Started 2026-09-19. Links to [[Hub]].")
        m.note("projects/x/Hub.md", "2026-10-01", "No links here. Mentions 1999-01-01 and 2026-09-25.")
        m.note("projects/x/Todo.md", "2026-10-02", "- [todo] do it #x\n- relates_to [[Hub]]")
        m.note("projects/y/Fresh.md", "2026-12-01", "Written 2026-11-20, see [[Missing note]].",
               front="confirmed_at: '2026-11-15'\n")
        m.note("projects/y/Edge.md", "2026-11-01", "Exactly thirty days before the newest change.")
        m.note("projects/y/Self.md", "2026-10-03", "Links only to itself: [[Self]]. Future date 2027-01-01.")
        self.n = m.build()

    def tearDown(self):
        self.m.dir.cleanup()

    def test_state(self):
        self.assertEqual(self.n["Fresh"]["state"], "active")
        self.assertEqual(self.n["Edge"]["state"], "active", "30 days from the newest change still counts")
        self.assertEqual(self.n["Todo"]["state"], "active", "an open todo keeps an old note active")
        self.assertEqual(self.n["Old"]["state"], "dormant")
        self.assertEqual(self.n["Hub"]["state"], "dormant")

    def test_state_counts_from_the_newest_note_not_from_today(self):
        # Every note is years old, yet the newest ones are active.
        m = Memory()
        m.note("a/One.md", "2020-01-01", "x")
        m.note("a/Two.md", "2020-03-01", "x")
        n = m.build()
        self.assertEqual((n["One"]["state"], n["Two"]["state"]), ("dormant", "active"))
        m.dir.cleanup()

    def test_unref(self):
        self.assertFalse(self.n["Hub"]["unref"], "two notes link to it")
        self.assertTrue(self.n["Old"]["unref"])
        self.assertTrue(self.n["Fresh"]["unref"], "a link to a missing note makes nothing referenced")
        self.assertTrue(self.n["Self"]["unref"], "a link to itself does not count")

    def test_first(self):
        self.assertEqual(self.n["Old"]["first"], "2026-09-19")
        self.assertEqual(self.n["Hub"]["first"], "2026-09-25", "a date before the memory began is ignored")
        self.assertEqual(self.n["Fresh"]["first"], "2026-11-15", "frontmatter dates count")
        self.assertEqual(self.n["Edge"]["first"], "2026-11-01", "no date in the note: the latest change")
        self.assertEqual(self.n["Self"]["first"], "2026-10-03", "a date after the latest change is ignored")
        for note in self.n.values():
            self.assertLessEqual(note["first"], note["updated"])
            self.assertNotIn("_dates", note)

    def test_sim_points_at_alike_notes_by_index_and_drops_the_key_text(self):
        m = Memory()
        m.note("a/Pump one.md", "2026-10-01", "Heat pump service and filter change.")
        m.note("a/Pump two.md", "2026-10-02", "Heat pump service and filter change.")
        for i in range(30):
            m.note("b/Other%d.md" % i, "2026-10-03", "word%da word%db" % (i, i))
        notes = extract.build(m.root)["notes"]
        index = {n["title"]: i for i, n in enumerate(notes)}
        one, two = notes[index["Pump one"]], notes[index["Pump two"]]
        self.assertEqual([j for j, _ in one["sim"]], [index["Pump two"]])
        self.assertEqual([j for j, _ in two["sim"]], [index["Pump one"]])
        self.assertGreaterEqual(one["sim"][0][1], similar_floor)
        self.assertEqual(notes[index["Other3"]]["sim"], [])
        for n in notes:
            self.assertNotIn("_key", n)
        m.dir.cleanup()

    def test_empty_memory(self):
        m = Memory()
        self.assertEqual(extract.build(m.root)["notes"], [])
        m.dir.cleanup()


class CommandLineTest(unittest.TestCase):
    def test_text_only_with_flag_and_areas_from_file(self):
        m = Memory()
        m.note("projects/x/One.md", "2026-10-01", "secret body words")
        areas = os.path.join(m.root, "areas.json")
        with open(areas, "w") as f:
            json.dump({"x": "Nice name"}, f)
        script = os.path.join(os.path.dirname(HERE), "extract.py")
        env = dict(os.environ, GRAPH_AREAS_FILE=areas)
        plain = json.loads(subprocess.run([sys.executable, script, m.root], check=True, capture_output=True, env=env).stdout)
        text = json.loads(subprocess.run([sys.executable, script, m.root, "--text"], check=True, capture_output=True, env=env).stdout)
        self.assertNotIn("text", plain["notes"][0])
        self.assertIn("secret body words", text["notes"][0]["text"])
        self.assertEqual(plain["areas"], {"x": "Nice name"})
        self.assertEqual(plain["notes"][0]["links"], [])
        m.dir.cleanup()


class SimilarListTest(unittest.TestCase):
    """extract.py --similar: groups of much alike notes."""

    def setUp(self):
        m = self.m = Memory()
        same = "Heat pump service and filter change."
        m.note("projects/x/Pump one.md", "2026-11-20", same)          # active
        m.note("projects/x/Pump two.md", "2026-09-01", same)          # dormant, same category
        m.note("projects/x/Cable a.md", "2026-09-02", "Fibre cable drawn through the attic.")
        m.note("projects/x/Cable b.md", "2026-09-03", "Fibre cable drawn through the attic.")
        m.note("projects/y/Solar a.md", "2026-12-01", "Started 2026-09-05. Solar panel inverter fault log.")
        m.note("projects/z/Solar b.md", "2026-09-10", "Solar panel inverter fault log.")
        m.note("projects/y/Roof a.md", "2026-12-01", "Roof gutter cleaning plan.")
        m.note("projects/z/Roof b.md", "2026-09-10", "Roof gutter cleaning plan.")
        for i in range(40):
            m.note("other/Other%d.md" % i, "2026-09-15", "word%da word%db" % (i, i))
        self.notes = extract.build(m.root, with_text=True)["notes"]

    def tearDown(self):
        self.m.dir.cleanup()

    def groups(self, **kw):
        return {g["members"][0]["title"][:-2].strip(): g for g in extract.similar_groups(self.notes, 0.5, **kw)}

    def test_labels(self):
        g = self.groups(dormant=True)
        self.assertEqual(g["Pump o"]["label"], "duplicates", "one category")
        self.assertEqual(g["Solar"]["label"], "related", "two categories whose time spans overlap")
        self.assertEqual(g["Roof"]["label"], "alike", "two categories worked on at different times")

    def test_groups_without_an_active_note_only_on_request(self):
        self.assertNotIn("Cable", self.groups())
        self.assertIn("Cable", self.groups(dormant=True))

    def test_active_member_first_and_fields(self):
        g = self.groups()["Pump o"]
        self.assertEqual([m["title"] for m in g["members"]], ["Pump one", "Pump two"])
        self.assertEqual((g["size"], g["members"][0]["state"], g["members"][0]["category"]), (2, "active", "x"))
        self.assertGreaterEqual(g["low"], 0.5)
        self.assertLessEqual(g["low"], g["high"])

    def test_text_shows_five_members_unless_asked(self):
        found = [{"size": 7, "low": 0.81, "high": 0.9, "label": "duplicates", "members": [
            {"title": "T%d" % i, "path": "a/T%d.md" % i, "state": "dormant", "updated": "2026-01-01"} for i in range(7)]}]
        short = extract.similar_text(found, 0.8)
        self.assertIn("7 anteckningar, likhet 81–90 %: troliga dubbletter", short)
        self.assertIn("T4", short)
        self.assertNotIn("T5", short)
        self.assertIn("och 2 till", short)
        self.assertIn("T6", extract.similar_text(found, 0.8, every=True))
        self.assertIn("Inga grupper", extract.similar_text([], 0.8))

    def test_command_line_reads_folder_and_graph_json(self):
        script = os.path.join(os.path.dirname(HERE), "extract.py")

        def run(*args):
            return subprocess.run([sys.executable, script] + list(args), capture_output=True, text=True)

        text = run(self.m.root, "--similar", "--threshold=0.5").stdout
        self.assertIn("Pump one", text)
        self.assertNotIn("Cable", text)
        from_folder = json.loads(run(self.m.root, "--similar", "--threshold=0.5", "--dormant", "--json").stdout)
        self.assertEqual(from_folder["threshold"], 0.5)
        self.assertEqual(len(from_folder["groups"]), 4)
        graph = os.path.join(self.m.root, "graph.json")
        with open(graph, "w") as f:
            f.write(run(self.m.root, "--text").stdout)
        from_file = json.loads(run(graph, "--similar", "--threshold=0.5", "--dormant", "--json").stdout)
        self.assertEqual(from_file["groups"], from_folder["groups"])
        self.assertIn("likhet 100 %: troliga dubbletter", run(self.m.root, "--similar").stdout, "default threshold 0.8")
        self.assertEqual(run(self.m.root, "--similar", "--threshold=1.01").stdout.strip(), "Inga grupper med likhet minst 101 %.")
        with open(graph, "w") as f:
            f.write(run(self.m.root).stdout)
        refused = run(graph, "--similar")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("--text", refused.stderr)


if __name__ == "__main__":
    unittest.main()
