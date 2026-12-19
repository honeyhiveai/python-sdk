"""Compare exported attribute values with the OpenTelemetry protobuf encoder."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from types import MappingProxyType
from typing import Any, TypeAlias
from unittest.mock import Mock

import pytest
import requests
from google.protobuf.json_format import ParseDict
from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans
from opentelemetry.proto.common.v1.common_pb2 import AnyValue, ArrayValue, KeyValue
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import Event, ReadableSpan
from opentelemetry.sdk.trace.export import SpanExportResult
from opentelemetry.sdk.util.instrumentation import InstrumentationScope
from opentelemetry.trace import SpanContext, SpanKind, TraceFlags

from honeyhive.tracer.processing.otlp_exporter import OTLPJSONExporter

Attribute: TypeAlias = (
    str
    | bool
    | int
    | float
    | bytes
    | None
    | Sequence["Attribute"]
    | Mapping[object, "Attribute"]
)


def _export(attributes: Mapping[str, Any]) -> tuple[dict[str, Any], ReadableSpan]:
    # Construct readable spans to isolate encoding from attribute admission.
    span = ReadableSpan(
        name="encoding",
        context=SpanContext(1, 2, False, TraceFlags(1)),
        resource=Resource({"service.name": "encoding-test"}),
        attributes=attributes,
        events=[Event("encoding.control", attributes=attributes, timestamp=2)],
        kind=SpanKind.CLIENT,
        start_time=1,
        end_time=3,
        instrumentation_scope=InstrumentationScope("encoding-test", "1.0"),
    )
    session = Mock(spec=requests.Session)
    session.post.return_value.status_code = 200
    exporter = OTLPJSONExporter("https://example.invalid/v1/traces", session=session)
    try:
        assert exporter.export([span]) == SpanExportResult.SUCCESS
    finally:
        exporter.shutdown()
    session.post.assert_called_once()
    assert (
        session.post.call_args.kwargs["headers"]["Content-Type"] == "application/json"
    )
    payload = json.loads(session.post.call_args.kwargs["data"])
    wire_span: dict[str, Any] = payload["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
    assert wire_span["name"] == span.name
    assert wire_span["kind"] == "SPAN_KIND_CLIENT"
    return wire_span, span


@pytest.mark.parametrize(
    "key,value",
    [
        pytest.param(
            "gen_ai.input.messages",
            [{"role": "user", "parts": [{"type": "text", "content": "Hello"}]}],
            id="nested-messages",
        ),
        pytest.param(
            "gen_ai.output.messages",
            [{"role": "assistant", "parts": [{"type": "text", "content": "Hi"}]}],
            id="nested-output",
        ),
        pytest.param(
            "gen_ai.system_instructions",
            [{"type": "text", "content": "Answer briefly"}],
            id="system-instructions",
        ),
        pytest.param(
            "gen_ai.tool.call.arguments",
            {"query": "weather", "options": {"days": 3, "nearby": True}},
            id="tool-arguments",
        ),
        pytest.param(
            "gen_ai.tool.call.result",
            {"results": [{"score": 0.91, "tags": ["rain", "cold"]}, {}]},
            id="tool-result",
        ),
        pytest.param(
            "gen_ai.input.messages",
            [
                {
                    "role": "user",
                    "parts": [
                        {
                            "type": "blob",
                            "modality": "image",
                            "mime_type": "image/png",
                            "content": b"\x89PNG\r\n\x1a\n",
                        }
                    ],
                }
            ],
            id="native-blob-bytes",
        ),
        pytest.param(
            "custom.value",
            MappingProxyType({"items": (False, 0, "")}),
            id="generic-mapping",
        ),
        pytest.param(
            "custom.value",
            {"empty_map": {}, "empty_array": [], "bytes": b""},
            id="empty-containers",
        ),
        pytest.param("custom.value", b"\x00\xff\x80", id="binary-bytes"),
        pytest.param("custom.value", {1: "a"}, id="integer-mapping-key"),
        pytest.param("custom.value", {("part", 1): "a"}, id="tuple-mapping-key"),
        pytest.param(
            "custom.value",
            (True, False, 0, -(2**63), 2**63 - 1, 2**53 + 1, 0.5, ""),
            id="scalars-and-integer-precision",
        ),
    ],
)
def test_json_values_match_reference(key: str, value: Attribute) -> None:
    attributes: dict[str, Attribute] = {
        key: value,
        "honeyhive_event_type": "model",
        "honeyhive_inputs.query": "hello",
        "honeyhive_outputs.answer": "world",
        "honeyhive.session_id": "11111111-1111-4111-8111-111111111111",
    }
    wire, span = _export(attributes)
    reference = encode_spans([span]).resource_spans[0].scope_spans[0].spans[0]
    for actual, expected in (
        (wire["attributes"], reference.attributes),
        (wire["events"][0]["attributes"], reference.events[0].attributes),
    ):
        assert {item["key"] for item in actual} == set(attributes)
        # Decode values only: OTLP JSON trace IDs use hex, unlike protobuf JSON IDs.
        assert [ParseDict(item, KeyValue()) for item in actual] == list(expected)


def test_nested_null_encodes_as_unset_any_value() -> None:
    wire, _ = _export({"nested": {"content": None, "parts": [None]}})
    # Older reference encoders reject None. Compare with the protobuf schema.
    expected = [
        KeyValue(key="content", value=AnyValue()),
        KeyValue(
            key="parts", value=AnyValue(array_value=ArrayValue(values=[AnyValue()]))
        ),
    ]
    for actual in (wire["attributes"], wire["events"][0]["attributes"]):
        assert len(actual) == 1
        nested = ParseDict(actual[0], KeyValue())
        assert nested.key == "nested"
        assert list(nested.value.kvlist_value.values) == expected


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_nested_non_finite_values_keep_string_fallback(value: float) -> None:
    wire, _ = _export({"nested": {"values": [value]}})
    expected = [
        {
            "key": "nested",
            "value": {
                "kvlistValue": {
                    "values": [
                        {
                            "key": "values",
                            "value": {
                                "arrayValue": {"values": [{"stringValue": str(value)}]}
                            },
                        }
                    ]
                }
            },
        }
    ]
    assert wire["attributes"] == expected
    assert wire["events"][0]["attributes"] == expected
    json.dumps(wire, allow_nan=False)
