"""Керування: категорії, бюджет, повторювані операції, команда та бізнеси, розсилка за розкладом."""
import re
from datetime import date

from flask import Blueprint, abort, flash, g, redirect, render_template, request, session, url_for

from . import fx, recurring
from . import repository as repo
from .auth import OWNER, WRITE, need
from .validators import (GROUPS, ROLES, parse_budget_amount, parse_category, parse_month,
                         parse_recurring)

bp = Blueprint("manage", __name__)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
NAME_RE = re.compile(r"^[^\W\d_]+(?:[ '’-][^\W\d_]+)*$")
DAYS = ["понеділок", "вівторок", "середа", "четвер", "пʼятниця", "субота", "неділя"]


# ---------- бізнеси ----------
@bp.post("/business/switch")
def business_switch():
    try:
        bid = int(request.form.get("business_id", ""))
    except ValueError:
        abort(400)
    if bid not in {b["id"] for b in g.businesses}:
        abort(403)
    session["business_id"] = bid
    return redirect(url_for("main.dashboard"))


@bp.post("/business/new")
def business_new():
    name = (request.form.get("name") or "").strip()
    if not 1 <= len(name) <= 100:
        flash("Назва бізнесу: від 1 до 100 символів.")
        return redirect(url_for("manage.team"))
    session["business_id"] = repo.create_business(session["user_id"], name)
    flash("Бізнес створено; ви — його власник.", "ok")
    return redirect(url_for("main.settings"))


# ---------- команда та ролі ----------
@bp.route("/team", methods=["GET", "POST"])
@need(*OWNER)
def team():
    if request.method == "POST":
        action = request.form.get("action")
        role = request.form.get("role")
        if action == "add" and role in ROLES:
            ok = repo.add_member((request.form.get("username") or "").strip(), role)
            flash("Учасника додано." if ok else "Користувача з таким логіном не знайдено.", "ok" if ok else "error")
        elif action == "remove":
            try:
                uid = int(request.form.get("user_id", ""))
            except ValueError:
                abort(400)
            if repo.member_role(uid) == "owner" and repo.owners_count() <= 1:
                flash("Не можна прибрати єдиного власника.")
            else:
                repo.remove_member(uid)
                flash("Учасника прибрано.", "ok")
        elif action == "rename" and 1 <= len((request.form.get("name") or "").strip()) <= 100:
            repo.rename_business(request.form["name"].strip())
        else:
            flash("Некоректна дія.")
        return redirect(url_for("manage.team"))
    return render_template("team.html", members=repo.members(), roles=ROLES)


# ---------- категорії ----------
@bp.get("/categories")
def categories():
    return render_template("categories.html", rows=repo.categories_usage(), groups=GROUPS)


def _category_form(cid=None):
    cat, errors = (repo.get_category(cid) if cid else {}), []
    if cid and cat is None:
        abort(404)
    if request.method == "POST":
        data, errors = parse_category(request.form)
        if cid and not errors and data["kind"] != cat["kind"] and repo.category_uses(cid):
            errors.append("Тип категорії з операціями змінити не можна: створіть нову категорію.")
        if not errors and not repo.save_category(data, cid):
            errors.append("Категорія з такою назвою й типом уже існує.")
        if not errors:
            flash("Категорію збережено.", "ok")
            return redirect(url_for("manage.categories"))
        cat = request.form
    return render_template("category_form.html", cat=cat, errors=errors, groups=GROUPS,
                           title="Редагування категорії" if cid else "Нова категорія")


@bp.route("/categories/new", methods=["GET", "POST"])
@need(*WRITE)
def category_new():
    return _category_form()


@bp.route("/categories/<int:cid>/edit", methods=["GET", "POST"])
@need(*WRITE)
def category_edit(cid):
    return _category_form(cid)


@bp.post("/categories/<int:cid>/delete")
@need(*WRITE)
def category_delete(cid):
    if repo.get_category(cid) is None:
        abort(404)
    if repo.category_uses(cid):
        flash("Категорію використано в операціях або шаблонах — видалити не можна.")
    else:
        repo.delete_category(cid)
        flash("Категорію видалено.", "ok")
    return redirect(url_for("manage.categories"))


