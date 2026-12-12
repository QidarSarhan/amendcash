# Case input formats

Prepare these four UTF-8 files in one local directory. Select `case.json` in the CLI. Replace every placeholder before running. Set `review_state` to `pending` until the reviewer confirms the case. Financial results are withheld in that state.

```json
{
  "schema_version": 1,
  "entity_id": "<exact entity ID>",
  "jurisdiction": "<context label>",
  "currency": "USD",
  "invoice_id": "<exact invoice ID>",
  "amendment_version": "<applicable version>",
  "clause_label": "<clause label>",
  "amendment_line_range": [1, 1],
  "baseline_expected_collection_date": "<YYYY-MM-DD>",
  "revised_expected_collection_date": "<YYYY-MM-DD>",
  "review_state": "pending",
  "acknowledges_one_applicable_amendment": false,
  "acknowledges_receipt_in_baseline": false,
  "source_sha256": {
    "amendment.txt": "<64 hex digits>",
    "invoices.csv": "<64 hex digits>",
    "cash-plan.csv": "<64 hex digits>"
  }
}
```

- **amendment.txt** contains a human-prepared excerpt. Cite a nonempty span of inclusive one-based physical lines in the manifest.
- **invoices.csv** uses the header below. Supply a unique exact entity and invoice match, a positive open amount and the baseline expected receipt date. Enter expected collection timing explicitly.
- **cash-plan.csv** uses the second header below. Supply unique, contiguous months spanning both dates, in the case entity and currency. Put the target invoice ID and its full open balance in the baseline receipt month only. Use a blank receipt ID and zero receipt amount elsewhere. Supply baseline closing cash for every month.

```csv
entity_id,invoice_id,currency,open_amount,expected_receipt_date
```

```csv
entity_id,month,currency,baseline_closing_cash,receipt_invoice_id,baseline_receipt_amount
```

Use calendar dates `YYYY-MM-DD`, months `YYYY-MM` and plain decimal amounts with up to two fractional digits. Use exact IDs without control characters. Quote CSV fields as needed and keep each record on a single physical line. Row numbers include the header.

Calculate SHA-256 over the exact bytes of each source after saving it. Recheck the amendment version, outstanding conditions, dates, invoice match and baseline inclusion before setting both acknowledgements to true and changing review state to confirmed. If a source changes, review it again before updating the digest and renewing confirmation.
