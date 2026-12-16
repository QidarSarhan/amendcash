#!/usr/bin/env python3
"""Trace a user-confirmed receipt movement through an operational cash plan."""

import argparse
import csv
import hashlib
import json
import os
import re
import stat
import sys
import unicodedata
from contextlib import ExitStack, contextmanager
from datetime import date
from decimal import Context, Decimal
from pathlib import Path
from typing import Dict, NamedTuple, Optional, Tuple


MAX_INPUT_BYTES = 5 * 1024 * 1024
MAX_DIRECTORY_ENTRIES = 4096
MAX_AMENDMENT_LINES = 100_000
MAX_MONEY_DIGITS = 60
MAX_CASH_PLAN_ROWS = 1200
BUNDLE_FILES = ("case.json", "amendment.txt", "invoices.csv", "cash-plan.csv")


class BundleError(ValueError):
    """An authored diagnostic that contains no input values."""


class BundleFile(NamedTuple):
    data: bytes
    sha256: str


def _case_path(case):
    raw = os.fspath(case)
    if not isinstance(raw, str) or any(ord(char) < 32 for char in raw):
        raise BundleError("Invalid case path.")
    portable = raw.replace("\\", "/")
    if portable.startswith("//") or ".." in portable.split("/"):
        raise BundleError("Invalid case path.")

    path = Path(raw)
    if os.name == "nt":
        if (path.anchor and not path.is_absolute()) or (
            path.drive and (len(path.drive) != 2 or path.drive[0] not in
                            "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")
        ):
            raise BundleError("Invalid case path.")
        parts = path.parts[1:] if path.anchor else path.parts
        # Block DOS device names, alternate streams and Win32 name normalization
        # before opening a directory or input.
        reserved = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
        reserved.update(prefix + digit for prefix in ("COM", "LPT")
                        for digit in "0123456789¹²³")
        for part in parts:
            if (part.endswith((" ", ".")) or any(c in '<>:"|?*' for c in part)
                    or part.split(".", 1)[0].rstrip().upper() in reserved):
                raise BundleError("Invalid case path.")
    elif "\\" in raw or ":" in raw:
        raise BundleError("Invalid case path.")
    if path.name != BUNDLE_FILES[0]:
        raise BundleError("Select the case manifest by its fixed filename.")
    return path if path.is_absolute() else Path.cwd() / path


def _read_fd(fd):
    with os.fdopen(fd, "rb", closefd=False) as source:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise BundleError("Bundle inputs must be regular files.")
        if os.name != "nt" and info.st_nlink != 1:
            raise BundleError("Bundle inputs must have exactly one hard link.")
        if info.st_size > MAX_INPUT_BYTES:
            raise BundleError("A bundle input exceeds the byte limit.")
        data = source.read(MAX_INPUT_BYTES + 1)
    if len(data) > MAX_INPUT_BYTES:
        raise BundleError("A bundle input exceeds the byte limit.")
    return BundleFile(data, hashlib.sha256(data).hexdigest())


def _check_names(directory):
    # Preserve exact spelling even on case-insensitive filesystems.
    missing = set(BUNDLE_FILES)
    with os.scandir(directory) as entries:
        for count, entry in enumerate(entries, 1):
            if count > MAX_DIRECTORY_ENTRIES:
                raise BundleError(
                    f"Bundle directory scan exceeds {MAX_DIRECTORY_ENTRIES} entries. "
                    "Use a directory containing only the four bundle files.")
            missing.discard(entry.name)
            if not missing:
                return
    raise BundleError("Unable to read the case bundle.")


def _fingerprint(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            info.st_ctime_ns, info.st_nlink)


def _read_posix(parent):
    if (os.open not in os.supports_dir_fd
            or not all(hasattr(os, flag) for flag in
                       ("O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK"))):
        raise BundleError("Required filesystem controls are unavailable.")
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    file_flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with ExitStack() as stack:
        directory = os.open(parent.anchor, directory_flags)
        stack.callback(os.close, directory)
        for part in parent.parts[1:]:
            directory = os.open(part, directory_flags, dir_fd=directory)
            stack.callback(os.close, directory)
        _check_names(directory)
        files = {}
        for name in BUNDLE_FILES:
            info = os.stat(name, dir_fd=directory, follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode):
                raise BundleError("Bundle inputs must be regular files.")
            fd = os.open(name, file_flags, dir_fd=directory)
            stack.callback(os.close, fd)
            if not os.path.samestat(info, os.fstat(fd)):
                raise BundleError("Bundle inputs changed during reading.")
            files[name] = (fd, _fingerprint(info))
        bundle = {name: _read_fd(fd) for name, (fd, _) in files.items()}
        for name, (fd, before) in files.items():
            current = os.stat(name, dir_fd=directory, follow_symlinks=False)
            if (before != _fingerprint(os.fstat(fd)) or before != _fingerprint(current)
                    or len(bundle[name].data) != current.st_size):
                raise BundleError("Bundle inputs changed during reading.")
        return bundle


