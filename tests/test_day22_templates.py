"""Day 22：M10 模板中心的纯逻辑测试（不连数据库）。

模板是代码常量，所以在宿主/容器里都能直接 import；这里校验：
- 三个内置模板的 key/类别/文件清单；
- 生成的 app.py 语法正确、零第三方依赖、带 aif_sid cookie；
- 三语文件是合法 JSON 且键集合一致；
- 实例化请求的 schema 校验。
"""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from app.modules.m10_market.schemas.template import (
    TemplateInstantiateIn,
    TemplateInstantiateOut,
)
from app.modules.m10_market.service import catalog

REQUIRED = {
    "app.py",
    "requirements.txt",
    "README.md",
    "farch.template.json",
    "tests/test_app.py",
    "i18n/zh-CN.json",
    "i18n/en.json",
    "i18n/vi.json",
}


def test_builtin_keys_and_categories() -> None:
    assert catalog.BUILTIN_ORDER == ("crud-admin", "data-insight", "internal-tool")
    assert {item.key for item in catalog.builtin_list()} == set(catalog.BUILTIN_ORDER)
    assert catalog.builtin("crud-admin").category == "admin"
    assert catalog.builtin("data-insight").category == "analytics"
    assert catalog.builtin("internal-tool").category == "tool"
    assert catalog.builtin("missing") is None


def test_each_template_has_required_files() -> None:
    for key in catalog.BUILTIN_ORDER:
        spec = catalog.builtin(key)
        assert REQUIRED.issubset(spec.files), key
        assert spec.files["app.py"].startswith("#!/usr/bin/env python3")
        assert "FROM" not in spec.files["README.md"]  # Dockerfile 由构建器生成
        manifest = json.loads(spec.files["farch.template.json"])
        assert manifest["key"] == key


def test_generated_app_is_stdlib_only_and_compiles() -> None:
    for key in catalog.BUILTIN_ORDER:
        spec = catalog.builtin(key)
        app = spec.files["app.py"]
        compile(app, f"{key}/app.py", "exec")
        assert "aif_sid" in app
        assert "/api/beacon" in app
        for forbidden in ("flask", "fastapi", "django", "sqlalchemy"):
            assert forbidden not in app.lower(), (key, forbidden)
        requirements = spec.files["requirements.txt"]
        assert requirements.strip().startswith("#")


def test_mode_specific_routes() -> None:
    crud = catalog.builtin("crud-admin").files["app.py"]
    insight = catalog.builtin("data-insight").files["app.py"]
    tool = catalog.builtin("internal-tool").files["app.py"]
    assert "/api/items" in crud
    assert "/api/data" in insight and "render_insight" in insight
    assert "/api/requests" in tool and "render_tool" in tool


def test_i18n_files_are_valid_and_consistent() -> None:
    for key in catalog.BUILTIN_ORDER:
        spec = catalog.builtin(key)
        messages = {
            locale: json.loads(spec.files[f"i18n/{locale}.json"])
            for locale in ("zh-CN", "en", "vi")
        }
        keys = {locale: set(payload) for locale, payload in messages.items()}
        assert keys["zh-CN"] == keys["en"] == keys["vi"]
        assert keys["zh-CN"], "i18n 文件不能为空"


def test_instantiate_schema() -> None:
    with pytest.raises(ValidationError):
        TemplateInstantiateIn(name="   ")
    with pytest.raises(ValidationError):
        TemplateInstantiateIn(name="x", locales=["zh-CN", "en", "vi", "ja"])
    payload = TemplateInstantiateIn(name="  库存  ", description="d")
    assert payload.name == "库存"
    assert payload.locales == []


def test_instantiate_out_defaults() -> None:
    out = TemplateInstantiateOut(
        project_id="00000000-0000-0000-0000-000000000001",
        project_slug="demo",
        template_key="crud-admin",
        files_written=8,
    )
    assert out.head is None
    assert out.skills_found == [] and out.skills_missing == []


def test_template_specs_have_skills_and_default_requirement() -> None:
    for key in catalog.BUILTIN_ORDER:
        spec = catalog.builtin(key)
        assert spec.skills
        assert spec.default_requirement
        assert str(spec.tech_stack.get("backend", "")).lower() == "python"
