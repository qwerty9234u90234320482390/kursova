"""SQL-запити до БД. Усі значення передаються параметрами (захист від SQL-ін'єкцій).

Кожен запит обмежений поточним бізнесом (g.business_id): користувач бачить лише дані своїх бізнесів.
Суми у валюті cur перераховуються за курсом НБУ на дату кожної операції (таблиця fx_rates).
"""
from flask import g

from .db import get_conn

# Одиниця групування підставляється лише з білого списку, а не з введення користувача.
GROUPS = {"month": "month", "quarter": "quarter", "year": "year"}

DEFAULT_CATEGORIES = [
    ("Продаж товарів", "income", None, "operating"), ("Послуги", "income", None, "operating"),
    ("Оренда", "expense", "fixed", "operating"), ("Зарплата", "expense", "fixed", "operating"),
    ("Закупівля товарів", "expense", "variable", "operating"), ("Маркетинг", "expense", "variable", "operating"),
    ("Податки", "expense", "variable", "tax"), ("Амортизація", "expense", "fixed", "depreciation"),
]

_PERIOD = """
    t.business_id = %(b)s
    AND (%(df)s::date IS NULL OR t.op_date >= %(df)s::date)
    AND (%(dt)s::date IS NULL OR t.op_date <= %(dt)s::date)
"""
# курс на дату операції: останній відомий до неї, інакше найраніший; для гривні — 1
_FX = """LEFT JOIN LATERAL (SELECT COALESCE(
        (SELECT rate FROM fx_rates WHERE code = %(cur)s AND rate_date <= t.op_date ORDER BY rate_date DESC LIMIT 1),
        (SELECT rate FROM fx_rates WHERE code = %(cur)s ORDER BY rate_date LIMIT 1), 1) AS rate) fx ON true"""


def _sum(cond=None):
    """Сума в обраній валюті, округлена до копійок (за потреби — з умовою FILTER)."""
    flt = f" FILTER (WHERE {cond})" if cond else ""
    return f"ROUND(COALESCE(SUM(t.amount / fx.rate){flt}, 0), 2)"


def _rows(sql, params=None):
    return get_conn().execute(sql, {"b": g.get("business_id"), **(params or {})}).fetchall()


def _exec(sql, params=None):
    conn = get_conn()
    cur = conn.execute(sql, {"b": g.get("business_id"), **(params or {})})
    conn.commit()
    return cur


# ---------- категорії ----------
def categories():
    return _rows("SELECT id, name, kind, cost_type, group_name FROM categories "
                 "WHERE business_id = %(b)s ORDER BY kind, name")


def categories_usage():
    return _rows("""SELECT c.id, c.name, c.kind, c.cost_type, c.group_name,
                           (SELECT COUNT(*) FROM transactions t WHERE t.category_id = c.id) AS uses
                    FROM categories c WHERE c.business_id = %(b)s ORDER BY c.kind, c.name""")


def get_category(cid):
    rows = _rows("SELECT id, name, kind, cost_type, group_name FROM categories "
                 "WHERE id = %(id)s AND business_id = %(b)s", {"id": cid})
    return rows[0] if rows else None


def category_uses(cid):
    return _rows("SELECT (SELECT COUNT(*) FROM transactions WHERE category_id = %(id)s) + "
                 "(SELECT COUNT(*) FROM recurring WHERE category_id = %(id)s) AS n", {"id": cid})[0]["n"]


def save_category(d, cid=None):
    """Створює або оновлює категорію; повертає False, якщо така назва й тип уже існують."""
    import psycopg
    conn = get_conn()
    try:
        if cid is None:
            conn.execute("INSERT INTO categories (business_id, name, kind, cost_type, group_name) "
                         "VALUES (%(b)s, %(name)s, %(kind)s, %(cost_type)s, %(group_name)s)",
                         {"b": g.business_id, **d})
        else:
            conn.execute("UPDATE categories SET name = %(name)s, kind = %(kind)s, cost_type = %(cost_type)s, "
                         "group_name = %(group_name)s WHERE id = %(id)s AND business_id = %(b)s",
                         {"b": g.business_id, "id": cid, **d})
        conn.commit()
        return True
    except psycopg.errors.UniqueViolation:
        conn.rollback()
        return False


