"""Фабрика Flask-застосунку."""
from flask import Flask
from markupsafe import Markup

from config import Config


def money(value):
    """Форматує суму з пробілом як роздільником тисяч."""
    return "—" if value is None else f"{value:,.2f}".replace(",", " ")


def moneyh(value):
    """Сума з приглушеними копійками (HTML): 1 240 800<span>.00</span>."""
    if value is None:
        return "—"
    whole, cents = money(value).rsplit(".", 1)
    return Markup(f'{whole}<span class="cents">.{cents}</span>')


def pct(value):
    """Форматує відсоток; None відображається як тире."""
    return "—" if value is None else f"{value:.2f} %"


def create_app(config=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if config:
        app.config.update(config)

    from . import auth, db, jobs, manage, routes

    db.init_app(app)
    app.jinja_env.filters["money"] = money
    app.jinja_env.filters["moneyh"] = moneyh
    app.jinja_env.filters["pct"] = pct
    app.jinja_env.globals["csrf_token"] = auth.csrf_token
    app.register_blueprint(auth.bp)
    app.register_blueprint(routes.bp)
    app.register_blueprint(manage.bp)
    jobs.start(app)
    return app
