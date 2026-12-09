"""Обёртка CatBoost-модели цены КАСКО (Артём).

Модель обучена на log(premium): MAPE-лосс CatBoost неустойчив на крупных
таргетах, поэтому обучение идёт по RMSE на log-таргете, а эта обёртка
прячет преобразование от интеграции.

Использование у бэкендера (Тимофей) — тривиально:

    model = joblib.load('data/casco_model.joblib')
    premium = model.predict(df[model.features])   # руб./год, numpy array
"""
from typing import List

import numpy as np


class CascoModel:
    """Обёртка: CatBoost внутри обучен на log(premium_rub)."""

    def __init__(self, model, features: List[str], cat_features: List[str]):
        self.model = model
        self.features = list(features)
        self.cat_features = list(cat_features)

    def predict(self, df) -> np.ndarray:
        """Премия КАСКО в рублях за год. Вход — DataFrame с колонками features."""
        X = df[self.features]
        return np.exp(self.model.predict(X))
