"""Pure-Python flood risk models: Weighted Baseline, Softmax Logistic Regression, and Random Forest.

All models serialize to plain JSON (no pickle) and run with zero external binary
dependencies on Python 3.12-3.14.
"""

from __future__ import annotations

import math
import random
from typing import Any

from ml.features.schema import FEATURE_NAMES, RISK_CLASSES


def _softmax(logits: list[float], temperature: float = 1.0) -> list[float]:
    t = max(0.1, temperature)
    scaled = [x / t for x in logits]
    m = max(scaled)
    exps = [math.exp(max(-40.0, min(40.0, x - m))) for x in scaled]
    s = sum(exps)
    return [e / s for e in exps]


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def expected_risk_score(probs: list[float]) -> float:
    """Convert 4-class probabilities into a continuous 0..1 expected risk score."""
    centers = (0.12, 0.37, 0.62, 0.88)
    return round(_clamp(sum(p * c for p, c in zip(probs, centers)), 0.0, 1.0), 4)


def fit_temperature(y_true: list[int], raw_logits: list[list[float]]) -> float:
    """Grid-search temperature scaling on validation logits to minimize NLL."""
    eps = 1e-12
    best_t = 1.0
    best_nll = float("inf")
    candidates = [0.4 + 0.1 * i for i in range(27)]  # 0.4 .. 3.0
    for t in candidates:
        nll = 0.0
        for yt, logits in zip(y_true, raw_logits):
            p = _softmax(logits, temperature=t)
            nll += -math.log(max(eps, p[yt]))
        if nll < best_nll:
            best_nll = nll
            best_t = t
    return round(best_t, 3)


