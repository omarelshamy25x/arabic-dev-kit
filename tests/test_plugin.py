"""Validate the marketplace, the plugin manifest and every skill.

The official check is `claude plugin validate <dir>`, which needs the Claude Code CLI. These
tests are the same checks that can run anywhere: the JSON parses, the required fields are
there, every entry points at a directory that exists, and every skill has usable frontmatter.
"""

import json
import re
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MARKETPLACE = ROOT / ".claude-plugin" / "marketplace.json"
PLUGIN_DIR = ROOT / "plugins" / "arabic-dev-kit"
MANIFEST = PLUGIN_DIR / ".claude-plugin" / "plugin.json"

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")


def load(path):
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def _parse_block_scalar(lines, start_idx, indicator):
    """Parse a YAML block scalar (>, >-, |, |-) starting after the key line."""
    collected = []
    idx = start_idx
    while idx < len(lines):
        raw = lines[idx]
        if raw.strip() and not raw[0].isspace():
            break
        collected.append(raw)
        idx += 1

    while collected and not collected[-1].strip():
        collected.pop()

    dedented = textwrap.dedent("\n".join(collected)).splitlines()
    if indicator.startswith(">"):
        paragraphs = []
        current = []
        for line in dedented:
            if line.strip():
                current.append(line.strip())
            else:
                if current:
                    paragraphs.append(" ".join(current))
                    current = []
                paragraphs.append("")
        if current:
            paragraphs.append(" ".join(current))
        result = "\n".join(paragraphs)
    else:
        result = "\n".join(dedented)

    if result and not indicator.endswith("-"):
        result += "\n"
    return result, idx


def frontmatter(path):
    """Read the YAML frontmatter of a SKILL.md as a flat dict of strings.

    Supports single-line ``key: value`` entries as well as YAML block scalars
    (``>``, ``>-``, ``|``, ``|-``).
    """
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n"), "%s must start with frontmatter" % path
    end = text.index("\n---\n", 3)
    block = text[4:end]
    lines = block.splitlines()
    data = {}
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        if not line.strip():
            idx += 1
            continue
        key, _, value = line.partition(":")
        key = key.strip()
        value = value.strip()
        if value in (">", ">-", "|", "|-"):
            data[key], idx = _parse_block_scalar(lines, idx + 1, value)
        else:
            data[key] = value
            idx += 1
    body = text[end + 5 :]
    return data, body


# --- the marketplace -------------------------------------------------------


def test_the_marketplace_file_is_where_it_belongs():
    assert MARKETPLACE.is_file()


def test_the_marketplace_has_the_fields_it_needs():
    data = load(MARKETPLACE)
    assert NAME_RE.match(data["name"])
    assert data["description"]
    assert data["owner"]["name"]
    assert isinstance(data["plugins"], list) and data["plugins"]


def test_the_marketplace_name_does_not_borrow_a_brand():
    name = load(MARKETPLACE)["name"].lower()
    for borrowed in ("claude", "anthropic"):
        assert borrowed not in name


def test_every_plugin_entry_points_at_a_real_plugin():
    for entry in load(MARKETPLACE)["plugins"]:
        assert NAME_RE.match(entry["name"]), entry["name"]
        assert entry["description"]
        source = (ROOT / entry["source"]).resolve()
        assert source.is_dir(), "no plugin directory at %s" % entry["source"]
        assert (source / ".claude-plugin" / "plugin.json").is_file()


def test_every_plugin_directory_is_listed_in_the_marketplace():
    listed = {(ROOT / entry["source"]).resolve() for entry in load(MARKETPLACE)["plugins"]}
    for candidate in (ROOT / "plugins").iterdir():
        if candidate.is_dir():
            assert candidate.resolve() in listed, "%s is not in marketplace.json" % candidate.name


# --- the manifest ----------------------------------------------------------


def test_the_manifest_has_the_fields_it_needs():
    data = load(MANIFEST)
    assert NAME_RE.match(data["name"])
    assert SEMVER_RE.match(data["version"])
    assert data["description"]
    assert data["author"]["name"]


def test_the_manifest_name_matches_its_marketplace_entry():
    manifest = load(MANIFEST)["name"]
    entries = [entry for entry in load(MARKETPLACE)["plugins"] if entry["source"].endswith(manifest)]
    assert entries
    assert entries[0]["name"] == manifest


# --- the skills ------------------------------------------------------------


def skill_files():
    return sorted((PLUGIN_DIR / "skills").glob("*/SKILL.md"))


def test_the_plugin_has_skills():
    assert len(skill_files()) >= 3


@pytest.mark.parametrize("path", skill_files(), ids=lambda path: path.parent.name)
def test_every_skill_has_usable_frontmatter(path):
    data, body = frontmatter(path)
    assert data.get("description"), "%s has no description" % path
    assert 20 <= len(data["description"]) <= 1024, "description length is %d" % len(data["description"])
    if "name" in data:
        assert data["name"] == path.parent.name, "the frontmatter name must match the folder"
    assert len(body.strip()) > 200, "the instructions are too thin to be useful"


def test_frontmatter_supports_folded_and_literal_block_scalars(tmp_path):
    fixture = ROOT / "tests" / "fixtures" / "folded-description.md"
    data, _ = frontmatter(fixture)
    assert data["name"] == "folded"
    assert (
        data["description"]
        == "Reviews Arabic text and reports the mechanical defects. Use when the user asks for a review."
    )

    literal = tmp_path / "literal.md"
    literal.write_text(
        "---\nname: literal\ndescription: |\n  First line.\n  Second line.\n---\n\nBody.\n",
        encoding="utf-8",
    )
    literal_data, _ = frontmatter(literal)
    assert literal_data["description"] == "First line.\nSecond line.\n"


@pytest.mark.parametrize("path", skill_files(), ids=lambda path: path.parent.name)
def test_no_skill_is_a_placeholder(path):
    text = path.read_text(encoding="utf-8")
    for marker in ("TODO", "FIXME", "Lorem ipsum"):
        assert marker not in text, "%s still holds %s" % (path, marker)


@pytest.mark.parametrize("path", skill_files(), ids=lambda path: path.parent.name)
def test_every_skill_description_says_when_to_use_it(path):
    data, _ = frontmatter(path)
    description = data["description"].lower()
    assert any(word in description for word in ("use when", "when the user", "when a")), (
        "%s should say when it applies" % path
    )


# --- the readme ------------------------------------------------------------


def test_the_readme_says_how_to_install_the_marketplace_and_the_plugin():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "/plugin marketplace add" in readme
    assert "/plugin install arabic-dev-kit@arabic-dev-kit" in readme


def test_the_readme_lists_every_skill():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for path in skill_files():
        assert path.parent.name in readme, "%s is not mentioned in the README" % path.parent.name
