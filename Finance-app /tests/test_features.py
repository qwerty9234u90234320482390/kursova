"""Тести аналітики для власника: дельти, план, запас ходу, висновки, курс, експорт."""
import json
import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock, patch

from app import calculations as c
from app import create_app, fx, insights
from app.validators import parse_settings
from tests.test_routes import ROWS, RoutesBase


class MetricsTest(unittest.TestCase):
    def test_plan_and_delta(self):
        self.assertAlmostEqual(c.plan_progress(3100, 4000), 77.5)
        self.assertAlmostEqual(c.plan_gap(900, 1000), -10.0)
        self.assertIsNone(c.plan_progress(10, 0))
        self.assertIsNone(c.plan_progress(10, None))
        self.assertAlmostEqual(c.delta_pct(114.2, 100), 14.2)

    def test_burn_and_runway(self):
        self.assertAlmostEqual(c.burn_rate([600, 700, 800]), 700)
        self.assertAlmostEqual(c.runway(2100, 700), 3.0)
        self.assertEqual(c.runway(-50, 700), 0.0)
        self.assertIsNone(c.runway(1000, 0))
        self.assertIsNone(c.burn_rate([]))


class InsightsTest(unittest.TestCase):
    def test_messages(self):
        table = [{"label": "2026-01", "profit": 100, "increase": None, "margin": 20.0},
                 {"label": "2026-02", "profit": 50, "increase": -50.0, "margin": 13.79}]
        out = insights.build(table, {"Маркетинг": [100.0, 118.0]}, 60.0, 4.2)
        text = " ".join(out)
        self.assertIn("знизився на 50.0 %", text)
        self.assertIn("«Маркетинг» зросли на 18.0 %", text)
        self.assertIn("13.79 %", text)
        self.assertIn("нижче безпечних 6 місяців", text)

    def test_no_signals(self):
        self.assertEqual(len(insights.build([], {}, None, None)), 1)


class FxTest(unittest.TestCase):
    def setUp(self):
        fx._cache.clear()

    def test_rate_cached_and_fallback(self):
        resp = MagicMock()
        resp.__enter__.return_value = resp
        resp.read.return_value = json.dumps([{"rate": 41.5}]).encode()
        with patch("urllib.request.urlopen", return_value=resp) as op:
            self.assertEqual(fx.rate("USD"), Decimal("41.5"))
            self.assertEqual(fx.rate("USD"), Decimal("41.5"))
            self.assertEqual(op.call_count, 1)
        self.assertEqual(fx.rate("UAH"), Decimal(1))
        self.assertIsNone(fx.rate("GBP"))

    def test_unavailable(self):
        with patch("urllib.request.urlopen", side_effect=OSError("offline")):
            self.assertIsNone(fx.rate("EUR"))


class SettingsValidationTest(unittest.TestCase):
    def test_valid_and_invalid(self):
        ok, errs = parse_settings({"year": "2026", "quarter": "2", "opening_cash": "1 000,50",
                                   "income_target": "", "profit_target": "-10"})
        self.assertEqual(errs, [])
        self.assertEqual(ok["opening_cash"], Decimal("1000.50"))
        self.assertIsNone(ok["income_target"])
        _, errs = parse_settings({"year": "1999", "quarter": "5", "opening_cash": "-1", "income_target": "x"})
        self.assertGreaterEqual(len(errs), 3)


