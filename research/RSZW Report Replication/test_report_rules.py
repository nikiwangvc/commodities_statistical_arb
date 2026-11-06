"""Behavioral examples distinguishing PDF entry from the gold crossover rule."""
import math
import unittest
from .report_rules import reverting_entry_direction


class EntryRulesTest(unittest.TestCase):
    def test_short_while_still_outside_two(self):
        self.assertEqual(reverting_entry_direction(3.0,2.7),-1)

    def test_long_while_still_outside_minus_two(self):
        self.assertEqual(reverting_entry_direction(-3.0,-2.7),1)

    def test_no_gold_style_crossover_entry(self):
        self.assertEqual(reverting_entry_direction(2.2,1.9),0)

    def test_no_entry_while_diverging_or_flat(self):
        self.assertEqual(reverting_entry_direction(2.5,2.8),0)
        self.assertEqual(reverting_entry_direction(-2.8,-2.8),0)

    def test_no_boundary_invalid_or_cross_side_entry(self):
        for previous,current in [(3,2),(math.nan,2.8),(math.inf,2.8),(3,-2.8)]:
            self.assertEqual(reverting_entry_direction(previous,current),0)


if __name__=='__main__':
    unittest.main()
