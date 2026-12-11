import unittest
from semantic_search import passages, search


class SemanticSearchTest(unittest.TestCase):
    def test_vector_order_and_no_match(self):
        material = "heat moves through metal\n\nplants need sunlight"
        def embed(texts):
            return [[1, 0], [0.9, 0.1], [0, 1]]
        self.assertEqual(search("thermal conduction", material, embed)[0]["text"], "heat moves through metal")
        self.assertEqual(search("unrelated", material, lambda texts: [[1, 0], [0, 1], [0, 1]]), [])

    def test_input_bounds_and_invalid_model(self):
        with self.assertRaises(ValueError):
            search("", "text", lambda texts: [])
        with self.assertRaises(ValueError):
            passages("a" * 100001)
        with self.assertRaises(ValueError):
            search("query", "text", lambda texts: [[0, 0], [1, 0]])
        self.assertEqual(search("query", "", lambda texts: []), [])
        self.assertTrue(all(len(chunk) <= 280 for chunk in passages("a" * 1000)))
        with self.assertRaises(ValueError):
            passages("a\n\n" * 1001)


if __name__ == "__main__":
    unittest.main()
