"""Structured scores on experiment sessions and individual spans."""

import asyncio
import json
from types import MappingProxyType
from typing import Never, cast
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider

from honeyhive import HoneyHiveTracer, enrich_span, evaluate
from honeyhive.experiments.core import ClientEvaluators, _run_client_evaluators
from honeyhive.utils.evaluation_scores import EvaluationScores


@pytest.mark.parametrize("async_function", [False, True])
@pytest.mark.parametrize("output", [{"result": "yes"}, "yes", None])
def test_session_scores(async_function: bool, output: object) -> None:
    """Use one post-flush update even when there are only scores to send."""
    inputs = {"query": "test"}
    truth = {"expected": "yes"} if output is not None else None
    score = {"details": {"flags": [False, None, "ok"]}, "score": 0.9}
    quality = Mock(return_value=score)
    passed = AsyncMock(return_value={"score": False})
    legacy = Mock(return_value=1, __name__="legacy")
    order: list[str] = []

    def run(_dp: object) -> object:
        return output

    async def arun(dp: object) -> object:
        return run(dp)

    with (
        patch("honeyhive.experiments.core.HoneyHive") as client_class,
        patch("honeyhive.experiments.core.HoneyHiveTracer") as tracer_class,
        patch("honeyhive.experiments.core.force_flush_tracer") as flush,
        patch("honeyhive.experiments.core._get_run_result"),
        patch("honeyhive.tracer.instrumentation.enrichment.enrich_span") as attach,
    ):
        client = client_class.return_value
        client.experiments._create_run.return_value.run_id = "run-1"
        tracer_class.return_value.session_id = "session-1"
        flush.side_effect = lambda *_: order.append("flush")
        client.events.update.side_effect = lambda **_: order.append("update")
        evaluate(
            function=arun if async_function else run,
            dataset=[{"inputs": inputs, "ground_truth": truth}],
            project_id="project-1",
            evaluators=[legacy],
            client_evaluators={
                "throws": Mock(side_effect=RuntimeError("failed")),
                "invalid": Mock(return_value={"score": float("nan")}),
                "quality-v2": quality,
                "passed": passed,
            },
            print_results=False,
        )

    args = (output, inputs, truth) if truth else (output, inputs)
    quality.assert_called_once_with(*args)
    passed.assert_awaited_once_with(*args)
    legacy.assert_called_once_with(*args)
    assert attach.call_args.kwargs["metrics"] == {"legacy": 1}
    assert order == ["flush", "update"]
    request = client.events.update.call_args.kwargs["data"]
    assert request.event_id == "session-1"
    assert request.evaluations == {"quality-v2": score, "passed": {"score": False}}
    assert request.metrics is None
    assert request.outputs == ({"value": "yes"} if output == "yes" else output)
    assert request.feedback == ({"ground_truth": truth} if truth else None)


def test_enrich_span_preserves_structured_scores() -> None:
    """Replacing a score leaves sibling slugs and legacy metrics intact."""
    tracer = TracerProvider().get_tracer("test")
    score: dict[str, object] = {"details": {"flags": [True, None, "ok"]}}
    with tracer.start_as_current_span("check") as span:
        enrich_span(
            metrics={"accuracy": 0.75}, evaluations={"quality-v2": {"score": 1}}
        )
        enrich_span(
            evaluations={
                "quality-v2": score,
                "has_answer": {"score": False},
                "broken": {"score": float("inf")},
                "invalid.slug": {},
            }
        )
        assert isinstance(span, ReadableSpan)
        attrs = dict(span.attributes or {})
    assert set(attrs) == {
        "honeyhive_metrics.accuracy",
        "honeyhive_evaluations.quality-v2",
        "honeyhive_evaluations.has_answer",
    }
    assert attrs["honeyhive_metrics.accuracy"] == 0.75
    assert json.loads(str(attrs["honeyhive_evaluations.quality-v2"])) == score
    assert json.loads(str(attrs["honeyhive_evaluations.has_answer"])) == {
        "score": False
    }


def test_empty_and_rejected_span_scores_are_successful_noops() -> None:
    """An active span accepts empty enrichment and warns for rejected scores."""
    tracer = TracerProvider().get_tracer("test")
    with (
        tracer.start_as_current_span("check") as span,
        patch("honeyhive.tracer.instrumentation.enrichment.safe_log") as log,
    ):
        assert enrich_span()
        assert enrich_span(evaluations={})
        assert not any(c.args[1] == "warning" for c in log.call_args_list)
        assert enrich_span(evaluations={"quality": {"score": float("nan")}})
        assert isinstance(span, ReadableSpan)
        assert not span.attributes
        warnings = [c.args for c in log.call_args_list if c.args[1] == "warning"]
        assert len(warnings) == 1
        assert "quality" in warnings[0][2] % warnings[0][3:]


def test_enrich_existing_event() -> None:
    """An explicit event ID routes scores through the event update API."""
    tracer = MagicMock()
    enrich_span(
        event_id="event-1", evaluations={"quality": {"score": 0}}, tracer=tracer
    )
    request = tracer.client.events.update.call_args.kwargs["data"]
    assert request.event_id == "event-1"
    assert request.evaluations == {"quality": {"score": 0}}
    assert request.metadata is None


def test_invalid_scores_do_not_update_an_event() -> None:
    tracer = MagicMock()
    assert not enrich_span(
        event_id="event-1",
        evaluations={
            "01arz3ndektsv4rrffq69g5fav": {"score": True},
            "invalid": {"score": object()},
            "bad_key": {"details": {1: "coerced"}},
        },
        tracer=tracer,
    )
    tracer.client.events.update.assert_not_called()


