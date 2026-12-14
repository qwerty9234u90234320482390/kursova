"""Тести автентифікації та захисту сторінок (БД підмінено)."""
import unittest
from unittest.mock import patch

from werkzeug.security import generate_password_hash

from app import create_app

USER = {"id": 7, "username": "owner", "password_hash": generate_password_hash("secret-pass-1")}


class AuthTest(unittest.TestCase):
    def setUp(self):
        self.client = create_app({"TESTING": True}).test_client()
        p = patch("app.repository.user_businesses", return_value=[{"id": 1, "name": "T", "role": "owner"}])
        p.start()
        self.addCleanup(p.stop)
        self.client.get("/login")                      # створює токен CSRF у сесії
        with self.client.session_transaction() as s:
            self.tok = s["csrf"]

    def post(self, url, **data):
        return self.client.post(url, data={"csrf_token": self.tok, **data})

    def test_pages_require_login(self):
        for url in ("/", "/analysis", "/records", "/records/new"):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302, url)
            self.assertIn("/login", r.headers["Location"])

    def test_login_ok_and_wrong_password(self):
        with patch("app.repository.get_user_by_username", return_value=USER):
            self.assertEqual(self.post("/login", username="owner", password="bad").status_code, 200)
            r = self.post("/login", username="owner", password="secret-pass-1")
            self.assertEqual(r.status_code, 302)
            with self.client.session_transaction() as s:
                self.assertEqual(s["user_id"], 7)

    def test_login_unknown_user(self):
        with patch("app.repository.get_user_by_username", return_value=None):
            r = self.post("/login", username="nobody", password="whatever")
            self.assertIn("Невірний логін або пароль", r.get_data(as_text=True))

    def test_login_requires_csrf(self):
        r = self.client.post("/login", data={"username": "owner", "password": "x"})
        self.assertEqual(r.status_code, 400)

    def test_open_redirect_blocked(self):
        with patch("app.repository.get_user_by_username", return_value=USER):
            r = self.post("/login?next=//evil.example", username="owner", password="secret-pass-1")
            self.assertNotIn("evil.example", r.headers["Location"])

    def test_register_validation_and_success(self):
        with patch("app.repository.create_user", return_value=5) as create:
            bad = self.post("/register", username="x", password="short", password2="other")
            self.assertEqual(bad.status_code, 200)
            create.assert_not_called()
            ok = self.post("/register", username="new_user", password="long-enough-1", password2="long-enough-1")
            self.assertEqual(ok.status_code, 302)
            stored = create.call_args[0][1]
            self.assertNotIn("long-enough-1", stored)       # пароль зберігається лише як хеш

    def test_register_duplicate_login(self):
        with patch("app.repository.create_user", return_value=None):
            r = self.post("/register", username="owner", password="long-enough-1", password2="long-enough-1")
            self.assertIn("уже зайнято", r.get_data(as_text=True))

    def test_logout(self):
        with self.client.session_transaction() as s:
            s["user_id"] = 1
        self.assertEqual(self.post("/logout").status_code, 302)
        with self.client.session_transaction() as s:
            self.assertNotIn("user_id", s)


if __name__ == "__main__":
    unittest.main()
