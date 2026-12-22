# AmendCash

<p align="center"><img src="docs/banner.svg" alt="AmendCash traces a payment term change through expected monthly cash."></p>

**Status** · v0.1.0, first public release.

**A customer's payment date moved. Which month's cash changes?** AmendCash applies one confirmed payment-term change to one open USD invoice and shows the effect on expected closing cash, month by month. It reads local files only.

## Quick install

```bash
npx skills add QidarSarhan/amendcash
```

[![skills.sh](https://skills.sh/b/QidarSarhan/amendcash)](https://skills.sh/QidarSarhan/amendcash)

An operational cash scenario based on user-confirmed inputs. Trace one amended payment term to one open invoice and its effect on monthly expected cash in USD. No legal, tax or audit advice.

## Quick Start

Run from the repository root with Python 3.8 or later. On Windows, substitute `py -3 -I` for `python3 -I`. See Verified for the configured Python and OS pairs.

```sh
python3 -I skills/amendcash/scripts/amendcash.py demo
python3 -I skills/amendcash/scripts/amendcash.py evidence --demo
```

Both commands use the bundled synthetic example under the skill's `examples/demo/`. The fictional example moves the USD 12,000 receipt for INV-104 from May to June 2027. May closing cash moves from USD 18,000 to USD 6,000. June closing cash is USD 18,000 after carrying forward May's delta and adding June's receipt. Ask the finance owner to review the May spending plan. Invoke and time the synthetic demo in your host to measure the installed walkthrough.

<p align="center"><img src="docs/flow.svg" alt="Confirm a term change, trace one open invoice, and compare baseline and scenario cash by month."></p>

For your own case, create `review-bundle/case.json` and its three sibling files using the [input formats](skills/amendcash/references/formats.md). Run private cases yourself in your terminal and decide what to share.

```sh
python3 -I skills/amendcash/scripts/amendcash.py trace "review-bundle/case.json" --format json
python3 -I skills/amendcash/scripts/amendcash.py evidence --case "review-bundle/case.json"
```

Text is the default. Use `--format json` for a JSON report with an `untrusted_data_notice` field. Both formats include the notice. Exit 0 indicates a complete trace, exit 1 indicates needs review with no financial results, and exit 2 indicates a usage, malformed input, read error, or report write error (including a flush failure), with a diagnostic on stderr.

If the bundle directory or a required file is missing, the CLI reports `amendcash: Unable to read the case bundle.` on stderr.

In a host with the skill enabled, explicitly invoke `$amendcash` for the demo workflow or private-case instructions. See the [skill workflow](skills/amendcash/SKILL.md), [limits](skills/amendcash/references/limits.md) and [security policy](SECURITY.md).

<!-- BEGIN GENERATED INSTALL -->
## Install

[العربية](README.ar.md)

Extract `amendcash-v0.1.0.zip` and use `skills/amendcash/` as the standalone skill directory.
For Claude, repackage the standalone skill folder as the ZIP root before uploading.

Copy the full `skills/amendcash/` directory from the checkout to the matching project location. Each path below ends at the installed skill directory.

| Host | Project location |
| --- | --- |
| [Claude Code](https://code.claude.com/docs/en/skills) | `.claude/skills/amendcash/` |
| [Codex](https://learn.chatgpt.com/docs/build-skills) | `.agents/skills/amendcash/` |
| [Gemini CLI](https://geminicli.com/docs/cli/skills/) | `.gemini/skills/amendcash/` |
| [GitHub Copilot](https://docs.github.com/en/copilot/how-tos/copilot-on-github/customize-copilot/customize-cloud-agent/add-skills) | `.github/skills/amendcash/` |
| [Cursor](https://cursor.com/docs/context/skills) | `.cursor/skills/amendcash/` |
| [OpenCode](https://opencode.ai/docs/skills/) | `.opencode/skills/amendcash/` |
| [Claude](https://support.claude.com/en/articles/12512198-how-to-create-custom-skills) | In Customize > Skills, upload a ZIP with `amendcash/` at the archive root and `amendcash/SKILL.md` inside it. |

Ask the host to use amendcash explicitly. Check discovery with a synthetic example before supplying your own inputs. CI covers the terminal workflow and package checks.
<!-- END GENERATED INSTALL -->

The release builder limits source files and ZIP members to 5 MiB each and rejects an existing ZIP larger than 128 MiB before publication. It stages the checksum first and then stages the ZIP. Publication uses two successive replacements, so an interruption between them can leave a mismatched pair.

Apache-2.0 licensed.

## Verified

These checks are configured in CI. See the workflow runs for results by commit.

| Check | CI command and scope | Runner and Python |
| --- | --- | --- |
| Unit tests | `python -I -W error -m unittest discover -s tests`. Synthetic CLI, review gating, cash scenarios and filesystem cases. | Ubuntu 22.04 on 3.8, Ubuntu latest on 3.14, Windows on 3.8 and 3.14, macOS on 3.14 |
| Package check | `python -I tools/build.py --check` | Ubuntu 22.04 on 3.8, Ubuntu latest on 3.14, Windows on 3.8 and 3.14, macOS on 3.14 |

[CI workflow runs](https://github.com/QidarSarhan/amendcash/actions/workflows/ci.yml)