@pytest.mark.parametrize(
    "invalid",
    [
        "tag",
        42,
        [],
        {"broken": 1},
        {"bad": {"score": 10**5000}},
        {"bad": {"explanation": "\ud800"}},
    ],
)
def test_bad_evaluations_preserve_other_fields(invalid: object) -> None:
    """Skip malformed evaluations on spans and event updates without touching metrics."""
    # Simulate invalid data supplied by an untyped caller.
    scores = cast(EvaluationScores, invalid)
    metrics = {"accuracy": 0.5}
    feedback = {"correct": True}
    tracer = TracerProvider().get_tracer("test")
    with tracer.start_as_current_span("check") as span:
        assert enrich_span(evaluations=scores, metrics=metrics, feedback=feedback)
        assert isinstance(span, ReadableSpan)
        assert dict(span.attributes or {}) == {
            "honeyhive_metrics.accuracy": 0.5,
            "honeyhive_feedback.correct": True,
        }
    client_tracer = MagicMock()
    assert enrich_span(
        event_id="event-1",
        tracer=client_tracer,
        evaluations=scores,
        metrics=metrics,
        feedback=feedback,
    )
    request = client_tracer.client.events.update.call_args.kwargs["data"]
    assert request.model_dump(exclude_none=True) == {
        "event_id": "event-1",
        "metrics": {"accuracy": 0.5},
        "feedback": {"correct": True},
    }


@pytest.mark.parametrize(
    "config, error, reason",
    [
        ([], TypeError, "map evaluator slugs"),
        ({"quality.v2": Mock()}, ValueError, r"quality\.v2"),
        ({"01arz3ndektsv4rrffq69g5fav": Mock()}, ValueError, "ULIDs"),
        ({"quality": 42}, TypeError, "must be callable"),
    ],
)
def test_reject_bad_configuration_before_creating_run(
    config: object, error: type[Exception], reason: str
) -> None:
    function = Mock()
    with patch("honeyhive.experiments.core.HoneyHive") as client:
        with pytest.raises(error, match=reason):
            evaluate(
                function=function,
                dataset=[{"inputs": {}}],
                client_evaluators=cast(ClientEvaluators, config),
            )
    client.assert_not_called()
    function.assert_not_called()


@pytest.mark.parametrize("with_callback", [True, False])
def test_scalar_output_and_ground_truth_survive_without_scores(
    with_callback: bool,
) -> None:
    with (
        patch("honeyhive.experiments.core.HoneyHive") as client_class,
        patch("honeyhive.experiments.core.HoneyHiveTracer") as tracer_class,
        patch("honeyhive.experiments.core.force_flush_tracer"),
        patch("honeyhive.experiments.core._get_run_result"),
    ):
        client = client_class.return_value
        client.experiments._create_run.return_value.run_id = "run-1"
        tracer_class.return_value.session_id = "session-1"
        evaluate(
            function=lambda dp: "yes",
            dataset=[{"inputs": {}, "ground_truth": {"expected": "yes"}}],
            project_id="project-1",
            client_evaluators={"quality": Mock(side_effect=RuntimeError)}
            if with_callback
            else None,
            print_results=False,
        )

    client.events.update.assert_called_once()
    request = client.events.update.call_args.kwargs["data"]
    assert request.model_dump(exclude_none=True) == {
        "event_id": "session-1",
        "outputs": {"value": "yes"},
        "feedback": {"ground_truth": {"expected": "yes"}},
    }


def test_concurrent_callbacks_preserve_successful_scores() -> None:
    barrier = asyncio.Barrier(2)

    class UnreadableScore(dict[str, object]):
        def items(self) -> Never:
            raise ValueError("sensitive input")

    async def check(*_args: object) -> dict[str, object]:
        await asyncio.wait_for(barrier.wait(), timeout=2)
        return {"score": True}

    with patch("honeyhive.experiments.core.logger.warning") as warn:
        scores = asyncio.run(
            _run_client_evaluators(
                {
                    "first": check,
                    "second": check,
                    "bad": Mock(return_value=1),
                    "unreadable": Mock(return_value=UnreadableScore()),
                    "failed": Mock(side_effect=KeyError("sensitive input")),
                },
                {},
                "yes",
                None,
                max_workers=2,
            )
        )
    assert scores == {"first": {"score": True}, "second": {"score": True}}
    warnings = [c.args[0] % c.args[1:] for c in warn.call_args_list]
    assert any("bad" in w and "JSON object" in w for w in warnings)
    assert any("failed" in w and "KeyError" in w for w in warnings)
    assert any("unreadable" in w and "Could not read score" in w for w in warnings)
    assert all("sensitive input" not in w for w in warnings)


def test_tracer_instance_span_scores(honeyhive_tracer: HoneyHiveTracer) -> None:
    tracer = TracerProvider().get_tracer("test")
    details = MappingProxyType({"flags": [True, None]})
    with tracer.start_as_current_span("check") as span:
        assert honeyhive_tracer.enrich_span(
            evaluations={"quality": MappingProxyType({"details": details})},
        )
        assert isinstance(span, ReadableSpan)
        attrs = dict(span.attributes or {})
    assert json.loads(str(attrs["honeyhive_evaluations.quality"])) == {
        "details": {"flags": [True, None]}
    }


def test_tracer_instance_event_scores(honeyhive_tracer: HoneyHiveTracer) -> None:
    with patch.object(honeyhive_tracer, "client") as client:
        assert honeyhive_tracer.enrich_span(
            event_id="event-1", evaluations={"quality": {"score": 1}}
        )
    client.events.update.assert_called_once()
    request = client.events.update.call_args.kwargs["data"]
    assert request.event_id == "event-1"
    assert request.evaluations == {"quality": {"score": 1}}