# ---------- бюджет за категоріями ----------
@bp.route("/budget", methods=["GET", "POST"])
def budget():
    today = date.today().replace(day=1)
    month = parse_month(request.values.get("month"), today)
    if request.method == "POST":
        if g.role not in WRITE:
            abort(403)
        errors, values = [], {}
        rows = repo.budget_rows(month)
        if request.form.get("action") == "copy":
            prev = month.replace(year=month.year - 1, month=12) if month.month == 1 else month.replace(month=month.month - 1)
            repo.copy_budget(prev, month)
            flash("Бюджет скопійовано з попереднього місяця (наявні значення збережено).", "ok")
        else:
            for r in rows:
                values[r["id"]] = parse_budget_amount(request.form.get(f"b{r['id']}"), errors, r["name"])
            if errors:
                for e in errors:
                    flash(e)
            else:
                for cid, v in values.items():
                    repo.set_budget(cid, month, v)
                flash("Бюджет збережено.", "ok")
        return redirect(url_for("manage.budget", month=month.strftime("%Y-%m")))
    rows = repo.budget_rows(month)
    for r in rows:
        r["used"] = float(r["fact"]) / float(r["budget"]) * 100 if r["budget"] else None
    total_b = sum((r["budget"] or 0) for r in rows)
    total_f = sum(r["fact"] for r in rows)
    return render_template("budget.html", rows=rows, month=month, total_b=total_b, total_f=total_f)


# ---------- повторювані операції ----------
@bp.get("/recurring")
def recurring_list():
    return render_template("recurring.html", rows=repo.list_recurring(), today=date.today(),
                           nxt=recurring.next_occurrence)


def _recurring_form(rid=None):
    rec, errors = (repo.get_recurring(rid) if rid else {"start_date": date.today(), "day_of_month": date.today().day}), []
    if rid and rec is None:
        abort(404)
    cats = repo.categories()
    if request.method == "POST":
        data, errors = parse_recurring(request.form, {c["id"]: c for c in cats})
        if not errors:
            repo.save_recurring(data, rid)
            recurring.run_due()
            flash("Шаблон збережено.", "ok")
            return redirect(url_for("manage.recurring_list"))
        rec = {"category_id": request.form.get("category_id"), "amount": request.form.get("amount"),
               "description": request.form.get("description"), "day_of_month": request.form.get("day"),
               "start_date": request.form.get("start"), "end_date": request.form.get("end")}
    return render_template("recurring_form.html", rec=rec, categories=cats, errors=errors,
                           title="Редагування шаблону" if rid else "Нова повторювана операція")


@bp.route("/recurring/new", methods=["GET", "POST"])
@need(*WRITE)
def recurring_new():
    return _recurring_form()


@bp.route("/recurring/<int:rid>/edit", methods=["GET", "POST"])
@need(*WRITE)
def recurring_edit(rid):
    return _recurring_form(rid)


@bp.post("/recurring/<int:rid>/<action>")
@need(*WRITE)
def recurring_action(rid, action):
    if repo.get_recurring(rid) is None or action not in ("toggle", "delete"):
        abort(404)
    (repo.toggle_recurring if action == "toggle" else repo.delete_recurring)(rid)
    return redirect(url_for("manage.recurring_list"))


# ---------- розсилка за розкладом ----------
@bp.post("/schedules")
@need(*OWNER)
def schedule_add():
    f, errors = request.form, []
    first, last = (f.get("first_name") or "").strip(), (f.get("last_name") or "").strip()
    email = (f.get("email") or "").strip()
    try:
        weekday, hour, days = int(f.get("weekday")), int(f.get("hour")), int(f.get("period_days"))
        if not (0 <= weekday <= 6 and 0 <= hour <= 23 and days in (0, 7, 30, 90, 365)):
            raise ValueError
    except (TypeError, ValueError):
        errors.append("Некоректний розклад.")
    if not all(len(n) <= 50 and NAME_RE.match(n) for n in (first, last)):
        errors.append("Вкажіть ім’я та прізвище (лише літери).")
    if len(email) > 254 or not EMAIL_RE.match(email):
        errors.append("Вкажіть коректну адресу електронної пошти.")
    cur = f.get("currency", "UAH")
    if cur not in fx.CURRENCIES:
        errors.append("Некоректна валюта.")
    if len(repo.list_schedules()) >= 10:
        errors.append("Не більше 10 розсилок на бізнес.")
    if errors:
        for e in errors:
            flash(e)
    else:
        repo.add_schedule({"email": email, "recipient": f"{first} {last}", "weekday": weekday, "hour": hour,
                           "currency": cur, "period_days": days})
        flash("Розсилку створено.", "ok")
    return redirect(url_for("main.documents"))


@bp.post("/schedules/<int:sid>/delete")
@need(*OWNER)
def schedule_delete(sid):
    repo.delete_schedule(sid)
    return redirect(url_for("main.documents"))
