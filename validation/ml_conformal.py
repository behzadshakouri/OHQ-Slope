"""Conformalized quantile regression (CQR) and evaluation metrics for the paper's ML/conformal contribution; see docs/ml_conformal_protocol.md."""
import math
import time
import numpy as np


def synthetic_target(params, param_order, rng):
    """Placeholder target for exercising the CQR machinery -- not a model of this project's soil or slope."""
    idx = {k: i for i, k in enumerate(param_order)}
    ksat = params[:, idx['ksat_m_day']]
    theta_sat = params[:, idx['theta_sat']]
    rain = params[:, idx['rainfall_mult']]
    h0 = params[:, idx['initial_head_m']]
    mean = 2.0 * np.log(ksat + 0.05) + 8.0 * theta_sat + 1.5 * rain - 0.3 * h0
    noise_scale = 0.3 + 0.4 * rain
    noise = rng.normal(size=len(params)) * noise_scale
    return mean + noise, noise_scale


def knn_quantile_surrogate(x_train, y_train, x_query, quantiles, k=25):
    mu = x_train.mean(axis=0)
    sd = x_train.std(axis=0) + 1e-12
    xt = (x_train - mu) / sd
    xq = (x_query - mu) / sd
    out = np.empty((len(x_query), len(quantiles)))
    for i, q in enumerate(xq):
        d2 = ((xt - q) ** 2).sum(axis=1)
        nn = np.argpartition(d2, min(k, len(d2) - 1))[:k]
        out[i] = np.quantile(y_train[nn], quantiles)
    return out


def conformalize_cqr(cal_lo, cal_hi, cal_y, alpha):
    """Split-CQR (Romano, Patterson & Candes 2019), exact finite-sample rank.

    With n calibration scores, returns the k-th smallest score for the
    one-based rank k = ceil((n+1)(1-alpha)), when k <= n. This is NOT the
    same index as passing level=k/n into numpy.quantile(method='higher'):
    that method's fractional-level indexing is based on n-1, not on the
    paper's own one-based rank, and the two disagree even for the
    distinct-score case (e.g. n=9, alpha=0.2 gives rank 8, not 9; n=125,
    alpha=0.1 gives rank 114, not 115 -- Codex phase113 review,
    Progress/113_Codex_ML_CQR_Scaffold_Review_2026-12-26).

    When k > n there is not enough calibration data to support any finite
    correction at this level: the finite-sample-exact split-CQR construction
    is then unbounded (per Romano/Patterson/Candes, the corrected interval
    is (-inf, inf), i.e. q_hat = +inf), returned explicitly rather than
    silently clipped to the largest available score (the clipped value
    understates the needed correction and is not the documented method).
    """
    n = len(cal_y)
    if n == 0:
        raise ValueError('conformalize_cqr requires at least one calibration point')
    if not (0 < alpha < 1):
        raise ValueError(f'alpha must be in (0, 1), got {alpha}')
    cal_lo = np.asarray(cal_lo, dtype=float)
    cal_hi = np.asarray(cal_hi, dtype=float)
    cal_y = np.asarray(cal_y, dtype=float)
    if not (cal_lo.shape == cal_hi.shape == cal_y.shape == (n,)):
        raise ValueError('cal_lo, cal_hi, cal_y must be equal-length 1-D arrays')
    if not (np.isfinite(cal_lo).all() and np.isfinite(cal_hi).all() and np.isfinite(cal_y).all()):
        raise ValueError('cal_lo, cal_hi, cal_y must be finite')
    if not np.all(cal_lo <= cal_hi):
        raise ValueError('cal_lo must be <= cal_hi elementwise (base quantiles out of order)')

    k = math.ceil((n + 1) * (1 - alpha))
    if k > n:
        return float('inf')
    scores = np.maximum(cal_lo - cal_y, cal_y - cal_hi)
    return float(np.sort(scores)[k - 1])


def picp(y, lo, hi):
    """Fraction of test points covered by [lo, hi].

    An inverted interval (lo > hi, which a sufficiently negative CQR
    correction can produce -- see conformalize_cqr) is empty by
    construction: (y >= lo) & (y <= hi) cannot both hold when lo > hi, so it
    is already correctly scored as non-covering with no special-casing, and
    is never dropped from the denominator (len(y) is unchanged).
    """
    return float(np.mean((y >= lo) & (y <= hi)))


def mpiw(lo, hi):
    """Mean prediction interval width.

    An inverted interval (lo > hi) is empty; its width is reported as 0,
    not a negative number. Each point's width is clipped at 0 individually,
    before averaging, so one empty interval is never masked by other wide
    positive-width intervals in the mean.
    """
    return float(np.mean(np.maximum(0.0, hi - lo)))


