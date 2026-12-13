import unittest

import app


class ApplicationTests(unittest.TestCase):
    def test_add(self):
        self.assertEqual(app.add(2, 3), 5)

    def test_subtract(self):
        self.assertEqual(app.subtract(5, 3), 2)

    def test_power_positive_exponent(self):
        self.assertEqual(app.power(2, 3), 8)

    def test_power_zero_exponent(self):
        self.assertEqual(app.power(5, 0), 1)

    def test_power_negative_exponent(self):
        self.assertEqual(app.power(2, -2), 0.25)

    def test_classify(self):
        self.assertEqual(app.classify(0), "zero")
        self.assertEqual(app.classify(7), "positive")
        self.assertEqual(app.classify(-2), "negative")


if __name__ == "__main__":
    unittest.main()
