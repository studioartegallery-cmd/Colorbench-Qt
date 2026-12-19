# rev 1.0
"""
colorbench/core/batch.py

Prepare batch: how many grams of each paint make a batch of a chosen weight. The recipe's percentages are read as
shares by weight, so no density is involved. Without Flask or Qt.
"""

DEFAULT_GRAMS = 10.0


def batch_grams(percentages, total_grams):
    """Grams per percentage, in the same order, to 0.01 g. They are shares of the sum of the percentages (which need
    not be 100), and the rounded figures add up to the total: the hundredths left over after rounding down go to the
    largest remainders."""
    whole = sum(percentages)
    if whole <= 0 or total_grams <= 0:
        return [0.0 for _ in percentages]
    exact = [total_grams * 100 * p / whole for p in percentages]
    units = [int(x) for x in exact]
    left = round(total_grams * 100) - sum(units)
    for i in sorted(range(len(units)), key=lambda i: units[i] - exact[i])[:left]:
        units[i] += 1
    return [u / 100 for u in units]
