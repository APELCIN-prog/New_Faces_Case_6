"""Обучение CatBoost-модели цены ДМС на синтетике (Артём).

Выход по образцу КАСКО:
- data/dms_model.joblib — обёртка DmsModel (app/ml/dms_model.py);
  интеграция у бэкендера тривиальна: model.predict(df[model.features]) -> руб./год
- data/dms_model_meta.json — метаданные: список фичей, версии, MAPE train/test

Техническая деталь та же, что в КАСКО: обучение по RMSE на log(premium),
обратное преобразование спрятано в обёртке DmsModel.

Запуск:
    python backend/scripts/train_dms_model.py
"""
import json
import platform
import sys
from datetime import date
from pathlib import Path

import catboost
import joblib
import numpy as np
import pandas as pd
from catboost import CatBoostRegressor

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.ml.dms_model import DmsModel  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]

FEATURES = ["age_years", "gender", "region", "program", "chronic_count", "sport"]
CAT_FEATURES = ["gender", "region", "program"]
TARGET = "premium_rub"

MAPE_GOAL = 0.10  # порог приёмки (проверяется в tests/test_dms_model.py)
SEED = 42


def mape(y_true, y_pred) -> float:
    return float((np.abs(y_true - y_pred) / y_true).mean())


def main() -> None:
    train = pd.read_csv(ROOT / "data" / "dms_train.csv")
    test = pd.read_csv(ROOT / "data" / "dms_test.csv")

    model = CatBoostRegressor(
        iterations=400,
        depth=6,
        learning_rate=0.1,
        loss_function="RMSE",
        random_seed=SEED,
        verbose=False,
    )
    # обучаемся на log(premium): устойчивый RMSE-лосс, MAPE считается на рублях
    model.fit(train[FEATURES], np.log(train[TARGET]), cat_features=CAT_FEATURES)

    wrapped = DmsModel(model, FEATURES, CAT_FEATURES)
    mape_train = mape(train[TARGET], wrapped.predict(train[FEATURES]))
    mape_test = mape(test[TARGET], wrapped.predict(test[FEATURES]))

    joblib.dump(wrapped, ROOT / "data" / "dms_model.joblib")

    meta = {
        "model": "DmsModel(CatBoostRegressor, log-target)",
        "features": FEATURES,
        "cat_features": CAT_FEATURES,
        "target": TARGET,
        "dataset": {
            "train_rows": len(train),
            "test_rows": len(test),
            "generator": "backend/scripts/make_dms_dataset.py",
            "synthetic": True,
            "seed": SEED,
        },
        "metrics": {
            "mape_train": round(mape_train, 4),
            "mape_test": round(mape_test, 4),
            "goal_max_mape": MAPE_GOAL,
        },
        "versions": {
            "catboost": catboost.__version__,
            "pandas": pd.__version__,
            "python": platform.python_version(),
        },
        "created_at": date.today().isoformat(),
        "usage": (
            "model = joblib.load('data/dms_model.joblib'); "
            "model.predict(df[model.features]) -> руб./год (эндпоинт /calc/dms — по образцу /calc/kasko)"
        ),
    }
    (ROOT / "data" / "dms_model_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(meta["metrics"], ensure_ascii=False))
    print("OK: data/dms_model.joblib + data/dms_model_meta.json")


if __name__ == "__main__":
    main()
