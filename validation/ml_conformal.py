"""Conformalized quantile regression (CQR) and evaluation metrics for the paper's ML/conformal contribution; see docs/ml_conformal_protocol.md."""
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
    """Split-CQR (Romano, Patterson & Candes 2019)."""
    n = len(cal_y)
    scores = np.maximum(cal_lo - cal_y, cal_y - cal_hi)
    level = min(1.0, np.ceil((n + 1) * (1 - alpha)) / n)
    return np.quantile(scores, level, method='higher')


def picp(y, lo, hi):
    return float(np.mean((y >= lo) & (y <= hi)))


def mpiw(lo, hi):
    return float(np.mean(hi - lo))


def interval_score(y, lo, hi, alpha):
    """Gneiting & Raftery (2007)."""
    width = hi - lo
    below = (2 / alpha) * np.maximum(lo - y, 0)
    above = (2 / alpha) * np.maximum(y - hi, 0)
    return float(np.mean(width + below + above))


def run_smoke_test(scenario_set, param_order, alpha=0.10, k=25, n_repeats=30):
    """Repeats the noise draw + fit + evaluate cycle to check marginal coverage against the known synthetic target; scenario params/split stay frozen."""
    is_train = scenario_set.split == 'train'
    is_cal = scenario_set.split == 'calibration'
    is_test = scenario_set.split == 'test'
    x_train, x_cal, x_test = (scenario_set.params[m] for m in (is_train, is_cal, is_test))

    conf_picp, conf_mpiw, conf_is = [], [], []
    raw_picp, raw_mpiw, raw_is = [], [], []
    fit_times, predict_times = [], []

    for rep in range(n_repeats):
        rng = np.random.default_rng(1000 + rep)
        y, _ = synthetic_target(scenario_set.params, param_order, rng)
        y_train, y_cal, y_test = y[is_train], y[is_cal], y[is_test]

        t0 = time.perf_counter()
        cal_q = knn_quantile_surrogate(x_train, y_train, x_cal, [alpha / 2, 1 - alpha / 2], k=k)
        fit_times.append(time.perf_counter() - t0)

        q_hat = conformalize_cqr(cal_q[:, 0], cal_q[:, 1], y_cal, alpha)

        t0 = time.perf_counter()
        test_q = knn_quantile_surrogate(x_train, y_train, x_test, [alpha / 2, 1 - alpha / 2], k=k)
        predict_times.append(time.perf_counter() - t0)

        lo, hi = test_q[:, 0] - q_hat, test_q[:, 1] + q_hat
        raw_lo, raw_hi = test_q[:, 0], test_q[:, 1]

        conf_picp.append(picp(y_test, lo, hi)); conf_mpiw.append(mpiw(lo, hi))
        conf_is.append(interval_score(y_test, lo, hi, alpha))
        raw_picp.append(picp(y_test, raw_lo, raw_hi)); raw_mpiw.append(mpiw(raw_lo, raw_hi))
        raw_is.append(interval_score(y_test, raw_lo, raw_hi, alpha))

    return dict(
        alpha=alpha, n_repeats=n_repeats,
        n_train=int(is_train.sum()), n_cal=int(is_cal.sum()), n_test=int(is_test.sum()),
        conformalized=dict(
            picp_mean=float(np.mean(conf_picp)), picp_std=float(np.std(conf_picp)),
            mpiw_mean=float(np.mean(conf_mpiw)), interval_score_mean=float(np.mean(conf_is))),
        uncalibrated=dict(
            picp_mean=float(np.mean(raw_picp)), picp_std=float(np.std(raw_picp)),
            mpiw_mean=float(np.mean(raw_mpiw)), interval_score_mean=float(np.mean(raw_is))),
        target_coverage=1 - alpha,
        surrogate_fit_seconds_mean=float(np.mean(fit_times)),
        surrogate_predict_seconds_per_batch_mean=float(np.mean(predict_times)),
    )
