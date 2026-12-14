"""Маршрути вебзастосунку."""
import csv
import io
import re
import time
from collections import deque
from datetime import date, timedelta
from decimal import Decimal

from flask import (Blueprint, Response, abort, current_app, flash, g, jsonify, redirect,
                   render_template, request, session, url_for)

from . import calculations as calc
from . import fx, insights, mailer, pdf_report, recurring
from . import repository as repo
from .auth import OWNER, WRITE, need
from .validators import parse_record, parse_settings

bp = Blueprint("main", __name__)

DAYS = ["понеділок", "вівторок", "середа", "четвер", "пʼятниця", "субота", "неділя"]
GROUP_NAMES = {"month": "місяць", "quarter": "квартал", "year": "рік"}


def _parse_date(raw, label, errors):
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        errors.append(f"Некоректна дата «{label}».")
        return None


def _filters():
    """Зчитує параметри періоду, групування та кількості періодів k."""
    errors = []
    f = {
        "date_from": _parse_date(request.args.get("date_from"), "від", errors),
        "date_to": _parse_date(request.args.get("date_to"), "до", errors),
        "group": request.args.get("group", "month"),
        "cur": request.args.get("cur", "UAH"),
    }
    if f["cur"] not in fx.CURRENCIES:
        f["cur"] = "UAH"
    if f["group"] not in GROUP_NAMES:
        f["group"] = "month"
    try:
        f["k"] = min(max(int(request.args.get("k", 3)), 1), 12)
    except ValueError:
        f["k"] = 3
    if f["date_from"] and f["date_to"] and f["date_from"] > f["date_to"]:
        errors.append("Дата «від» пізніша за дату «до».")
        f["date_from"] = f["date_to"] = None
    return f, errors


def _label(d, group):
    if group == "month":
        return d.strftime("%Y-%m")
    if group == "quarter":
        return f"{d.year}-Q{(d.month - 1) // 3 + 1}"
    return str(d.year)


def _periods(rows, group):
    """Будує таблицю періодів із прибутком, рентабельністю та темпами зміни."""
    table, prev_profit = [], None
    for r in rows:
        profit = calc.net_profit(r["income"], r["expense"])
        table.append({
            "period": r["period"], "label": _label(r["period"], group),
            "income": r["income"], "expense": r["expense"], "profit": profit,
            "margin": calc.profitability(profit, r["income"]),
            "growth": calc.growth_rate(profit, prev_profit),
            "increase": calc.growth_increase(profit, prev_profit),
        })
        prev_profit = profit
    return table


def _quarter_bounds(ref):
    q = (ref.month - 1) // 3 + 1
    start = date(ref.year, 3 * q - 2, 1)
    end = (date(ref.year + 1, 1, 1) if q == 4 else date(ref.year, 3 * q + 1, 1)) - timedelta(days=1)
    return ref.year, q, start, end


