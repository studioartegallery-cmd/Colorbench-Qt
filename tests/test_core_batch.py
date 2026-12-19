# rev 1.0
"""colorbench.core.batch: the grams of each paint for a batch."""
import unittest

from colorbench.core.batch import batch_grams


class BatchGramsTests(unittest.TestCase):
    def test_each_paint_gets_its_share_of_the_batch(self):
        self.assertEqual(batch_grams([70, 30], 10), [7.0, 3.0])
        self.assertEqual(batch_grams([70, 30], 5), [3.5, 1.5])

    def test_percentages_need_not_add_up_to_100(self):
        self.assertEqual(batch_grams([30, 20, 10], 12), [6.0, 4.0, 2.0])
        self.assertEqual(batch_grams([140, 60], 10), [7.0, 3.0])

    def test_rounded_grams_add_up_to_the_batch(self):
        grams = batch_grams([1, 1, 1], 10)
        self.assertEqual(sorted(grams), [3.33, 3.33, 3.34])
        self.assertEqual(round(sum(grams), 2), 10.0)

    def test_nothing_to_weigh(self):
        self.assertEqual(batch_grams([0, 0], 10), [0.0, 0.0])
        self.assertEqual(batch_grams([], 10), [])


if __name__ == "__main__":
    unittest.main()
