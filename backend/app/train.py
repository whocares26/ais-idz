import argparse
import json
import os
import shutil
from collections import Counter
from datetime import datetime
from pathlib import Path
from tempfile import mkdtemp
from uuid import uuid4

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.calibration import calibration_curve
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    ConfusionMatrixDisplay, accuracy_score, average_precision_score, brier_score_loss,
    confusion_matrix, f1_score, precision_score, recall_score, roc_auc_score, roc_curve,
)
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sqlalchemy import insert, select

from app.db import engine, runs, sources, users
from app.domain import CATEGORIES, DAY, FEATURE_VERSION, NUMERIC, SCENARIO, WEEK, histories, now, registration_known, snapshot, targets

ROOT = Path(os.getenv("ARTIFACTS", "artifacts"))
FEATURES = [*CATEGORIES, *NUMERIC]


def example(user, history, observation):
    start = user["registered_at"]
    if start + WEEK > observation:
        return None
    known = [event for event in history if (event["source_available_at"] or event["received_at"]) <= observation]
    target_times = targets(user, known)
    if not registration_known(user, known, historical=True) or any(time <= start + DAY for time in target_times):
        return None
    return dict(snapshot(user, known, historical=True), user_id=user["id"], external_id=user["external_id"],
                registered_at=start, label=int(bool(target_times)))


def collect(observation):
    with engine.connect().execution_options(isolation_level="REPEATABLE READ") as conn:
        population = conn.execute(select(users).join(sources).where(
            users.c.registered_at <= observation - WEEK, users.c.scenario_version == SCENARIO,
        ).order_by(users.c.registered_at, users.c.id)).mappings().all()
        history = histories(conn, [user["id"] for user in population], observation, historical=True)
    return pd.DataFrame(row for user in population
                        if (row := example(user, history[user["id"]], observation)) is not None)


def split(data):
    if len(data) < 100:
        raise ValueError("Нужно не менее 100 зрелых пользователей после исключения ранних активаций")
    by_time = data.sort_values(["registered_at", "user_id"]).reset_index(drop=True)
    dates = by_time.registered_at
    validation_start = dates.iloc[int(len(data) * .69)]
    test_start = dates.iloc[int(len(data) * .85)]
    partitions = {
        "train": by_time[dates < validation_start - WEEK],
        "validation": by_time[(dates >= validation_start) & (dates < test_start - WEEK)],
        "test": by_time[dates >= test_start],
    }
    if any(part.label.nunique() != 2 for part in partitions.values()):
        raise ValueError("В каждом временном периоде должны присутствовать оба класса")
    return partitions


def preprocess():
    numeric = Pipeline([("impute", SimpleImputer(strategy="median", keep_empty_features=True)),
                        ("scale", StandardScaler())])
    categorical = Pipeline([("impute", SimpleImputer(strategy="most_frequent")),
                            ("encode", OneHotEncoder(handle_unknown="ignore", sparse_output=False))])
    return ColumnTransformer([("numeric", numeric, list(NUMERIC)), ("category", categorical, list(CATEGORIES))])


def evaluate(y, probability):
    binary = probability >= .5
    return dict(accuracy=accuracy_score(y, binary), precision=precision_score(y, binary, zero_division=0),
                recall=recall_score(y, binary, zero_division=0), f1=f1_score(y, binary, zero_division=0),
                roc_auc=roc_auc_score(y, probability), average_precision=average_precision_score(y, probability),
                brier=brier_score_loss(y, probability), confusion=confusion_matrix(y, binary, labels=[0, 1]).tolist())