class FeaturesRoutesTest(RoutesBase):
    def test_dashboard_new_blocks(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("Ключові висновки", html)
        self.assertIn("77.50 %", html)                        # виконання плану доходів
        self.assertIn('class="badge', html)
        self.assertNotIn("MAPE", html)
        self.assertIn("Залишок коштів", html)
        self.assertIn("Runway", html)
        self.assertIn("EBITDA", html)

    def test_donut_total_equals_expense_card(self):
        """Сума категорій у кільцевій діаграмі має дорівнювати загальним витратам."""
        import re
        html = self.client.get("/").get_data(as_text=True)
        chart = json.loads(re.search(r'id="chart-data" type="application/json">(.*?)</script>', html, re.S).group(1))
        self.assertAlmostEqual(sum(chart["cat_values"]), sum(chart["expense"]))

    def test_currency_switch(self):
        with patch("app.routes.fx.rate", return_value=Decimal("40")), patch("app.routes.fx.ensure", return_value=True), \
                patch("app.repository.period_summary", return_value=ROWS) as ps:
            html = self.client.get("/?cur=USD").get_data(as_text=True)
        self.assertEqual(ps.call_args.kwargs["cur"], "USD")       # перерахунок за курсом на дату — у SQL
        self.assertIn('150<span class="cents">.00</span>', html)   # залишок: (5000+3100-2100) / 40
        with patch("app.routes.fx.rate", return_value=None):
            html = self.client.get("/?cur=EUR").get_data(as_text=True)
        self.assertIn("Курс НБУ тимчасово недоступний", html)

    def test_export_and_report(self):
        r = self.client.get("/export.csv")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/csv", r.content_type)
        self.assertIn("attachment", r.headers["Content-Disposition"])
        body = r.get_data(as_text=True)
        self.assertIn("Період;Доходи;Витрати", body)
        self.assertIn("2026-01;1000;600;400", body)
        self.assertIn("Звіт для інвесторів", self.client.get("/report").get_data(as_text=True))

    def test_top_expenses_api(self):
        r = self.client.get("/api/top-expenses?period=2026-03-01&group=month")
        self.assertEqual(r.get_json(), [{"name": "Оренда", "amount": 500.0}])
        self.assertEqual(self.client.get("/api/top-expenses?period=bad").status_code, 400)
        self.assertEqual(self.client.get("/api/top-expenses?period=2026-03-01&group=zzz").status_code, 400)

    def test_settings_page(self):
        self.assertEqual(self.client.get("/settings").status_code, 200)
        good = {"year": "2026", "quarter": "4", "opening_cash": "1000", "income_target": "5000",
                "profit_target": "", "csrf_token": "tok"}
        with patch("app.repository.set_plan") as plan, patch("app.repository.set_setting") as st:
            self.assertEqual(self.client.post("/settings", data=good).status_code, 302)
            plan.assert_called_once()
            st.assert_called_once()
            r = self.client.post("/settings", data={**good, "quarter": "9"})
            self.assertEqual(r.status_code, 200)
            plan.assert_called_once()


if __name__ == "__main__":
    unittest.main()


class MailTest(RoutesBase):
    """Тести PDF-звіту та надсилання пошти (SMTP підмінено)."""

    def setUp(self):
        super().setUp()
        from app import routes
        routes._SENT.clear()
        self.app = self.client.application
        self.app.config.update(SMTP_HOST="smtp.test", SMTP_PORT=587, SMTP_USER="u", SMTP_PASSWORD="p", SMTP_FROM="from@test.io")

    def post(self, email="boss@example.com"):
        return self.client.post("/report/send?cur=UAH", data={"first_name": "Іван", "last_name": "Петренко", "email": email, "csrf_token": "tok"})

    def test_pdf_download(self):
        r = self.client.get("/report.pdf")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, "application/pdf")
        self.assertTrue(r.data.startswith(b"%PDF"))
        self.assertGreater(len(r.data), 2000)

    def test_send_ok(self):
        with patch("smtplib.SMTP") as smtp:
            r = self.post()
            self.assertEqual(r.status_code, 302)
            server = smtp.return_value
            server.starttls.assert_called_once()
            server.login.assert_called_once_with("u", "p")
            msg = server.send_message.call_args[0][0]
            self.assertEqual(msg["To"], "boss@example.com")
            self.assertIn("Іван Петренко", msg["Subject"])             # тема формується з імені
            self.assertIn("Шановний(а) Іван Петренко", msg.get_body().get_content())
            names = [part.get_filename() for part in msg.iter_attachments()]
            self.assertTrue(names[0].endswith(".pdf"))
            self.assertTrue(next(msg.iter_attachments()).get_content().startswith(b"%PDF"))

    def test_invalid_email_and_header_injection(self):
        with patch("smtplib.SMTP") as smtp:
            for bad in ("nope", "a@b", "x@y.com\nBcc: evil@e.com", "a" * 260 + "@b.com"):
                self.post(bad)
            smtp.assert_not_called()

    def test_not_configured(self):
        self.app.config["SMTP_HOST"] = ""
        with patch("smtplib.SMTP") as smtp:
            r = self.client.post("/report/send", data={"first_name": "Іван", "last_name": "Петренко", "email": "a@b.co", "csrf_token": "tok"}, follow_redirects=True)
            smtp.assert_not_called()
            self.assertIn("не налаштовано", r.get_data(as_text=True))

    def test_smtp_failure_and_rate_limit(self):
        import smtplib
        with patch("smtplib.SMTP", side_effect=smtplib.SMTPException("boom")):
            r = self.client.post("/report/send", data={"first_name": "Іван", "last_name": "Петренко", "email": "a@b.co", "csrf_token": "tok"}, follow_redirects=True)
            self.assertIn("Не вдалося надіслати", r.get_data(as_text=True))
        with patch("smtplib.SMTP") as smtp:
            for _ in range(8):
                self.post()
            self.assertLessEqual(smtp.return_value.send_message.call_count, 5)


class DocumentsTest(RoutesBase):
    def test_page_and_name_validation(self):
        html = self.client.get("/documents?cur=UAH").get_data(as_text=True)
        for needle in ("first_name", "last_name", "report.pdf", "export.csv", "Документи"):
            self.assertIn(needle, html)
        self.client.application.config["SMTP_HOST"] = "smtp.test"
        with patch("smtplib.SMTP") as smtp:
            for first, last in (("", "Петренко"), ("Іван1", "Петренко"), ("Іван\nBcc: x@y.com", "П"), ("А" * 51, "П")):
                self.client.post("/report/send", data={"first_name": first, "last_name": last,
                                                       "email": "a@b.co", "csrf_token": "tok"})
            smtp.assert_not_called()
            ok = self.client.post("/report/send", data={"first_name": "Марія-Анна", "last_name": "О’Коннор",
                                                        "email": "a@b.co", "csrf_token": "tok"})
            self.assertEqual(ok.status_code, 302)
            smtp.return_value.send_message.assert_called_once()

    def test_pdf_download_attachment(self):
        r = self.client.get("/report.pdf?download=1")
        self.assertIn("attachment", r.headers["Content-Disposition"])


