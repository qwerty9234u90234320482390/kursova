import unittest
from decimal import Decimal

from app.validators import parse_record

CATS = {1: {"id": 1}, 2: {"id": 2}}


def form(**kw):
    base = {"op_date": "2026-03-15", "amount": "1 250,50", "category_id": "1", "description": " Продаж "}
    base.update(kw)
    return base


class ValidatorsTest(unittest.TestCase):
    def test_valid(self):
        data, errors = parse_record(form(), CATS)
        self.assertEqual(errors, [])
        self.assertEqual(data["amount"], Decimal("1250.50"))
        self.assertEqual(data["description"], "Продаж")

    def test_bad_values(self):
        for bad in (dict(amount="0"), dict(amount="-5"), dict(amount="abc"),
                    dict(amount="NaN"), dict(amount="1.234"), dict(amount="1e20"),
                    dict(op_date="2026-13-40"), dict(op_date=""), dict(op_date="1999-01-01"),
                    dict(category_id="9"), dict(category_id="x"),
                    dict(description="a" * 256)):
            _, errors = parse_record(form(**bad), CATS)
            self.assertTrue(errors, bad)


if __name__ == "__main__":
    unittest.main()