def charts(path, report):
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.size": 11, "font.family": "DejaVu Sans", "axes.spines.top": False,
                         "axes.spines.right": False, "axes.grid": True, "grid.alpha": .20})
    fig, ax = plt.subplots(figsize=(7, 4), layout="constrained")
    for name, roc in report["roc"].items():
        ax.plot(roc["fpr"], roc["tpr"], label=name)
    ax.set(xlabel="Доля ложноположительных", ylabel="Доля истинноположительных", title="ROC · тест")
    ax.legend()
    fig.savefig(path / "roc.png", dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7, 4), layout="constrained")
    ax.plot(range(1, len(report["loss"]) + 1), report["loss"], color="#315caa")
    ax.set(xlabel="Итерация", ylabel="Логарифмическая потеря", title="Функция потерь · обучение")
    fig.savefig(path / "loss.png", dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(6, 4), layout="constrained")
    ConfusionMatrixDisplay(np.array(report["metrics"]["test"]["MLP"]["confusion"])).plot(ax=ax, cmap="Blues")
    ax.set(xlabel="Прогноз", ylabel="Фактический класс", title="Матрица ошибок · тест")
    fig.savefig(path / "confusion.png", dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7, 4), layout="constrained")
    values = pd.DataFrame(report["metrics"]["test"]).T
    values[["roc_auc", "average_precision", "f1"]].astype(float).plot.bar(ax=ax, rot=0)
    ax.set(ylim=(0, 1), title="Сравнение моделей · тест")
    fig.savefig(path / "comparison.png", dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7, 4), layout="constrained")
    ax.plot([0, 1], [0, 1], linestyle="--", label="Идеальная калибровка")
    for name, values in report["calibration"].items():
        ax.plot(values["mean_score"], values["fraction_positive"], "o-", label=name)
    ax.set(xlabel="Средняя оценка", ylabel="Фактическая доля активаций", title="Калибровка · тест")
    ax.legend()
    fig.savefig(path / "calibration.png", dpi=150)
    plt.close(fig)


def train(observation, seed):
    data = collect(observation)
    partitions = split(data)
    estimators = {
        "Dummy": DummyClassifier(strategy="prior"),
        "Logistic": LogisticRegression(max_iter=300, random_state=seed),
        "MLP": MLPClassifier(hidden_layer_sizes=(32, 16), activation="relu", solver="adam",
                             random_state=seed, alpha=.01, max_iter=350, tol=.0005),
    }
    version = f"{now():%Y%m%d-%H%M%S}-{uuid4().hex[:8]}"
    report = dict(version=version, observation=observation.isoformat(), seed=seed, feature_version=FEATURE_VERSION,
                  features=FEATURES, sklearn=sklearn.__version__, threshold=.5, partitions={}, metrics={},
                  eligible_rows=len(data), embargo_rows=len(data) - sum(map(len, partitions.values())),
                  roc={}, calibration={})
    for name, part in partitions.items():
        report["partitions"][name] = dict(size=len(part), classes=dict(Counter(map(str, part.label))),
                                         first=part.registered_at.min().isoformat(),
                                         last=part.registered_at.max().isoformat())
        report["metrics"][name] = {}
    metric_rows = []
    for name, estimator in estimators.items():
        pipeline = Pipeline([("preprocess", preprocess()), ("classifier", estimator)])
        pipeline.fit(partitions["train"][FEATURES], partitions["train"].label)
        for phase, part in partitions.items():
            p = pipeline.predict_proba(part[FEATURES])[:, 1]
            results = evaluate(part.label, p)
            report["metrics"][phase][name] = results
            metric_rows.append(dict(split=phase, model=name, **results))
            if phase == "test":
                fpr, tpr, _ = roc_curve(part.label, p)
                report["roc"][name] = dict(fpr=fpr.tolist(), tpr=tpr.tolist())
                positives, scores = calibration_curve(part.label, p, n_bins=8)
                report["calibration"][name] = dict(mean_score=scores.tolist(), fraction_positive=positives.tolist())
        if name == "MLP":
            mlp = pipeline
            report.update(loss=estimator.loss_curve_, parameters=estimator.get_params(), iterations=estimator.n_iter_,
                          input_units=int(estimator.n_features_in_))
    root = ROOT / "runs"
    root.mkdir(parents=True, exist_ok=True)
    staging = Path(mkdtemp(dir=root, prefix=".staging-"))
    destination = root / version
    try:
        joblib.dump(mlp, staging / "pipeline.joblib", compress=3)
        data["split"] = "embargo"
        data = data.set_index("user_id", drop=False)
        for phase, part in partitions.items():
            data.loc[part.user_id, "split"] = phase
        data.to_csv(staging / "dataset.csv", index=False)
        pd.DataFrame(metric_rows).to_csv(staging / "metrics.csv", index=False)
        (staging / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        charts(staging, report)
        staging.rename(destination)
        with engine.begin() as conn:
            conn.execute(insert(runs).values(id=version, observation=observation, seed=seed,
                                            artifact=f"runs/{version}/pipeline.joblib", report=report))
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    print(json.dumps({key: report[key] for key in ("version", "partitions", "metrics")}, indent=2))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--observation", default=os.getenv("OBSERVATION", "2026-12-01T12:00:00Z"))
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    observation = datetime.fromisoformat(args.observation)
    if observation.utcoffset() is None or observation > now():
        parser.error("Укажите прошедший момент наблюдения с часовым поясом")
    train(observation, args.seed)


if __name__ == "__main__":
    main()
