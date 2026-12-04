"""SKILL.md 解析（Day 10）。

Skill 的文件是**事实源**：团队把 `SKILL.md` 放进仓库、review、再导入平台。
这里只做纯解析，不碰数据库 —— 解析失败与存储冲突是两类错误，混在一起会
让「导入」这个动作的报错不可读。
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

import yaml

MAX_FILE_BYTES = 64 * 1024
MAX_NAME_LENGTH = 120
MAX_DESCRIPTION_LENGTH = 400
MAX_CATEGORY_LENGTH = 64
KEY_PATTERN = re.compile(r"^[a-z][a-z0-9-]{1,63}$")
VERSION_PATTERN = re.compile(r"^[0-9]+(\.[0-9]+){0,2}(-[A-Za-z0-9.]+)?$")

_FRONT_MATTER = re.compile(r"^---\r?\n(.*?)\r?\n---\r?\n?(.*)$", re.DOTALL)


class SkillParseError(Exception):
    """SKILL.md 不合法。message 直接给用户看，所以要说清是哪一项。"""

    def __init__(self, message: str, *, field_name: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.field_name = field_name


@dataclass(frozen=True, slots=True)
class ParsedSkill:
    key: str
    name: str
    version: str
    category: str
    description: str
    tags: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    content: str = ""
    checksum: str = ""

    def frontmatter(self) -> dict[str, object]:
        return {
            "key": self.key,
            "name": self.name,
            "version": self.version,
            "category": self.category,
            "description": self.description,
            "tags": list(self.tags),
            "tools": list(self.tools),
        }


def _require_str(meta: dict[str, object], key: str) -> str:
    value = meta.get(key)
    if not isinstance(value, str) or not value.strip():
        raise SkillParseError(f"front-matter 缺少字符串字段 `{key}`", field_name=key)
    return value.strip()


def _str_list(meta: dict[str, object], key: str) -> list[str]:
    value = meta.get(key)
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise SkillParseError(f"`{key}` 必须是字符串列表", field_name=key)
    # 去重并保持顺序：同一个 tag 写两遍没有意义，但顺序在 UI 上要稳定
    seen: set[str] = set()
    unique: list[str] = []
    for item in value:
        text = item.strip()
        if text and text not in seen:
            seen.add(text)
            unique.append(text)
    if len(unique) > 16:
        raise SkillParseError(f"`{key}` 最多 16 项", field_name=key)
    return unique


def parse_skill_markdown(raw: str) -> ParsedSkill:
    """解析完整 SKILL.md（front-matter + 正文）。

    正文允许为空（有些 Skill 只是「禁用清单」），但 front-matter 必须齐全。
    """
    if len(raw.encode("utf-8")) > MAX_FILE_BYTES:
        raise SkillParseError(f"SKILL.md 超过 {MAX_FILE_BYTES // 1024} KB", field_name="content")

    match = _FRONT_MATTER.match(raw.lstrip("\ufeff"))
    if match is None:
        raise SkillParseError(
            "缺少 YAML front-matter：文件必须以 `---` 开头，包含 key/name/version/category/description",
            field_name="frontmatter",
        )

    header, body = match.group(1), match.group(2).strip()
    try:
        meta = yaml.safe_load(header)
    except yaml.YAMLError as exc:
        raise SkillParseError(f"front-matter 不是合法 YAML：{exc}", field_name="frontmatter") from exc
    if not isinstance(meta, dict):
        raise SkillParseError("front-matter 必须是键值映射", field_name="frontmatter")

    key = _require_str(meta, "key")
    if not KEY_PATTERN.match(key):
        raise SkillParseError("`key` 只允许小写字母、数字与连字符，且以字母开头（如 fastapi-crud）", field_name="key")

    name = _require_str(meta, "name")
    if len(name) > MAX_NAME_LENGTH:
        raise SkillParseError(f"`name` 超过 {MAX_NAME_LENGTH} 字符", field_name="name")

    # YAML 会把未加引号的 `version: 1` 解析成整数；这里接受数字标量，
    # 否则用户写 `version: 1` 会得到「缺少字符串字段」这种莫名其妙的报错。
    version_raw = meta.get("version")
    if isinstance(version_raw, (int, float)) and not isinstance(version_raw, bool):
        version = str(version_raw)
    else:
        version = _require_str(meta, "version")
    if not VERSION_PATTERN.match(version):
        raise SkillParseError("`version` 需形如 1、1.2 或 1.2.0（可带 -suffix）", field_name="version")

    category = _require_str(meta, "category")
    if len(category) > MAX_CATEGORY_LENGTH:
        raise SkillParseError(f"`category` 超过 {MAX_CATEGORY_LENGTH} 字符", field_name="category")

    description = _require_str(meta, "description")
    if len(description) > MAX_DESCRIPTION_LENGTH:
        raise SkillParseError(f"`description` 超过 {MAX_DESCRIPTION_LENGTH} 字符", field_name="description")

    tags = _str_list(meta, "tags")
    tools = _str_list(meta, "tools")

    checksum = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return ParsedSkill(
        key=key,
        name=name,
        version=version,
        category=category,
        description=description,
        tags=tags,
        tools=tools,
        content=raw,
        checksum=checksum,
    )


def render_skill_block(name: str, version: str, body: str) -> str:
    """把 Skill 正文渲染成注入 system prompt 的一段。

    只注入正文（front-matter 是元数据，模型看了没意义还占 token）。
    """
    return f"### Skill: {name} (v{version})\n\n{body.strip()}\n"


def split_body(content: str) -> str:
    """取正文部分，供注入时使用。"""
    match = _FRONT_MATTER.match(content.lstrip("\ufeff"))
    if match is None:
        return content.strip()
    return match.group(2).strip()
