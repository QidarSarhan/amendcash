"""Synthetic arithmetic tests through the bundle validation and exact join."""

import hashlib
import json
import unittest
from datetime import date
from decimal import Decimal, localcontext

from test_inputs import CASH_HEADER, INVOICE_HEADER, trace


class CashTests(unittest.TestCase):
    def trace_result(self, baseline="2027-05-20", revised="2027-06-20",
                     months=("2027-05", "2027-06"), amount="12000.00",
                     closing="18000", review_state="confirmed"):
        invoice = f"fictional,INV-104,USD,{amount},{baseline}\n".encode("ascii")
        rows = []
        for month in months:
            receipt = f"INV-104,{amount}" if month == baseline[:7] else ",0"
            rows.append(f"fictional,{month},USD,{closing},{receipt}\n".encode("ascii"))
        sources = {
            "amendment.txt": b"Fictional amendment\nFictional clause\n",
            "invoices.csv": INVOICE_HEADER + invoice,
            "cash-plan.csv": CASH_HEADER + b"".join(rows),
        }
        bundle = {name: trace.BundleFile(data, hashlib.sha256(data).hexdigest())
                  for name, data in sources.items()}
        case = {
            "schema_version": 1,
            "entity_id": "fictional",
            "jurisdiction": "Fictional",
            "currency": "USD",
            "invoice_id": "INV-104",
            "amendment_version": "v1",
            "clause_label": "Section 2",
            "amendment_line_range": [2, 2],
            "baseline_expected_collection_date": baseline,
            "revised_expected_collection_date": revised,
            "review_state": review_state,
            "acknowledges_one_applicable_amendment": True,
            "acknowledges_receipt_in_baseline": True,
            "source_sha256": {name: source.sha256 for name, source in bundle.items()},
        }
        data = json.dumps(case).encode("utf-8")
        bundle["case.json"] = trace.BundleFile(data, hashlib.sha256(data).hexdigest())
        return trace.resolve_trace(bundle)

    def scenario(self, **kwargs):
        return trace.calculate_cash(self.trace_result(**kwargs))

    def assert_amounts(self, scenario, field, *expected):
        self.assertEqual(tuple(getattr(row, field) for row in scenario.monthly_results),
                         tuple(Decimal(amount) for amount in expected))

    def test_may_to_june_golden_fixture(self):
        result = self.scenario()
        self.assertEqual(result.receipt_move,
                         (date(2027, 5, 20), date(2027, 6, 20), Decimal("12000.00")))
        self.assert_amounts(result, "baseline_closing_cash", "18000", "18000")
        self.assert_amounts(result, "receipt_delta", "-12000", "12000")
        self.assert_amounts(result, "closing_cash_delta", "-12000", "0")
        self.assert_amounts(result, "revised_closing_cash", "6000", "18000")

    def test_earlier_receipt(self):
        result = self.scenario(baseline="2027-06-20", revised="2027-05-20")
        self.assert_amounts(result, "receipt_delta", "12000", "-12000")
        self.assert_amounts(result, "revised_closing_cash", "30000", "18000")

    def test_later_receipt_carries_through_intervening_month(self):
        result = self.scenario(revised="2027-07-20", months=("2027-05", "2027-06", "2027-07"))
        self.assert_amounts(result, "receipt_delta", "-12000", "0", "12000")
        self.assert_amounts(result, "closing_cash_delta", "-12000", "-12000", "0")

    def test_earlier_receipt_carries_through_intervening_month(self):
        result = self.scenario(baseline="2027-07-20", revised="2027-05-20",
                               months=("2027-05", "2027-06", "2027-07"))
        self.assert_amounts(result, "closing_cash_delta", "12000", "12000", "0")

    def test_year_boundary(self):
        result = self.scenario(baseline="2027-12-31", revised="2028-01-01",
                               months=("2027-12", "2028-01"))
        self.assert_amounts(result, "revised_closing_cash", "6000", "18000")

    def test_same_month_preserves_date_change_and_zero_effect(self):
        result = self.scenario(revised="2027-05-31", months=("2027-05",))
        self.assertEqual(result.receipt_move.revised_date, date(2027, 5, 31))
        self.assert_amounts(result, "receipt_delta", "0")
        self.assert_amounts(result, "closing_cash_delta", "0")
        self.assert_amounts(result, "revised_closing_cash", "18000")

    def test_cents_are_exact(self):
        result = self.scenario(amount="0.02", closing="1.01")
        self.assert_amounts(result, "revised_closing_cash", "0.99", "1.01")

    def test_negative_baseline_and_revised_closing_cash(self):
        result = self.scenario(closing="-1.25")
        self.assert_amounts(result, "revised_closing_cash", "-12001.25", "-1.25")

    def test_receipt_conservation(self):
        result = self.scenario(amount="123.45")
        self.assertEqual(sum(row.receipt_delta for row in result.monthly_results), Decimal("0"))

    def test_months_outside_movement_keep_baseline(self):
        result = self.scenario(months=("2027-04", "2027-05", "2027-06", "2027-07"))
        self.assert_amounts(result, "revised_closing_cash", "18000", "6000", "18000", "18000")

    def test_input_order_does_not_change_results(self):
        self.assertEqual(self.scenario(months=("2027-06", "2027-05")), self.scenario())

    def test_missing_baseline_month_is_rejected(self):
        with self.assertRaisesRegex(trace.BundleError, "span both collection dates"):
            self.scenario(months=("2027-06",))

    def test_missing_revised_month_is_rejected(self):
        with self.assertRaisesRegex(trace.BundleError, "span both collection dates"):
            self.scenario(months=("2027-05",))

    def test_month_gap_is_rejected(self):
        with self.assertRaisesRegex(trace.BundleError, "contiguous months"):
            self.scenario(revised="2027-07-20", months=("2027-05", "2027-07"))

    def test_large_amounts_keep_cents_under_low_decimal_precision(self):
        with localcontext() as context:
            context.prec = 2
            result = self.scenario(baseline="2027-06-20", revised="2027-05-20",
                                   amount="0.02", closing="999999999999999999999999999999.99")
        self.assert_amounts(result, "revised_closing_cash",
                            "1000000000000000000000000000000.01",
                            "999999999999999999999999999999.99")

    def test_pending_review_has_no_financial_results(self):
        result = self.scenario(review_state="pending")
        self.assertIsNone(result.receipt_move)
        self.assertEqual(result.monthly_results, ())
