"""Чисті функції розрахунку фінансових показників (формули розділу 2)."""
import math
from decimal import Decimal


def total(values):
    """Сума значень (формули 2.1 і 2.2)."""
    return sum((Decimal(str(v)) for v in values), Decimal("0"))


def net_profit(income, expense):
    """Чистий прибуток П = Д - В (формула 2.3)."""
    return income - expense


def profitability(profit, income):
    """Рентабельність, % (2.4); без доходів не визначена."""
    return None if not income else float(profit) / float(income) * 100


def forecast_mean(values, k):
    """Прогноз як середнє k останніх значень (2.5); None, якщо даних замало."""
    if k < 1:
        raise ValueError("k має бути не менше 1")
    if len(values) < k:
        return None
    return sum(float(v) for v in values[-k:]) / k


def growth_rate(current, previous):
    """Темп зростання, % (2.7); визначений лише за додатного попереднього значення."""
    if previous is None or previous <= 0:
        return None
    return float(current) / float(previous) * 100


def growth_increase(current, previous):
    """Темп приросту, % (2.8)."""
    rate = growth_rate(current, previous)
    return None if rate is None else rate - 100


def mape(values, k):
    """MAPE ретроспективного прогнозу за k попередніми періодами (2.12)."""
    errors = []
    for t in range(k, len(values)):
        actual = float(values[t])
        if actual == 0:
            continue
        forecast = forecast_mean(values[:t], k)
        errors.append(abs(actual - forecast) / abs(actual))
    return None if not errors else sum(errors) / len(errors) * 100


def std_dev(values):
    """Стандартне відхилення σ (2.13)."""
    n = len(values)
    if n == 0:
        return None
    mean = sum(float(v) for v in values) / n
    return math.sqrt(sum((float(v) - mean) ** 2 for v in values) / n)


def variation(values):
    """Коефіцієнт варіації, % (2.14); береться модуль середнього."""
    if not values:
        return None
    mean = sum(float(v) for v in values) / len(values)
    if mean == 0:
        return None
    return std_dev(values) / abs(mean) * 100


def breakeven(fixed, variable, income):
    """Доходи в точці беззбитковості (2.11); потрібно, щоб змінні витрати < доходів."""
    fixed, variable, income = float(fixed), float(variable), float(income)
    if income <= 0 or variable >= income:
        return None
    return fixed / (1 - variable / income)


def safety_margin(income, be):
    """Запас міцності, % (2.15)."""
    if be is None or not income:
        return None
    return (float(income) - be) / float(income) * 100


def npv(rate, invest, flows):
    """Чиста приведена вартість (2.16); rate - частка (0.1 = 10 %)."""
    return -float(invest) + sum(
        float(cf) / (1 + rate) ** t for t, cf in enumerate(flows, start=1)
    )


def irr(invest, flows):
    """Внутрішня норма дохідності методом бісекції (2.17); None, якщо кореня немає."""
    lo, hi = -0.99, 10.0
    f_lo, f_hi = npv(lo, invest, flows), npv(hi, invest, flows)
    if f_lo * f_hi > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        f_mid = npv(mid, invest, flows)
        if abs(f_mid) < 1e-9:
            return mid
        if f_lo * f_mid < 0:
            hi = mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) / 2


def roi(invest, flows):
    """Рентабельність інвестицій, % (2.18)."""
    if not invest:
        return None
    return (sum(float(cf) for cf in flows) - float(invest)) / float(invest) * 100


def delta_pct(current, previous):
    """Зміна до попереднього періоду, % (тут — темп приросту)."""
    return growth_increase(current, previous)


def plan_progress(fact, plan):
    """Виконання плану, %; без плану (або нульового) не визначене."""
    if plan is None or float(plan) <= 0:
        return None
    return float(fact) / float(plan) * 100


def plan_gap(fact, plan):
    """Відхилення факту від плану, %."""
    progress = plan_progress(fact, plan)
    return None if progress is None else progress - 100


def burn_rate(monthly_expenses):
    """Темп витрат: середні місячні витрати."""
    if not monthly_expenses:
        return None
    return sum(float(v) for v in monthly_expenses) / len(monthly_expenses)


def runway(cash, burn):
    """Запас ходу в місяцях за нульових доходів: залишок / темп витрат."""
    if burn is None or burn <= 0:
        return None
    return max(float(cash), 0.0) / burn
