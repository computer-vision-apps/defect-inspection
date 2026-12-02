"""Documentation and in-app text stay readable and correct: no planning jargon, working links, valid placeholders."""
import json
import re
from pathlib import Path

import pytest

from backend.inspection.common import ROOT

DOCS = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md")), *sorted((ROOT / "exercises").glob("*.md"))]
CONTENT = ROOT / "public" / "defect-inspection.model.json"
# Words that describe the project's own process, or that a visitor cannot decode, must not appear in text for users.
BANNED = re.compile(
    r"CV-0\d|\bM\d\b|milestones?\b|\bphases?\b|\bslices?\b|handoff|ledger|workspace owner|the owner|teach-back|"
    r"learning checkpoint|\bagents?\b|this session|AGENTS\.md|sealed scene|\bprofile\b|loopback|provider-issued|"
    r"\bacceptance\b|\bADR\b|\bOV-\d|so nothing is hidden|honest limitations|no claim of|twelve-project", re.I)
OWNER = re.compile(r"\bowners?\b", re.I)
OWNER_ALLOWED = {"docs/dataset-register.md"}  # there it names the owner of a dataset, which is the point
FENCE = re.compile(r"```.*?```", re.S)
CODE_SPAN = re.compile(r"`[^`\n]*`")
LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)\)|!\[[^\]]*\]\(([^)\s]+)\)")


def prose(path: Path) -> str:
    return CODE_SPAN.sub("", FENCE.sub("", path.read_text(encoding="utf-8")))


def slug(heading: str) -> str:
    text = re.sub(r"[`*_]", "", heading.strip().lower())
    return re.sub(r"\s", "-", re.sub(r"[^\w\s-]", "", text))


def anchors(path: Path) -> set[str]:
    headings = re.findall(r"^#{1,6}\s+(.*?)\s*$", FENCE.sub("", path.read_text(encoding="utf-8")), re.M)
    return {slug(item) for item in headings}


@pytest.mark.parametrize("path", DOCS, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_docs_contain_no_planning_jargon(path: Path):
    text = prose(path)
    assert BANNED.findall(text) == []
    if path.relative_to(ROOT).as_posix() not in OWNER_ALLOWED:
        assert OWNER.findall(text) == []


@pytest.mark.parametrize("path", DOCS, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_every_relative_link_and_anchor_resolves(path: Path):
    broken = []
    for match in LINK.finditer(FENCE.sub("", path.read_text(encoding="utf-8"))):
        target = match.group(1) or match.group(2)
        if re.match(r"[a-z]+:", target):
            continue
        name, _, anchor = target.partition("#")
        found = path if not name else (path.parent / name).resolve()
        if not found.exists() or (anchor and found.suffix == ".md" and anchor not in anchors(found)):
            broken.append(target)
    assert broken == []


def test_in_app_text_has_no_planning_jargon_and_valid_placeholders():
    english = json.loads(CONTENT.read_text(encoding="utf-8"))["locales"]["en"]
    for key, value in english.items():
        assert value.strip(), key
        assert not BANNED.search(value) and not OWNER.search(value), f"{key}: {value}"
        for name in re.findall(r"\{([^}]*)\}", value):
            assert re.fullmatch(r"[a-z]+", name), f"{key} has placeholder {{{name}}}"