def _context(f):
    """Збирає всі показники дашборда, звіту та експорту (суми вже в обраній валюті)."""
    cur = f["cur"]
    rate = fx.rate(cur)               # поточний курс: лише для залишку коштів і плану (це не операції)
    if rate is None or not fx.ensure(cur, f["date_from"], f["date_to"]):
        flash("Курс НБУ тимчасово недоступний — показано гривню.")
        f["cur"] = cur = "UAH"
        rate = Decimal(1)

    def sc(v):
        return (Decimal(v) / rate).quantize(Decimal("0.01"))

    table = _periods(repo.period_summary(f["date_from"], f["date_to"], f["group"], cur=cur), f["group"])
    income = calc.total(r["income"] for r in table)
    expense = calc.total(r["expense"] for r in table)
    profit = calc.net_profit(income, expense)
    profits = [r["profit"] for r in table]
    forecast = calc.forecast_mean(profits, f["k"])
    delta = {k: (calc.delta_pct(table[-1][k], table[-2][k]) if len(table) >= 2 else None)
             for k in ("income", "expense", "profit")}

    # квартальний план: квартал кінцевої дати фільтра (або поточний)
    year, quarter, q_start, q_end = _quarter_bounds(f["date_to"] or date.today())
    raw_plan = repo.get_plan(year, quarter)
    plan = None
    if raw_plan:
        q_rows = repo.period_summary(q_start, q_end, "quarter", cur=cur)
        fact_income = calc.total(r["income"] for r in q_rows)
        fact_profit = calc.total(r["income"] - r["expense"] for r in q_rows)
        target_income = sc(raw_plan["income_target"]) if raw_plan["income_target"] is not None else None
        target_profit = sc(raw_plan["profit_target"]) if raw_plan["profit_target"] is not None else None
        plan = {"label": f"Q{quarter} {year}", "income_fact": fact_income, "income_target": target_income,
                "income_progress": calc.plan_progress(fact_income, target_income),
                "profit_target": target_profit, "profit_gap": calc.plan_gap(fact_profit, target_profit)}

    # життєздатність: залишок коштів, темп витрат, запас ходу, EBITDA
    totals = repo.cash_totals()
    opening = repo.get_setting("opening_cash") or Decimal(0)
    cash = sc(opening + totals["income"] - totals["expense"])
    last_months = repo.period_summary(None, None, "month", cur=cur)[-3:]
    burn = calc.burn_rate([r["expense"] for r in last_months])
    runway = calc.runway(cash, burn)
    split = repo.group_split(f["date_from"], f["date_to"], cur=cur)
    ebitda = income - split["operating"]
    ebit = ebitda - split["depreciation"]

    index = {r["period"]: i for i, r in enumerate(table)}
    series = {}
    for r in repo.category_period(f["date_from"], f["date_to"], f["group"], cur=cur):
        if r["period"] in index:
            series.setdefault(r["name"], [0.0] * len(table))[index[r["period"]]] = float(r["amount"])
    structure = repo.expense_by_category(f["date_from"], f["date_to"], cur=cur)
    chart = {
        "labels": [r["label"] for r in table], "starts": [r["period"].isoformat() for r in table],
        "income": [float(r["income"]) for r in table], "expense": [float(r["expense"]) for r in table],
        "profit": [float(r["profit"]) for r in table],
        "anomalies": [i for i, r in enumerate(table) if r["increase"] is not None and r["increase"] < -15],
        "cat_labels": [r["name"] for r in structure], "cat_values": [float(r["amount"]) for r in structure],
        "group": f["group"], "cur": f["cur"],
    }
    return dict(
        f=f, cur=f["cur"], groups=GROUP_NAMES, args=request.args.to_dict(), table=table, chart=chart,
        income=income, expense=expense, profit=profit, margin=calc.profitability(profit, income),
        forecast=forecast, mape=calc.mape(profits, f["k"]), delta=delta, plan=plan,
        cash=cash, burn=burn, runway=runway, ebitda=ebitda,
        ebitda_margin=calc.profitability(ebitda, income), operating_margin=calc.profitability(ebit, income),
        insights=insights.build(table, series, forecast, runway),
    )


@bp.get("/")
def dashboard():
    f, errors = _filters()
    for e in errors:
        flash(e)
    recurring.run_due()
    reminders = recurring.upcoming(repo.list_recurring(), date.today())
    return render_template("dashboard.html", reminders=reminders, **_context(f))


@bp.get("/report")
def report():
    f, errors = _filters()
    for e in errors:
        flash(e)
    return render_template("report.html", today=date.today(), **_context(f))


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
NAME_RE = re.compile(r"^[^\W\d_]+(?:[ '’-][^\W\d_]+)*$")   # лише літери, пробіл, апостроф, дефіс
_SENT = {}          # id користувача -> часові мітки відправлень (обмеження частоти)
MAX_EMAILS, WINDOW = 5, 600


def _allow_send(user_id):
    """Не більше 5 листів за 10 хвилин на користувача."""
    now, stamps = time.time(), _SENT.setdefault(user_id, deque())
    while stamps and now - stamps[0] > WINDOW:
        stamps.popleft()
    if len(stamps) >= MAX_EMAILS:
        return False
    stamps.append(now)
    return True


