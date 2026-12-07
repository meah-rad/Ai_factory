"""Day 21：成本估算、模型价格字段、Prometheus 文本格式的纯函数测试。"""

from __future__ import annotations

from app.modules.m04_models.schemas.provider import ModelSpec, UsageEventOut
from app.modules.m04_models.service.provider_service import (
    _models_payload,
    estimate_cost_usd,
    model_pricing,
)
from app.modules.m09_runtime.service import metrics_service


def test_estimate_cost_uses_separate_input_output_prices() -> None:
    # 1M 输入 @ $0.5 + 2M 输出 @ $1.5 = 0.5 + 3.0
    cost = estimate_cost_usd(
        prompt_tokens=1_000_000,
        completion_tokens=2_000_000,
        input_usd_per_1m=0.5,
        output_usd_per_1m=1.5,
    )
    assert cost == 3.5


def test_estimate_cost_rounds_to_six_decimals() -> None:
    cost = estimate_cost_usd(
        prompt_tokens=1,
        completion_tokens=1,
        input_usd_per_1m=1.0,
        output_usd_per_1m=1.0,
    )
    assert cost == 0.000002


def test_estimate_cost_zero_prices_is_free() -> None:
    assert (
        estimate_cost_usd(
            prompt_tokens=10_000,
            completion_tokens=10_000,
            input_usd_per_1m=0.0,
            output_usd_per_1m=0.0,
        )
        == 0.0
    )


def test_model_pricing_reads_jsonb_and_falls_back_to_zero() -> None:
    class FakeProvider:
        models = [
            {
                "id": "gpt-6-sol",
                "display_name": "GPT-6",
                "input_usd_per_1m": 0.5,
                "output_usd_per_1m": 1.5,
            },
            {"id": "legacy", "display_name": "legacy"},
        ]

    assert model_pricing(FakeProvider, "gpt-6-sol") == (0.5, 1.5)
    assert model_pricing(FakeProvider, "legacy") == (0.0, 0.0)
    assert model_pricing(FakeProvider, "missing") == (0.0, 0.0)


def test_model_spec_defaults_to_unpriced() -> None:
    spec = ModelSpec(id="m1", display_name="m1")
    assert spec.input_usd_per_1m == 0.0
    assert spec.output_usd_per_1m == 0.0


def test_models_payload_keeps_prices() -> None:
    payload = _models_payload(
        [ModelSpec(id="m1", display_name="M1", input_usd_per_1m=0.5, output_usd_per_1m=1.5)]
    )
    assert payload == [
        {
            "id": "m1",
            "display_name": "M1",
            "context_window": None,
            "input_usd_per_1m": 0.5,
            "output_usd_per_1m": 1.5,
        }
    ]


def test_usage_event_out_carries_cost_and_agent_snapshot() -> None:
    fields = UsageEventOut.model_fields
    assert "cost_usd" in fields
    assert "agent_id" in fields
    assert "agent_name" in fields


def test_prometheus_labels_are_escaped() -> None:
    label = metrics_service._labels(model='a"b\\c')
    assert label == '{model="a\\"b\\\\c"}'


def test_prometheus_sample_renders_number() -> None:
    line = metrics_service._sample("aif_x", {"model": "m"}, 3.5)
    assert line == 'aif_x{model="m"} 3.5'
