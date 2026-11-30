"""Two-noisy-instruments line fit and fixed-seed bootstrap percentile limits."""
import numpy as np

from core.errors import DomainError


def fit(xs, ys, ratio):
    dx, dy = xs - xs.mean(), ys - ys.mean()
    xx, yy, xy = float(np.mean(dx * dx)), float(np.mean(dy * dy)), float(np.mean(dx * dy))
    if xx < 1e-9 or xy <= 1e-9:
        raise ValueError("Pair samples have no usable rising relation")
    term = yy - ratio * xx
    beta = (term + np.sqrt(term ** 2 + 4 * ratio * xy ** 2)) / (2 * xy)
    return float(ys.mean() - beta * xs.mean()), float(beta)


def estimate(raw, rows, ratio):
    xs = np.array([r["test_ratio"] for r in rows], dtype=float)
    ys = np.array([r["standard_ratio"] for r in rows], dtype=float)
    if len(xs) < 20 or np.ptp(xs) < .05 or not xs.min() <= raw <= xs.max():
        raise DomainError(409, "Probe calibration lacks support across the actual residual")
    try:
        alpha, beta = fit(xs, ys, ratio)
    except ValueError:
        raise DomainError(409, "Calibration pairs are not positively associated") from None
    rng = np.random.default_rng(311)
    predictions = []
    for trial in rng.integers(len(xs), size=(160, len(xs))):
        try:
            a, b = fit(xs[trial], ys[trial], ratio)
        except ValueError:
            continue
        predictions.append(a + b * raw)
    if len(predictions) < 135:
        raise DomainError(409, "Too few viable paired bootstrap calibrations")
    bounds = np.quantile(predictions, (.05, .95))
    return {"corrected_residual": round(alpha + beta * raw, 6),
            "lower": round(float(bounds[0]), 6), "upper": round(float(bounds[1]), 6),
            "slope": round(beta, 6), "sample_count": len(xs), "bootstrap_count": len(predictions)}
