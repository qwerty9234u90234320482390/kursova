"""Автоматичні короткі висновки на основі таблиці періодів."""


def _n(value):
    return f"{value:,.0f}".replace(",", " ")


def build(table, series, forecast, runway_months):
    """table - періоди з прибутком; series - {категорія: суми за періодами}."""
    out = []
    drops = [r for r in table if r["increase"] is not None]
    if drops:
        worst = min(drops, key=lambda r: r["increase"])
        if worst["increase"] < -10:
            out.append(f"Прибуток у періоді {worst['label']} знизився на {abs(worst['increase']):.1f} % "
                       "порівняно з попереднім періодом.")
    if len(table) >= 2:
        best = None
        for name, vals in series.items():
            if len(vals) >= 2 and vals[-2] > 0:
                growth = (float(vals[-1]) - float(vals[-2])) / float(vals[-2]) * 100
                if growth > 10 and (best is None or growth > best[1]):
                    best = (name, growth)
        if best:
            m = table[-1]["margin"]
            tail = f", рентабельність періоду — {m:.2f} %" if m is not None else ""
            out.append(f"Витрати на «{best[0]}» зросли на {best[1]:.1f} % у періоді {table[-1]['label']}{tail}.")
    if forecast is not None and table:
        avg = sum(float(r["profit"]) for r in table) / len(table)
        if avg > 0 and abs(forecast - avg) / avg >= 0.05:
            word = "нижчий" if forecast < avg else "вищий"
            out.append(f"Прогноз прибутку на наступний період ({_n(forecast)}) {word} за середній "
                       f"({_n(avg)}) на {abs(forecast - avg) / avg * 100:.1f} %.")
    if runway_months is not None:
        if runway_months < 6:
            out.append(f"Запас ходу становить {runway_months:.1f} міс. за нульових доходів — нижче безпечних 6 місяців.")
        else:
            out.append(f"Запас ходу становить {runway_months:.1f} міс. за нульових доходів.")
    return out[:4] or ["Помітних відхилень за обраний період не виявлено."]
