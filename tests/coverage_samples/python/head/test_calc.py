import unittest

import calc


class Calc(unittest.TestCase):
    def test_add(self):
        self.assertEqual(calc.add(2, 3), 5)

    def test_divide(self):
        self.assertEqual(calc.divide(6, 3), 2)

    def test_describe_positive(self):
        self.assertEqual(calc.describe(5), "positive")

    def test_drive(self):
        self.assertTrue(calc.drive())
