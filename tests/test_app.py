import unittest

import app


class ApplicationTests(unittest.TestCase):
    def test_add(self):
        self.assertEqual(app.add(2, 3), 5)

    def test_subtract(self):
        self.assertEqual(app.subtract(5, 3), 2)

    def test_floor_divide_positive(self):
        self.assertEqual(app.floor_divide(7, 2), 3)

    def test_floor_divide_negative(self):
        self.assertEqual(app.floor_divide(-7, 2), -4)

    def test_floor_divide_by_zero(self):
        with self.assertRaises(ValueError):
            app.floor_divide(1, 0)

    def test_power_positive_exponent(self):
        self.assertEqual(app.power(2, 3), 8)

    def test_power_zero_exponent(self):
        self.assertEqual(app.power(5, 0), 1)

    def test_power_negative_exponent(self):
        self.assertEqual(app.power(2, -2), 0.25)

    def test_square_zero(self):
        self.assertEqual(app.square(0), 0)

    def test_square_positive(self):
        self.assertEqual(app.square(4), 16)

    def test_square_negative(self):
        self.assertEqual(app.square(-3), 9)

    def test_classify(self):
        self.assertEqual(app.classify(0), "zero")
        self.assertEqual(app.classify(7), "positive")
        self.assertEqual(app.classify(-2), "negative")


if __name__ == "__main__":
    unittest.main()
