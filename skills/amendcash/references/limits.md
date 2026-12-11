# Scope and limits

An operational cash scenario based on user-confirmed inputs. No legal, tax or audit advice.

- One entity, one USD invoice receipt movement and a contiguous set of supplied monthly baselines. The CLI moves the full open amount between expected collection months and carries the cumulative receipt delta into closing cash. A move within one month changes the expected collection date and has zero monthly cash delta.
- The operator establishes applicability, including signed versus draft status, competing amendments and any conditions. The CLI reads the excerpt as opaque evidence and gates the calculation on the operator's review state and acknowledgements. The jurisdiction label provides context only. A digest identifies bytes and a locator points a reviewer to a source.
- Inputs are manually prepared. PDF extraction, ledger posting, reconciliation, live connectors, tax, formation and jurisdiction rules are outside this workflow. Compatibility with Xero export variants is **UNPROVEN**.
- The CLI caps each file at 5 MiB, the amendment at 100,000 physical lines, each money field at 60 decimal digits, and the cash plan at 1200 rows. It accepts the fixed sibling names beside an explicit local manifest. Keep the bundle on a trusted local filesystem. Network filesystems mounted at local paths can be indistinguishable from local storage.
- The CLI design uses local file reads and standard-library calculation. Platform behavior, installed host invocation, agent adherence, private-data handling and observed outbound behavior are **UNPROVEN**.
