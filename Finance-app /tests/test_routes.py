"""Тести маршрутів із підміною шару БД (PostgreSQL не потрібен)."""
import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from app import create_app

CATS = [
    {"id": 1, "name": "Продаж", "kind": "income", "cost_type": None},
    {"id": 2, "name": "Оренда", "kind": "expense", "cost_type": "fixed"},
]
ROWS = [
    {"period": date(2026, 1, 1), "income": Decimal("1000"), "expense": Decimal("600")},
    {"period": date(2026, 2, 1), "income": Decimal("1200"), "expense": Decimal("700")},
    {"period": date(2026, 3, 1), "income": Decimal("900"), "expense": Decimal("800")},
]


class RoutesBase(unittest.TestCase):
    """Спільна підготовка: вхід користувача та підміна шару БД."""

    def setUp(self):
        self.client = create_app({"TESTING": True}).test_client()
        with self.client.session_transaction() as s:   # імітація входу користувача
            s.update(user_id=1, username="tester", csrf="tok", business_id=1)
        self.p = patch.multiple(
            "app.repository",
            user_businesses=lambda uid: [{"id": 1, "name": "Тест", "role": getattr(self, 'role', 'owner')}],
            list_recurring=lambda *a, **k: [],
            list_schedules=lambda: [],
            budget_rows=lambda m: [{"id": 2, "name": "Оренда", "budget": Decimal(100), "fact": Decimal(120)}],
            categories_usage=lambda: [dict(c, group_name="operating", uses=0) for c in CATS],
            members=lambda: [{"id": 1, "username": "tester", "role": "owner"}],
            categories=lambda: CATS,
            period_summary=lambda *a, **k: ROWS,
            expense_by_category=lambda *a, **k: [{"name": "Оренда", "amount": Decimal("2100")}],
            cost_split=lambda *a, **k: {"fixed": Decimal("1500"), "variable": Decimal("600")},
            list_records=lambda *a, **k: [{"id": 1, "op_date": date(2026, 3, 5), "amount": Decimal("10"),
                                           "description": "x", "category": "Продаж", "kind": "income"}],
            category_period=lambda *a, **k: [{"period": date(2026, 3, 1), "name": "Оренда", "amount": Decimal("500")},
                                        {"period": date(2026, 2, 1), "name": "Оренда", "amount": Decimal("300")}],
            group_split=lambda *a, **k: {"operating": Decimal("1800"), "depreciation": Decimal("200"),
                                    "tax": Decimal("100"), "interest": Decimal("0")},
            cash_totals=lambda *a, **k: {"income": Decimal("3100"), "expense": Decimal("2100")},
            get_setting=lambda k: Decimal("5000"),
            get_plan=lambda y, q: {"income_target": Decimal("4000"), "profit_target": Decimal("1000")},
            top_expenses=lambda s, g, **k: [{"name": "Оренда", "amount": Decimal("500")}],
            get_record=lambda i: {"id": i, "category_id": 1, "op_date": date(2026, 3, 5),
                                  "amount": Decimal("10"), "description": "x"} if i == 1 else None,
        )
        self.p.start()

    def tearDown(self):
        self.p.stop()


class RoutesTest(RoutesBase):
    def test_dashboard_values(self):
        html = self.client.get("/?k=3").get_data(as_text=True)
        self.assertIn('3 100<span class="cents">.00</span>', html)      # доходи
        self.assertIn('2 100<span class="cents">.00</span>', html)      # витрати
        self.assertIn('1 000<span class="cents">.00</span>', html)      # прибуток
        self.assertIn("chart-data", html)

    def test_analysis_has_margin_forecast(self):
        html = self.client.get("/analysis?k=3").get_data(as_text=True)
        self.assertIn("32.26 %", html)       # рентабельність 1000/3100
        self.assertIn("MAPE", html)

    def test_dashboard_bad_dates_do_not_crash(self):
        r = self.client.get("/?date_from=bad&group=zzz&k=abc")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Некоректна дата", r.get_data(as_text=True))

    def test_other_pages(self):
        for url in ("/analysis", "/analysis?invest=abc", "/records", "/records?kind=income&category_id=1&q=x",
                    "/records/new", "/records/1/edit", "/records/1/delete"):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertEqual(self.client.get("/records/99/edit").status_code, 404)

    def test_create_valid_and_invalid(self):
        good = {"op_date": "2026-03-01", "amount": "10.5", "category_id": "1", "description": "t", "csrf_token": "tok"}
        with patch("app.repository.insert_record") as ins:
            r = self.client.post("/records/new", data=good)
            self.assertEqual(r.status_code, 302)
            ins.assert_called_once()
        with patch("app.repository.insert_record") as ins:
            r = self.client.post("/records/new", data={**good, "amount": "-1"})
            self.assertEqual(r.status_code, 200)
            ins.assert_not_called()

    def test_post_without_csrf_rejected(self):
        with patch("app.repository.insert_record") as ins:
            r = self.client.post("/records/new", data={"op_date": "2026-03-01", "amount": "1", "category_id": "1"})
            self.assertEqual(r.status_code, 400)
            ins.assert_not_called()

    def test_update_and_delete(self):
        with patch("app.repository.update_record") as upd, patch("app.repository.delete_record") as dele:
            data = {"op_date": "2026-03-01", "amount": "5", "category_id": "2", "description": "", "csrf_token": "tok"}
            self.assertEqual(self.client.post("/records/1/edit", data=data).status_code, 302)
            self.assertEqual(self.client.post("/records/1/delete", data={"csrf_token": "tok"}).status_code, 302)
            upd.assert_called_once()
            dele.assert_called_once_with(1)


if __name__ == "__main__":
    unittest.main()