def delete_category(cid):
    _exec("DELETE FROM categories WHERE id = %(id)s AND business_id = %(b)s", {"id": cid})


# ---------- звіти (суми в обраній валюті) ----------
def period_summary(date_from, date_to, group, cur="UAH"):
    """Доходи та витрати, згруповані за періодами."""
    unit = GROUPS[group]
    sql = f"""
        SELECT date_trunc('{unit}', t.op_date)::date AS period,
               {_sum("c.kind = 'income'")} AS income, {_sum("c.kind = 'expense'")} AS expense
        FROM transactions t JOIN categories c ON c.id = t.category_id {_FX}
        WHERE {_PERIOD} GROUP BY period ORDER BY period"""
    return _rows(sql, {"df": date_from, "dt": date_to, "cur": cur})


def expense_by_category(date_from, date_to, cur="UAH"):
    sql = f"""
        SELECT c.name, {_sum()} AS amount
        FROM transactions t JOIN categories c ON c.id = t.category_id {_FX}
        WHERE c.kind = 'expense' AND {_PERIOD}
        GROUP BY c.name ORDER BY amount DESC"""
    return _rows(sql, {"df": date_from, "dt": date_to, "cur": cur})


def cost_split(date_from, date_to, cur="UAH"):
    """Сума постійних і змінних витрат за період."""
    sql = f"""
        SELECT {_sum("c.cost_type = 'fixed'")} AS fixed, {_sum("c.cost_type = 'variable'")} AS variable
        FROM transactions t JOIN categories c ON c.id = t.category_id {_FX}
        WHERE c.kind = 'expense' AND {_PERIOD}"""
    return _rows(sql, {"df": date_from, "dt": date_to, "cur": cur})[0]


def category_period(date_from, date_to, group, cur="UAH"):
    """Витрати за категоріями в розрізі періодів."""
    unit = GROUPS[group]
    sql = f"""
        SELECT date_trunc('{unit}', t.op_date)::date AS period, c.name, {_sum()} AS amount
        FROM transactions t JOIN categories c ON c.id = t.category_id {_FX}
        WHERE c.kind = 'expense' AND {_PERIOD}
        GROUP BY period, c.name"""
    return _rows(sql, {"df": date_from, "dt": date_to, "cur": cur})


def group_split(date_from, date_to, cur="UAH"):
    """Витрати за групами: операційні, податки, амортизація, відсотки."""
    sql = f"""
        SELECT {_sum("c.group_name = 'operating'")} AS operating,
               {_sum("c.group_name = 'depreciation'")} AS depreciation,
               {_sum("c.group_name = 'tax'")} AS tax, {_sum("c.group_name = 'interest'")} AS interest
        FROM transactions t JOIN categories c ON c.id = t.category_id {_FX}
        WHERE c.kind = 'expense' AND {_PERIOD}"""
    return _rows(sql, {"df": date_from, "dt": date_to, "cur": cur})[0]


def top_expenses(period_start, group, cur="UAH"):
    """Найбільші категорії витрат в одному періоді (для аналізу провалів)."""
    unit = GROUPS[group]
    sql = f"""
        SELECT c.name, {_sum()} AS amount
        FROM transactions t JOIN categories c ON c.id = t.category_id {_FX}
        WHERE c.kind = 'expense' AND t.business_id = %(b)s
          AND date_trunc('{unit}', t.op_date)::date = %(s)s::date
        GROUP BY c.name ORDER BY amount DESC LIMIT 3"""
    return _rows(sql, {"s": period_start, "cur": cur})


def cash_totals():
    """Усі доходи й витрати за весь час у гривнях (для залишку коштів)."""
    return _rows("""
        SELECT COALESCE(SUM(t.amount) FILTER (WHERE c.kind = 'income'), 0)  AS income,
               COALESCE(SUM(t.amount) FILTER (WHERE c.kind = 'expense'), 0) AS expense
        FROM transactions t JOIN categories c ON c.id = t.category_id
        WHERE t.business_id = %(b)s""")[0]