def _pdf(f, recipient=None):
    ctx = _context(f)
    name = f"report_{ctx['cur']}_{date.today().isoformat()}.pdf"
    return ctx, pdf_report.build_pdf(ctx, date.today(), recipient), name


@bp.get("/documents")
def documents():
    """Сторінка «Документи»: звіти, експорт і надсилання поштою."""
    f, errors = _filters()
    for e in errors:
        flash(e)
    return render_template("documents.html", f=f, groups=GROUP_NAMES, args=request.args.to_dict(),
                           smtp_ok=bool(current_app.config.get("SMTP_HOST")),
                           schedules=repo.list_schedules() if g.role in OWNER else [], days=DAYS)


@bp.get("/report.pdf")
def report_pdf():
    f, _ = _filters()
    _, pdf, name = _pdf(f)
    return Response(pdf, mimetype="application/pdf",
                    headers={"Content-Disposition": f'{"attachment" if request.args.get("download") else "inline"}; filename="{name}"'})


@bp.post("/report/send")
@need(*WRITE)
def send_report():
    """Надсилає PDF-звіт на вказану адресу."""
    f, _ = _filters()
    target = url_for("main.documents", **request.args.to_dict())
    email = (request.form.get("email") or "").strip()
    first = (request.form.get("first_name") or "").strip()
    last = (request.form.get("last_name") or "").strip()
    if not all(len(n) <= 50 and NAME_RE.match(n) for n in (first, last)):
        flash("Вкажіть ім’я та прізвище (лише літери, до 50 символів).")
    elif len(email) > 254 or not EMAIL_RE.match(email):
        flash("Вкажіть коректну адресу електронної пошти.")
    elif not current_app.config.get("SMTP_HOST"):
        flash("Надсилання пошти не налаштовано: вкажіть SMTP_HOST у змінних середовища.")
    elif not _allow_send(session["user_id"]):
        flash("Забагато відправлень: не більше 5 листів за 10 хвилин.")
    else:
        who = f"{first} {last}"
        ctx, pdf, name = _pdf(f, who)
        body = (f"Шановний(а) {who},\n\nу вкладенні — фінансовий звіт ({ctx['cur']}), сформований {date.today()}.\n"
                f"Доходи: {ctx['income']}, витрати: {ctx['expense']}, чистий прибуток: {ctx['profit']}.\n"
                "Докладніше — у вкладеному PDF.\n\nЗ повагою,\nLedgerPro")
        try:
            mailer.send_report(current_app.config, email, f"Фінансовий звіт для {who} — {date.today()}",
                               body, pdf, name)
            flash(f"Звіт надіслано на {email}.", "ok")
        except mailer.MailError as exc:
            flash(str(exc))
    return redirect(target)