def _read_windows(parent):
    import ctypes
    import msvcrt
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32")
    create = kernel.CreateFileW
    create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                       wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD,
                       wintypes.HANDLE)
    create.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes = (wintypes.HANDLE,)
    close.restype = wintypes.BOOL
    file_type = kernel.GetFileType
    file_type.argtypes = (wintypes.HANDLE,)
    file_type.restype = wintypes.DWORD
    drive_type = kernel.GetDriveTypeW
    drive_type.argtypes = (wintypes.LPCWSTR,)
    drive_type.restype = wintypes.UINT
    get_info = kernel.GetFileInformationByHandleEx
    get_info.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
    get_info.restype = wintypes.BOOL
    get_final_path = kernel.GetFinalPathNameByHandleW
    get_final_path.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD)
    get_final_path.restype = wintypes.DWORD

    class AttributeTagInfo(ctypes.Structure):
        _fields_ = [("attributes", wintypes.DWORD), ("tag", wintypes.DWORD)]

    class StandardInfo(ctypes.Structure):
        _fields_ = [("allocation_size", ctypes.c_longlong),
                    ("end_of_file", ctypes.c_longlong),
                    ("number_of_links", wintypes.DWORD),
                    ("delete_pending", ctypes.c_ubyte),
                    ("directory", ctypes.c_ubyte)]

    @contextmanager
    def open_checked(path, directory):
        read_attributes = 0x80
        generic_read = 0x80000000
        share_read = 1
        open_existing = 3
        open_reparse_point = 0x00200000
        backup_semantics = 0x02000000
        access = read_attributes if directory else generic_read
        handle = create(str(path), access, share_read, None, open_existing,
                        open_reparse_point | backup_semantics, None)
        if handle == ctypes.c_void_p(-1).value:
            raise OSError("Unable to open a bundle path.")
        try:
            info = AttributeTagInfo()
            if file_type(handle) != 1 or not get_info(handle, 9, ctypes.byref(info),
                                                     ctypes.sizeof(info)):
                raise BundleError("Unable to inspect a bundle path.")
            if (info.attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
                    or bool(info.attributes & stat.FILE_ATTRIBUTE_DIRECTORY) != directory):
                raise BundleError("Invalid bundle path type.")
            if not directory:
                final = ctypes.create_unicode_buffer(32768)
                size = get_final_path(handle, final, len(final), 0)
                if not size or size >= len(final):
                    raise BundleError("Unable to inspect a bundle path.")
                actual = Path(final.value)
                if actual.name != path.name:
                    raise BundleError("Bundle inputs must match the fixed filename.")
            if directory:
                yield
            else:
                # The Windows CRT stat call can omit the link count.
                standard = StandardInfo()
                if not get_info(handle, 1, ctypes.byref(standard), ctypes.sizeof(standard)):
                    raise BundleError("Unable to inspect a bundle path.")
                if standard.number_of_links != 1:
                    raise BundleError("Bundle inputs must have exactly one hard link.")
                fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
                handle = None  # The CRT descriptor now owns the handle.
                try:
                    yield fd
                finally:
                    os.close(fd)
        finally:
            if handle is not None:
                close(handle)

    # Fixed and removable local drives only. Held directory handles deny
    # deletion while the validated components are used by subsequent opens.
    if drive_type(parent.anchor) not in (2, 3):
        raise BundleError("Bundle inputs require a local drive.")
    with ExitStack() as stack:
        directory = Path(parent.anchor)
        stack.enter_context(open_checked(directory, directory=True))
        for part in parent.parts[1:]:
            directory /= part
            stack.enter_context(open_checked(directory, directory=True))

        # Hold all four read-only shares together to deny writers across reads.
        files = {name: stack.enter_context(open_checked(directory / name, directory=False))
                 for name in BUNDLE_FILES}
        return {name: _read_fd(fd) for name, fd in files.items()}