class BaselineRiskModel:
    """Interpretable weighted linear index R = w1*P + w2*E + w3*W + w4*H."""

    name = "WeightedBaseline"

    def __init__(self, weights: dict[str, float] | None = None, sharpness: float = 7.5):
        self.weights = weights or {
            "rainfall": 0.34,
            "water_level": 0.34,
            "terrain": 0.18,
            "history": 0.14,
        }
        self.sharpness = sharpness
        self.feature_names = list(FEATURE_NAMES)

    def _score_row(self, x: list[float]) -> float:
        idx = {name: i for i, name in enumerate(self.feature_names)}
        r24 = x[idx["rain_24h_mm"]]
        r6 = x[idx["rain_6h_mm"]]
        r1 = x[idx["rain_1h_mm"]]
        wl_pct = x[idx["water_level_pct_of_baseline"]]
        wl_rate = x[idx["water_level_rate_cm_hr"]]
        elev = x[idx["elevation_m"]]
        low = x[idx["low_lying_indicator"]]
        slope = x[idx["slope_pct"]]
        hist = x[idx["hist_flood_freq"]]
        awi = x[idx["antecedent_wetness_index"]]

        p_term = _clamp(0.50 * (r24 / 190.0) + 0.30 * (r6 / 110.0) + 0.20 * (r1 / 48.0), 0.0, 1.0)
        w_term = _clamp(0.60 * (wl_pct / 1.8) + 0.40 * (max(0.0, wl_rate) / 22.0), 0.0, 1.0)
        t_term = _clamp(0.50 * (1.0 - elev / 20.0) + 0.30 * low + 0.20 * (1.0 - min(slope, 4.0) / 4.0), 0.0, 1.0)
        h_term = _clamp(0.65 * hist + 0.35 * (awi / 240.0), 0.0, 1.0)

        return _clamp(
            self.weights["rainfall"] * p_term
            + self.weights["water_level"] * w_term
            + self.weights["terrain"] * t_term
            + self.weights["history"] * h_term,
            0.0,
            1.0,
        )

    def predict_proba_one(self, x: list[float]) -> list[float]:
        s = self._score_row(x)
        centers = (0.12, 0.37, 0.62, 0.88)
        logits = [-((s - c) ** 2) * (self.sharpness ** 2) / 2.0 for c in centers]
        return _softmax(logits, temperature=1.0)

    def predict_proba(self, X: list[list[float]]) -> list[list[float]]:
        return [self.predict_proba_one(x) for x in X]

    def feature_importances(self) -> dict[str, float]:
        return {
            "rain_24h_mm": 0.17,
            "rain_6h_mm": 0.102,
            "rain_1h_mm": 0.068,
            "water_level_pct_of_baseline": 0.204,
            "water_level_rate_cm_hr": 0.136,
            "elevation_m": 0.09,
            "low_lying_indicator": 0.054,
            "slope_pct": 0.036,
            "hist_flood_freq": 0.091,
            "antecedent_wetness_index": 0.049,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "baseline",
            "name": self.name,
            "weights": self.weights,
            "sharpness": self.sharpness,
            "feature_names": self.feature_names,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BaselineRiskModel:
        return cls(weights=data["weights"], sharpness=float(data["sharpness"]))


class SoftmaxClassifier:
    """L2-regularized multinomial logistic regression with feature standardization."""

    name = "SoftmaxLogisticRegression"

    def __init__(self, n_features: int, n_classes: int = 4, temperature: float = 1.0):
        self.n_features = n_features
        self.n_classes = n_classes
        self.temperature = temperature
        self.means = [0.0] * n_features
        self.stds = [1.0] * n_features
        self.weights = [[0.0] * n_features for _ in range(n_classes)]
        self.biases = [0.0] * n_classes

    def _standardize_fit(self, X: list[list[float]]) -> list[list[float]]:
        n = len(X)
        for j in range(self.n_features):
            col = [row[j] for row in X]
            mu = sum(col) / n
            var = sum((v - mu) ** 2 for v in col) / n
            sd = math.sqrt(var)
            self.means[j] = mu
            self.stds[j] = sd if sd > 1e-8 else 1.0
        return [self._transform_one(row) for row in X]

    def _transform_one(self, row: list[float]) -> list[float]:
        return [(row[j] - self.means[j]) / self.stds[j] for j in range(self.n_features)]

    def fit(
        self,
        X: list[list[float]],
        y: list[int],
        *,
        epochs: int = 240,
        lr: float = 0.25,
        l2: float = 0.004,
    ) -> SoftmaxClassifier:
        Xs = self._standardize_fit(X)
        n = len(Xs)
        counts = [max(1, y.count(c)) for c in range(self.n_classes)]
        # Inverse-frequency class weights boost recall on minority Critical events.
        class_w = [n / (self.n_classes * cnt) for cnt in counts]
        # Slightly cap extreme class weighting to keep probabilities well-behaved.
        class_w = [min(2.5, max(0.5, w)) for w in class_w]

        for epoch in range(epochs):
            step_lr = lr / (1.0 + 0.006 * epoch)
            grad_w = [[0.0] * self.n_features for _ in range(self.n_classes)]
            grad_b = [0.0] * self.n_classes
            for row, yt in zip(Xs, y):
                logits = [
                    sum(self.weights[c][j] * row[j] for j in range(self.n_features)) + self.biases[c]
                    for c in range(self.n_classes)
                ]
                probs = _softmax(logits)
                w = class_w[yt]
                for c in range(self.n_classes):
                    diff = (probs[c] - (1.0 if c == yt else 0.0)) * w
                    grad_b[c] += diff
                    for j in range(self.n_features):
                        grad_w[c][j] += diff * row[j]
            for c in range(self.n_classes):
                self.biases[c] -= step_lr * (grad_b[c] / n)
                for j in range(self.n_features):
                    self.weights[c][j] -= step_lr * (grad_w[c][j] / n + l2 * self.weights[c][j])
        return self

    def logits(self, X: list[list[float]]) -> list[list[float]]:
        out: list[list[float]] = []
        for row in X:
            z = self._transform_one(row)
            out.append(
                [
                    sum(self.weights[c][j] * z[j] for j in range(self.n_features)) + self.biases[c]
                    for c in range(self.n_classes)
                ]
            )
        return out

    def calibrate(self, X_val: list[list[float]], y_val: list[int]) -> float:
        self.temperature = fit_temperature(y_val, self.logits(X_val))
        return self.temperature

    def predict_proba_one(self, x: list[float]) -> list[float]:
        z = self._transform_one(x)
        logits = [
            sum(self.weights[c][j] * z[j] for j in range(self.n_features)) + self.biases[c]
            for c in range(self.n_classes)
        ]
        return _softmax(logits, temperature=self.temperature)

    def predict_proba(self, X: list[list[float]]) -> list[list[float]]:
        return [self.predict_proba_one(x) for x in X]

    def feature_importances(self) -> dict[str, float]:
        raw = [
            sum(abs(self.weights[c][j]) for c in range(self.n_classes))
            for j in range(self.n_features)
        ]
        total = sum(raw) or 1.0
        return {name: round(val / total, 4) for name, val in zip(FEATURE_NAMES, raw)}

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "softmax",
            "name": self.name,
            "n_features": self.n_features,
            "n_classes": self.n_classes,
            "temperature": self.temperature,
            "means": [round(v, 6) for v in self.means],
            "stds": [round(v, 6) for v in self.stds],
            "weights": [[round(w, 6) for w in row] for row in self.weights],
            "biases": [round(b, 6) for b in self.biases],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SoftmaxClassifier:
        model = cls(
            n_features=int(data["n_features"]),
            n_classes=int(data["n_classes"]),
            temperature=float(data.get("temperature", 1.0)),
        )
        model.means = [float(v) for v in data["means"]]
        model.stds = [float(v) for v in data["stds"]]
        model.weights = [[float(w) for w in row] for row in data["weights"]]
        model.biases = [float(b) for b in data["biases"]]
        return model


class _DecisionTree:
    """Compact CART classification tree using Gini impurity."""

    def __init__(
        self,
        *,
        max_depth: int = 7,
        min_samples_leaf: int = 6,
        n_features_try: int = 6,
        n_classes: int = 4,
    ):
        self.max_depth = max_depth
        self.min_samples_leaf = min_samples_leaf
        self.n_features_try = n_features_try
        self.n_classes = n_classes
        self.tree: dict[str, Any] = {}
        self.importances = [0.0]

    @staticmethod
    def _gini(counts: list[int], total: int) -> float:
        if total <= 0:
            return 0.0
        return 1.0 - sum((c / total) ** 2 for c in counts)

    def fit(self, X: list[list[float]], y: list[int], rng: random.Random) -> _DecisionTree:
        n_features = len(X[0])
        self.importances = [0.0] * n_features
        indices = list(range(len(X)))
        self.tree = self._build(X, y, indices, depth=0, rng=rng, n_features=n_features)
        return self

    def _leaf(self, counts: list[int]) -> dict[str, Any]:
        total = sum(counts) or 1
        return {"p": [round(c / total, 4) for c in counts]}

    def _build(
        self,
        X: list[list[float]],
        y: list[int],
        indices: list[int],
        depth: int,
        rng: random.Random,
        n_features: int,
    ) -> dict[str, Any]:
        counts = [0] * self.n_classes
        for i in indices:
            counts[y[i]] += 1
        total = len(indices)

        if (
            depth >= self.max_depth
            or total < 2 * self.min_samples_leaf
            or sum(1 for c in counts if c > 0) <= 1
        ):
            return self._leaf(counts)

        parent_gini = self._gini(counts, total)
        best_gain = 1e-6
        best_feat = -1
        best_thresh = 0.0
        best_left: list[int] = []
        best_right: list[int] = []

        candidates = rng.sample(range(n_features), k=min(self.n_features_try, n_features))
        for feat in candidates:
            vals = sorted({X[i][feat] for i in indices})
            if len(vals) < 2:
                continue
            # Evaluate up to 10 quantile thresholds for fast deterministic splitting.
            step = max(1, len(vals) // 10)
            thresholds = [vals[k] for k in range(step, len(vals), step)][:10]
            for thresh in thresholds:
                lc = [0] * self.n_classes
                rc = [0] * self.n_classes
                ln = 0
                rn = 0
                for i in indices:
                    if X[i][feat] <= thresh:
                        lc[y[i]] += 1
                        ln += 1
                    else:
                        rc[y[i]] += 1
                        rn += 1
                if ln < self.min_samples_leaf or rn < self.min_samples_leaf:
                    continue
                weighted_gini = (ln / total) * self._gini(lc, ln) + (rn / total) * self._gini(rc, rn)
                gain = parent_gini - weighted_gini
                if gain > best_gain:
                    best_gain = gain
                    best_feat = feat
                    best_thresh = thresh

        if best_feat == -1:
            return self._leaf(counts)

        best_left = [i for i in indices if X[i][best_feat] <= best_thresh]
        best_right = [i for i in indices if X[i][best_feat] > best_thresh]
        self.importances[best_feat] += best_gain * total
        return {
            "f": best_feat,
            "t": round(best_thresh, 5),
            "l": self._build(X, y, best_left, depth + 1, rng, n_features),
            "r": self._build(X, y, best_right, depth + 1, rng, n_features),
        }

    def predict_one(self, x: list[float]) -> list[float]:
        node = self.tree
        while "p" not in node:
            node = node["l"] if x[node["f"]] <= node["t"] else node["r"]
        return node["p"]


class RandomForestClassifier:
    """Bagged CART decision-tree ensemble with temperature-calibrated probabilities."""

    name = "RandomForestEnsemble"

    def __init__(
        self,
        *,
        n_trees: int = 35,
        max_depth: int = 7,
        min_samples_leaf: int = 6,
        n_features: int = len(FEATURE_NAMES),
        n_classes: int = len(RISK_CLASSES),
        temperature: float = 1.0,
    ):
        self.n_trees = n_trees
        self.max_depth = max_depth
        self.min_samples_leaf = min_samples_leaf
        self.n_features = n_features
        self.n_classes = n_classes
        self.temperature = temperature
        self.trees: list[dict[str, Any]] = []
        self._importances: list[float] = [0.0] * n_features

    def fit(self, X: list[list[float]], y: list[int], *, seed: int = 42) -> RandomForestClassifier:
        rng = random.Random(seed)
        n = len(X)
        m_try = max(3, int(math.sqrt(self.n_features)) + 1)
        agg_imp = [0.0] * self.n_features
        self.trees = []

        for _ in range(self.n_trees):
            sample_idx = [rng.randrange(n) for _ in range(n)]
            Xs = [X[i] for i in sample_idx]
            ys = [y[i] for i in sample_idx]
            tree = _DecisionTree(
                max_depth=self.max_depth,
                min_samples_leaf=self.min_samples_leaf,
                n_features_try=m_try,
                n_classes=self.n_classes,
            )
            tree.fit(Xs, ys, rng)
            self.trees.append(tree.tree)
            for j, val in enumerate(tree.importances):
                agg_imp[j] += val

        total = sum(agg_imp) or 1.0
        self._importances = [round(v / total, 4) for v in agg_imp]
        return self

    def _raw_probs_one(self, x: list[float]) -> list[float]:
        avg = [0.0] * self.n_classes
        for root in self.trees:
            node = root
            while "p" not in node:
                node = node["l"] if x[node["f"]] <= node["t"] else node["r"]
            for c in range(self.n_classes):
                avg[c] += node["p"][c]
        k = max(1, len(self.trees))
        return [v / k for v in avg]

    def calibrate(self, X_val: list[list[float]], y_val: list[int]) -> float:
        eps = 1e-6
        logits = [[math.log(max(eps, p)) for p in self._raw_probs_one(x)] for x in X_val]
        self.temperature = fit_temperature(y_val, logits)
        return self.temperature

    def predict_proba_one(self, x: list[float]) -> list[float]:
        eps = 1e-6
        probs = self._raw_probs_one(x)
        if abs(self.temperature - 1.0) < 1e-3:
            s = sum(probs) or 1.0
            return [p / s for p in probs]
        logits = [math.log(max(eps, p)) for p in probs]
        return _softmax(logits, temperature=self.temperature)

    def predict_proba(self, X: list[list[float]]) -> list[list[float]]:
        return [self.predict_proba_one(x) for x in X]

    def feature_importances(self) -> dict[str, float]:
        return {name: val for name, val in zip(FEATURE_NAMES, self._importances)}

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "random_forest",
            "name": self.name,
            "n_trees": self.n_trees,
            "max_depth": self.max_depth,
            "min_samples_leaf": self.min_samples_leaf,
            "n_features": self.n_features,
            "n_classes": self.n_classes,
            "temperature": self.temperature,
            "importances": self._importances,
            "trees": self.trees,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RandomForestClassifier:
        model = cls(
            n_trees=int(data["n_trees"]),
            max_depth=int(data["max_depth"]),
            min_samples_leaf=int(data["min_samples_leaf"]),
            n_features=int(data["n_features"]),
            n_classes=int(data["n_classes"]),
            temperature=float(data.get("temperature", 1.0)),
        )
        model._importances = [float(v) for v in data["importances"]]
        model.trees = data["trees"]
        return model


def load_model(data: dict[str, Any]) -> BaselineRiskModel | SoftmaxClassifier | RandomForestClassifier:
    kind = data.get("type")
    if kind == "random_forest":
        return RandomForestClassifier.from_dict(data)
    if kind == "softmax":
        return SoftmaxClassifier.from_dict(data)
    if kind == "baseline":
        return BaselineRiskModel.from_dict(data)
    raise ValueError(f"Unknown model type: {kind}")
