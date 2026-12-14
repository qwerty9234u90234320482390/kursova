"""Перевірка даних, введених користувачем у форму запису."""
from datetime import date
from decimal import Decimal, InvalidOperation

MAX_AMOUNT = Decimal("999999999999.99")


def parse_record(form, categories):
    """Повертає (дані, помилки). categories - словник {id: рядок категорії}."""
    errors = []
    data = {}

    raw_date = (form.get("op_date") or "").strip()
    try:
        data["op_date"] = date.fromisoformat(raw_date)
        if data["op_date"].year < 2000:
            errors.append("Дата не може бути раніше 2000 року.")
    except ValueError:
        errors.append("Вкажіть коректну дату.")

    raw_amount = (form.get("amount") or "").strip().replace(" ", "").replace(",", ".")
    try:
        amount = Decimal(raw_amount)
        if not amount.is_finite() or amount <= 0:
            errors.append("Сума має бути додатним числом.")
        elif amount > MAX_AMOUNT:
            errors.append("Сума завелика.")
        elif amount.as_tuple().exponent < -2:
            errors.append("Сума може мати не більше двох знаків після коми.")
        else:
            data["amount"] = amount
    except InvalidOperation:
        errors.append("Вкажіть суму числом.")

    try:
        category_id = int(form.get("category_id", ""))
        if category_id not in categories:
            raise ValueError
        data["category_id"] = category_id
    except ValueError:
        errors.append("Оберіть категорію зі списку.")

    description = (form.get("description") or "").strip()
    if len(description) > 255:
        errors.append("Опис не може бути довшим за 255 символів.")
    data["description"] = description
    return data, errors


def _decimal(raw, label, errors, allow_empty=False, minimum=None):
    raw = (raw or "").strip().replace(" ", "").replace(",", ".")
    if not raw and allow_empty:
        return None
    try:
        value = Decimal(raw)
        if not value.is_finite() or abs(value) > MAX_AMOUNT or value.as_tuple().exponent < -2:
            raise InvalidOperation
        if minimum is not None and value < minimum:
            errors.append(f"«{label}» не може бути меншим за {minimum}.")
            return None
        return value
    except InvalidOperation:
        errors.append(f"«{label}»: вкажіть коректне число (до двох знаків після коми).")
        return None


def parse_settings(form):
    """Перевіряє форму налаштувань: початковий залишок та квартальний план."""
    errors = []
    try:
        year, quarter = int(form.get("year", "")), int(form.get("quarter", ""))
        if not (2000 <= year <= 2100 and 1 <= quarter <= 4):
            raise ValueError
    except ValueError:
        errors.append("Вкажіть коректні рік (2000–2100) і квартал (1–4).")
        year = quarter = None
    data = {
        "year": year, "quarter": quarter,
        "opening_cash": _decimal(form.get("opening_cash"), "Початковий залишок", errors, minimum=Decimal(0)),
        "income_target": _decimal(form.get("income_target"), "План доходів", errors, True, Decimal(0)),
        "profit_target": _decimal(form.get("profit_target"), "План прибутку", errors, True),
    }
    return data, errors


ROLES = {"owner": "власник", "accountant": "бухгалтер", "viewer": "лише перегляд"}
GROUPS = {"operating": "операційні", "tax": "податки", "depreciation": "амортизація", "interest": "відсотки"}


def parse_category(form):
    """Назва, тип, постійні/змінні та група EBITDA (для доходів — лише операційні без типу витрат)."""
    errors, name = [], (form.get("name") or "").strip()
    kind = form.get("kind")
    if not 1 <= len(name) <= 100:
        errors.append("Назва: від 1 до 100 символів.")
    if kind not in ("income", "expense"):
        errors.append("Оберіть тип категорії.")
    cost_type = form.get("cost_type") if kind == "expense" else None
    group = form.get("group_name") if kind == "expense" else "operating"
    if kind == "expense" and cost_type not in ("fixed", "variable"):
        errors.append("Оберіть: постійні чи змінні витрати.")
    if group not in GROUPS:
        errors.append("Оберіть групу витрат.")
    return {"name": name, "kind": kind, "cost_type": cost_type, "group_name": group}, errors


def parse_month(raw, default):
    """Місяць у форматі РРРР-ММ -> перше число місяця."""
    try:
        y, m = (raw or "").split("-")
        return date(int(y), int(m), 1)
    except (ValueError, TypeError):
        return default


def parse_budget_amount(raw, errors, name):
    raw = (raw or "").strip().replace(" ", "").replace(",", ".")
    if not raw:
        return None
    try:
        v = Decimal(raw)
        if not v.is_finite() or v <= 0 or v > MAX_AMOUNT or v.as_tuple().exponent < -2:
            raise InvalidOperation
        return v
    except InvalidOperation:
        errors.append(f"«{name}»: сума має бути додатним числом (до двох знаків після коми).")
        return None


def parse_recurring(form, categories):
    """Шаблон повторюваної операції: категорія, сума, день місяця, початок і кінець."""
    base, errors = parse_record({**form, "op_date": form.get("start") or ""}, categories)
    data = {"category_id": base.get("category_id"), "amount": base.get("amount"),
            "description": base["description"], "start": base.get("op_date"), "end": None}
    try:
        data["day"] = int(form.get("day", ""))
        if not 1 <= data["day"] <= 31:
            raise ValueError
    except ValueError:
        errors.append("День місяця: число від 1 до 31.")
    if (form.get("end") or "").strip():
        try:
            data["end"] = date.fromisoformat(form["end"].strip())
            if data["start"] and data["end"] < data["start"]:
                errors.append("Дата завершення раніше за дату початку.")
        except ValueError:
            errors.append("Некоректна дата завершення.")
    return data, [e.replace("Вкажіть коректну дату.", "Вкажіть коректну дату початку.") for e in errors]