def read_bundle(case) -> Dict[str, BundleFile]:
    """Read the fixed siblings as bounded bytes and hash those same bytes."""
    try:
        parent = _case_path(case).parent
        if os.name == "posix":
            return _read_posix(parent)
        if os.name == "nt":
            return _read_windows(parent)
        raise BundleError("Required filesystem controls are unavailable.")
    except (OSError, TypeError, UnicodeError):
        raise BundleError("Unable to read the case bundle.") from None


class LocatorError(BundleError):
    """An amendment locator cannot identify the cited text."""


class CaseManifest(NamedTuple):
    schema_version: int
    entity_id: str
    jurisdiction: str
    currency: str
    invoice_id: str
    amendment_version: str
    clause_label: str
    amendment_line_range: Tuple[int, int]
    baseline_expected_collection_date: date
    revised_expected_collection_date: date
    review_state: str
    acknowledges_one_applicable_amendment: bool
    acknowledges_receipt_in_baseline: bool
    source_sha256: Dict[str, str]


class InvoiceRow(NamedTuple):
    entity_id: str
    invoice_id: str
    currency: str
    open_amount: Decimal
    expected_receipt_date: date
    row_number: int


class CashPlanRow(NamedTuple):
    entity_id: str
    month: date  # First day of the supplied month.
    currency: str
    baseline_closing_cash: Decimal
    receipt_invoice_id: str
    baseline_receipt_amount: Decimal
    row_number: int


class ParsedBundle(NamedTuple):
    case: CaseManifest
    invoices: Tuple[InvoiceRow, ...]
    cash_plan: Tuple[CashPlanRow, ...]
    source_sha256: Dict[str, str]


def _decode(data):
    try:
        return data.decode("utf-8-sig")
    except UnicodeError:
        raise BundleError("Bundle inputs must be UTF-8.") from None


def _json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise BundleError("Duplicate case manifest key.")
        result[key] = value
    return result


def _json_integer(value):
    # Line numbers cannot exceed the bounded source's byte count.
    if len(value) > len(str(MAX_INPUT_BYTES)) + 1:
        raise BundleError("Invalid case manifest integer.")
    return int(value)


def _reject_json_number(value):
    raise BundleError("Invalid case manifest number.")


def _label(value):
    if (not isinstance(value, str) or not value.strip()
            or any(unicodedata.category(char) in {"Cc", "Cf", "Cs", "Zl", "Zp"}
                   for char in value)):
        raise BundleError("Invalid structured identifier or label.")
    return value


def _currency(value):
    if value != "USD":
        raise BundleError("Unsupported currency.")
    return value


def _date(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise BundleError("Invalid calendar date.")


def _month(value):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}", value):
        raise BundleError("Invalid cash-plan month.")
    return _date(value + "-01")


def _money(value):
    if not re.fullmatch(r"-?[0-9]+(?:\.[0-9]{1,2})?", value):
        raise BundleError("Invalid money amount.")
    digits = value.lstrip("-").replace(".", "")
    if len(digits) > MAX_MONEY_DIGITS:
        raise BundleError("Money amount exceeds the supported size.")
    return Decimal(value)


def parse_case(data):
    """Parse a UTF-8 schema-v1 manifest without applying review decisions."""
    try:
        case = json.loads(_decode(data), object_pairs_hook=_json_object,
                          parse_int=_json_integer, parse_float=_reject_json_number,
                          parse_constant=_reject_json_number)
    except (json.JSONDecodeError, RecursionError):
        raise BundleError("Malformed case manifest.") from None
    if not isinstance(case, dict) or case.keys() != set(CaseManifest._fields):
        raise BundleError("Invalid case manifest fields.")
    if type(case["schema_version"]) is not int or case["schema_version"] != 1:
        raise BundleError("Unsupported case manifest schema.")
    for field in ("entity_id", "jurisdiction", "invoice_id", "amendment_version",
                  "clause_label"):
        _label(case[field])
    _currency(case["currency"])
    if case["review_state"] not in ("pending", "confirmed"):
        raise BundleError("Invalid case review state.")
    for field in ("acknowledges_one_applicable_amendment",
                  "acknowledges_receipt_in_baseline"):
        if type(case[field]) is not bool:
            raise BundleError("Invalid case acknowledgement.")
    for field in ("baseline_expected_collection_date",
                  "revised_expected_collection_date"):
        case[field] = _date(case[field])
    line_range = case["amendment_line_range"]
    if (not isinstance(line_range, list) or len(line_range) != 2
            or any(type(number) is not int for number in line_range)):
        raise BundleError("Invalid amendment line range format.")
    case["amendment_line_range"] = tuple(line_range)
    digests = case["source_sha256"]
    if (not isinstance(digests, dict) or digests.keys() != set(BUNDLE_FILES[1:])
            or any(not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", value)
                   for value in digests.values())):
        raise BundleError("Invalid source digest fields.")
    case["source_sha256"] = {name: value.lower() for name, value in digests.items()}
    return CaseManifest(**case)


