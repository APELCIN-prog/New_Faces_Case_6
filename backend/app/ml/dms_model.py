"""Обёртка CatBoost-модели цены ДМС (Артём).

Модель обучена на log(premium_rub) — как и в КАСКО, MAPE-лосс CatBoost
неустойчив на крупных таргетах, поэтому обучение идёт по RMSE на
log-таргете, а преобразование спрятано от интеграции.

Использование у бэкендера (Тимофей, /calc/dms по образцу /calc/kasko):

    model = joblib.load('data/dms_model.joblib')
    premium = model.predict(df[model.features])   # руб./год, numpy array
"""
from typing import List

import numpy as np


class DmsModel:
    """Обёртка: CatBoost внутри обучен на log(premium_rub)."""

    def __init__(self, model, features: List[str], cat_features: List[str]):
        self.model = model
        self.features = list(features)
        self.cat_features = list(cat_features)

    def predict(self, df) -> np.ndarray:
        """Годовая премия ДМС в рублях. Вход — DataFrame с колонками features."""
        X = df[self.features]
        return np.exp(self.model.predict(X))
