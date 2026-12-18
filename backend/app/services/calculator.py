"""Калькулятор ОСАГО по тарифам Банка России.

Правовая база (сверено 2026-12-09): Указание № 7204-У от 09.10.2025
(в силе с 09.12.2025, заменило № 6007-У); КТ-таблица — с изменениями
№ 7349-У от 04.05.2026 (в силе с 22.06.2026, снижены КТ Новосибирской
области). КТ-таблица (361 строка) лежит в data/osago_kt.csv — там же её
и обновлять.

Формула (п. 14 прил. 4 к № 7204-У): премия = ТБ × КТ × КБМ × КВС × КО ×
КМ × КС — потолка 3×(ТБ×КТ) и коэффициента нарушений КН в № 7204-У нет
(отменены вместе с № 6007-У). В полисе без ограничений КВС не применяется,
КО = 3,16 (введено № 6949-У от 27.01.2025, действует в редакции № 7204-У).
"""
import csv
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Тарифный коридор базовой ставки, легковые B/BE, граждане (₽ за год)
TB_MIN, TB_TYPICAL, TB_MAX = 1399, 5032, 8665

KO_UNRESTRICTED = 3.16

# КБМ: 15 классов бонус-малус (прил. 2 к 7204-У)
KBM: Dict[str, float] = {
    "M": 3.92, "0": 2.94, "1": 2.25, "2": 1.76, "3": 1.17, "4": 1.0,
    "5": 0.91, "6": 0.83, "7": 0.78, "8": 0.74, "9": 0.68, "10": 0.63,
    "11": 0.57, "12": 0.52, "13": 0.46,
}

# КВС (прил. 2 п. 5.1 к 7204-У): легковые, 8 возрастных × 8 стажевых
# диапазонов, таблица начинается с 18 лет; None — клетки, исключённые из таблицы
_AGE_BANDS: List[Tuple[int, str]] = [
    (21, "18-21"), (24, "22-24"), (29, "25-29"), (34, "30-34"),
    (39, "35-39"), (49, "40-49"), (59, "50-59"), (999, "60+"),
]
_EXP_BANDS: List[Tuple[int, str]] = [
    (0, "0"), (1, "1"), (2, "2"), (4, "3-4"),
    (6, "5-6"), (9, "7-9"), (14, "10-14"), (999, "15+"),
]
_KVS_RAW: Dict[str, Dict[str, Optional[float]]] = {
    "18-21": {"0": 2.27, "1": 1.92, "2": 1.84, "3-4": 1.65, "5-6": 1.62, "7-9": None, "10-14": None, "15+": None},
    "22-24": {"0": 1.88, "1": 1.72, "2": 1.71, "3-4": 1.13, "5-6": 1.10, "7-9": 1.09, "10-14": None, "15+": None},
    "25-29": {"0": 1.72, "1": 1.60, "2": 1.54, "3-4": 1.09, "5-6": 1.08, "7-9": 1.07, "10-14": 1.02, "15+": None},
    "30-34": {"0": 1.56, "1": 1.50, "2": 1.48, "3-4": 1.05, "5-6": 1.04, "7-9": 1.01, "10-14": 0.97, "15+": 0.95},
    "35-39": {"0": 1.54, "1": 1.47, "2": 1.46, "3-4": 1.00, "5-6": 0.97, "7-9": 0.95, "10-14": 0.94, "15+": 0.93},
    "40-49": {"0": 1.50, "1": 1.44, "2": 1.43, "3-4": 0.96, "5-6": 0.95, "7-9": 0.94, "10-14": 0.93, "15+": 0.91},
    "50-59": {"0": 1.46, "1": 1.40, "2": 1.39, "3-4": 0.93, "5-6": 0.92, "7-9": 0.91, "10-14": 0.90, "15+": 0.86},
    "60+":   {"0": 1.43, "1": 1.36, "2": 1.35, "3-4": 0.91, "5-6": 0.90, "7-9": 0.89, "10-14": 0.88, "15+": 0.83},
}

# КМ: мощность, л.с. (граница диапазона, коэффициент)
_KM_BANDS: List[Tuple[int, float]] = [
    (50, 0.6), (70, 1.0), (100, 1.1), (120, 1.2), (150, 1.4), (10**9, 1.6),
]