def validate_amendment_locator(data, line_range):
    """Require an inclusive physical line range with some nonblank content."""
    content = _decode(data).replace("\r\n", "\n")
    if "\r" in content:
        raise LocatorError("Amendment lines must use LF or CRLF.")
    line_count = content.count("\n") + bool(content and not content.endswith("\n"))
    if line_count > MAX_AMENDMENT_LINES:
        raise LocatorError("Amendment exceeds the 100000-line limit.")
    lines = content.split("\n")
    if lines[-1] == "":
        lines.pop()
    first, last = line_range
    if (not 1 <= first <= last <= len(lines)
            or not any(line.strip() for line in lines[first - 1:last])):
        raise LocatorError("Amendment locator does not identify a nonblank line range.")


# The CSV reader also accepts bare quotes in unquoted fields. Require each field
# to have a valid quoted or unquoted form before handing the line to the reader.
_CSV_FIELD = r'(?:"(?:[^"]*"")*[^"]*"|[^",]*)'


def _csv_rows(data, header):
    lines = _decode(data).replace("\r\n", "\n").split("\n")
    if lines[0] != ",".join(header):
        raise BundleError("Invalid CSV header.")
    if lines[-1] == "":
        lines.pop()
    row_pattern = re.compile(",".join([_CSV_FIELD] * len(header)))
    for row_number, line in enumerate(lines[1:], start=2):
        if "\r" in line or not row_pattern.fullmatch(line):
            raise BundleError("Malformed CSV row.")
        try:
            row = next(csv.reader([line], strict=True))
        except csv.Error:
            raise BundleError("Malformed CSV row.") from None
        if tuple(row) == header:
            raise BundleError("Repeated CSV header.")
        yield row_number, row


def parse_invoices(data):
    """Parse invoice rows and preserve their physical row numbers."""
    rows = []
    for row_number, row in _csv_rows(data, InvoiceRow._fields[:-1]):
        entity, invoice, currency, amount, expected_date = row
        amount = _money(amount)
        if amount <= 0:
            raise BundleError("Invoice open amount must be positive.")
        rows.append(InvoiceRow(_label(entity), _label(invoice), _currency(currency),
                               amount, _date(expected_date), row_number))
    return tuple(rows)


def parse_cash_plan(data):
    """Parse cash rows and require a contiguous set of unique months."""
    rows = []
    months = set()
    for row_number, row in _csv_rows(data, CashPlanRow._fields[:-1]):
        entity, month, currency, closing, invoice, receipt = row
        month = _month(month)
        month_index = month.year * 12 + month.month
        if month_index in months:
            raise BundleError("Duplicate cash-plan month.")
        months.add(month_index)
        if invoice:
            _label(invoice)
        receipt = _money(receipt)
        if receipt < 0:
            raise BundleError("Cash-plan receipt amount cannot be negative.")
        rows.append(CashPlanRow(_label(entity), month, _currency(currency),
                                _money(closing), invoice, receipt, row_number))
    if not months or max(months) - min(months) + 1 != len(months):
        raise BundleError("Cash plan must contain contiguous months.")
    if len(rows) > MAX_CASH_PLAN_ROWS:
        raise BundleError("Cash plan exceeds the supported row limit.")
    return tuple(rows)


