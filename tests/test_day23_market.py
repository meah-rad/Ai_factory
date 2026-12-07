"""Day 23 应用市场：schema 与可见性规则。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.modules.m10_market.schemas.market import (
    MarketAppIn,
    MarketAppPatchIn,
    MarketCloneIn,
)
from app.modules.m10_market.service.market_service import _can_see, _out


def _principal(user_id, role="member"):
    membership = SimpleNamespace(role=role)
    return SimpleNamespace(
        user_id=user_id,
        active_team_id=uuid.uuid4(),
        membership=lambda team_id: membership,
    )


def test_publish_requires_title_in_at_least_one_locale():
    with pytest.raises(ValidationError):
        MarketAppIn(project_id=uuid.uuid4(), title_i18n={}, summary_i18n={"en": "x"})
    payload = MarketAppIn(
        project_id=uuid.uuid4(),
        title_i18n={"zh-CN": "客户管理", "en": "CRM"},
        summary_i18n={"en": "Keep customers"},
    )
    assert payload.visibility == "team"
    assert payload.title_i18n["en"] == "CRM"


def test_publish_limits_and_strips_values():
    payload = MarketAppIn(
        project_id=uuid.uuid4(),
        title_i18n={"zh-CN": "  标题  ", "en": "  "},
        summary_i18n={"zh-CN": "简介"},
    )
    assert payload.title_i18n == {"zh-CN": "标题"}
    with pytest.raises(ValidationError):
        MarketAppIn(
            project_id=uuid.uuid4(),
            title_i18n={"zh-CN": "x" * 121},
            summary_i18n={"zh-CN": "s"},
        )
    with pytest.raises(ValidationError):
        MarketAppPatchIn(visibility="public")  # type: ignore[arg-type]


def test_clone_payload_is_optional():
    empty = MarketCloneIn()
    assert empty.name is None
    assert MarketCloneIn(name="副本").name == "副本"


def test_private_app_visible_only_to_publisher_or_manager():
    team_id = uuid.uuid4()
    publisher = uuid.uuid4()
    stranger = uuid.uuid4()
    row = SimpleNamespace(visibility="private", published_by=publisher)
    assert _can_see(_principal(publisher), row, team_id)
    assert not _can_see(_principal(stranger), row, team_id)
    assert _can_see(_principal(stranger, role="owner"), row, team_id)
    team_row = SimpleNamespace(visibility="team", published_by=publisher)
    assert _can_see(_principal(stranger), team_row, team_id)


def test_out_includes_deployment_url_and_counts():
    row = SimpleNamespace(
        id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        deployment_id=uuid.uuid4(),
        title_i18n={"zh-CN": "看板"},
        summary_i18n={"zh-CN": "说明"},
        visibility="team",
        is_active=True,
        view_count=3,
        install_count=2,
        published_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    deployment = SimpleNamespace(url="http://demo.apps.localhost")
    out = _out(row, "看板项目", "demo", deployment)
    assert out.url == "http://demo.apps.localhost"
    assert out.project_name == "看板项目"
    assert out.view_count == 3
    assert out.install_count == 2
