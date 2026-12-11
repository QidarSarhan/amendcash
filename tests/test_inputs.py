"""Synthetic schema, CSV and source locator tests."""

import hashlib
import importlib.util
import json
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path


SCRIPT = (Path(__file__).resolve().parents[1] / "skills" / "amendcash"
          / "scripts" / "amendcash.py")
SPEC = importlib.util.spec_from_file_location("amendcash", str(SCRIPT))
trace = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(trace)

INVOICE_HEADER = b"entity_id,invoice_id,currency,open_amount,expected_receipt_date\n"
CASH_HEADER = (b"entity_id,month,currency,baseline_closing_cash,"
               b"receipt_invoice_id,baseline_receipt_amount\n")
INVOICE = b"fictional,INV-104,USD,12000.00,2027-05-20\n"
MAY = b"fictional,2027-05,USD,18000,INV-104,12000\n"
JUNE = b"fictional,2027-06,USD,18000,,0\n"


class InputTests(unittest.TestCase):
    def setUp(self):
        self.sources = {
            "amendment.txt": b"Fictional amendment\r\nFictional clause\r\n",
            "invoices.csv": INVOICE_HEADER + INVOICE,
            "cash-plan.csv": CASH_HEADER + MAY + JUNE,
        }
        self.case = {
            "schema_version": 1,
            "entity_id": "fictional",
            "jurisdiction": "Fictional",
            "currency": "USD",
            "invoice_id": "INV-104",
            "amendment_version": "v1",
            "clause_label": "\u00a72",
            "amendment_line_range": [2, 2],
            "baseline_expected_collection_date": "2027-05-20",
            "revised_expected_collection_date": "2027-06-20",
            "review_state": "confirmed",
            "acknowledges_one_applicable_amendment": True,
            "acknowledges_receipt_in_baseline": True,
            "source_sha256": {
                name: hashlib.sha256(data).hexdigest()
                for name, data in self.sources.items()
            },
        }

    def manifest(self):
        return json.dumps(self.case).encode("utf-8")

    def bundle(self):
        files = {**self.sources, "case.json": self.manifest()}
        return {name: trace.BundleFile(data, hashlib.sha256(data).hexdigest())
                for name, data in files.items()}

    def test_parse_bundle_preserves_types_and_locators(self):
        self.sources["cash-plan.csv"] = CASH_HEADER + JUNE + MAY
        result = trace.parse_bundle(self.bundle())
        self.assertEqual(result.case.amendment_line_range, (2, 2))
        self.assertEqual(result.case.baseline_expected_collection_date, date(2027, 5, 20))
        self.assertEqual(result.invoices[0].open_amount, Decimal("12000.00"))
        self.assertEqual(result.invoices[0].row_number, 2)
        self.assertEqual([(row.month, row.row_number) for row in result.cash_plan],
                         [(date(2027, 6, 1), 2), (date(2027, 5, 1), 3)])
        self.assertEqual(result.source_sha256["amendment.txt"],
                         self.case["source_sha256"]["amendment.txt"])
        self.assertEqual(result.source_sha256["cash-plan.csv"],
                         hashlib.sha256(self.sources["cash-plan.csv"]).hexdigest())
        self.assertNotEqual(result.source_sha256["cash-plan.csv"],
                            result.case.source_sha256["cash-plan.csv"])

    def test_missing_field(self):
        del self.case["jurisdiction"]
        with self.assertRaisesRegex(trace.BundleError, "manifest fields"):
            trace.parse_case(self.manifest())

    def test_unknown_field(self):
        self.case["unexpected"] = "synthetic"
        with self.assertRaisesRegex(trace.BundleError, "manifest fields"):
            trace.parse_case(self.manifest())

    def test_duplicate_keys_at_both_levels(self):
        original = self.manifest()
        top = b'{"schema_version":1,' + original[1:]
        nested = original.replace(b'"source_sha256": {',
                                  b'"source_sha256": {"amendment.txt":"duplicate",')
        for data in (top, nested):
            with self.subTest(data=data):
                with self.assertRaisesRegex(trace.BundleError, "Duplicate"):
                    trace.parse_case(data)

    def test_strict_json_types_and_tokens(self):
        original = self.manifest()
        for token in (b"true", b"1.0", b"NaN", b"Infinity", b"2", b"9" * 100):
            with self.subTest(token=token):
                with self.assertRaises(trace.BundleError):
                    trace.parse_case(original.replace(b'"schema_version": 1',
                                                       b'"schema_version": ' + token))
        self.case["acknowledges_receipt_in_baseline"] = 1
        with self.assertRaisesRegex(trace.BundleError, "acknowledgement"):
            trace.parse_case(self.manifest())

    def test_pending_and_false_acknowledgement_are_valid_inputs(self):
        self.case.update(review_state="pending", acknowledges_receipt_in_baseline=False)
        result = trace.parse_case(self.manifest())
        self.assertEqual(result.review_state, "pending")
        self.assertFalse(result.acknowledges_receipt_in_baseline)

    def test_digest_keys_and_syntax(self):
        valid = self.case["source_sha256"]
        upper = {key: value.upper() for key, value in valid.items()}
        self.case["source_sha256"] = upper
        self.assertEqual(trace.parse_case(self.manifest()).source_sha256, valid)
        for digests in ({"../amendment.txt": "f" * 64}, dict(valid, extra="f" * 64),
                        dict(valid, **{"amendment.txt": "g" * 64})):
            with self.subTest(digests=digests):
                self.case["source_sha256"] = digests
                with self.assertRaisesRegex(trace.BundleError, "source digest"):
                    trace.parse_case(self.manifest())

    def test_invalid_utf8(self):
        for parse, data in ((trace.parse_case, b"\xff"),
                            (trace.parse_invoices, INVOICE_HEADER + b"\xff"),
                            (trace.parse_cash_plan, CASH_HEADER + b"\xff"),
                            (trace.validate_amendment_locator, b"\xff")):
            with self.subTest(parse=parse):
                args = (data, (1, 1)) if parse is trace.validate_amendment_locator else (data,)
                with self.assertRaisesRegex(trace.BundleError, "UTF-8"):
                    parse(*args)

    def test_bom_and_crlf(self):
        bom = b"\xef\xbb\xbf"
        self.assertEqual(trace.parse_case(bom + self.manifest()).schema_version, 1)
        row, = trace.parse_invoices(bom + (INVOICE_HEADER + INVOICE).replace(b"\n", b"\r\n"))
        self.assertEqual(row.row_number, 2)
        trace.validate_amendment_locator(bom + b"\r\nFictional\r\n", (1, 2))

    def test_empty_inputs_and_header_only_invoice_export(self):
        for parse in (trace.parse_case, trace.parse_invoices, trace.parse_cash_plan):
            with self.subTest(parse=parse):
                with self.assertRaises(trace.BundleError):
                    parse(b"")
        self.assertEqual(trace.parse_invoices(INVOICE_HEADER), ())
        with self.assertRaises(trace.BundleError):
            trace.parse_cash_plan(CASH_HEADER)

    def test_csv_quoting_and_exact_ids(self):
        row, = trace.parse_invoices(INVOICE_HEADER
                                    + b'"fictional, inc.","INV-""104""",USD,12,2027-05-20')
        self.assertEqual(row.entity_id, "fictional, inc.")
        self.assertEqual(row.invoice_id, 'INV-"104"')

    def test_malformed_csv_quotes(self):
        for entity in (b'"fictional', b'fic"tional', b'"fictional" '):
            with self.subTest(entity=entity):
                with self.assertRaisesRegex(trace.BundleError, "Malformed CSV row"):
                    trace.parse_invoices(INVOICE_HEADER + INVOICE.replace(b"fictional", entity))

    def test_multiline_and_blank_records(self):
        for row in (INVOICE.replace(b"fictional", b'"fic\r\ntional"'), b"\n"):
            with self.subTest(row=row):
                with self.assertRaisesRegex(trace.BundleError, "Malformed CSV row"):
                    trace.parse_invoices(INVOICE_HEADER + row)

    def test_exact_header_and_repeated_header(self):
        with self.assertRaisesRegex(trace.BundleError, "Invalid CSV header"):
            trace.parse_invoices(INVOICE_HEADER.replace(b"entity_id", b'"entity_id"') + INVOICE)
        with self.assertRaisesRegex(trace.BundleError, "Repeated CSV header"):
            trace.parse_invoices(INVOICE_HEADER + INVOICE + INVOICE_HEADER)

    def test_extra_and_missing_columns(self):
        for row in (INVOICE.rstrip() + b",extra\n", INVOICE.replace(b",USD", b"")):
            with self.subTest(row=row):
                with self.assertRaisesRegex(trace.BundleError, "Malformed CSV row"):
                    trace.parse_invoices(INVOICE_HEADER + row)

    def test_dates_are_exact_and_calendar_valid(self):
        for invalid in ("2027-02-29", "2028-2-09", "20280520", "0000-05-20", "2028-05-20 "):
            with self.subTest(invalid=invalid):
                self.case["revised_expected_collection_date"] = invalid
                with self.assertRaisesRegex(trace.BundleError, "calendar date"):
                    trace.parse_case(self.manifest())
        row, = trace.parse_invoices(INVOICE_HEADER + INVOICE.replace(b"2027-05-20", b"2028-02-29"))
        self.assertEqual(row.expected_receipt_date, date(2028, 2, 29))

    def test_money_rejects_oversized_digit_strings(self):
        big = b"1" * (trace.MAX_MONEY_DIGITS + 1)
        with self.assertRaisesRegex(trace.BundleError, "supported size"):
            trace.parse_invoices(INVOICE_HEADER + INVOICE.replace(b"12000.00", big))
        with self.assertRaisesRegex(trace.BundleError, "supported size"):
            trace.parse_cash_plan(CASH_HEADER + MAY.replace(b"18000", b"-" + b"9" * (trace.MAX_MONEY_DIGITS + 1)) + JUNE)

    def test_cash_plan_row_limit_is_bounded(self):
        rows = [b"fictional,2000-01,USD,1,INV-104,12000.00\n"]
        for i in range(1, trace.MAX_CASH_PLAN_ROWS + 1):
            year = 2000 + (i // 12)
            month = (i % 12) + 1
            rows.append(f"fictional,{year:04d}-{month:02d},USD,1,,0\n".encode("ascii"))
        data = CASH_HEADER + b"".join(rows)
        with self.assertRaisesRegex(trace.BundleError, "row limit"):
            trace.parse_cash_plan(data)

    def test_cash_months_are_valid_unique_and_contiguous(self):
        for month in (b"2027-05", b"2027-07", b"2027-13", b"2027-6"):
            with self.subTest(month=month):
                with self.assertRaises(trace.BundleError):
                    trace.parse_cash_plan(CASH_HEADER + MAY + JUNE.replace(b"2027-06", month))

    def test_cash_horizon_spans_both_dates(self):
        for field, value in (("baseline_expected_collection_date", "2027-04-30"),
                             ("revised_expected_collection_date", "2027-07-01")):
            with self.subTest(field=field):
                original = self.case[field]
                self.case[field] = value
                with self.assertRaisesRegex(trace.BundleError, "span both"):
                    trace.parse_bundle(self.bundle())
                self.case[field] = original

    def test_money_rejects_nondecimal_forms_and_excess_precision(self):
        for amount in (b'"12,000.00"', b"1e2", b"1.001", b"+12", b" 12", b".50", b"NaN"):
            with self.subTest(amount=amount):
                with self.assertRaisesRegex(trace.BundleError, "Invalid money amount"):
                    trace.parse_invoices(INVOICE_HEADER + INVOICE.replace(b"12000.00", amount))
        row, = trace.parse_cash_plan(CASH_HEADER + MAY.replace(b"18000", b"-0.01"))
        self.assertEqual(row.baseline_closing_cash, Decimal("-0.01"))

    def test_nonpositive_open_amounts(self):
        for amount in (b"0", b"-1", b"-0.00"):
            with self.subTest(amount=amount):
                with self.assertRaisesRegex(trace.BundleError, "must be positive"):
                    trace.parse_invoices(INVOICE_HEADER + INVOICE.replace(b"12000.00", amount))

    def test_currency_in_each_input(self):
        self.case["currency"] = "usd"
        for parse, data in ((trace.parse_case, self.manifest()),
                            (trace.parse_invoices, INVOICE_HEADER + INVOICE.replace(b"USD", b"EUR")),
                            (trace.parse_cash_plan, CASH_HEADER + MAY + JUNE.replace(b"USD", b"EUR"))):
            with self.subTest(parse=parse):
                with self.assertRaisesRegex(trace.BundleError, "Unsupported currency"):
                    parse(data)

    def test_structured_controls_and_surrogates(self):
        for value in ("bad\x00id", "bad\u0085id", "bad\u202eid", "bad\ud800id", " "):
            with self.subTest(value=value):
                self.case["invoice_id"] = value
                with self.assertRaisesRegex(trace.BundleError, "structured identifier"):
                    trace.parse_case(self.manifest())
        with self.assertRaisesRegex(trace.BundleError, "structured identifier"):
            trace.parse_invoices(INVOICE_HEADER + INVOICE.replace(b"INV-104", b"INV\t104"))

    def test_amendment_line_limit_counts_physical_lines(self):
        at_limit = b"\r\n" * 99_999 + b"Fictional\r\n"
        trace.validate_amendment_locator(at_limit, (100_000, 100_000))
        with self.assertRaisesRegex(trace.LocatorError, "100000-line limit"):
            trace.validate_amendment_locator(at_limit + b"\n", (1, 100_001))

    def test_locator_validates_inclusive_nonblank_physical_lines(self):
        data = b"\nFictional\r\nFinal"
        trace.validate_amendment_locator(data, (1, 2))
        trace.validate_amendment_locator(data, (3, 3))
        for bounds in ((0, 1), (3, 2), (1, 1), (1, 4)):
            with self.subTest(bounds=bounds):
                with self.assertRaises(trace.LocatorError):
                    trace.validate_amendment_locator(data, bounds)
        for data in (b"", b" \r\n", b"Fictional\n"):
            with self.subTest(data=data):
                with self.assertRaises(trace.LocatorError):
                    trace.validate_amendment_locator(data, (2, 2))
        with self.assertRaisesRegex(trace.LocatorError, "LF or CRLF"):
            trace.validate_amendment_locator(b"Fictional\rFinal", (1, 1))
        self.case["amendment_line_range"] = [True, 2]
        with self.assertRaisesRegex(trace.BundleError, "line range format"):
            trace.parse_case(self.manifest())

    def test_errors_omit_input_values(self):
        marker = "synthetic-private-marker"
        for parse, data in ((trace.parse_case, ('{"' + marker + '":}').encode()),
                            (trace.parse_invoices, INVOICE_HEADER + ('"' + marker).encode())):
            with self.subTest(parse=parse):
                with self.assertRaises(trace.BundleError) as caught:
                    parse(data)
                self.assertNotIn(marker, str(caught.exception))


if __name__ == "__main__":
    unittest.main()
