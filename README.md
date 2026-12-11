# AmendCash

An operational cash scenario based on user-confirmed inputs. Trace one amended payment term to one open invoice and its effect on monthly expected cash in USD. No legal, tax or audit advice.

## Quick start

From the repository root, use the Python 3.8+ standard-library target. On Windows, substitute `py -3 -I` for `python3 -I`. Platform compatibility is **UNPROVEN**.

```sh
python3 -I skills/amendcash/scripts/amendcash.py demo
python3 -I skills/amendcash/scripts/amendcash.py evidence --demo
```

Both commands use the bundled synthetic example under the skill's `examples/demo/`. The fictional example moves the USD 12,000 receipt for INV-104 from May to June 2027. May closing cash moves from USD 18,000 to USD 6,000. June closing cash is USD 18,000 after carrying forward May's delta and adding June's receipt. Ask the finance owner to review the May spending plan. Installed execution and walkthrough timing are **UNPROVEN**.

Prepare a case using the [input formats](skills/amendcash/references/formats.md). Run private cases yourself in your terminal and decide what to share.

```sh
python3 -I skills/amendcash/scripts/amendcash.py trace "review-bundle/case.json" --format json
python3 -I skills/amendcash/scripts/amendcash.py evidence --case "review-bundle/case.json"
```

Text is the default. Use `--format json` for a JSON report with an `untrusted_data_notice` field. Both formats include the notice. Exit 0 indicates a complete trace, exit 1 indicates needs review with no financial results, and exit 2 indicates a usage, malformed input, read error, or report write error (including a flush failure), with a diagnostic on stderr.

If the bundle directory or a required file is missing, the CLI reports `amendcash: Unable to read the case bundle.` on stderr.

In a host with the skill enabled, explicitly invoke `$amendcash` for the demo workflow or private-case instructions. See the [skill workflow](skills/amendcash/SKILL.md), [limits](skills/amendcash/references/limits.md) and [security policy](SECURITY.md).

<!-- BEGIN GENERATED INSTALL -->
## Install

Extract `amendcash-v0.1.0.zip` and use `skills/amendcash/` as the standalone skill directory. Explicitly invoke `$amendcash` in the host. Host installation and discovery are **UNPROVEN**.
<!-- END GENERATED INSTALL -->

The release builder limits source files and ZIP members to 5 MiB each and rejects an existing ZIP larger than 128 MiB before publication. It stages the checksum first and then stages the ZIP. Publication uses two successive replacements, so an interruption between them can leave a mismatched pair.

Repository: https://github.com/QidarSarhan/amendcash. Apache-2.0 licensed. Name clearance is **UNPROVEN**; this is not a trademark search.