# ---------- операції ----------
def list_records(date_from, date_to, category_id=None, kind=None, text=None, limit=300):
    sql = f"""
        SELECT t.id, t.op_date, t.amount, t.description, c.name AS category, c.kind,
               (t.recurring_id IS NOT NULL) AS auto
        FROM transactions t JOIN categories c ON c.id = t.category_id
        WHERE {_PERIOD}
          AND (%(cat)s::int IS NULL OR t.category_id = %(cat)s::int)
          AND (%(kind)s::text IS NULL OR c.kind = %(kind)s::text)
          AND (%(q)s::text IS NULL OR t.description ILIKE '%%' || %(q)s::text || '%%')
        ORDER BY t.op_date DESC, t.id DESC LIMIT %(lim)s"""
    return _rows(sql, {"df": date_from, "dt": date_to, "cat": category_id, "kind": kind,
                       "q": text, "lim": limit})


def get_record(record_id):
    rows = _rows("SELECT id, category_id, op_date, amount, description FROM transactions "
                 "WHERE id = %(id)s AND business_id = %(b)s", {"id": record_id})
    return rows[0] if rows else None


def insert_record(d):
    _exec("INSERT INTO transactions (business_id, category_id, op_date, amount, description) "
          "VALUES (%(b)s, %(category_id)s, %(op_date)s, %(amount)s, %(description)s)", d)


def update_record(record_id, d):
    _exec("UPDATE transactions SET category_id = %(category_id)s, op_date = %(op_date)s, "
          "amount = %(amount)s, description = %(description)s WHERE id = %(id)s AND business_id = %(b)s",
          {**d, "id": record_id})


def delete_record(record_id):
    _exec("DELETE FROM transactions WHERE id = %(id)s AND business_id = %(b)s", {"id": record_id})


def date_bounds():
    r = _rows("SELECT MIN(op_date) AS first, MAX(op_date) AS last FROM transactions "
              "WHERE business_id = %(b)s")[0]
    return r["first"], r["last"]


# ---------- налаштування та план ----------
def get_setting(key):
    rows = _rows("SELECT value FROM settings WHERE business_id = %(b)s AND key = %(k)s", {"k": key})
    return rows[0]["value"] if rows else None


def set_setting(key, value):
    _exec("INSERT INTO settings (business_id, key, value) VALUES (%(b)s, %(k)s, %(v)s) "
          "ON CONFLICT (business_id, key) DO UPDATE SET value = EXCLUDED.value", {"k": key, "v": value})


def get_plan(year, quarter):
    rows = _rows("SELECT income_target, profit_target FROM plans "
                 "WHERE business_id = %(b)s AND year = %(y)s AND quarter = %(q)s", {"y": year, "q": quarter})
    return rows[0] if rows else None


def set_plan(year, quarter, income_target, profit_target):
    _exec("INSERT INTO plans (business_id, year, quarter, income_target, profit_target) "
          "VALUES (%(b)s, %(y)s, %(q)s, %(i)s, %(p)s) ON CONFLICT (business_id, year, quarter) "
          "DO UPDATE SET income_target = EXCLUDED.income_target, profit_target = EXCLUDED.profit_target",
          {"y": year, "q": quarter, "i": income_target, "p": profit_target})


# ---------- бюджет за категоріями ----------
def budget_rows(month):
    """Статті витрат: бюджет і факт (у гривнях) за місяць."""
    return _rows("""
        SELECT c.id, c.name, bu.amount AS budget,
               COALESCE((SELECT SUM(t.amount) FROM transactions t WHERE t.category_id = c.id
                         AND date_trunc('month', t.op_date)::date = %(m)s::date), 0) AS fact
        FROM categories c LEFT JOIN budgets bu ON bu.category_id = c.id AND bu.month = %(m)s::date
        WHERE c.business_id = %(b)s AND c.kind = 'expense' ORDER BY c.name""", {"m": month})


def set_budget(category_id, month, amount):
    """Зберігає бюджет статті; порожнє значення видаляє рядок."""
    if amount is None:
        _exec("DELETE FROM budgets WHERE category_id = %(c)s AND month = %(m)s AND business_id = %(b)s",
              {"c": category_id, "m": month})
    else:
        _exec("INSERT INTO budgets (business_id, category_id, month, amount) VALUES (%(b)s, %(c)s, %(m)s, %(a)s) "
              "ON CONFLICT (category_id, month) DO UPDATE SET amount = EXCLUDED.amount",
              {"c": category_id, "m": month, "a": amount})