@bp.get("/export.csv")
def export_csv():
    f, _ = _filters()
    ctx = _context(f)
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";")
    writer.writerow(["Період", "Доходи", "Витрати", "Прибуток", "Рентабельність, %", "Темп зростання, %"])
    for r in ctx["table"]:
        writer.writerow([r["label"], r["income"], r["expense"], r["profit"],
                         "" if r["margin"] is None else f"{r['margin']:.2f}",
                         "" if r["growth"] is None else f"{r['growth']:.2f}"])
    body = "\ufeff" + out.getvalue()                 # BOM, щоб Excel розпізнав UTF-8
    name = f"report_{ctx['cur']}_{date.today().isoformat()}.csv"
    return Response(body, mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@bp.get("/api/top-expenses")
def api_top_expenses():
    """Топ-3 витрат періоду: пояснення провалу прибутку (клік по точці графіка)."""
    try:
        start = date.fromisoformat(request.args.get("period", ""))
    except ValueError:
        abort(400)
    group = request.args.get("group", "month")
    if group not in GROUP_NAMES:
        abort(400)
    cur = request.args.get("cur", "UAH")
    cur = cur if cur in fx.CURRENCIES else "UAH"
    return jsonify([{"name": r["name"], "amount": float(r["amount"])}
                    for r in repo.top_expenses(start, group, cur=cur)])


@bp.route("/settings", methods=["GET", "POST"])
@need(*OWNER)
def settings():
    errors = []
    if request.method == "POST":
        data, errors = parse_settings(request.form)
        if not errors:
            repo.set_setting("opening_cash", data["opening_cash"])
            repo.set_plan(data["year"], data["quarter"], data["income_target"], data["profit_target"])
            flash("Налаштування збережено.", "ok")
            return redirect(url_for("main.settings"))
    today = date.today()
    return render_template("settings.html", errors=errors, form=request.form if errors else {},
                           opening=repo.get_setting("opening_cash"), year=today.year,
                           quarter=(today.month - 1) // 3 + 1)


@bp.get("/analysis")
def analysis():
    f, errors = _filters()
    try:
        invest = float(request.args.get("invest", 100000))
        rate = float(request.args.get("rate", 1))
        if invest < 0 or rate <= -100:
            raise ValueError
    except ValueError:
        errors.append("Інвестиції та ставка мають бути коректними числами.")
        invest, rate = 100000.0, 1.0
    for e in errors:
        flash(e)
    table = _periods(repo.period_summary(f["date_from"], f["date_to"], f["group"]), f["group"])
    income = calc.total(r["income"] for r in table)
    split = repo.cost_split(f["date_from"], f["date_to"])
    be = calc.breakeven(split["fixed"], split["variable"], income)
    flows = [float(r["profit"]) for r in table]
    expense = calc.total(r["expense"] for r in table)
    profits = [r["profit"] for r in table]
    structure = [
        {"name": r["name"], "amount": r["amount"],
         "share": float(r["amount"]) / float(expense) * 100 if expense else None}
        for r in repo.expense_by_category(f["date_from"], f["date_to"])
    ]
    return render_template(
        "analysis.html", f=f, groups=GROUP_NAMES, invest=invest, rate=rate,
        income=income, split=split, be=be, margin_of_safety=calc.safety_margin(income, be),
        variation=calc.variation(flows), structure=structure, periods=len(flows),
        margin=calc.profitability(calc.net_profit(income, expense), income),
        forecast=calc.forecast_mean(profits, f["k"]), mape=calc.mape(profits, f["k"]),
        npv=calc.npv(rate / 100, invest, flows) if flows else None,
        irr=calc.irr(invest, flows) if flows else None,
        roi=calc.roi(invest, flows) if flows else None,
    )


@bp.get("/records")
def records():
    f, errors = _filters()
    kind = request.args.get("kind") or None
    kind = kind if kind in ("income", "expense") else None
    try:
        category_id = int(request.args.get("category_id")) if request.args.get("category_id") else None
    except ValueError:
        category_id = None
    text = (request.args.get("q") or "").strip() or None
    for e in errors:
        flash(e)
    return render_template(
        "records.html", f=f, kind=kind, category_id=category_id, q=text or "",
        categories=repo.categories(),
        rows=repo.list_records(f["date_from"], f["date_to"], category_id, kind, text),
    )


def _form(record, title, record_id=None):
    cats = repo.categories()
    errors = []
    if request.method == "POST":
        data, errors = parse_record(request.form, {c["id"]: c for c in cats})
        if not errors:
            if record_id is None:
                repo.insert_record(data)
            else:
                repo.update_record(record_id, data)
            return redirect(url_for("main.records"))
        record = request.form
    return render_template("form.html", record=record, categories=cats,
                           errors=errors, title=title)


@bp.route("/records/new", methods=["GET", "POST"])
@need(*WRITE)
def record_new():
    return _form({"op_date": date.today().isoformat()}, "Новий запис")


@bp.route("/records/<int:record_id>/edit", methods=["GET", "POST"])
@need(*WRITE)
def record_edit(record_id):
    record = repo.get_record(record_id)
    if record is None:
        abort(404)
    return _form(record, "Редагування запису", record_id)


@bp.route("/records/<int:record_id>/delete", methods=["GET", "POST"])
@need(*WRITE)
def record_delete(record_id):
    record = repo.get_record(record_id)
    if record is None:
        abort(404)
    if request.method == "POST":
        repo.delete_record(record_id)
        return redirect(url_for("main.records"))
    return render_template("delete.html", record=record)
