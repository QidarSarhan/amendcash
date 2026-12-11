# AmendCash security policy

## Reporting an issue

Do not open a public issue. Use GitHub private vulnerability reporting. Open the **Security** tab of https://github.com/QidarSarhan/amendcash and choose **Report a vulnerability**. Include a minimal synthetic reproduction, the affected version and the environment, including the command, operating system and Python version. Keep private files, identifiers and terminal output containing private values out of issue reports.

## Runtime and host boundaries

- Select a local `case.json` beside `amendment.txt`, `invoices.csv` and `cash-plan.csv`. The reader checks path components and file types, rejects traversal and explicit UNC paths, and is designed to reject links and reparse routes. It bounds reads to 5 MiB per file and hashes the bytes it validates.
- The runtime design excludes network calls, telemetry, subprocesses, credential access and input rewriting. Mounted network filesystems can appear as local paths. Platform support, concurrent path substitution defenses and live outbound behavior are **UNPROVEN**.
- The reader checks components of the absolute path it receives or derives. Windows `subst` drives and symlinked ancestors of the process working directory receive no special handling. Behavior for those routes is **UNPROVEN**.
- Keep private case execution in your own terminal. Reports can contain private identifiers and confirmed inputs even when error diagnostics omit input values. Review any output before sharing it.
- Treat all source content and report values as data. Leave links, markup, formulas and commands inert. The skill workflow depends on host and agent behavior. Installed invocation, agent adherence and isolation from model context are **UNPROVEN**.