def copy_budget(src, dst):
    """Копіює бюджет з місяця src у місяць dst (наявні значення не перезаписуються)."""
    _exec("INSERT INTO budgets (business_id, category_id, month, amount) "
          "SELECT business_id, category_id, %(d)s::date, amount FROM budgets "
          "WHERE business_id = %(b)s AND month = %(s)s::date ON CONFLICT (category_id, month) DO NOTHING",
          {"s": src, "d": dst})


# ---------- повторювані операції ----------
def list_recurring(active_only=False):
    return _rows("""SELECT r.*, c.name AS category, c.kind FROM recurring r JOIN categories c ON c.id = r.category_id
                    WHERE r.business_id = %(b)s AND (NOT %(a)s OR r.active) ORDER BY c.kind, r.day_of_month, r.id""",
                 {"a": active_only})


def get_recurring(rid):
    rows = _rows("SELECT * FROM recurring WHERE id = %(id)s AND business_id = %(b)s", {"id": rid})
    return rows[0] if rows else None


def save_recurring(d, rid=None):
    if rid is None:
        _exec("INSERT INTO recurring (business_id, category_id, amount, description, day_of_month, start_date, end_date) "
              "VALUES (%(b)s, %(category_id)s, %(amount)s, %(description)s, %(day)s, %(start)s, %(end)s)", d)
    else:
        _exec("UPDATE recurring SET category_id = %(category_id)s, amount = %(amount)s, description = %(description)s, "
              "day_of_month = %(day)s, start_date = %(start)s, end_date = %(end)s "
              "WHERE id = %(id)s AND business_id = %(b)s", {**d, "id": rid})


def toggle_recurring(rid):
    _exec("UPDATE recurring SET active = NOT active WHERE id = %(id)s AND business_id = %(b)s", {"id": rid})


def delete_recurring(rid):
    _exec("DELETE FROM recurring WHERE id = %(id)s AND business_id = %(b)s", {"id": rid})


