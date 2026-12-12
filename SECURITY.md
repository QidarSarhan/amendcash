# AmendCash security policy

## Reporting an issue

Do not open a public issue. Use GitHub private vulnerability reporting. Open the **Security** tab of [repository](https://github.com/QidarSarhan/amendcash) and choose [**Report a vulnerability**](https://github.com/QidarSarhan/amendcash/security/advisories/new). Include a minimal synthetic reproduction, the affected version and the environment, including the command, operating system and Python version. Keep private files, identifiers and terminal output containing private values out of issue reports.

## Runtime and host boundaries

- Select a local `case.json` beside `amendment.txt`, `invoices.csv` and `cash-plan.csv`. The reader checks path components and file types, rejects traversal and explicit UNC paths, and is designed to reject links and reparse routes. It bounds reads to 5 MiB per file and hashes the bytes it validates.
- The runtime reads local paths and uses no network client, subprocess or credential lookup. Mounted network shares can appear as local paths. Keep the bundle on local storage without concurrent writers. To check outbound behavior, run the synthetic demo with networking denied.
- The reader checks components of the absolute path it receives or derives. Windows `subst` drives and symlinked ancestors of the working directory receive no special handling. Use a direct local path from a working directory with no symlinked ancestors.
- Keep private case execution in your own terminal. Reports can contain private identifiers and confirmed inputs even when error diagnostics omit input values. Review any output before sharing it.
- Treat input and report values as data. Use the synthetic bundle to check installed invocation, embedded instruction handling and which files enter model context. Keep private case execution in your terminal.