# КС: период использования, месяцев (коэффициент)
KS: Dict[int, float] = {3: 0.5, 4: 0.6, 5: 0.65, 6: 0.7, 7: 0.8, 8: 0.9, 9: 0.95, 10: 1.0, 11: 1.0, 12: 1.0}

_KT_FILE = Path(__file__).resolve().parents[3] / "data" / "osago_kt.csv"
_KT_EXAMPLES = "Москва, Санкт-Петербург, Новосибирск, Екатеринбург, Казань"


def _norm(name: str) -> str:
    return name.strip().lower().replace("ё", "е")


def _load_kt() -> Dict[str, List[Tuple[str, float]]]:
    """city → [(регион, КТ)]; города с одинаковым именем в разных регионах дают список."""
    kt: Dict[str, List[Tuple[str, float]]] = {}
    with open(_KT_FILE, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            region, _, city = row["key"].partition(": ")
            if "Прочие" in city:
                continue
            kt.setdefault(_norm(city), []).append((region, float(row["value"])))
    return kt


KT = _load_kt()


def _kt(city: str) -> float:
    entries = KT.get(_norm(city), [])
    if ": " in city:  # явное уточнение региона: «Амурская область: Благовещенск»
        region, _, tail = city.partition(": ")
        entries = [
            (r, v) for r, v in KT.get(_norm(tail), [])
            if _norm(r) == _norm(region)
        ]
    if not entries:
        raise ValueError(
            f"Город '{city}' не найден в таблице КТ. Примеры поддерживаемых: {_KT_EXAMPLES}"
        )
    if len(entries) > 1:
        options = "; ".join(f"«{region}: {city}» (КТ {value})" for region, value in entries)
        raise ValueError(
            f"Город '{city}' встречается в нескольких регионах: {options}. "
            "Передайте город вместе с регионом"
        )
    return entries[0][1]


def _kvs(age: int, experience: int) -> float:
    age_band = next(band for limit, band in _AGE_BANDS if age <= limit)
    exp_band = next(band for limit, band in _EXP_BANDS if experience <= limit)
    value = _KVS_RAW[age_band][exp_band]
    if value is None:
        raise ValueError(
            f"Сочетание возраста {age} и стажа {experience} отсутствует в таблице КВС"
        )
    return value


def _km(horsepower: int) -> float:
    for limit, factor in _KM_BANDS:
        if horsepower <= limit:
            return factor
    return _KM_BANDS[-1][1]  # недостижимо, последний диапазон открыт


def calc_osago(
    city: str,
    horsepower: int,
    unrestricted: bool = False,
    age: Optional[int] = None,
    experience: Optional[int] = None,
    kbm_class: str = "3",
    months: int = 12,
) -> dict:
    """Справедливая вилка цены ОСАГО: min/typical/max по коридору базовой ставки."""
    if kbm_class.strip().upper() not in KBM:
        allowed = ", ".join(KBM)
        raise ValueError(f"Неизвестный класс КБМ '{kbm_class}'. Допустимые: {allowed}")

    kt = _kt(city)
    kbm = KBM[kbm_class.strip().upper()]
    km = _km(horsepower)
    ks = KS[months]

    if unrestricted:
        ko, kvs = KO_UNRESTRICTED, None
    else:
        if age is None or experience is None:
            raise ValueError("Укажите age и experience либо передайте unrestricted=true")
        if age < 18:
            raise ValueError("Категория B/BE: водитель не может быть моложе 18 лет")
        if experience > age - 18:
            raise ValueError(
                f"Стаж {experience} недостижим в возрасте {age}: права категории B выдаются с 18 лет"
            )
        ko, kvs = 1.0, _kvs(age, experience)

    def price(tb: int) -> int:
        return round(tb * kt * kbm * (kvs if kvs is not None else 1.0) * ko * km * ks)

    return {
        "coefficients": {
            "KT": kt, "KBM": kbm, "KVS": kvs, "KO": ko,
            "KM": km, "KS": ks,
        },
        "prices": {
            "min_price": price(TB_MIN),
            "typical_price": price(TB_TYPICAL),
            "max_price": price(TB_MAX),
        },
    }


# ---------- КАСКО: справедливая вилка ----------
# Эвристика-фолбэк: среднерыночный коридор ставок КАСКО, не методика ЦБ
# (КАСКО государством не тарифицируется). Когда в запросе есть данные
# для модели (возраст авто, стаж, регион, сигнализация) — типичную цену
# считает CatBoost Артёма (data/casco_model.joblib).
KASKO_RATE_MIN, KASKO_RATE_TYPICAL, KASKO_RATE_MAX = 0.040, 0.055, 0.070

KASKO_REGIONS = ("Москва", "Санкт-Петербург", "Екатеринбург", "Другой регион")
_CASCO_MODEL_PATH = Path(__file__).resolve().parents[3] / "data" / "casco_model.joblib"
_casco_model_cache = None


def _load_casco_model():
    global _casco_model_cache
    if _casco_model_cache is None:
        import joblib

        _casco_model_cache = joblib.load(_CASCO_MODEL_PATH)
    return _casco_model_cache


def _model_typical_price(car_value, car_age_years, driver_experience_years, region, alarm) -> int:
    """Типичная премия по CatBoost; кидает любое исключение вверх → фолбэк."""
    import pandas as pd

    model = _load_casco_model()
    df = pd.DataFrame([{
        "price_rub": car_value,
        "car_age_years": car_age_years,
        "driver_experience_years": driver_experience_years,
        "region": region,
        "alarm": int(bool(alarm)),
    }])
    return int(model.predict(df)[0])


def kasko_fair_price(
    car_value: int,
    franchise: int = 0,
    actual_premium: Optional[int] = None,
    car_age_years: Optional[int] = None,
    driver_experience_years: Optional[int] = None,
    region: Optional[str] = None,
    alarm: Optional[bool] = None,
) -> dict:
    """Вилка справедливой цены КАСКО: CatBoost при полных данных, иначе эвристика.

    Модель не знает про франшизу — её скидка применяется поверх обеих оценок.
    """
    if car_value <= 0:
        raise ValueError("Страховая сумма должна быть положительной")
    if franchise < 0:
        raise ValueError("Франшиза не может быть отрицательной")

    # франшиза делит убытки со страховщиком — пропорционально снижает ставку
    discount = 1 - 0.5 * min(franchise / car_value, 0.4)

    has_model_data = car_age_years is not None or driver_experience_years is not None \
        or region is not None or alarm is not None
    rates = None
    if has_model_data:
        try:
            typical = _model_typical_price(
                car_value,
                car_age_years if car_age_years is not None else 3,
                driver_experience_years if driver_experience_years is not None else 10,
                region if region is not None else "Другой регион",
                bool(alarm),
            ) * discount
            prices = {
                "min_price": round(typical * 0.8),
                "typical_price": round(typical),
                "max_price": round(typical * 1.2),
            }
            note = ("CatBoost-модель (синтетический датасет, MAPE 4,2% на тесте; "
                    "коридор ±20% — рыночный разброс, франшиза учтена скидкой).")
        except Exception:
            prices = None  # модель недоступна — ниже эвристика
    else:
        prices = None

    if prices is None:
        rates = {
            "min_rate": KASKO_RATE_MIN * discount,
            "typical_rate": KASKO_RATE_TYPICAL * discount,
            "max_rate": KASKO_RATE_MAX * discount,
        }
        prices = {
            "min_price": round(car_value * rates["min_rate"]),
            "typical_price": round(car_value * rates["typical_rate"]),
            "max_price": round(car_value * rates["max_rate"]),
        }
        note = ("Эвристика: среднерыночный коридор ставок КАСКО 4–7% годовых "
                "от страховой суммы (не тариф конкретной СК). Для оценки по "
                "данным вашего авто (возраст ТС, стаж, регион, сигнализация) "
                "укажите их — посчитаем CatBoost-моделью.")

    verdict = None
    if actual_premium is not None:
        ratio = actual_premium / prices["typical_price"]
        if ratio >= 1.25:
            verdict = "overpaid"
        elif ratio <= 0.75:
            verdict = "suspiciously_cheap"
        else:
            verdict = "market"

    return {"rates": None, "prices": prices, "verdict": verdict, "note": note}


# ---------- ДМС: CatBoost-модель (Артём, по образцу КАСКО) ----------

_DMS_MODEL_PATH = Path(__file__).resolve().parents[3] / "data" / "dms_model.joblib"
_dms_model_cache = None

_DMS_REGION_MULT = {"Москва": 1.35, "Санкт-Петербург": 1.15, "Екатеринбург": 1.00, "Другой регион": 0.90}
_DMS_PROGRAM_MULT = {"базовая": 0.80, "стандартная": 1.00, "расширенная": 1.45, "премиум": 2.20}


def _load_dms_model():
    global _dms_model_cache
    if _dms_model_cache is None:
        import joblib

        _dms_model_cache = joblib.load(_DMS_MODEL_PATH)
    return _dms_model_cache


def _dms_typical_premium(age_years, gender, region, program, chronic_count, sport) -> int:
    """Типичная премия ДМС по CatBoost; любое исключение уходит вверх → эвристика."""
    import pandas as pd

    model = _load_dms_model()
    df = pd.DataFrame([{
        "age_years": int(age_years),
        "gender": gender,
        "region": region,
        "program": program,
        "chronic_count": int(chronic_count),
        "sport": int(bool(sport)),
    }])
    return int(model.predict(df)[0])


def dms_fair_price(
    age_years: int,
    gender: str,
    region: str,
    program: str,
    chronic_count: int = 0,
    sport: bool = False,
    actual_premium: Optional[int] = None,
) -> dict:
    """Вилка справедливой цены ДМС по профилю застрахованного (CatBoost, ±20%)."""
    if age_years < 18 or age_years > 75:
        raise ValueError("Возраст застрахованного — от 18 до 75 лет")
    if chronic_count < 0 or chronic_count > 3:
        raise ValueError("Число хронических заболеваний — от 0 до 3")

    try:
        typical = _dms_typical_premium(age_years, gender, region, program, chronic_count, sport)
        note = ("CatBoost-модель ДМС (синтетический датасет, MAPE 4,0% на тесте; "
                "коридор ±20% — рыночный разброс).")
    except Exception:
        # тарифная эвристика — та же учебная формула, что в генераторе датасета
        typical = round(
            25_000
            * (1.0 + 0.035 * max(0, age_years - 18))
            * (1.03 if gender == "ж" else 1.00)
            * _DMS_REGION_MULT[region]
            * _DMS_PROGRAM_MULT[program]
            * (1.0 + 0.22 * chronic_count)
            * (1.12 if sport else 1.00)
            + 3_000
        )
        note = "Модель ДМС недоступна — тарифная эвристика (учебные коэффициенты)."

    prices = {
        "min_price": round(typical * 0.8),
        "typical_price": round(typical),
        "max_price": round(typical * 1.2),
    }

    verdict = None
    if actual_premium is not None:
        ratio = actual_premium / prices["typical_price"]
        if ratio >= 1.25:
            verdict = "overpaid"
        elif ratio <= 0.75:
            verdict = "suspiciously_cheap"
        else:
            verdict = "market"

    return {"rates": None, "prices": prices, "verdict": verdict, "note": note}


# ---------- Премия из текста полиса vs справедливая цена ----------

_PREMIUM_RE = r"страхова[яй]\s+премия\D{0,60}?(\d[\d\s\u00a0]{2,18})"
_SUM_RE = r"страхова[яй]\s+сумма\D{0,60}?(\d[\d\s\u00a0]{2,18})"
_FRANCHISE_RE = r"франшиз[аыю]\D{0,60}?(\d[\d\s\u00a0]{2,18})"


def _first_int(text: str, pattern: str, cap: Optional[int] = None) -> Optional[int]:
    """Первое число после маркера; при cap — первое число, не превышающее cap.

    cap отсекает ловушки вида «СТРАХОВАЯ СУММА И ФРАНШИЗА
    Страховая сумма — 1 500 000», где заголовок раздела съедает маркер.
    """
    import re

    matches = list(re.finditer(pattern, text, re.IGNORECASE))
    if not matches:
        return None
    fallback = None
    for match in matches:
        digits = re.sub(r"\D", "", match.group(1))
        if not digits:
            continue
        value = int(digits)
        if fallback is None:
            fallback = value
        if cap is None or value <= cap:
            return value
    return fallback


# shortcut: опорный профиль для ОСАГО — город/КБМ из текста полиса не извлечь;
# это оценка «примерно такой же страховки», точную вилку даёт /calc/osago
_OSAGO_REF = {"KBM": 1.17, "KVS": 0.97, "KM": 1.1, "KT": (0.70, 1.30, 1.80)}
_OSAGO_REF_NOTE = (
    "ОСАГО тарифицируется указаниями ЦБ. Сравнение с типовым профилем "
    "(крупный город, класс КБМ 3, возраст 30+/стаж 10+, ~100 л.с.); "
    "точную вилку для ваших города и КБМ посчитайте в калькуляторе ОСАГО"
)


def osago_reference_prices() -> dict:
    """Вилка «примерно такой же» ОСАГО по типовому профилю (см. _OSAGO_REF)."""
    base = TB_TYPICAL * _OSAGO_REF["KBM"] * _OSAGO_REF["KVS"] * _OSAGO_REF["KM"]
    return {f"{name}_price": round(base * kt) for name, kt in zip(("min", "typical", "max"), _OSAGO_REF["KT"])}


_CAR_YEAR_RE = r"(\d{4})\s*(?:года выпуска|г\.?\s*в\.)"
_REGION_HINTS = (
    ("москва", "Москва"),
    ("санкт-петербург", "Санкт-Петербург"),
    ("екатеринбург", "Екатеринбург"),
)


def _car_age_from_text(text: str) -> Optional[int]:
    import re
    from datetime import date

    match = re.search(_CAR_YEAR_RE, text, re.IGNORECASE)
    if not match:
        return None
    age = date.today().year - int(match.group(1))
    return age if 0 <= age <= 30 else None


def _region_from_text(text: str) -> Optional[str]:
    low = text.lower()
    for hint, region in _REGION_HINTS:
        if hint in low:
            return region
    return None


def compare_premium(text: str) -> dict:
    """Третий вид вердикта: премия из полиса против справедливой вилки.

    КАСКО — против рыночного коридора; ОСАГО — против опорного профиля ЦБ.
    Ваня использует этот словарь в /policy/score; отчёт — в /policy/report.
    """
    if "ОСАГО" in text.upper():
        premium = _first_int(text, _PREMIUM_RE)
        if not premium:
            return {
                "found": False,
                "verdict": None,
                "note": "Полис ОСАГО: страховая премия в тексте не распознана",
            }
        fair = osago_reference_prices()
        ratio = premium / fair["typical_price"]
        verdict = "overpaid" if ratio >= 1.25 else ("suspiciously_cheap" if ratio <= 0.75 else "market")
        return {
            "found": True,
            "premium": premium,
            "car_value": None,
            "franchise": 0,
            "fair_prices": fair,
            "ratio": round(ratio, 2),
            "verdict": verdict,
            "note": _OSAGO_REF_NOTE,
        }

    # ДМС: премия медицинского полиса не сравнивается с КАСКО-вилкой
    if "ДМС" in text.upper() or "медицинск" in text.lower():
        return {
            "found": False,
            "verdict": None,
            "note": "Полис ДМС: тариф зависит от программы страховой — премия не сравнивается",
        }

    car_value = _first_int(text, _SUM_RE)
    premium = _first_int(text, _PREMIUM_RE, cap=car_value and int(car_value * 0.3))
    franchise = _first_int(text, _FRANCHISE_RE, cap=car_value and int(car_value * 0.2)) or 0
    if not premium or not car_value:
        return {
            "found": False,
            "verdict": None,
            "note": "Страховая премия или страховая сумма в полисе не распознаны",
        }

    # справедливая цена — CatBoost-модель Артёма; возраст ТС и город читаем из
    # полиса, стаж/сигнализацию берём модельными дефолтами (в полисе их нет)
    fair = kasko_fair_price(
        car_value, franchise, actual_premium=premium,
        car_age_years=_car_age_from_text(text),
        region=_region_from_text(text),
    )
    ratio = premium / fair["prices"]["typical_price"]
    return {
        "found": True,
        "premium": premium,
        "car_value": car_value,
        "franchise": franchise,
        "fair_prices": fair["prices"],
        "ratio": round(ratio, 2),
        "verdict": fair["verdict"],
        "note": fair["note"],
    }
