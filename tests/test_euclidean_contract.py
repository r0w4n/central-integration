"""Consumer-side verification; active once the real canary adds the helper."""

import unittest

import app


@unittest.skipUnless(hasattr(app, "euclidean_divmod"), "The real canary has not delivered this helper.")
class EuclideanDivisionContract(unittest.TestCase):
    def test_integer_division_identity_and_nonnegative_remainder(self):
        for numerator, denominator in (
            (17, 5), (17, -5), (-17, 5), (-17, -5), (-25, -5), (0, -5),
            (2**80 + 7, -5), (-(2**80 + 7), -5),
        ):
            with self.subTest(numerator=numerator, denominator=denominator):
                quotient, remainder = app.euclidean_divmod(numerator, denominator)
                self.assertIs(type(quotient), int)
                self.assertIs(type(remainder), int)
                self.assertEqual(numerator, quotient * denominator + remainder)
                self.assertLessEqual(0, remainder)
                self.assertLess(remainder, abs(denominator))

    def test_zero_divisor_raises_value_error(self):
        with self.assertRaises(ValueError):
            app.euclidean_divmod(1, 0)