def _parse_bundle_tables(bundle: Dict[str, BundleFile]) -> ParsedBundle:
    case = parse_case(bundle["case.json"].data)
    invoices = parse_invoices(bundle["invoices.csv"].data)
    cash_plan = parse_cash_plan(bundle["cash-plan.csv"].data)
    months = {row.month for row in cash_plan}
    if any(day.replace(day=1) not in months for day in
           (case.baseline_expected_collection_date, case.revised_expected_collection_date)):
        raise BundleError("Cash plan must span both collection dates.")
    return ParsedBundle(case, invoices, cash_plan,
                        {name: bundle[name].sha256 for name in BUNDLE_FILES[1:]})


def parse_bundle(bundle: Dict[str, BundleFile]) -> ParsedBundle:
    """Validate the bounded reader's bytes and retain the observed source hashes."""
    parsed = _parse_bundle_tables(bundle)
    validate_amendment_locator(bundle["amendment.txt"].data,
                               parsed.case.amendment_line_range)
    return parsed


class TraceIssue(NamedTuple):
    code: str
    message: str
    filename: str


class Evidence(NamedTuple):
    filename: str
    sha256: str
    locator: dict


class TraceResult(NamedTuple):
    status: str
    case: CaseManifest
    invoice: Optional[InvoiceRow]
    cash_plan: Tuple[CashPlanRow, ...]
    evidence: Tuple[Evidence, ...]
    issues: Tuple[TraceIssue, ...]


def resolve_trace(bundle: Dict[str, BundleFile]) -> TraceResult:
    """Resolve a bundle from read_bundle, raising BundleError for malformed input."""
    parsed = _parse_bundle_tables(bundle)
    case = parsed.case
    issues = []
    try:
        validate_amendment_locator(bundle["amendment.txt"].data, case.amendment_line_range)
    except LocatorError:
        issues.append(TraceIssue("invalid_amendment_locator",
                                 "Review the cited amendment line range.", "amendment.txt"))

    for name, observed in parsed.source_sha256.items():
        if observed != case.source_sha256[name]:
            issues.append(TraceIssue("stale_source",
                                     "Source digest changed. Review and confirm again.", name))
    if case.review_state != "confirmed":
        issues.append(TraceIssue("confirmation_required",
                                 "Confirm the proposed receipt movement.", "case.json"))
    if not case.acknowledges_one_applicable_amendment:
        issues.append(TraceIssue("amendment_acknowledgement_required",
                                 "Confirm that exactly one amendment applies.", "case.json"))
    if not case.acknowledges_receipt_in_baseline:
        issues.append(TraceIssue("baseline_acknowledgement_required",
                                 "Confirm receipt inclusion in the baseline.", "case.json"))
    if issues:
        return TraceResult("needs_review", case, None, (), (), tuple(issues))

    matches = [row for row in parsed.invoices
               if (row.entity_id, row.invoice_id) == (case.entity_id, case.invoice_id)]
    invoice = None
    if not matches:
        issues.append(TraceIssue("invoice_missing", "No exact invoice match.", "invoices.csv"))
    elif len(matches) > 1:
        issues.append(TraceIssue("invoice_duplicate", "Multiple exact invoice matches.",
                                 "invoices.csv"))
    else:
        invoice = matches[0]
        if invoice.expected_receipt_date != case.baseline_expected_collection_date:
            issues.append(TraceIssue("invoice_date_mismatch",
                                     "Invoice receipt date differs from the confirmed baseline.",
                                     "invoices.csv"))

    # The parsers currently require USD in every input, including unmatched rows.
    if any(row.entity_id != case.entity_id for row in parsed.cash_plan):
        issues.append(TraceIssue("cash_plan_entity_mismatch",
                                 "Cash-plan rows must use the confirmed entity.", "cash-plan.csv"))
    baseline_month = case.baseline_expected_collection_date.replace(day=1)
    baseline = next(row for row in parsed.cash_plan if row.month == baseline_month)
    if baseline.receipt_invoice_id != case.invoice_id:
        issues.append(TraceIssue("baseline_receipt_mismatch",
                                 "Baseline month must identify the exact invoice.", "cash-plan.csv"))
    elif invoice is not None and baseline.baseline_receipt_amount != invoice.open_amount:
        issues.append(TraceIssue("baseline_amount_mismatch",
                                 "Baseline receipt must equal the invoice open amount.",
                                 "cash-plan.csv"))
    if any(row.receipt_invoice_id or row.baseline_receipt_amount != 0
           for row in parsed.cash_plan if row.month != baseline_month):
        issues.append(TraceIssue("unexpected_receipt",
                                 "Only the baseline month may include the receipt.",
                                 "cash-plan.csv"))
    if issues:
        return TraceResult("needs_review", case, None, (), (), tuple(issues))

    cash_plan = tuple(sorted(parsed.cash_plan, key=lambda row: row.month))
    first, last = case.amendment_line_range
    evidence = [
        Evidence("amendment.txt", parsed.source_sha256["amendment.txt"],
                 {"first_line": first, "last_line": last, "clause_label": case.clause_label}),
        Evidence("invoices.csv", parsed.source_sha256["invoices.csv"],
                 {"row": invoice.row_number}),
    ]
    evidence.extend(Evidence("cash-plan.csv", parsed.source_sha256["cash-plan.csv"],
                             {"row": row.row_number}) for row in cash_plan)
    return TraceResult("complete", case, invoice, cash_plan, tuple(evidence), ())


