"""Курс валют НБУ (гривень за одиницю валюти) із кешем на одну годину."""
import json
import time
import urllib.request
from decimal import Decimal

URL = "https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange?valcode={}&json"
CURRENCIES = ("UAH", "USD", "EUR")
_cache = {}


def rate(code):
    """Повертає Decimal або None, якщо курс недоступний і кешу немає."""
    if code == "UAH":
        return Decimal(1)
    if code not in CURRENCIES:
        return None
    cached = _cache.get(code)
    if cached and time.time() - cached[0] < 3600:
        return cached[1]
    try:
        with urllib.request.urlopen(URL.format(code), timeout=4) as resp:
            value = Decimal(str(json.load(resp)[0]["rate"]))
        if value <= 0:
            raise ValueError("некоректний курс")
        _cache[code] = (time.time(), value)
        return value
    except Exception:
        return cached[1] if cached else None   # застарілий курс краще, ніж жодного


# ---------- курс на дату операції (історичні курси з кешем у БД) ----------
RANGE_URL = ("https://bank.gov.ua/NBU_Exchange/exchange_site?start={}&end={}&valcode={}"
             "&sort=exchangedate&order=asc&json")
_tried = {}          # (код, початок, кінець) -> час останньої спроби: не частіше ніж раз на годину


def _fetch_range(code, start, end):
    """Завантажує курси НБУ за діапазон дат: {дата: Decimal}. Помилка мережі -> порожній словник."""
    from datetime import datetime
    url = RANGE_URL.format(start.strftime("%Y%m%d"), end.strftime("%Y%m%d"), code.lower())
    try:
        with urllib.request.urlopen(url, timeout=8) as resp:
            data = json.load(resp)
        out = {}
        for row in data:
            value = Decimal(str(row["rate"]))
            if value > 0:
                out[datetime.strptime(row["exchangedate"], "%d.%m.%Y").date()] = value
        return out
    except Exception:
        return {}


def ensure(code, date_from, date_to, repo=None):
    """Гарантує, що в кеші БД є курси за період (докачує лише відсутнє).

    Повертає True, якщо для валюти є хоч якісь курси. Для гривні — завжди True.
    """
    from datetime import date, timedelta
    if code == "UAH":
        return True
    if repo is None:
        from . import repository as repo
    today = date.today()
    first, last = repo.date_bounds()
    start = date_from or first
    end = min(date_to or today, today)
    if start is None or start > end:
        return repo.fx_bounds(code)[0] is not None
    lo, hi = repo.fx_bounds(code)
    gaps = [(start, end)] if lo is None else []
    if lo is not None:
        if start < lo:
            gaps.append((start, lo - timedelta(days=1)))
        if end > hi:
            gaps.append((hi + timedelta(days=1), end))
    for a, b in gaps:
        while a <= b:                                   # НБУ: безпечніше завантажувати по року
            chunk_end = min(b, a + timedelta(days=364))
            key = (code, a, chunk_end)
            if time.time() - _tried.get(key, 0) > 3600:
                _tried[key] = time.time()
                rates = _fetch_range(code, a, chunk_end)
                if rates:
                    repo.fx_store(code, rates)
            a = chunk_end + timedelta(days=1)
    return repo.fx_bounds(code)[0] is not None