def insert_generated(rec, dates):
    """Створює операції за шаблоном; повторний виклик не дублює записи."""
    conn = get_conn()
    for d in dates:
        conn.execute(
            "INSERT INTO transactions (business_id, category_id, op_date, amount, description, recurring_id) "
            "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            (rec["business_id"], rec["category_id"], d, rec["amount"], rec["description"], rec["id"]))
    conn.execute("UPDATE recurring SET last_generated = %s WHERE id = %s", (max(dates), rec["id"]))
    conn.commit()


def all_recurring_businesses():
    """Бізнеси з активними шаблонами (для фонового завдання)."""
    return [r["business_id"] for r in get_conn().execute(
        "SELECT DISTINCT business_id FROM recurring WHERE active").fetchall()]


# ---------- курси валют (кеш НБУ) ----------
def fx_bounds(code):
    r = get_conn().execute("SELECT MIN(rate_date) AS a, MAX(rate_date) AS b FROM fx_rates WHERE code = %s",
                           (code,)).fetchone()
    return r["a"], r["b"]


def fx_store(code, rates):
    conn = get_conn()
    for d, value in rates.items():
        conn.execute("INSERT INTO fx_rates (code, rate_date, rate) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                     (code, d, value))
    conn.commit()


# ---------- розсилка за розкладом ----------
def list_schedules():
    return _rows("SELECT * FROM report_schedules WHERE business_id = %(b)s ORDER BY id")


def add_schedule(d):
    _exec("INSERT INTO report_schedules (business_id, email, recipient, weekday, hour, currency, period_days) "
          "VALUES (%(b)s, %(email)s, %(recipient)s, %(weekday)s, %(hour)s, %(currency)s, %(period_days)s)", d)


def delete_schedule(sid):
    _exec("DELETE FROM report_schedules WHERE id = %(id)s AND business_id = %(b)s", {"id": sid})


def all_schedules():
    return get_conn().execute("SELECT * FROM report_schedules ORDER BY id").fetchall()


def claim_schedule(sid, today):
    """Атомарно «забирає» розсилку на сьогодні: лише один процес отримає True."""
    conn = get_conn()
    row = conn.execute("UPDATE report_schedules SET last_sent = %s WHERE id = %s "
                       "AND (last_sent IS NULL OR last_sent < %s) RETURNING id", (today, sid, today)).fetchone()
    conn.commit()
    return row is not None


def set_schedule_status(sid, status):
    conn = get_conn()
    conn.execute("UPDATE report_schedules SET last_status = %s WHERE id = %s", (status[:200], sid))
    conn.commit()


# ---------- користувачі, бізнеси, ролі ----------
def get_user_by_username(username):
    rows = get_conn().execute("SELECT id, username, password_hash FROM users WHERE username = %s",
                              (username,)).fetchall()
    return rows[0] if rows else None


def user_businesses(user_id):
    return get_conn().execute(
        "SELECT b.id, b.name, m.role FROM memberships m JOIN businesses b ON b.id = m.business_id "
        "WHERE m.user_id = %s ORDER BY b.id", (user_id,)).fetchall()


def create_business(user_id, name):
    """Створює бізнес зі стандартними категоріями; користувач стає власником."""
    conn = get_conn()
    bid = conn.execute("INSERT INTO businesses (name) VALUES (%s) RETURNING id", (name,)).fetchone()["id"]
    conn.execute("INSERT INTO memberships (user_id, business_id, role) VALUES (%s, %s, 'owner')", (user_id, bid))
    for c in DEFAULT_CATEGORIES:
        conn.execute("INSERT INTO categories (business_id, name, kind, cost_type, group_name) "
                     "VALUES (%s, %s, %s, %s, %s)", (bid, *c))
    conn.commit()
    return bid


def create_user(username, password_hash):
    """Створює користувача та його бізнес; повертає id або None, якщо логін зайнятий.

    Перший користувач отримує у власність демонстраційний бізнес без власника (з seed.sql).
    """
    import psycopg  # імпорт тут, щоб тести працювали без драйвера

    conn = get_conn()
    try:
        uid = conn.execute("INSERT INTO users (username, password_hash) VALUES (%s, %s) RETURNING id",
                           (username, password_hash)).fetchone()["id"]
        orphan = conn.execute(
            "SELECT b.id FROM businesses b WHERE NOT EXISTS (SELECT 1 FROM memberships m WHERE m.business_id = b.id) "
            "ORDER BY b.id LIMIT 1 FOR UPDATE SKIP LOCKED").fetchone()
        if orphan:
            conn.execute("INSERT INTO memberships (user_id, business_id, role) VALUES (%s, %s, 'owner')",
                         (uid, orphan["id"]))
            conn.commit()
        else:
            conn.commit()
            create_business(uid, f"Бізнес {username}")
        return uid
    except psycopg.errors.UniqueViolation:
        conn.rollback()
        return None


def members():
    return _rows("SELECT u.id, u.username, m.role FROM memberships m JOIN users u ON u.id = m.user_id "
                 "WHERE m.business_id = %(b)s ORDER BY m.role, u.username")


def add_member(username, role):
    """Додає наявного користувача до бізнесу; False — користувача не знайдено."""
    rows = _exec("INSERT INTO memberships (user_id, business_id, role) SELECT id, %(b)s, %(r)s FROM users "
                 "WHERE username = %(u)s ON CONFLICT (user_id, business_id) DO UPDATE SET role = EXCLUDED.role "
                 "RETURNING user_id", {"u": username, "r": role}).fetchall()
    return bool(rows)


def owners_count():
    return _rows("SELECT COUNT(*) AS n FROM memberships WHERE business_id = %(b)s AND role = 'owner'")[0]["n"]


def member_role(user_id):
    rows = _rows("SELECT role FROM memberships WHERE business_id = %(b)s AND user_id = %(u)s", {"u": user_id})
    return rows[0]["role"] if rows else None


def remove_member(user_id):
    _exec("DELETE FROM memberships WHERE business_id = %(b)s AND user_id = %(u)s", {"u": user_id})


def rename_business(name):
    _exec("UPDATE businesses SET name = %(n)s WHERE id = %(b)s", {"n": name})
