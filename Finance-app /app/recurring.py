"""Повторювані операції: обчислення дат спрацювання, автоматичне створення записів і нагадування."""
from calendar import monthrange
from datetime import date, timedelta

from . import repository as repo


def _on(year, month, day):
    """День місяця з обмеженням: 31-го в лютому -> останній день місяця."""
    return date(year, month, min(day, monthrange(year, month)[1]))


def _months(start, until):
    y, m = start.year, start.month
    for _ in range(12 * 120):                      # запобіжник від нескінченного циклу
        yield y, m
        if (y, m) >= (until.year, until.month):
            return
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def occurrences(start, day, after, until, end=None):
    """Дати щомісячного спрацювання в межах [start; min(until, end)], строго після `after`."""
    limit = min(until, end) if end else until
    out = []
    for y, m in _months(start, limit):
        d = _on(y, m, day)
        if start <= d <= limit and (after is None or d > after):
            out.append(d)
    return out


def next_occurrence(start, day, end, today):
    """Найближча дата спрацювання, що настає після `today` (або None)."""
    for y, m in _months(max(start, today), today + timedelta(days=62)):
        d = _on(y, m, day)
        if d > today and d >= start and (end is None or d <= end):
            return d
    return None


def run_due(today=None):
    """Створює всі прострочені операції активних шаблонів поточного бізнесу; повертає їх кількість."""
    today, created = today or date.today(), 0
    for rec in repo.list_recurring(active_only=True):
        dates = occurrences(rec["start_date"], rec["day_of_month"], rec["last_generated"], today, rec["end_date"])
        if dates:
            repo.insert_generated(rec, dates)
            created += len(dates)
    return created


def upcoming(recs, today, days=7):
    """Нагадування: активні шаблони, що спрацюють протягом найближчих `days` днів."""
    out = []
    for r in recs:
        if not r["active"]:
            continue
        d = next_occurrence(r["start_date"], r["day_of_month"], r["end_date"], today)
        if d and (d - today).days <= days:
            out.append({"date": d, "left": (d - today).days, "category": r["category"], "kind": r["kind"],
                        "amount": r["amount"], "description": r["description"]})
    return sorted(out, key=lambda x: x["date"])