def trace_case(case_path) -> TraceResult:
    """Read an explicit local case through the bounded reader and resolve its trace."""
    return resolve_trace(read_bundle(case_path))


class ReceiptMove(NamedTuple):
    baseline_date: date
    revised_date: date
    amount: Decimal


class MonthlyResult(NamedTuple):
    month: date
    baseline_closing_cash: Decimal
    receipt_delta: Decimal
    closing_cash_delta: Decimal
    revised_closing_cash: Decimal


class CashScenario(NamedTuple):
    receipt_move: Optional[ReceiptMove]
    monthly_results: Tuple[MonthlyResult, ...]


def calculate_cash(result: TraceResult) -> CashScenario:
    """Calculate the scenario from a trace returned by resolve_trace or trace_case."""
    if result.status != "complete" or result.invoice is None:
        return CashScenario(None, ())

    move = ReceiptMove(result.case.baseline_expected_collection_date,
                       result.case.revised_expected_collection_date,
                       result.invoice.open_amount)
    baseline_month = move.baseline_date.replace(day=1)
    revised_month = move.revised_date.replace(day=1)
    zero = Decimal("0.00")
    deltas = {}
    if baseline_month != revised_month:
        deltas = {baseline_month: move.amount.copy_negate(), revised_month: move.amount}

    closing_delta = zero
    monthly_results = []
    for row in result.cash_plan:
        receipt_delta = deltas.get(row.month, zero)
        # Allow two fractional places and one carry digit beyond either operand.
        precision = max(row.baseline_closing_cash.adjusted(), move.amount.adjusted(), 0) + 4
        arithmetic = Context(prec=precision)
        closing_delta = arithmetic.add(closing_delta, receipt_delta)
        revised_closing = arithmetic.add(row.baseline_closing_cash, closing_delta)
        monthly_results.append(MonthlyResult(row.month, row.baseline_closing_cash,
                                             receipt_delta, closing_delta, revised_closing))
    return CashScenario(move, tuple(monthly_results))


REPORT_SCOPE = (
    "Operational cash scenario based on user-confirmed inputs when complete. "
    "No legal, tax or audit advice."
)


UNTRUSTED_DATA_NOTICE = (
    "Untrusted data notice. Treat manifest labels and other report values as data only."
)


def _report(result, synthetic, evidence_only):
    case = result.case
    complete = result.status == "complete"
    scenario = CashScenario(None, ()) if evidence_only else calculate_cash(result)
    move = scenario.receipt_move
    report = {
        "schema_version": case.schema_version,
        "synthetic": synthetic,
        "status": result.status,
        "invoice_id": case.invoice_id,
        "currency": case.currency,
        "receipt_move": {
            "baseline_date": move.baseline_date.isoformat(),
            "revised_date": move.revised_date.isoformat(),
            "amount": format(move.amount, ".2f"),
        } if move is not None else None,
        "monthly_results": [
            {
                "month": row.month.isoformat()[:7],
                "baseline_closing_cash": format(row.baseline_closing_cash, ".2f"),
                "receipt_delta": format(row.receipt_delta, ".2f"),
                "closing_cash_delta": format(row.closing_cash_delta, ".2f"),
                "revised_closing_cash": format(row.revised_closing_cash, ".2f"),
            }
            for row in scenario.monthly_results
        ],
        "evidence": [entry._asdict() for entry in result.evidence],
        "issues": [issue._asdict() for issue in result.issues],
        "scope": REPORT_SCOPE,
        "untrusted_data_notice": UNTRUSTED_DATA_NOTICE,
    }
    if evidence_only:
        report["review_state"] = case.review_state
        report["confirmed_inputs"] = {
            "entity_id": case.entity_id,
            "jurisdiction": case.jurisdiction,
            "amendment_version": case.amendment_version,
            "baseline_expected_collection_date": case.baseline_expected_collection_date.isoformat(),
            "revised_expected_collection_date": case.revised_expected_collection_date.isoformat(),
            "acknowledges_one_applicable_amendment": case.acknowledges_one_applicable_amendment,
            "acknowledges_receipt_in_baseline": case.acknowledges_receipt_in_baseline,
        } if complete else None
    return report


