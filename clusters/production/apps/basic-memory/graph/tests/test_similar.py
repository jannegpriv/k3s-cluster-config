"""Tests for similar.py. Run: python3 -m unittest discover -s tests"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import similar  # noqa: E402


def filler(n):
    """Texts that share no word with anything else, to give the other words a low share."""
    return ["unik%dalfa unik%dbeta" % (i, i) for i in range(n)]


class TokensTest(unittest.TestCase):
    def test_identifier_is_kept_whole_and_split_at_capitals(self):
        self.assertEqual(similar.tokens("VäderKollen"), ["väderkollen", "väder", "kollen"])
        self.assertEqual(similar.tokens("basic_memory"), ["basic_memory", "basic", "memory"])
        self.assertEqual(similar.tokens("openHAB"), ["openhab", "open", "hab"])

    def test_plain_word_is_not_doubled(self):
        self.assertEqual(similar.tokens("Router router"), ["router", "router"])

    def test_common_words_numbers_and_single_letters_are_dropped(self):
        self.assertEqual(similar.tokens("och det är en router från 2026-11-30 i x"), ["router"])

    def test_swedish_letters_stay_inside_words(self):
        self.assertEqual(similar.tokens("värmepump, Åkersberga!"), ["värmepump", "åkersberga"])


class KeyTextTest(unittest.TestCase):
    def test_title_tags_and_first_paragraph(self):
        body = "\n# Heading\n\nFirst paragraph\nsecond line.\n\n## Section\n\nLater text.\n"
        self.assertEqual(similar.key_text("Title", ["a", "b"], body), "Title\na b\nFirst paragraph second line.")

    def test_no_paragraph(self):
        self.assertEqual(similar.key_text("Title", [], "# Only a heading\n"), "Title\n\n")


class VectorsTest(unittest.TestCase):
    def test_weights_follow_the_formula_and_are_normalised(self):
        vecs, df = similar.vectors(["pump pump pump tank", "pump tank tank", "garden", "garden pump"])
        self.assertEqual(df["pump"], 3)
        raw = {"pump": (1 + math.log(3)) * math.log(4 / 3), "tank": (1 + math.log(1)) * math.log(4 / 2)}
        norm = math.sqrt(sum(x * x for x in raw.values()))
        self.assertAlmostEqual(vecs[0]["pump"], raw["pump"] / norm)
        self.assertAlmostEqual(vecs[0]["tank"], raw["tank"] / norm)
        for v in vecs:
            self.assertAlmostEqual(sum(x * x for x in v.values()), 1.0)

    def test_word_in_a_single_text_is_dropped(self):
        vecs, _ = similar.vectors(["pump lonely", "pump tank", "tank"])
        self.assertNotIn("lonely", vecs[0])

    def test_text_without_shared_words_gets_an_empty_vector(self):
        vecs, _ = similar.vectors(["alone here", "pump tank", "pump tank"])
        self.assertEqual(vecs[0], {})


class NeighboursTest(unittest.TestCase):
    def test_same_words_are_fully_alike_and_no_shared_word_is_no_neighbour(self):
        nb = similar.neighbours(["heat pump service", "heat pump service", "garden fence paint", "garden fence paint"] + filler(40))
        self.assertEqual(nb[0], [[1, 1.0]])
        self.assertEqual(nb[2], [[3, 1.0]])
        self.assertEqual(nb[10], [])

    def test_likeness_is_symmetric_and_between_floor_and_one(self):
        texts = ["heat pump service filter", "heat pump filter", "pump filter garden", "garden fence"] + filler(40)
        nb = similar.neighbours(texts, floor=0.05)
        for i, row in enumerate(nb):
            for j, s in row:
                self.assertTrue(0.05 <= s <= 1.0)
                self.assertIn([i, s], nb[j])
                self.assertNotEqual(i, j)

    def test_word_in_more_than_a_tenth_of_the_texts_does_not_count(self):
        # "common" is in 6 of 40 texts (15 %), "rare" in 2 (5 %).
        texts = ["common rare", "common rare"] + ["common extra%d" % i for i in range(4)] + filler(34)
        nb = similar.neighbours(texts, floor=0.0)
        self.assertEqual([j for j, _ in nb[0]], [1], "only the rare word makes neighbours")
        self.assertLess(nb[0][0][1], 1.0, "the common word still counts in the length of the vector")
        self.assertEqual(nb[2], [])

    def test_floor_and_top(self):
        texts = ["zeta kappa"] * 20 + filler(200)
        nb = similar.neighbours(texts)
        self.assertEqual(len(nb[0]), similar.TOP)
        self.assertEqual(similar.neighbours(["zeta kappa", "zeta kappa"] + filler(40), floor=1.01)[0], [])

    def test_on_equal_likeness_an_active_note_comes_first(self):
        texts = ["zeta kappa"] * 4 + filler(40)
        active = [False, False, False, True] + [False] * 40
        self.assertEqual([j for j, _ in similar.neighbours(texts, active)[0]], [3, 1, 2])

    def test_empty_and_single(self):
        self.assertEqual(similar.neighbours([]), [])
        self.assertEqual(similar.neighbours(["one text"]), [[]])


class GroupsTest(unittest.TestCase):
    def test_a_chain_of_alike_texts_is_one_group(self):
        # A is alike B and B is alike C; A and C share less, yet all three are one group.
        texts = ["alfa beta gamma", "alfa beta gamma delta", "beta gamma delta epsilon", "zeta eta"] + filler(60)
        found = similar.groups(texts, threshold=0.5)
        self.assertEqual([g["members"] for g in found], [[0, 1, 2]])
        self.assertLess(found[0]["low"], found[0]["high"])
        self.assertLessEqual(found[0]["high"], 1.0)

    def test_threshold_and_order(self):
        texts = ["rho sigma", "rho sigma", "tau upsilon phi", "tau upsilon phi", "tau upsilon phi"] + filler(60)
        found = similar.groups(texts)
        self.assertEqual([g["members"] for g in found], [[2, 3, 4], [0, 1]], "largest group first")
        self.assertEqual((found[1]["low"], found[1]["high"]), (1.0, 1.0))
        self.assertEqual(similar.groups(texts, threshold=1.01), [])

    def test_no_group_of_one(self):
        self.assertEqual(similar.groups(filler(10)), [])


if __name__ == "__main__":
    unittest.main()