def interval_score(y, lo, hi, alpha):
    """Gneiting & Raftery (2007) interval score.

    Gneiting & Raftery's properness result (truthful reporting minimizes
    the expected score) is proved for ORDERED intervals (lo <= hi) only.
    The treatment below of an inverted interval -- width clipped at 0,
    miss-penalty terms computed on lo/hi exactly as given -- is a
    reasonable, explicit extension chosen for this scaffold, not itself a
    proven proper scoring rule in the inverted case (Codex review,
    Progress/116_Codex_ML_Correction_Review_2026-12-26). It is used only so
    an inverted interval is penalized as a large miss rather than silently
    scored as a tiny or negative interval; only the width term is clipped
    at 0, matching mpiw, so width and penalty stay on the same
    (non-negative) scale.
    """
    width = np.maximum(0.0, hi - lo)
    below = (2 / alpha) * np.maximum(lo - y, 0)
    above = (2 / alpha) * np.maximum(y - hi, 0)
    return float(np.mean(width + below + above))


def run_smoke_test(scenario_set, param_order, alpha=0.10, k=25, n_repeats=30):
    """Repeats the noise draw + evaluate cycle to check marginal coverage against the known synthetic target; scenario params/split stay frozen.

    This is a qualitative sanity check, not a correctness proof: it reuses
    one fixed covariate design (the scenario params and the train/
    calibration/test split) across every repeat and redraws only the
    synthetic noise, so its cross-repeat spread (picp_std / picp_sem below)
    is a conditional-design smoke test, not a theorem check over new
    designs, and understates the true design-level uncertainty a full
    redraw of params+split would show. A gap between picp_mean and
    target_coverage is reported with its standard error, not silently
    diagnosed as noise or tuned away (Codex phase113 review).
    """
    is_train = scenario_set.split == 'train'
    is_cal = scenario_set.split == 'calibration'
    is_test = scenario_set.split == 'test'
    x_train, x_cal, x_test = (scenario_set.params[m] for m in (is_train, is_cal, is_test))

    conf_picp, conf_mpiw, conf_is = [], [], []
    raw_picp, raw_mpiw, raw_is = [], [], []
    cal_query_times, test_query_times = [], []

    for rep in range(n_repeats):
        rng = np.random.default_rng(1000 + rep)
        y, _ = synthetic_target(scenario_set.params, param_order, rng)
        y_train, y_cal, y_test = y[is_train], y[is_cal], y[is_test]

        t0 = time.perf_counter()
        cal_q = knn_quantile_surrogate(x_train, y_train, x_cal, [alpha / 2, 1 - alpha / 2], k=k)
        cal_query_times.append(time.perf_counter() - t0)

        q_hat = conformalize_cqr(cal_q[:, 0], cal_q[:, 1], y_cal, alpha)

        t0 = time.perf_counter()
        test_q = knn_quantile_surrogate(x_train, y_train, x_test, [alpha / 2, 1 - alpha / 2], k=k)
        test_query_times.append(time.perf_counter() - t0)

        lo, hi = test_q[:, 0] - q_hat, test_q[:, 1] + q_hat
        raw_lo, raw_hi = test_q[:, 0], test_q[:, 1]

        conf_picp.append(picp(y_test, lo, hi)); conf_mpiw.append(mpiw(lo, hi))
        conf_is.append(interval_score(y_test, lo, hi, alpha))
        raw_picp.append(picp(y_test, raw_lo, raw_hi)); raw_mpiw.append(mpiw(raw_lo, raw_hi))
        raw_is.append(interval_score(y_test, raw_lo, raw_hi, alpha))

    conf_picp_std = float(np.std(conf_picp))
    raw_picp_std = float(np.std(raw_picp))
    return dict(
        alpha=alpha, n_repeats=n_repeats,
        n_train=int(is_train.sum()), n_cal=int(is_cal.sum()), n_test=int(is_test.sum()),
        conformalized=dict(
            picp_mean=float(np.mean(conf_picp)), picp_std=conf_picp_std,
            picp_sem_same_design_repeats_only=conf_picp_std / math.sqrt(n_repeats),
            mpiw_mean=float(np.mean(conf_mpiw)), interval_score_mean=float(np.mean(conf_is))),
        uncalibrated=dict(
            picp_mean=float(np.mean(raw_picp)), picp_std=raw_picp_std,
            picp_sem_same_design_repeats_only=raw_picp_std / math.sqrt(n_repeats),
            mpiw_mean=float(np.mean(raw_mpiw)), interval_score_mean=float(np.mean(raw_is))),
        target_coverage=1 - alpha,
        # KNN is a lazy learner: there is no separate model-fit step, so
        # these time the calibration-/test-set quantile QUERY cost only,
        # never a "fit" (Codex phase113 review).
        calibration_query_seconds_mean=float(np.mean(cal_query_times)),
        test_query_seconds_per_batch_mean=float(np.mean(test_query_times)),
    )