class NewFeaturesTest(unittest.TestCase):
    def test_recurring_dates(self):
        from app import recurring as r
        self.assertEqual(r.occurrences(date(2026, 1, 31), 31, None, date(2026, 3, 31)),
                         [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31)])
        self.assertEqual(r.occurrences(date(2026, 1, 5), 5, date(2026, 2, 5), date(2026, 4, 10), date(2026, 3, 31)),
                         [date(2026, 3, 5)])
        self.assertEqual(r.next_occurrence(date(2026, 1, 1), 5, None, date(2026, 12, 10)), date(2027, 1, 5))
        self.assertIsNone(r.next_occurrence(date(2026, 1, 1), 5, date(2026, 6, 1), date(2026, 12, 10)))

    def test_upcoming_reminders(self):
        from app import recurring as r
        rec = {"active": True, "start_date": date(2026, 1, 1), "day_of_month": 15, "end_date": None,
               "category": "Оренда", "kind": "expense", "amount": Decimal(10), "description": ""}
        self.assertEqual(len(r.upcoming([rec], date(2026, 12, 10))), 1)
        self.assertEqual(r.upcoming([rec], date(2026, 12, 1)), [])
        self.assertEqual(r.upcoming([{**rec, "active": False}], date(2026, 12, 10)), [])

    def test_category_validation(self):
        from app.validators import parse_category
        d, e = parse_category({"name": " Консалтинг ", "kind": "expense", "cost_type": "variable", "group_name": "tax"})
        self.assertEqual((e, d["group_name"]), ([], "tax"))
        d, e = parse_category({"name": "X", "kind": "income", "cost_type": "fixed", "group_name": "tax"})
        self.assertEqual((e, d["cost_type"], d["group_name"]), ([], None, "operating"))
        self.assertTrue(parse_category({"name": "", "kind": "expense"})[1])

    def test_schedule_due(self):
        from datetime import datetime
        from app.jobs import _due
        s = {"weekday": 0, "hour": 8, "last_sent": None}
        self.assertTrue(_due(s, datetime(2026, 12, 7, 9, 0)))          # понеділок
        self.assertFalse(_due(s, datetime(2026, 12, 7, 7, 0)))         # ще рано
        self.assertFalse(_due(s, datetime(2026, 12, 8, 9, 0)))         # вівторок
        self.assertFalse(_due({**s, "last_sent": date(2026, 12, 7)}, datetime(2026, 12, 7, 9, 0)))

    def test_fx_ensure_fetches_only_gaps(self):
        from unittest.mock import MagicMock
        repo = MagicMock()
        repo.date_bounds.return_value = (date(2026, 1, 1), date(2026, 3, 1))
        repo.fx_bounds.return_value = (date(2026, 2, 1), date(2026, 2, 10))
        fx._tried.clear()
        with patch("app.fx._fetch_range", return_value={date(2026, 1, 5): Decimal("41")}) as f:
            self.assertTrue(fx.ensure("USD", date(2026, 1, 1), date(2026, 3, 1), repo))
        self.assertEqual([c.args[1:] for c in f.call_args_list],
                         [(date(2026, 1, 1), date(2026, 1, 31)), (date(2026, 2, 11), date(2026, 3, 1))])
        self.assertTrue(fx.ensure("UAH", None, None, repo))


class RolesTest(RoutesBase):
    def test_viewer_cannot_write(self):
        self.role = "viewer"
        for url in ("/records/new", "/settings", "/team", "/categories/new", "/recurring/new"):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.client.post("/records/new", data={"csrf_token": "tok"}).status_code, 403)
        for url in ("/", "/records", "/budget", "/categories", "/recurring"):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_accountant_limits(self):
        self.role = "accountant"
        self.assertEqual(self.client.get("/records/new").status_code, 200)
        self.assertEqual(self.client.get("/categories/new").status_code, 200)
        self.assertEqual(self.client.get("/settings").status_code, 403)
        self.assertEqual(self.client.post("/schedules", data={"csrf_token": "tok"}).status_code, 403)

    def test_foreign_business_switch_denied(self):
        r = self.client.post("/business/switch", data={"business_id": "99", "csrf_token": "tok"})
        self.assertEqual(r.status_code, 403)

    def test_owner_pages_and_theme_button(self):
        for url in ("/team", "/budget", "/categories", "/categories/new", "/recurring/new", "/documents"):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertIn('id="theme-btn"', self.client.get("/").get_data(as_text=True))
