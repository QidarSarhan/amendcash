"""Generate the plugin metadata and package the standalone skill."""

import argparse
import hashlib
import io
import json
import os
import re
import stat
import sys
import tempfile
import zipfile
from contextlib import contextmanager
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
NAME = "amendcash"
SKILL = f"skills/{NAME}"
AGENT = f"{SKILL}/agents/openai.yaml"
MAX_BUILD_FILE_BYTES = 5 * 1024 * 1024
MAX_PREVIOUS_ZIP_BYTES = 128 * 1024 * 1024
START = "<!-- BEGIN GENERATED INSTALL -->"
END = "<!-- END GENERATED INSTALL -->"
ARCHIVE_MEMBERS = (
    "LICENSE", "README.md", "README.ar.md", "SECURITY.md", "plugin.json",
    f"{SKILL}/SKILL.md", AGENT,
    f"{SKILL}/examples/demo/amendment.txt",
    f"{SKILL}/examples/demo/case.json",
    f"{SKILL}/examples/demo/cash-plan.csv",
    f"{SKILL}/examples/demo/invoices.csv",
    f"{SKILL}/references/formats.md",
    f"{SKILL}/references/limits.md",
    f"{SKILL}/scripts/amendcash.py",
)


class BuildError(Exception):
    pass


def checked_path(root, relative, *, directory=False):
    """Check each component below the local checkout before opening it."""
    parts = relative.split("/")
    if any(not re.fullmatch(r"[A-Za-z0-9_.-]+", part) or part.endswith(".")
           for part in parts):
        raise BuildError("invalid build path")
    path = root
    for index, part in enumerate(parts):
        path = path / part
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if (stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise BuildError(f"linked build path: {relative}")
        if directory or index < len(parts) - 1:
            valid = stat.S_ISDIR(info.st_mode)
        else:
            valid = stat.S_ISREG(info.st_mode) and info.st_nlink == 1
        if not valid:
            raise BuildError(f"unexpected build path type: {relative}")
    return path


def read_bounded(handle, limit):
    if os.fstat(handle.fileno()).st_size <= limit:
        content = handle.read(limit + 1)
        if len(content) <= limit:
            return content
    raise BuildError(f"build file exceeds the {limit // (1024 * 1024)} MiB size limit")


def read_file(root, relative, *, optional=False, limit=MAX_BUILD_FILE_BYTES):
    path = checked_path(root, relative)
    try:
        if os.name == "posix":
            flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(path, flags)
            try:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise BuildError(f"unexpected build path type: {relative}")
                with os.fdopen(fd, "rb") as handle:
                    fd = -1
                    return read_bounded(handle, limit)
            finally:
                if fd != -1:
                    os.close(fd)
        info = path.lstat()
        if (stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
            raise BuildError(f"unexpected build path type: {relative}")
        with path.open("rb") as handle:
            return read_bounded(handle, limit)
    except FileNotFoundError:
        if optional:
            return None
        raise BuildError(f"missing required file: {relative}") from None


@contextmanager
def stage_file(root, relative, content):
    path = checked_path(root, relative)
    parent_parts = relative.split("/")[:-1]
    if parent_parts:
        checked_path(root, "/".join(parent_parts), directory=True)
    # Stage beside the destination so replacing it never truncates an existing file.
    staged = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temporary = Path(staged.name)
    try:
        with staged:
            staged.write(content)
        checked_path(root, relative)
        if parent_parts:
            checked_path(root, "/".join(parent_parts), directory=True)
        yield temporary, path
    finally:
        temporary.unlink(missing_ok=True)


def write_file(root, relative, content):
    with stage_file(root, relative, content) as (temporary, path):
        temporary.replace(path)


def load_sources(root):
    skill = read_file(root, f"{SKILL}/SKILL.md").decode("utf-8").splitlines()
    if not skill or skill[0] != "---" or "---" not in skill[1:]:
        raise BuildError("invalid SKILL.md frontmatter")
    frontmatter = skill[1:skill.index("---", 1)]
    fields = {}
    for key in ("name", "description", "license", "version"):
        prefix = "  version:" if key == "version" else key + ":"
        values = [line[len(prefix):].strip() for line in frontmatter if line.startswith(prefix)]
        if len(values) != 1 or not values[0]:
            raise BuildError(f"expected one SKILL.md {key}")
        fields[key] = values[0]
    version = fields["version"]
    if version.startswith('"') and version.endswith('"'):
        version = version[1:-1]
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", version):
        raise BuildError("invalid SKILL.md version")
    fields["version"] = version

    try:
        product = json.loads(read_file(root, "product.json").decode("utf-8"))
    except RecursionError as exc:
        raise BuildError("invalid product.json structure") from exc
    if not isinstance(product, dict) or product.get("name") != NAME or fields["name"] != NAME:
        raise BuildError("product and skill names must match the canonical skill directory")
    if fields["license"] != "Apache-2.0":
        raise BuildError("invalid SKILL.md license")
    for key in ("display_name", "short_description", "default_prompt"):
        value = product.get(key)
        if not isinstance(value, str) or not value.strip() or not value.isprintable():
            raise BuildError(f"invalid product.json {key}")
    if not 25 <= len(product["short_description"]) <= 64:
        raise BuildError("invalid short description length")
    if f"${NAME}" not in product["default_prompt"] or product.get("allow_implicit_invocation") is not False:
        raise BuildError("the skill must require explicit invocation")
    keywords = product.get("keywords")
    if not isinstance(keywords, list) or not keywords or any(
        not isinstance(keyword, str) or not re.fullmatch(r"[a-z0-9-]+", keyword)
        for keyword in keywords
    ):
        raise BuildError("invalid product.json keywords")
    return fields, product


def archive_name(version):
    return f"{NAME}-v{version}.zip"


def generated(root, skill, product):
    readme = read_file(root, "README.md").decode("utf-8")
    newline = "\r\n" if "\r\n" in readme else "\n"
    if readme.count(START) != 1 or readme.count(END) != 1 or readme.index(START) >= readme.index(END):
        raise BuildError("invalid README install markers")
    install = newline.join((
        START,
        "## Install",
        "",
        "[العربية](README.ar.md)",
        "",
        f"Extract `{archive_name(skill['version'])}` and use `{SKILL}/` as the standalone skill directory."
        "",
        "For Claude, repackage the standalone skill folder as the ZIP root before uploading.",
        "",
        "Copy the full `skills/amendcash/` directory from the checkout to the matching project location. Each path below ends at the installed skill directory.",
        "",
        "| Host | Project location |",
        "| --- | --- |",
        "| [Claude Code](https://code.claude.com/docs/en/skills) | `.claude/skills/amendcash/` |",
        "| [Codex](https://learn.chatgpt.com/docs/build-skills) | `.agents/skills/amendcash/` |",
        "| [Gemini CLI](https://geminicli.com/docs/cli/skills/) | `.gemini/skills/amendcash/` |",
        "| [GitHub Copilot](https://docs.github.com/en/copilot/how-tos/copilot-on-github/customize-copilot/customize-cloud-agent/add-skills) | `.github/skills/amendcash/` |",
        "| [Cursor](https://cursor.com/docs/context/skills) | `.cursor/skills/amendcash/` |",
        "| [OpenCode](https://opencode.ai/docs/skills/) | `.opencode/skills/amendcash/` |",
        "| [Claude](https://support.claude.com/en/articles/12512198-how-to-create-custom-skills) | In Customize > Skills, upload a ZIP with `amendcash/` at the archive root and `amendcash/SKILL.md` inside it. |",
        "",
        "Ask the host to use amendcash explicitly. Check discovery with a synthetic example before supplying your own inputs. CI covers the terminal workflow and package checks.",
        END,
    ))
    readme = readme[:readme.index(START)] + install + readme[readme.index(END) + len(END):]
    plugin = {
        "$schema": "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json",
        "name": skill["name"],
        "version": skill["version"],
        "description": skill["description"],
        "license": skill["license"],
        "keywords": product["keywords"],
    }
    agent = ["interface:"]
    for key in ("display_name", "short_description", "default_prompt"):
        agent.append(f"  {key}: {json.dumps(product[key], ensure_ascii=False)}")
    agent.extend(("policy:", "  allow_implicit_invocation: false", ""))
    arabic = read_file(root, "docs/README.ar.md.in").decode("utf-8")
    arabic = arabic.replace("@ARCHIVE@", archive_name(skill["version"]))
    return {
        "README.md": readme.encode("utf-8"),
        "README.ar.md": arabic.encode("utf-8"),
        "plugin.json": (json.dumps(plugin, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        AGENT: "\n".join(agent).encode("utf-8"),
    }


def build_archive(root, managed):
    """Package only the release tree, with stable ordering and ZIP metadata."""
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for relative in sorted(ARCHIVE_MEMBERS):
            content = managed[relative] if relative in managed else read_file(root, relative)
            if len(content) > MAX_BUILD_FILE_BYTES:
                raise BuildError("archive member exceeds the 5 MiB size limit")
            info = zipfile.ZipInfo(relative, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, content)
    return output.getvalue()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="check generated files for drift")
    parser.add_argument("--dist", action="store_true", help="write the release archive and checksum")
    parser.add_argument("--expect-tag", help="require a tag of v<version> from SKILL.md")
    args = parser.parse_args(argv)
    try:
        skill, product = load_sources(ROOT)
        version = skill["version"]
        if args.expect_tag is not None and args.expect_tag != f"v{version}":
            raise BuildError(f"tag does not match SKILL.md version v{version}")
        managed = generated(ROOT, skill, product)
        stale = []
        for relative, content in managed.items():
            current = read_file(ROOT, relative, optional=True)
            if current is None or current.replace(b"\r\n", b"\n") != content.replace(b"\r\n", b"\n"):
                stale.append(relative)
        if args.check and stale:
            print("build: stale " + ", ".join(stale), file=sys.stderr)
            return 1
        if args.dist:
            bundle = build_archive(ROOT, managed)
            filename = archive_name(version)
            checksum = f"{hashlib.sha256(bundle).hexdigest()}  {filename}\n".encode("ascii")
            output_dir = checked_path(ROOT, "dist", directory=True)
            zip_relative = f"dist/{filename}"
            checked_path(ROOT, zip_relative)
            checked_path(ROOT, "dist/SHA256SUMS")
        for relative in stale:
            write_file(ROOT, relative, managed[relative])
        if args.dist:
            output_dir.mkdir(exist_ok=True)
            previous_zip = read_file(ROOT, zip_relative, optional=True, limit=MAX_PREVIOUS_ZIP_BYTES)
            with stage_file(ROOT, "dist/SHA256SUMS", checksum) as (staged_sums, sums_path):
                with stage_file(ROOT, zip_relative, bundle) as (staged_zip, zip_path):
                    staged_zip.replace(zip_path)
                    try:
                        staged_sums.replace(sums_path)
                    except OSError:
                        if previous_zip is None:
                            zip_path.unlink(missing_ok=True)
                        else:
                            write_file(ROOT, zip_relative, previous_zip)
                        raise
        return 0
    except BuildError as exc:
        print(f"build: {exc}", file=sys.stderr)
    except (OSError, ValueError):
        print("build: unable to read, decode or write build files", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
