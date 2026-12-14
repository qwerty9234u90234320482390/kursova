"""Автентифікація (реєстрація, вхід, вихід) і захист форм від CSRF."""
import hmac
from functools import wraps
import re
import secrets

from flask import (Blueprint, abort, current_app, flash, g, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from . import repository as repo

bp = Blueprint("auth", __name__)
PUBLIC = {"auth.login", "auth.register"}
# сторінки, яким потрібен лише вхід, без обраного бізнесу
NO_BUSINESS = {"auth.logout", "manage.business_new", "manage.business_switch"}
WRITE = ("owner", "accountant")     # ролі, що можуть змінювати дані
OWNER = ("owner",)


def need(*roles):
    """Дозволяє виклик лише користувачам із переліченими ролями (інакше 403)."""
    def deco(fn):
        @wraps(fn)
        def inner(*a, **k):
            if g.get("role") not in roles:
                abort(403)
            return fn(*a, **k)
        return inner
    return deco
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,50}$")
# фіктивний хеш: перевірка виконується навіть для неіснуючого логіну (однаковий час відповіді)
_DUMMY_HASH = generate_password_hash("dummy-password")


def csrf_token():
    """Повертає токен сесії для прихованого поля форм."""
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


def _safe_next(target):
    """Дозволяє перенаправлення лише на внутрішні адреси."""
    if target and target.startswith("/") and not target.startswith("//"):
        return target
    return None


@bp.before_app_request
def guard():
    """Перевіряє CSRF-токен для POST та вимагає вхід для закритих сторінок."""
    if request.endpoint in (None, "static"):
        return None
    if request.method == "POST":
        sent = request.form.get("csrf_token", "").encode()
        if not sent or not hmac.compare_digest(session.get("csrf", "").encode(), sent):
            abort(400)
    if request.endpoint not in PUBLIC and "user_id" not in session:
        return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
    if request.endpoint in PUBLIC:
        return None
    # ролі перевіряються в БД на кожному запиті: відкликаний доступ діє одразу
    g.businesses = repo.user_businesses(session["user_id"])
    if request.endpoint in NO_BUSINESS:
        return None
    if not g.businesses:                      # користувача прибрано з усіх бізнесів
        user = repo.get_user_by_username(session["username"])
        if not user or user["id"] != session["user_id"]:   # стара сесія: такого користувача вже немає
            session.clear()
            return redirect(url_for("auth.login"))
        repo.create_business(session["user_id"], f"Бізнес {session['username']}")
        g.businesses = repo.user_businesses(session["user_id"])
    current = next((b for b in g.businesses if b["id"] == session.get("business_id")), g.businesses[0])
    session["business_id"] = g.business_id = current["id"]
    g.role, g.business_name = current["role"], current["name"]
    return None


def _start_session(user_id, username):
    session.clear()
    ms = repo.user_businesses(user_id)
    if ms:
        session["business_id"] = ms[0]["id"]
    session["user_id"] = user_id
    session["username"] = username
    csrf_token()


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = repo.get_user_by_username(username)
        ok = check_password_hash(user["password_hash"] if user else _DUMMY_HASH, password)
        if user and ok:
            _start_session(user["id"], user["username"])
            return redirect(_safe_next(request.args.get("next")) or url_for("main.dashboard"))
        flash("Невірний логін або пароль.")
    return render_template("auth.html", mode="login",
                           can_register=current_app.config["ALLOW_REGISTRATION"])


@bp.route("/register", methods=["GET", "POST"])
def register():
    if not current_app.config["ALLOW_REGISTRATION"]:
        abort(404)
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        errors = []
        if not USERNAME_RE.match(username):
            errors.append("Логін: 3–50 символів (латиниця, цифри, . _ -).")
        if len(password) < 8:
            errors.append("Пароль має містити щонайменше 8 символів.")
        if password != request.form.get("password2", ""):
            errors.append("Паролі не збігаються.")
        if not errors:
            user_id = repo.create_user(username, generate_password_hash(password))
            if user_id is None:
                errors.append("Такий логін уже зайнято.")
            else:
                _start_session(user_id, username)
                return redirect(url_for("main.dashboard"))
        for e in errors:
            flash(e)
    return render_template("auth.html", mode="register", can_register=True)


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
