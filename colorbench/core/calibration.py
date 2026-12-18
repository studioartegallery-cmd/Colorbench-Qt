# rev 1.0
"""
colorbench/core/calibration.py

Estimating how the user's own camera, paper and screen differ from the
catalog's electronic color values, so colors that have NOT been measured can
be mixed with a better guess.

Why this replaced the old single global offset
----------------------------------------------
The old model averaged (electronic - measured) over every measured color and
subtracted that one Lab offset from every unmeasured color. Built from a few
mostly-yellow tubes it moved everything the same way: pure white #FFFFFF
became #FFF8F4, neutral greys turned warm, blues shifted by several units --
colors nothing had been measured near. A single bad reading (a Yellow Oxide
that measured identical to Primary Yellow) also pulled every color.

The model now
-------------
* Every measured color is a sample: where it sits (its electronic Lab) and how
  the measurement differed (measured - electronic).
* Samples whose difference disagrees wildly with the rest are rejected as
  outliers (robust median / MAD), not averaged in.
* A color is corrected by the samples NEAR it only: each sample is weighted by
  a Gaussian of its Lab distance to the color, and the total is shrunk toward
  zero (a regularizer), so a color far from every measured one is left alone
  rather than extrapolated, and one lone nearby sample counts for less than
  several agreeing ones.

Everything here is pure: tuples in, tuples out. The caller reads the database
and turns hex into Lab.
"""
import math
from statistics import median

# At least this many accepted samples before any correction is applied.
MIN_SAMPLES = 5
# Lab distance (delta E 1976) over which a sample's influence fades (Gaussian).
SIGMA = 20.0
# Shrinkage: with total sample weight W the correction is W / (W + LAMBDA)
# of the weighted average -- 1 lone sample at distance 0 gives 2/3, 3 agreeing
# ones give 6/7.
LAMBDA = 0.5
# A sample is an outlier if its difference vector is further than this (or
# 3 robust standard deviations) from the median difference.
OUTLIER_MIN_DISTANCE = 12.0
OUTLIER_SIGMAS = 3.0
_MAD_TO_SIGMA = 1.4826


def _distance(p, q):
    return math.sqrt((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2)


def _finite(values):
    return all(isinstance(v, (int, float)) and math.isfinite(v) for v in values)


def build_model(samples):
    """samples: iterable of (electronic_lab, measured_lab), each (L, a, b).

    Returns {"active", "count", "rejected", "offset", "samples"}:
      count    accepted samples
      rejected samples dropped as outliers or non-finite
      offset   the robust median of (electronic - measured), the old model's
               sign convention, kept for display only
      samples  [(electronic_lab, delta)] actually used, delta = measured -
               electronic
    """
    usable = []
    dropped = 0
    for electronic, measured in samples:
        if not (_finite(electronic) and _finite(measured)):
            dropped += 1
            continue
        delta = tuple(m - e for e, m in zip(electronic, measured))
        usable.append((tuple(electronic), delta))

    accepted = usable
    if len(usable) >= 3:
        med = tuple(median(d[i] for _, d in usable) for i in range(3))
        residuals = [_distance(d, med) for _, d in usable]
        sigma = _MAD_TO_SIGMA * median(residuals)
        limit = max(OUTLIER_MIN_DISTANCE, OUTLIER_SIGMAS * sigma)
        accepted = [s for s, r in zip(usable, residuals) if r <= limit]
        dropped += len(usable) - len(accepted)

    if accepted:
        offset = tuple(-median(d[i] for _, d in accepted) for i in range(3))
    else:
        offset = (0.0, 0.0, 0.0)
    return {
        "active": len(accepted) >= MIN_SAMPLES,
        "count": len(accepted),
        "rejected": dropped,
        "offset": offset,
        "samples": accepted,
    }


def local_correction(model, lab):
    """The (dL, da, db) to ADD to an unmeasured color's electronic Lab."""
    if not model or not model.get("active") or not _finite(lab):
        return (0.0, 0.0, 0.0)
    total = 0.0
    acc = [0.0, 0.0, 0.0]
    for electronic, delta in model["samples"]:
        d = _distance(lab, electronic)
        w = math.exp(-((d / SIGMA) ** 2))
        total += w
        for i in range(3):
            acc[i] += w * delta[i]
    if total <= 1e-12:
        return (0.0, 0.0, 0.0)
    scale = 1.0 / (total + LAMBDA)
    return (acc[0] * scale, acc[1] * scale, acc[2] * scale)


def correct_lab(model, lab):
    """An unmeasured color's estimated measured Lab."""
    dL, da, db = local_correction(model, lab)
    return (lab[0] + dL, lab[1] + da, lab[2] + db)
