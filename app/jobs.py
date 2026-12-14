"""Фонові завдання: автоматична розсилка звітів за розкладом і створення повторюваних операцій."""
import logging
import threading
import time
from datetime import date, datetime, timedelta

from flask import g

from . import fx, mailer
from . import recurring
from . import repository as repo

log = logging.getLogger(__name__)
_started = False


def _due(s, now):
    """Розсилка спрацьовує у свій день тижня після заданої години, не більше разу на добу."""
    return (s["weekday"] == now.weekday() and now.hour >= s["hour"]
            and (s["last_sent"] is None or s["last_sent"] < now.date()))


def _send(app, s, today):
    from .routes import _pdf          # імпорт тут: уникаємо циклічної залежності
    f = {"date_from": today - timedelta(days=s["period_days"]) if s["period_days"] else None,
         "date_to": None, "group": "month", "cur": s["currency"], "k": 3}
    with app.test_request_context("/"):
        g.business_id = s["business_id"]
        ctx, pdf, name = _pdf(f, s["recipient"])
        body = (f"Шановний(а) {s['recipient']},\n\nавтоматичний щотижневий звіт ({ctx['cur']}) на {today}.\n"
                f"Доходи: {ctx['income']}, витрати: {ctx['expense']}, чистий прибуток: {ctx['profit']}.\n\n"
                "З повагою,\nLedgerPro")
        mailer.send_report(app.config, s["email"], f"Щотижневий фінансовий звіт — {today}", body, pdf, name)


def run_once(app, now=None):
    """Один прохід: повторювані операції всіх бізнесів і розсилки, яким настав час."""
    now = now or datetime.now()
    with app.app_context():
        for bid in repo.all_recurring_businesses():
            with app.test_request_context("/"):
                g.business_id = bid
                recurring.run_due(now.date())
        for s in repo.all_schedules():
            if not _due(s, now) or not repo.claim_schedule(s["id"], now.date()):
                continue
            try:
                if not app.config.get("SMTP_HOST"):
                    raise mailer.MailError("SMTP не налаштовано")
                _send(app, s, now.date())
                repo.set_schedule_status(s["id"], f"Надіслано {now:%Y-%m-%d %H:%M}")
            except Exception as exc:       # збій однієї розсилки не зупиняє інші
                log.exception("Розсилка %s не вдалася", s["id"])
                repo.set_schedule_status(s["id"], f"Помилка: {exc}")


def start(app):
    """Запускає фоновий потік (раз на хвилину). Дублікати між процесами виключає claim_schedule."""
    global _started
    if _started or not app.config.get("SCHEDULER_ENABLED") or app.config.get("TESTING"):
        return
    _started = True

    def loop():
        while True:
            try:
                run_once(app)
            except Exception:
                log.exception("Збій фонового завдання")
            time.sleep(app.config.get("SCHEDULER_INTERVAL", 60))

    threading.Thread(target=loop, name="ledger-jobs", daemon=True).start()