def _render_text(report):
    status = report["status"].replace("_", " ")
    currency = report["currency"]
    lines = [
        report["scope"],
        report["untrusted_data_notice"],
        f"Synthetic demo - {status}" if report["synthetic"] else f"Case - {status}",
        f"Invoice {ascii(report['invoice_id'])} ({currency})",
    ]
    if "review_state" in report:
        lines.append(f"User-entered review state: {report['review_state']}")
        if report["confirmed_inputs"] is not None:
            lines.append("User-confirmed inputs:")
            for field, value in report["confirmed_inputs"].items():
                label = field.replace("_", " ").capitalize()
                lines.append(f"  {label}: {ascii(value)}")
    move = report["receipt_move"]
    if move is not None:
        lines.append(f"Expected receipt {currency} {move['amount']} moves from "
                     f"{move['baseline_date']} to {move['revised_date']}.")
        for row in report["monthly_results"]:
            lines.append(f"  {row['month']} closing cash {currency} "
                         f"{row['baseline_closing_cash']} -> {row['revised_closing_cash']}"
                         f" (receipt delta {row['receipt_delta']}, "
                         f"closing cash delta {row['closing_cash_delta']})")
        if report["synthetic"]:
            lines.append("Ask the finance owner to review the May spending plan.")
    if report["evidence"]:
        lines.append("Evidence:")
        for entry in report["evidence"]:
            locator = entry["locator"]
            if "row" in locator:
                location = f"row {locator['row']}"
            else:
                location = (f"clause {ascii(locator['clause_label'])}, "
                            f"lines {locator['first_line']}-{locator['last_line']}")
            lines.append(f"  {entry['filename']}, {location}, SHA-256 {entry['sha256']}")
    for issue in report["issues"]:
        lines.append(f"  {issue['filename']} [{issue['code']}] {issue['message']}")
    return "\n".join(lines)


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse's default diagnostic can echo private paths and arbitrary values.
        self.print_usage(sys.stderr)
        self.exit(2, "amendcash: Invalid arguments. Use --help for usage.\n")


def main(argv=None):
    parser = _ArgumentParser(prog="amendcash", description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", allow_abbrev=False, help="Run the synthetic demo.")
    trace = commands.add_parser("trace", allow_abbrev=False, help="Trace a local case.")
    trace.add_argument("case", metavar="CASE")
    evidence = commands.add_parser("evidence", allow_abbrev=False, help="Review case evidence.")
    source = evidence.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true")
    source.add_argument("--case", metavar="CASE")
    for command in (demo, trace, evidence):
        command.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)

    evidence_only = args.command == "evidence"
    synthetic = args.command == "demo" or (evidence_only and args.demo)
    try:
        if synthetic:
            case = Path(__file__).absolute().parents[1] / "examples" / "demo" / "case.json"
        else:
            case = args.case
        result = trace_case(case)
    except BundleError as error:
        print(f"amendcash: {error}", file=sys.stderr)
        return 2
    except OSError:
        print("amendcash: Unable to read the case bundle.", file=sys.stderr)
        return 2

    try:
        report = _report(result, synthetic, evidence_only)
        print(json.dumps(report, indent=2) if args.format == "json" else _render_text(report),
              flush=True)
    except OSError:
        # Keep interpreter shutdown from retrying the flush against the failed sink.
        if sys.stdout is sys.__stdout__:
            try:
                fd = os.open(os.devnull, os.O_WRONLY)
                try:
                    os.dup2(fd, sys.stdout.fileno())
                finally:
                    os.close(fd)
            except OSError:
                pass
        print("amendcash: Unable to write the report.", file=sys.stderr)
        return 2
    return 0 if result.status == "complete" else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(newline="\n")
    sys.exit(main())
