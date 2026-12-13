import unittest

import app


class ApplicationTests(unittest.TestCase):
    def test_add(self):
        self.assertEqual(app.add(2, 3), 5)

    def test_subtract_positive_result(self):
        self.assertEqual(app.subtract(5, 3), 2)

    def test_subtract_negative_result(self):
        self.assertEqual(app.subtract(3, 5), -2)

    def test_subtract_zero_result(self):
        self.assertEqual(app.subtract(4, 4), 0)

    def test_classify(self):
        self.assertEqual(app.classify(0), "zero")
        self.assertEqual(app.classify(7), "positive")
        self.assertEqual(app.classify(-2), "negative")


if __name__ == "__main__":
    unittest.main()
