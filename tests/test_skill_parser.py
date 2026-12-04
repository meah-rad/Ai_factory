"""SKILL.md 解析器的单元测试（Day 10）。

解析器是纯函数，不碰数据库，所以这一层可以用最快的测试覆盖：
合法样本、校验和的稳定性、正文提取、以及每一种 front-matter 错误。
"""

from __future__ import annotations

import pytest

from app.modules.m05_skills.service.skill_parser import (
    MAX_FILE_BYTES,
    ParsedSkill,
    SkillParseError,
    parse_skill_markdown,
    render_skill_block,
    split_body,
)

VALID = """---
key: demo-skill
name: 演示技能
version: 1.0.0
category: docs
description: 用于测试的 Skill
tags: [alpha, beta]
tools:
  - read_file
---
# 步骤
1. 先复述目标。
2. 再动手。
"""


def test_parse_valid_frontmatter_and_body() -> None:
    skill = parse_skill_markdown(VALID)
    assert isinstance(skill, ParsedSkill)
    assert skill.key == "demo-skill"
    assert skill.name == "演示技能"
    assert skill.version == "1.0.0"
    assert skill.category == "docs"
    assert skill.description == "用于测试的 Skill"
    assert skill.tags == ["alpha", "beta"]
    assert skill.tools == ["read_file"]
    assert skill.content == VALID
    assert len(skill.checksum) == 64
    assert skill.frontmatter() == {
        "key": "demo-skill",
        "name": "演示技能",
        "version": "1.0.0",
        "category": "docs",
        "description": "用于测试的 Skill",
        "tags": ["alpha", "beta"],
        "tools": ["read_file"],
    }


def test_checksum_is_stable_and_content_sensitive() -> None:
    first = parse_skill_markdown(VALID)
    second = parse_skill_markdown(VALID)
    changed = parse_skill_markdown(VALID.replace("version: 1.0.0", "version: 1.0.1"))
    assert first.checksum == second.checksum
    assert first.checksum != changed.checksum


def test_utf8_bom_is_tolerated() -> None:
    skill = parse_skill_markdown("\ufeff" + VALID)
    assert skill.key == "demo-skill"


def test_split_body_strips_frontmatter() -> None:
    body = split_body(VALID)
    assert body.startswith("# 步骤")
    assert "先复述目标" in body
    assert "demo-skill" not in body


def test_split_body_without_frontmatter_returns_original() -> None:
    assert split_body("  纯正文  ") == "纯正文"


def test_render_skill_block_shape() -> None:
    block = render_skill_block("演示技能", "1.0.0", "# 步骤\n1. 先复述目标。")
    assert block == "### Skill: 演示技能 (v1.0.0)\n\n# 步骤\n1. 先复述目标。\n"


@pytest.mark.parametrize(
    ("raw", "fragment"),
    [
        ("没有 front-matter", "缺少 YAML front-matter"),
        (VALID.replace("key: demo-skill\n", ""), "`key`"),
        (VALID.replace("key: demo-skill", "key: Demo_Skill"), "小写字母"),
        (VALID.replace("version: 1.0.0", "version: v1"), "1.2.0"),
        (VALID.replace("name: 演示技能", "name: " + "长" * 121), "超过 120 字符"),
        (VALID.replace("description: 用于测试的 Skill", "description: " + "描" * 401), "超过 400 字符"),
        (VALID.replace("category: docs", "category: " + "类" * 65), "超过 64 字符"),
        (VALID.replace("tags: [alpha, beta]", "tags: alpha"), "`tags`"),
        ("---\n[bad yaml\n---\n正文", "不是合法 YAML"),
        ("---\n- a\n- b\n---\n正文", "必须是键值映射"),
    ],
)
def test_invalid_manifest_reports_field(raw: str, fragment: str) -> None:
    with pytest.raises(SkillParseError) as excinfo:
        parse_skill_markdown(raw)
    assert fragment in str(excinfo.value)


def test_too_large_file_is_rejected() -> None:
    oversized = VALID + "x" * MAX_FILE_BYTES
    with pytest.raises(SkillParseError, match="64 KB"):
        parse_skill_markdown(oversized)


def test_tags_are_deduplicated() -> None:
    raw = VALID.replace("tags: [alpha, beta]", "tags: [alpha, alpha, beta]")
    assert parse_skill_markdown(raw).tags == ["alpha", "beta"]


def test_body_may_be_empty() -> None:
    raw = """---
key: empty-body
name: 空正文
version: 1
category: general
description: 只有元数据
---
"""
    skill = parse_skill_markdown(raw)
    assert skill.version == "1"
    assert split_body(raw) == ""
