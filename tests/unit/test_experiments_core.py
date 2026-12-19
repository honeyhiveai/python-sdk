"""Unit tests for HoneyHive Experiments Core Functions.

This module contains comprehensive unit tests for the experiments module's
core orchestration logic, including experiment context, concurrent execution
with tracer multi-instance pattern, and full evaluate() orchestration.

Tests cover:
- ExperimentContext initialization and tracer config generation
- run_experiment() with ThreadPoolExecutor and tracer multi-instance
- evaluate() full orchestration (dataset prep, run creation, execution, results)
- Error handling, edge cases, and failure scenarios

Per-datapoint evaluator orchestration is exercised in
tests/unit/test_evaluator_metric_normalization.py (TestRunSingleEvaluator,
TestRunEvaluatorsForDatapoint, TestApplyInlineEvaluators).
"""

import threading
import warnings
from typing import Any, Collection, Dict, Optional, Tuple
from unittest.mock import ANY, Mock, call, patch

import httpx
import pytest
from opentelemetry.instrumentation.instrumentor import BaseInstrumentor

from honeyhive import MissingApiKeyError
from honeyhive._generated.api_config import HTTPException
from honeyhive._generated.models import Dataset
from honeyhive.experiments.core import (
    ExperimentContext,
    _update_run_with_results,
    evaluate,
    run_experiment,
)
from honeyhive.experiments.results import compare_runs, get_run_metrics, get_run_result

# Tests updated to match current implementation (base_url instead of server_url)

# pylint: disable=R0801
# Justification: Shared test patterns with experiment integration and performance tests

# pylint: disable=protected-access,redefined-outer-name,too-many-public-methods
# pylint: disable=too-many-lines,unused-argument,too-few-public-methods
# pylint: disable=line-too-long,too-many-positional-arguments,no-member
# Justification: Testing behavior, pytest fixture patterns, comprehensive coverage
# Justification: Mock setup and test names require descriptive length
# Justification: Mock objects have dynamic attributes


PROJECT_ID = "project-123"
PROJECT_KEY = "hh_" + "x" * 32
INGESTION_KEY = "hh_ingst_" + "A" * 24 + "_" + "b" * 64
DATA_PLANE_KEY = "hh_fgdp_" + "A" * 24 + "_" + "b" * 64

# The environment variable each kind of missing key is reported by.
MISSING_KEY_VARIABLES = {
    "project": "HH_DATA_PLANE_API_KEY",
    "ingestion": "HH_INGESTION_API_KEY",
    "data_plane": "HH_DATA_PLANE_API_KEY",
}


class TestExperimentContext:
    """Test suite for ExperimentContext class."""

    def test_initialization_required_fields(self) -> None:
        """Test ExperimentContext with only required fields."""
        context = ExperimentContext(
            run_id="run-123",
            dataset_id="ds-456",
        )

        assert context.run_id == "run-123"
        assert context.dataset_id == "ds-456"
        assert context.source == "evaluation"  # Default value
        assert context.metadata == {}  # Default value

    def test_initialization_with_optional_fields(self) -> None:
        """Test ExperimentContext with optional fields."""
        metadata = {"custom_key": "custom_value"}
        context = ExperimentContext(
            run_id="run-123",
            dataset_id="ds-456",
            source="custom-source",
            metadata=metadata,
        )

        assert context.source == "custom-source"
        assert context.metadata == metadata

    def test_to_tracer_config_returns_correct_structure(self) -> None:
        """Test that to_tracer_config returns proper tracer init kwargs."""
        context = ExperimentContext(
            run_id="run-123",
            dataset_id="EXT-abc",
            source="evaluation",
        )

        config = context.to_tracer_config("dp-1")

        assert isinstance(config, dict)
        assert config["is_evaluation"] is True
        assert config["run_id"] == "run-123"
        assert config["dataset_id"] == "EXT-abc"
        assert config["datapoint_id"] == "dp-1"
        assert config["source"] == "evaluation"

    def test_to_tracer_config_different_datapoint_ids(self) -> None:
        """Test that different datapoint IDs generate different configs."""
        context = ExperimentContext(
            run_id="run-123",
            dataset_id="ds-456",
        )

        config1 = context.to_tracer_config("dp-1")
        config2 = context.to_tracer_config("dp-2")

        assert config1["datapoint_id"] == "dp-1"
        assert config2["datapoint_id"] == "dp-2"
        # Other fields should be identical
        assert config1["run_id"] == config2["run_id"]
        assert config1["dataset_id"] == config2["dataset_id"]

    def test_metadata_defaults_to_empty_dict(self) -> None:
        """Test that metadata defaults to empty dict, not None."""
        context = ExperimentContext(
            run_id="run-123",
            dataset_id="ds-456",
        )

        assert context.metadata == {}
        assert isinstance(context.metadata, dict)


class TestRunExperiment:
    """Test suite for run_experiment function."""

    @pytest.fixture
    def mock_tracer(self) -> Mock:
        """Create a mock HoneyHiveTracer."""
        tracer = Mock()
        tracer.project = "test-project"
        # Set up start_span as a context manager for @trace decorator support
        mock_span = Mock()
        tracer.start_span.return_value.__enter__ = Mock(return_value=mock_span)
        tracer.start_span.return_value.__exit__ = Mock(return_value=False)
        return tracer

    @pytest.fixture
    def experiment_context(self) -> ExperimentContext:
        """Create a test experiment context."""
        return ExperimentContext(
            run_id="run-123",
            dataset_id="ds-456",
        )

    @pytest.fixture
    def simple_function(self) -> Any:
        """Simple test function."""

        def func(datapoint: Dict[str, Any]) -> Dict[str, Any]:
            inputs = datapoint.get("inputs", {})
            return {"output": f"processed-{inputs.get('query', 'default')}"}

        return func

    @patch("honeyhive.experiments.core.force_flush_tracer")
    @patch("honeyhive.experiments.core.HoneyHiveTracer")  # Patch where it's imported
    def test_successful_single_datapoint_execution(
        self,
        mock_tracer_class: Mock,
        mock_flush: Mock,
        experiment_context: ExperimentContext,
        simple_function: Any,
        mock_tracer: Mock,
    ) -> None:
        """Test successful execution with single datapoint."""
        mock_tracer_class.return_value = mock_tracer

        dataset = [{"inputs": {"query": "test"}, "ground_truth": {"answer": "a1"}}]
        datapoint_ids = ["dp-1"]

        results = run_experiment(
            function=simple_function,
            dataset=dataset,
            datapoint_ids=datapoint_ids,
            experiment_context=experiment_context,
            api_key="test-key",
            max_workers=1,
            verbose=False,
        )

        assert len(results) == 1
        assert results[0]["datapoint_id"] == "dp-1"
        assert results[0]["status"] == "success"
        assert results[0]["outputs"] == {"output": "processed-test"}
        assert results[0]["error"] is None

        # Verify tracer was created and flushed
        mock_tracer_class.assert_called_once()
        mock_flush.assert_called_once_with(mock_tracer)

    @patch("honeyhive.experiments.core.force_flush_tracer")
    @patch("honeyhive.experiments.core.HoneyHiveTracer")
    def test_multiple_datapoints_execution(
        self,
        mock_tracer_class: Mock,
        mock_flush: Mock,
        experiment_context: ExperimentContext,
        simple_function: Any,
        mock_tracer: Mock,
    ) -> None:
        """Test execution with multiple datapoints."""
        mock_tracer_class.return_value = mock_tracer

        dataset = [
            {"inputs": {"query": "test1"}, "ground_truth": {"answer": "a1"}},
            {"inputs": {"query": "test2"}, "ground_truth": {"answer": "a2"}},
            {"inputs": {"query": "test3"}, "ground_truth": {"answer": "a3"}},
        ]
        datapoint_ids = ["dp-1", "dp-2", "dp-3"]

        results = run_experiment(
            function=simple_function,
            dataset=dataset,
            datapoint_ids=datapoint_ids,
            experiment_context=experiment_context,
            api_key="test-key",
            max_workers=2,
            verbose=False,
        )

        assert len(results) == 3
        # Check all datapoints were processed
        result_ids = {r["datapoint_id"] for r in results}
        assert result_ids == {"dp-1", "dp-2", "dp-3"}

    @patch("honeyhive.experiments.core.force_flush_tracer")
    @patch("honeyhive.experiments.core.HoneyHiveTracer")
    def test_function_without_ground_truth(
        self,
        mock_tracer_class: Mock,
        mock_flush: Mock,
        experiment_context: ExperimentContext,
        mock_tracer: Mock,
    ) -> None:
        """Test execution when datapoint has no ground_truth."""
        mock_tracer_class.return_value = mock_tracer

        def func_no_gt(inputs: Dict[str, Any]) -> Dict[str, Any]:
            return {"output": "no-gt"}

        dataset = [{"inputs": {"query": "test"}}]  # No ground_truth
        datapoint_ids = ["dp-1"]

        results = run_experiment(
            function=func_no_gt,
            dataset=dataset,
            datapoint_ids=datapoint_ids,
            experiment_context=experiment_context,
            api_key="test-key",
            max_workers=1,
        )

        assert len(results) == 1
        assert results[0]["status"] == "success"
        assert results[0]["ground_truth"] is None

    @patch("honeyhive.experiments.core.force_flush_tracer")
    @patch("honeyhive.experiments.core.HoneyHiveTracer")
    def test_function_execution_error_handling(
        self,
        mock_tracer_class: Mock,
        mock_flush: Mock,
        experiment_context: ExperimentContext,
        mock_tracer: Mock,
    ) -> None:
        """Test error handling when function raises exception."""
        mock_tracer_class.return_value = mock_tracer

        def failing_function(inputs: Dict[str, Any]) -> Dict[str, Any]:
            raise ValueError("Test error")

        dataset = [{"inputs": {"query": "test"}}]
        datapoint_ids = ["dp-1"]

        results = run_experiment(
            function=failing_function,
            dataset=dataset,
            datapoint_ids=datapoint_ids,
            experiment_context=experiment_context,
            api_key="test-key",
            max_workers=1,
        )

        assert len(results) == 1
        assert results[0]["status"] == "failed"
        assert results[0]["error"] == "Test error"
        assert results[0]["outputs"] is None

        # Tracer should still be flushed even on error
        mock_flush.assert_called_once()

    def test_dataset_datapoint_ids_length_mismatch(
        self, experiment_context: ExperimentContext, simple_function: Any
    ) -> None:
        """Test validation error when dataset and datapoint_ids lengths don't match."""
        dataset = [{"inputs": {}}, {"inputs": {}}]
        datapoint_ids = ["dp-1"]  # Mismatch!

        with pytest.raises(ValueError, match="Dataset length.*does not match"):
            run_experiment(
                function=simple_function,
                dataset=dataset,
                datapoint_ids=datapoint_ids,
                experiment_context=experiment_context,
                api_key="test-key",
            )

    @patch("honeyhive.experiments.core.force_flush_tracer")
    @patch("honeyhive.experiments.core.HoneyHiveTracer")
    def test_tracer_flush_error_handling(
        self,
        mock_tracer_class: Mock,
        mock_flush: Mock,
        experiment_context: ExperimentContext,
        simple_function: Any,
        mock_tracer: Mock,
    ) -> None:
        """Test that flush errors are caught and logged."""
        mock_tracer_class.return_value = mock_tracer
        mock_flush.side_effect = Exception("Flush failed")

        dataset = [{"inputs": {"query": "test"}}]
        datapoint_ids = ["dp-1"]

        # Should not raise, error should be caught
        results = run_experiment(
            function=simple_function,
            dataset=dataset,
            datapoint_ids=datapoint_ids,
            experiment_context=experiment_context,
            api_key="test-key",
            max_workers=1,
        )

        assert len(results) == 1
        assert results[0]["status"] == "success"  # Function still succeeded

    @patch("honeyhive.experiments.core.force_flush_tracer")
    @patch("honeyhive.experiments.core.HoneyHiveTracer")
    def test_verbose_logging(
        self,
        mock_tracer_class: Mock,
        mock_flush: Mock,
        experiment_context: ExperimentContext,
        simple_function: Any,
        mock_tracer: Mock,
    ) -> None:
        """Test that verbose=True enables logging."""
        mock_tracer_class.return_value = mock_tracer

        dataset = [{"inputs": {"query": "test"}}]
        datapoint_ids = ["dp-1"]

        with patch("honeyhive.experiments.core.logger") as mock_logger:
            run_experiment(
                function=simple_function,
                dataset=dataset,
                datapoint_ids=datapoint_ids,
                experiment_context=experiment_context,
                api_key="test-key",
                max_workers=1,
                verbose=True,
            )

            # Verify logger was called
            assert mock_logger.info.called

    @patch("honeyhive.experiments.core.force_flush_tracer")
    @patch("honeyhive.experiments.core.HoneyHiveTracer")
    def test_instrumentor_lifecycle_runs_once_per_experiment(
        self,
        mock_tracer_class: Mock,
        mock_flush: Mock,
        experiment_context: ExperimentContext,
        mock_tracer: Mock,
    ) -> None:
        """Regression: instrumentor.instrument()/uninstrument() must fire
        exactly once per run_experiment(), not once per datapoint.

        ``BaseInstrumentor`` is a process-wide singleton, and its
        ``instrument()`` method is check-then-set without a lock. When
        ``process_datapoint`` previously called ``instrument()`` inside
        the ``ThreadPoolExecutor``, two datapoint threads could both pass
        the "already instrumented?" check before either set the flag —
        causing ``_instrument()`` to run twice. With wrapt-based
        instrumentors (OpenInference / Traceloop), the wrappers stack and
        every wrapped call emits a duplicate span nested inside the first.
        Hoisting the lifecycle to whole-experiment scope makes that race
        impossible by construction.
        """
        mock_tracer_class.return_value = mock_tracer

        instrument_calls = 0
        uninstrument_calls = 0

        class _CountingInstrumentor(BaseInstrumentor):
            # BaseInstrumentor stores its singleton + "already instrumented"
            # flag as class attributes; redeclaring them on the subclass
            # keeps this test from inheriting state from any other test.
            _instance = None
            _is_instrumented_by_opentelemetry = False

            def instrumentation_dependencies(self) -> Collection[str]:
                return []

            def instrument(self, **kwargs: Any) -> Any:
                nonlocal instrument_calls
                instrument_calls += 1
                return super().instrument(**kwargs)

            def uninstrument(self, **kwargs: Any) -> Any:
                nonlocal uninstrument_calls
                uninstrument_calls += 1
                return super().uninstrument(**kwargs)

            def _instrument(self, **kwargs: Any) -> None:
                pass

            def _uninstrument(self, **kwargs: Any) -> None:
                pass

        dataset = [
            {"inputs": {"i": 0}, "ground_truth": {}},
            {"inputs": {"i": 1}, "ground_truth": {}},
            {"inputs": {"i": 2}, "ground_truth": {}},
        ]

        # Block every worker inside process_datapoint until they're all
        # there, so the first one's lock acquisition is contended and the
        # singleton race is actually reachable from this test.
        barrier = threading.Barrier(len(dataset))

        def user_fn(dp: Dict[str, Any]) -> Dict[str, Any]:
            barrier.wait(timeout=5.0)
            return dp

        results = run_experiment(
            function=user_fn,
            dataset=dataset,
            datapoint_ids=["dp-0", "dp-1", "dp-2"],
            experiment_context=experiment_context,
            api_key="test-key",
            max_workers=len(dataset),
            instrumentors=[lambda: _CountingInstrumentor()],
        )

        assert len(results) == 3
        assert all(r.get("status") == "success" for r in results), (
            f"barrier deadlock — workers did not all enter process_datapoint: {results}"
        )
        assert instrument_calls == 1, (
            f"expected instrument() to fire once for the whole experiment; "
            f"got {instrument_calls} (per-datapoint instrumentation races "
            f"BaseInstrumentor's check-then-set under ThreadPoolExecutor)"
        )
        assert uninstrument_calls == 1, (
            f"expected uninstrument() to fire once for the whole experiment; got {uninstrument_calls}"
        )


# NOTE: per-datapoint evaluator orchestration is now exercised in
# tests/unit/test_evaluator_metric_normalization.py
# (TestRunEvaluatorsForDatapoint + TestApplyInlineEvaluators); the
# legacy cross-datapoint _run_evaluators() helper was removed when
# evaluators moved inline into process_datapoint.


class TestEvaluate:
    """Test suite for evaluate() function - the main user-facing API."""

    @pytest.fixture
    def simple_function(self) -> Any:
        """Simple test function."""

        def func(inputs: Dict[str, Any]) -> Dict[str, Any]:
            return {"output": "test"}

        return func

    def test_validation_neither_dataset_nor_dataset_id(
        self, simple_function: Any
    ) -> None:
        """Test that ValueError is raised when neither dataset nor dataset_id provided."""
        with pytest.raises(ValueError, match="Must provide either"):
            evaluate(
                function=simple_function,
                api_key="test-key",
            )

    def test_validation_both_dataset_and_dataset_id(self, simple_function: Any) -> None:
        """Test that ValueError is raised when both dataset and dataset_id provided."""
        with pytest.raises(ValueError, match="Cannot provide both"):
            evaluate(
                function=simple_function,
                dataset=[{"inputs": {}}],
                dataset_id="ds-123",
                api_key="test-key",
            )

    @pytest.mark.parametrize(
        "keys, missing, note",
        [
            pytest.param(
                {"project_id": PROJECT_ID, "ingestion_api_key": INGESTION_KEY},
                ("data_plane",),
                None,
                id="project_id-without-a-data-plane-key",
            ),
            pytest.param(
                {"project_id": PROJECT_ID, "data_plane_api_key": DATA_PLANE_KEY},
                ("ingestion",),
                None,
                id="project_id-without-an-ingestion-key",
            ),
            pytest.param(
                {
                    "project_id": PROJECT_ID,
                    "data_plane_api_key": DATA_PLANE_KEY,
                    "api_key": PROJECT_KEY,
                },
                ("ingestion",),
                "does not send traces with the classic API key",
                id="project_id-with-a-project-key-in-place-of-the-ingestion-key",
            ),
            pytest.param(
                {"project_id": PROJECT_ID},
                ("data_plane", "ingestion"),
                None,
                id="project_id-with-neither-key",
            ),
            pytest.param(
                {"ingestion_api_key": INGESTION_KEY},
                ("project",),
                None,
                id="no-project_id-and-no-project-key",
            ),
            pytest.param(
                {},
                ("project",),
                "evaluate() with project_id also needs an ingestion API key",
                id="no-project_id-and-no-key",
            ),
        ],
    )
    @patch("honeyhive.experiments.core.run_experiment")
    @patch("honeyhive.experiments.core.prepare_external_dataset")
    def test_missing_key_is_refused_before_anything_runs(
        self,
        mock_prepare_external: Mock,
        mock_run_experiment: Mock,
        keys: Dict[str, str],
        missing: Tuple[str, ...],
        note: Optional[str],
    ) -> None:
        """Each key evaluate() needs is checked before it prepares or sends.

        With project_id the data plane and ingestion keys work as a pair, and
        one error names every key of the pair that is missing. The project key
        stands in for neither, and the error says so when one is configured.
        Without project_id or a project key, the error names the project_id
        path, and a note names the ingestion key that path also needs when none
        is configured.
        """
        function = Mock(return_value={"output": "test"})

        with patch.dict("os.environ", {}, clear=True):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                with pytest.raises(MissingApiKeyError) as exc_info:
                    evaluate(function=function, dataset=[{"inputs": {}}], **keys)

        assert exc_info.value.key_kinds == missing
        message = str(exc_info.value)
        for kind in missing:
            assert MISSING_KEY_VARIABLES[kind] in message
        notes = getattr(exc_info.value, "__notes__", [])
        if note is None:
            assert not notes
        else:
            (only_note,) = notes
            assert note in only_note
        mock_prepare_external.assert_not_called()
        mock_run_experiment.assert_not_called()
        function.assert_not_called()

    @patch("honeyhive.experiments.core._get_run_result")
    @patch("honeyhive.experiments.core.run_experiment")
    @patch("honeyhive.experiments.core.ExperimentContext")
    @patch("honeyhive.experiments.core.prepare_run_request_data")
    @patch("honeyhive.experiments.core.uuid.uuid4")
    @patch("honeyhive.experiments.core.HoneyHive")
    def test_evaluate_with_project_id_names_the_project_in_every_request(
        self,
        mock_honeyhive_class: Mock,
        mock_uuid: Mock,
        mock_prepare_run: Mock,
        mock_context_class: Mock,
        mock_run_experiment: Mock,
        mock_get_result: Mock,
        simple_function: Any,
    ) -> None:
        """With project_id, every core and the result fetch receive it, unwarned."""
        mock_uuid.return_value = Mock(hex="abc123")
        mock_prepare_run.return_value = {
            "name": "test-experiment",
            "dataset_id": "ds-123",
            "event_ids": [],
        }

        mock_client = Mock()
        mock_client.data_plane_api_key = DATA_PLANE_KEY
        mock_client.ingestion_api_key = INGESTION_KEY
        mock_client.datasets._list.return_value = Mock(
            datasets=[Mock(datapoints=["dp-1"])]
        )
        mock_client.datapoints._get.return_value = Mock(
            datapoint=[Mock(inputs={"x": 1}, ground_truth={"y": 2}, id="dp-1")]
        )
        mock_client.experiments._create_run.return_value = Mock(run_id="run-789")
        mock_honeyhive_class.return_value = mock_client
        mock_context_class.return_value = Mock()
        mock_run_experiment.return_value = [
            {"datapoint_id": "dp-1", "outputs": {"result": "A"}},
        ]

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            result = evaluate(
                function=simple_function,
                dataset_id="ds-123",
                project_id=PROJECT_ID,
                data_plane_api_key=DATA_PLANE_KEY,
                ingestion_api_key=INGESTION_KEY,
                max_workers=1,
                aggregate_function="median",
                print_results=False,
            )

        assert result == mock_get_result.return_value
        assert not [w for w in caught if issubclass(w.category, DeprecationWarning)]
        mock_honeyhive_class.assert_called_once_with(
            api_key=None,
            ingestion_api_key=INGESTION_KEY,
            data_plane_api_key=DATA_PLANE_KEY,
            base_url=None,
        )
        mock_client.datasets._list.assert_called_once_with(
            dataset_id="ds-123", project_id=PROJECT_ID
        )
        mock_client.datapoints._get.assert_called_once_with(
            "dp-1", project_id=PROJECT_ID
        )
        mock_client.experiments._create_run.assert_called_once_with(
            ANY, project_id=PROJECT_ID
        )
        mock_client.experiments._update_run.assert_called_once_with(
            "run-789", ANY, project_id=PROJECT_ID
        )
        mock_get_result.assert_called_once_with(
            client=mock_client,
            run_id="run-789",
            aggregate_function="median",
            project_id=PROJECT_ID,
        )

    @patch("honeyhive.experiments.core._get_run_result")
    @patch("honeyhive.experiments.core.run_experiment")
    @patch("honeyhive.experiments.core.ExperimentContext")
    @patch("honeyhive.experiments.core.prepare_run_request_data")
    @patch("honeyhive.experiments.core.prepare_external_dataset")
    @patch("honeyhive.experiments.core.uuid.uuid4")
    @patch("honeyhive.experiments.core.HoneyHive")
    def test_evaluate_without_project_id_warns_its_caller_once(
        self,
        mock_honeyhive_class: Mock,
        mock_uuid: Mock,
        mock_prepare_external: Mock,
        mock_prepare_run: Mock,
        mock_context_class: Mock,
        mock_run_experiment: Mock,
        mock_get_result: Mock,
        simple_function: Any,
    ) -> None:
        """Without project_id the caller gets one warning naming both keys.

        The run still goes to the project key: every core and the result fetch
        are told there is no project_id, and none of them warns again.
        """
        mock_uuid.return_value = Mock(hex="abc123")
        mock_prepare_external.return_value = ("EXT-ds-123", ["dp-1"])
        mock_prepare_run.return_value = {"name": "test", "event_ids": []}
        mock_client = Mock()
        mock_client.experiments._create_run.return_value = Mock(run_id="run-123")
        mock_honeyhive_class.return_value = mock_client
        mock_context_class.return_value = Mock()
        mock_run_experiment.return_value = [
            {"datapoint_id": "dp-1", "outputs": {"result": "A"}},
        ]

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            evaluate(
                function=simple_function,
                dataset=[{"inputs": {"x": 1}}],
                api_key="test-key",
                print_results=False,
            )

        deprecations = [w for w in caught if issubclass(w.category, DeprecationWarning)]
        assert len(deprecations) == 1
        message = str(deprecations[0].message)
        assert "evaluate() without project_id" in message
        assert "HH_DATA_PLANE_API_KEY" in message
        assert "HH_INGESTION_API_KEY" in message
        assert deprecations[0].filename == __file__
        mock_client.experiments._create_run.assert_called_once_with(
            ANY, project_id=None
        )
        mock_client.experiments._update_run.assert_called_once_with(
            "run-123", ANY, project_id=None
        )
        assert mock_get_result.call_args.kwargs["project_id"] is None

    def test_project_argument_emits_deprecation_warning(
        self, simple_function: Any
    ) -> None:
        """Passing project warns, names project_id as the remedy, and is ignored."""
        with pytest.warns(
            DeprecationWarning, match="'project' argument.*Pass project_id"
        ):
            with patch("honeyhive.experiments.core.HoneyHive") as mock_honeyhive_class:
                mock_client = Mock()
                mock_client.experiments._create_run.side_effect = Exception(
                    "stop early"
                )
                mock_honeyhive_class.return_value = mock_client
                with pytest.raises(Exception):
                    evaluate(
                        function=simple_function,
                        dataset=[{"inputs": {}}],
                        api_key="test-key",
                        project="legacy-project",
                    )

    @patch("honeyhive.experiments.core._get_run_result")
    @patch("honeyhive.experiments.core.run_experiment")
    @patch("honeyhive.experiments.core.ExperimentContext")
    @patch("honeyhive.experiments.core.prepare_run_request_data")
    @patch("honeyhive.experiments.core.uuid.uuid4")
    @patch("honeyhive.experiments.core.HoneyHive")
    def test_evaluate_with_honeyhive_dataset(
        self,
        mock_honeyhive_class: Mock,
        mock_uuid: Mock,
        mock_prepare_run: Mock,
        mock_context_class: Mock,
        mock_run_experiment: Mock,
        mock_get_result: Mock,
        simple_function: Any,
    ) -> None:
        """Test evaluate() with HoneyHive dataset_id."""
        # Setup mocks
        mock_uuid.return_value = Mock(hex="abc123")
        mock_prepare_run.return_value = {
            "name": "test-experiment",
            "dataset_id": "ds-123",
            "event_ids": [],
        }

        mock_client = Mock()

        # The dataset response evaluate() reads through the list core
        mock_ds = Mock()
        mock_ds.datapoints = ["dp-1", "dp-2"]
        mock_ds_response = Mock()
        mock_ds_response.datasets = [mock_ds]
        mock_client.datasets._list.return_value = mock_ds_response

        # Mock datapoint responses — typed GetDatapointResponse with
        # `.datapoint` (List[Datapoint]) attribute.
        dp1 = Mock(inputs={"x": 1}, ground_truth={"y": 2}, id="dp-1")
        dp2 = Mock(inputs={"x": 3}, ground_truth={"y": 4}, id="dp-2")
        mock_client.datapoints._get.side_effect = [
            Mock(datapoint=[dp1]),
            Mock(datapoint=[dp2]),
        ]

        mock_run_response = Mock()
        mock_run_response.run_id = "run-789"
        mock_client.experiments._create_run.return_value = mock_run_response
        mock_client.experiments._update_run.return_value = None
        mock_honeyhive_class.return_value = mock_client

        mock_context = Mock()
        mock_context_class.return_value = mock_context

        mock_run_experiment.return_value = [
            {"datapoint_id": "dp-1", "outputs": {"result": "A"}},
            {"datapoint_id": "dp-2", "outputs": {"result": "B"}},
        ]

        mock_result = Mock()
        mock_result.success = True
        mock_result.passed = ["dp-1", "dp-2"]
        mock_result.failed = []
        mock_get_result.return_value = mock_result

        # Execute
        result = evaluate(
            function=simple_function,
            dataset_id="ds-123",
            api_key="test-key",
            max_workers=1,
            aggregate_function="median",
            verbose=True,
        )

        # Verify
        assert result == mock_result
        # Both reads go through cores, which never warn: evaluate() warns its
        # caller once itself. Without project_id every core is told so.
        mock_client.datasets._list.assert_called_once_with(
            dataset_id="ds-123", project_id=None
        )
        mock_client.datasets.list.assert_not_called()
        mock_client.datasets.get_dataset.assert_not_called()
        assert mock_client.datapoints._get.call_args_list == [
            call("dp-1", project_id=None),
            call("dp-2", project_id=None),
        ]
        mock_client.datapoints.get_datapoint.assert_not_called()
        mock_client.datapoints.get.assert_not_called()
        mock_run_experiment.assert_called_once()
        mock_get_result.assert_called_once()

    @patch("honeyhive.experiments.core._get_run_result")
    @patch("honeyhive.experiments.core.run_experiment")
    @patch("honeyhive.experiments.core.ExperimentContext")
    @patch("honeyhive.experiments.core.prepare_run_request_data")
    @patch("honeyhive.experiments.core.uuid.uuid4")
    @patch("honeyhive.experiments.core.HoneyHive")
    def test_evaluate_datapoint_fetch_error_handling(
        self,
        mock_honeyhive_class: Mock,
        mock_uuid: Mock,
        mock_prepare_run: Mock,
        mock_context_class: Mock,
        mock_run_experiment: Mock,
        mock_get_result: Mock,
        simple_function: Any,
    ) -> None:
        """evaluate() keeps going when a single datapoint fetch hits an HTTP error.

        Per-datapoint HTTP/network failures shouldn't kill the whole run
        — log a warning and continue with whatever datapoints did
        return. Anything that isn't a transient HTTP/transport failure
        is covered by ``test_evaluate_datapoint_fetch_propagates_non_http_errors``.
        """
        # Setup mocks
        mock_uuid.return_value = Mock(hex="abc123")
        mock_prepare_run.return_value = {
            "name": "test-experiment",
            "event_ids": [],
        }

        mock_client = Mock()

        # The dataset response evaluate() reads through the list core
        mock_ds = Mock()
        mock_ds.datapoints = ["dp-1", "dp-2"]
        mock_ds_response = Mock()
        mock_ds_response.datasets = [mock_ds]
        mock_client.datasets._list.return_value = mock_ds_response

        # First datapoint succeeds — the SDK returns a typed
        # GetDatapointResponse whose `.datapoint` is a list of Datapoint
        # Pydantic models; mock the attribute shape directly.
        first_dp = Mock(inputs={"x": 1}, ground_truth={"y": 2}, id="dp-1")
        first_response = Mock(datapoint=[first_dp])
        # Second datapoint hits a 503 — this is the kind of transient
        # failure the per-dp try/except is supposed to absorb.
        mock_client.datapoints._get.side_effect = [
            first_response,
            HTTPException(503, "service unavailable"),
        ]

        mock_run_response = Mock()
        mock_run_response.run_id = "run-abc"
        # The runtime client aliases self.evaluations = self.experiments,
        # but Mock() makes them independent auto-children; evaluate()
        # actually calls client.experiments._create_run/_update_run.
        mock_client.experiments._create_run.return_value = mock_run_response
        mock_client.experiments._update_run.return_value = None
        mock_honeyhive_class.return_value = mock_client

        mock_context = Mock()
        mock_context_class.return_value = mock_context

        mock_run_experiment.return_value = [
            {"datapoint_id": "dp-1", "outputs": {"result": "A"}},
        ]

        mock_result = Mock()
        mock_result.success = True
        mock_result.passed = ["dp-1"]
        mock_result.failed = []
        mock_get_result.return_value = mock_result

        # Execute
        result = evaluate(
            function=simple_function,
            dataset_id="ds-123",
            api_key="test-key",
        )

        # Verify - should continue with available datapoints
        assert result == mock_result
        assert mock_client.datapoints._get.call_count == 2

    @patch("honeyhive.experiments.core._get_run_result")
    @patch("honeyhive.experiments.core.run_experiment")
    @patch("honeyhive.experiments.core.ExperimentContext")
    @patch("honeyhive.experiments.core.prepare_run_request_data")
    @patch("honeyhive.experiments.core.uuid.uuid4")
    @patch("honeyhive.experiments.core.HoneyHive")
    def test_evaluate_datapoint_fetch_propagates_non_http_errors(
        self,
        mock_honeyhive_class: Mock,
        mock_uuid: Mock,
        mock_prepare_run: Mock,
        mock_context_class: Mock,  # noqa: ARG002 — fixture wiring only
        mock_run_experiment: Mock,  # noqa: ARG002 — fixture wiring only
        mock_get_result: Mock,  # noqa: ARG002 — fixture wiring only
        simple_function: Any,
    ) -> None:
        """Programming errors during datapoint fetch must propagate, not be swallowed.

        Regression for the bug fixed in this PR: ``get_datapoint``
        previously hit ``AttributeError`` on every call (we were calling
        ``.get()`` on a Pydantic model). The per-datapoint broad except
        swallowed it as a warning, the loop yielded zero datapoints,
        and the run completed with status=success / passed=0 — silent
        data loss. The narrow except (HTTPException, httpx.HTTPError)
        now lets programming errors bubble up so the run fails loudly.
        """
        mock_uuid.return_value = Mock(hex="abc123")
        mock_prepare_run.return_value = {
            "name": "test-experiment",
            "event_ids": [],
        }

        mock_client = Mock()
        mock_ds = Mock()
        mock_ds.datapoints = ["dp-1"]
        mock_ds_response = Mock()
        mock_ds_response.datasets = [mock_ds]
        mock_client.datasets._list.return_value = mock_ds_response

        # Programming error — must propagate.
        mock_client.datapoints._get.side_effect = AttributeError(
            "'GetDatapointResponse' object has no attribute 'get'"
        )
        mock_honeyhive_class.return_value = mock_client

        with pytest.raises(AttributeError, match="GetDatapointResponse"):
            evaluate(
                function=simple_function,
                dataset_id="ds-123",
                api_key="test-key",
            )

    @patch("honeyhive.experiments.core._get_run_result")
    @patch("honeyhive.experiments.core.run_experiment")
    @patch("honeyhive.experiments.core.ExperimentContext")
    @patch("honeyhive.experiments.core.prepare_run_request_data")
    @patch("honeyhive.experiments.core.uuid.uuid4")
    @patch("honeyhive.experiments.core.HoneyHive")
    def test_evaluate_datapoint_fetch_handles_httpx_transport_errors(
        self,
        mock_honeyhive_class: Mock,
        mock_uuid: Mock,
        mock_prepare_run: Mock,
        mock_context_class: Mock,
        mock_run_experiment: Mock,
        mock_get_result: Mock,
        simple_function: Any,
    ) -> None:
        """``httpx`` transport errors (connection refused, timeout, ...) are absorbed.

        These are also "transient fetch failure" shaped and should be
        treated like ``HTTPException`` — log + skip, don't crash.
        """
        mock_uuid.return_value = Mock(hex="abc123")
        mock_prepare_run.return_value = {
            "name": "test-experiment",
            "event_ids": [],
        }

        mock_client = Mock()
        mock_ds = Mock()
        mock_ds.datapoints = ["dp-1", "dp-2"]
        mock_ds_response = Mock()
        mock_ds_response.datasets = [mock_ds]
        mock_client.datasets._list.return_value = mock_ds_response

        first_dp = Mock(inputs={"x": 1}, ground_truth={"y": 2}, id="dp-1")
        first_response = Mock(datapoint=[first_dp])
        mock_client.datapoints._get.side_effect = [
            first_response,
            httpx.ConnectError("connection refused"),
        ]

        mock_run_response = Mock()
        mock_run_response.run_id = "run-abc"
        # See note in test_evaluate_datapoint_fetch_error_handling re. the
        # experiments/evaluations alias not propagating through Mock().
        mock_client.experiments._create_run.return_value = mock_run_response
        mock_client.experiments._update_run.return_value = None
        mock_honeyhive_class.return_value = mock_client

        mock_context_class.return_value = Mock()
        mock_run_experiment.return_value = [
            {"datapoint_id": "dp-1", "outputs": {"result": "A"}},
        ]
        mock_result = Mock()
        mock_result.success = True
        mock_get_result.return_value = mock_result

        # Should not raise.
        result = evaluate(
            function=simple_function,
            dataset_id="ds-123",
            api_key="test-key",
        )
        assert result == mock_result
        assert mock_client.datapoints._get.call_count == 2

    @patch("honeyhive.experiments.core._get_run_result")
    @patch("honeyhive.experiments.core.run_experiment")
    @patch("honeyhive.experiments.core.ExperimentContext")
    @patch("honeyhive.experiments.core.prepare_run_request_data")
    @patch("honeyhive.experiments.core.uuid.uuid4")
    @patch("honeyhive.experiments.core.HoneyHive")
    def test_evaluate_raises_when_all_datapoint_fetches_fail(
        self,
        mock_honeyhive_class: Mock,
        mock_uuid: Mock,
        mock_prepare_run: Mock,
        mock_context_class: Mock,  # noqa: ARG002 — fixture wiring only
        mock_run_experiment: Mock,  # noqa: ARG002 — fixture wiring only
        mock_get_result: Mock,  # noqa: ARG002 — fixture wiring only
        simple_function: Any,
    ) -> None:
        """Every-datapoint-failed → ValueError, not silent passed=0 run.

        With the narrow except in place, transient HTTPException on a
        single datapoint logs+skips. But if EVERY fetch hits a
        transient failure, the loop ends with dataset_list=[] and the
        old behavior would proceed to run_experiment(dataset=[]) and
        report passed=0 — the same silent-data-loss shape the broad
        except produced before. Guard raises ValueError instead.
        """
        mock_uuid.return_value = Mock(hex="abc123")
        mock_prepare_run.return_value = {
            "name": "test-experiment",
            "event_ids": [],
        }

        mock_client = Mock()
        mock_ds = Mock()
        mock_ds.datapoints = ["dp-1", "dp-2", "dp-3"]
        mock_ds_response = Mock()
        mock_ds_response.datasets = [mock_ds]
        mock_client.datasets._list.return_value = mock_ds_response

        # All three datapoint fetches hit transient errors — narrow
        # except absorbs them, but the post-loop guard must raise.
        mock_client.datapoints._get.side_effect = [
            HTTPException(503, "service unavailable"),
            HTTPException(503, "service unavailable"),
            HTTPException(503, "service unavailable"),
        ]
        mock_honeyhive_class.return_value = mock_client

        with pytest.raises(ValueError, match="every fetch returned no usable"):
            evaluate(
                function=simple_function,
                dataset_id="ds-123",
                api_key="test-key",
            )
        # Confirm we did try every datapoint before raising.
        assert mock_client.datapoints._get.call_count == 3

    @patch("honeyhive.experiments.core._get_run_result")
    @patch("honeyhive.experiments.core.run_experiment")
    @patch("honeyhive.experiments.core.ExperimentContext")
    @patch("honeyhive.experiments.core.prepare_run_request_data")
    @patch("honeyhive.experiments.core.prepare_external_dataset")
    @patch("honeyhive.experiments.core.uuid.uuid4")
    @patch("honeyhive.experiments.core.HoneyHive")
    def test_evaluate_update_run_error_handling(
        self,
        mock_honeyhive_class: Mock,
        mock_uuid: Mock,
        mock_prepare_external: Mock,
        mock_prepare_run: Mock,
        mock_context_class: Mock,
        mock_run_experiment: Mock,
        mock_get_result: Mock,
        simple_function: Any,
    ) -> None:
        """Test evaluate() handles run update errors gracefully."""
        # Setup mocks
        mock_uuid.return_value = Mock(hex="abc123")
        mock_prepare_external.return_value = ("EXT-ds-123", ["dp-1"])
        mock_prepare_run.return_value = {
            "name": "test",
            "event_ids": [],
        }

        mock_client = Mock()
        mock_run_response = Mock()
        mock_run_response.run_id = "run-xyz"
        mock_client.experiments._create_run.return_value = mock_run_response

        # experiments._update_run raises error (not evaluations.update_run_from_dict)
        mock_client.experiments._update_run.side_effect = Exception("API error")
        mock_honeyhive_class.return_value = mock_client

        mock_context = Mock()
        mock_context_class.return_value = mock_context

        mock_run_experiment.return_value = [
            {"datapoint_id": "dp-1", "outputs": {"result": "A"}},
        ]

        mock_result = Mock()
        mock_result.success = True
        mock_result.passed = ["dp-1"]
        mock_result.failed = []
        mock_get_result.return_value = mock_result

        # Execute - should not crash despite update error
        result = evaluate(
            function=simple_function,
            dataset=[{"inputs": {"x": 1}}],
            api_key="test-key",
        )

        # Verify - should still return result despite update failure
        assert result == mock_result
        mock_client.experiments._update_run.assert_called_once()

    @patch("honeyhive.experiments.core._get_run_result")
    @patch("honeyhive.experiments.core.run_experiment")
    @patch("honeyhive.experiments.core.ExperimentContext")
    @patch("honeyhive.experiments.core.prepare_run_request_data")
    @patch("honeyhive.experiments.core.prepare_external_dataset")
    @patch("honeyhive.experiments.core.uuid.uuid4")
    @patch("honeyhive.experiments.core.HoneyHive")
    def test_evaluate_without_evaluators(
        self,
        mock_honeyhive_class: Mock,
        mock_uuid: Mock,
        mock_prepare_external: Mock,
        mock_prepare_run: Mock,
        mock_context_class: Mock,
        mock_run_experiment: Mock,
        mock_get_result: Mock,
        simple_function: Any,
    ) -> None:
        """Test evaluate() without evaluators (skip evaluator step)."""
        # Setup mocks
        mock_uuid.return_value = Mock(hex="abc123")
        mock_prepare_external.return_value = ("EXT-ds-123", ["dp-1"])
        mock_prepare_run.return_value = {
            "name": "test",
            "event_ids": [],
        }

        mock_client = Mock()
        mock_run_response = Mock()
        mock_run_response.run_id = "run-123"
        mock_client.experiments._create_run.return_value = mock_run_response
        mock_client.experiments._update_run.return_value = None
        mock_honeyhive_class.return_value = mock_client

        mock_context = Mock()
        mock_context_class.return_value = mock_context

        mock_run_experiment.return_value = [
            {"datapoint_id": "dp-1", "outputs": {"result": "A"}},
        ]

        mock_result = Mock()
        mock_result.success = True
        mock_result.passed = ["dp-1"]
        mock_result.failed = []
        mock_get_result.return_value = mock_result

        # Execute without evaluators
        result = evaluate(
            function=simple_function,
            dataset=[{"inputs": {"x": 1}}],
            api_key="test-key",
            evaluators=None,  # No evaluators
            verbose=False,
        )

        # Verify
        assert result == mock_result

    @patch.dict(
        "os.environ",
        {
            "HH_API_KEY": "hh-from-env",
            "HH_INGESTION_API_KEY": "hh_ingst_" + "A" * 24 + "_" + "b" * 64,
            "HH_API_URL": "https://env.example.test",
        },
    )
    @patch("honeyhive.experiments.core._get_run_result")
    @patch("honeyhive.experiments.core.run_experiment")
    @patch("honeyhive.experiments.core.ExperimentContext")
    @patch("honeyhive.experiments.core.prepare_run_request_data")
    @patch("honeyhive.experiments.core.prepare_external_dataset")
    @patch("honeyhive.experiments.core.uuid.uuid4")
    @patch("honeyhive.experiments.core.HoneyHive")
    def test_evaluate_leaves_environment_resolution_to_the_client(
        self,
        mock_honeyhive_class: Mock,
        mock_uuid: Mock,
        mock_prepare_external: Mock,
        mock_prepare_run: Mock,
        mock_context_class: Mock,
        mock_run_experiment: Mock,
        mock_get_result: Mock,
        simple_function: Any,
    ) -> None:
        """evaluate() does not read the environment; the client it builds does.

        Without an explicit key or URL the client is constructed with None for
        both, so the one resolution the client performs is what applies.
        """
        # Setup mocks
        mock_uuid.return_value = Mock(hex="abc123")
        mock_prepare_external.return_value = ("EXT-ds-123", ["dp-1"])
        mock_prepare_run.return_value = {
            "name": "test",
            "event_ids": [],
        }

        mock_client = Mock()
        mock_run_response = Mock()
        mock_run_response.run_id = "run-123"
        mock_client.experiments._create_run.return_value = mock_run_response
        mock_client.experiments._update_run.return_value = None
        mock_honeyhive_class.return_value = mock_client

        mock_context = Mock()
        mock_context_class.return_value = mock_context

        mock_run_experiment.return_value = [
            {"datapoint_id": "dp-1", "outputs": {"result": "A"}},
        ]

        mock_result = Mock()
        mock_get_result.return_value = mock_result

        result = evaluate(
            function=simple_function,
            dataset=[{"inputs": {"x": 1}}],
        )

        mock_honeyhive_class.assert_called_once()
        call_kwargs = mock_honeyhive_class.call_args[1]
        assert call_kwargs["api_key"] is None
        assert call_kwargs["ingestion_api_key"] is None
        assert call_kwargs["base_url"] is None
        assert mock_run_experiment.call_args[1]["ingestion_api_key"] is None
        assert result == mock_result

    @patch("honeyhive.experiments.core._get_run_result")
    @patch("honeyhive.experiments.core.run_experiment")
    @patch("honeyhive.experiments.core.ExperimentContext")
    @patch("honeyhive.experiments.core.prepare_run_request_data")
    @patch("honeyhive.experiments.core.prepare_external_dataset")
    @patch("honeyhive.experiments.core.uuid.uuid4")
    @patch("honeyhive.experiments.core.HoneyHive")
    def test_evaluate_forwards_explicit_api_key_to_the_client(
        self,
        mock_honeyhive_class: Mock,
        mock_uuid: Mock,
        mock_prepare_external: Mock,
        mock_prepare_run: Mock,
        mock_context_class: Mock,
        mock_run_experiment: Mock,
        mock_get_result: Mock,
        simple_function: Any,
    ) -> None:
        """An explicit api_key reaches the client as given."""
        # Setup mocks
        mock_uuid.return_value = Mock(hex="abc123")
        mock_prepare_external.return_value = ("EXT-ds-123", ["dp-1"])
        mock_prepare_run.return_value = {
            "name": "test",
            "event_ids": [],
        }

        mock_client = Mock()
        mock_run_response = Mock()
        mock_run_response.run_id = "run-123"
        mock_client.experiments._create_run.return_value = mock_run_response
        mock_client.experiments._update_run.return_value = None
        mock_honeyhive_class.return_value = mock_client

        mock_context = Mock()
        mock_context_class.return_value = mock_context

        mock_run_experiment.return_value = [
            {"datapoint_id": "dp-1", "outputs": {"result": "A"}},
        ]

        mock_result = Mock()
        mock_get_result.return_value = mock_result

        result = evaluate(
            function=simple_function,
            dataset=[{"inputs": {"x": 1}}],
            api_key="test-key",
        )

        mock_honeyhive_class.assert_called_once()
        call_kwargs = mock_honeyhive_class.call_args[1]
        assert call_kwargs["api_key"] == "test-key"
        assert result == mock_result

    @patch("honeyhive.experiments.core._get_run_result")
    @patch("honeyhive.experiments.core.run_experiment")
    @patch("honeyhive.experiments.core.ExperimentContext")
    @patch("honeyhive.experiments.core.prepare_run_request_data")
    @patch("honeyhive.experiments.core.prepare_external_dataset")
    @patch("honeyhive.experiments.core.uuid.uuid4")
    @patch("honeyhive.experiments.core.HoneyHive")
    def test_evaluate_forwards_explicit_ingestion_api_key(
        self,
        mock_honeyhive_class: Mock,
        mock_uuid: Mock,
        mock_prepare_external: Mock,
        mock_prepare_run: Mock,
        mock_context_class: Mock,
        mock_run_experiment: Mock,
        mock_get_result: Mock,
        simple_function: Any,
    ) -> None:
        """An explicit ingestion_api_key reaches the client and the per-datapoint tracers."""
        ingestion_key = "hh_ingst_" + "A" * 24 + "_" + "b" * 64
        mock_uuid.return_value = Mock(hex="abc123")
        mock_prepare_external.return_value = ("EXT-ds-123", ["dp-1"])
        mock_prepare_run.return_value = {"name": "test", "event_ids": []}

        mock_client = Mock()
        mock_run_response = Mock()
        mock_run_response.run_id = "run-123"
        mock_client.experiments._create_run.return_value = mock_run_response
        mock_client.experiments._update_run.return_value = None
        mock_honeyhive_class.return_value = mock_client
        mock_context_class.return_value = Mock()
        mock_run_experiment.return_value = [
            {"datapoint_id": "dp-1", "outputs": {"result": "A"}},
        ]
        mock_get_result.return_value = Mock()

        evaluate(
            function=simple_function,
            dataset=[{"inputs": {"x": 1}}],
            api_key="test-key",
            ingestion_api_key=ingestion_key,
        )

        client_kwargs = mock_honeyhive_class.call_args[1]
        assert client_kwargs["api_key"] == "test-key"
        assert client_kwargs["ingestion_api_key"] == ingestion_key
        assert mock_run_experiment.call_args[1]["ingestion_api_key"] == ingestion_key

    @patch("honeyhive.experiments.core._get_run_result")
    @patch("honeyhive.experiments.core.run_experiment")
    @patch("honeyhive.experiments.core.ExperimentContext")
    @patch("honeyhive.experiments.core.prepare_run_request_data")
    @patch("honeyhive.experiments.core.prepare_external_dataset")
    @patch("honeyhive.experiments.core.uuid.uuid4")
    @patch("honeyhive.experiments.core.HoneyHive")
    def test_evaluate_explicit_server_url_parameter(
        self,
        mock_honeyhive_class: Mock,
        mock_uuid: Mock,
        mock_prepare_external: Mock,
        mock_prepare_run: Mock,
        mock_context_class: Mock,
        mock_run_experiment: Mock,
        mock_get_result: Mock,
        simple_function: Any,
    ) -> None:
        """Test that evaluate() accepts explicit server_url parameter."""
        # Setup mocks
        mock_uuid.return_value = Mock(hex="abc123")
        mock_prepare_external.return_value = ("EXT-ds-123", ["dp-1"])
        mock_prepare_run.return_value = {
            "name": "test",
            "event_ids": [],
        }

        mock_client = Mock()
        mock_run_response = Mock()
        mock_run_response.run_id = "run-123"
        mock_client.experiments._create_run.return_value = mock_run_response
        mock_client.experiments._update_run.return_value = None
        mock_honeyhive_class.return_value = mock_client

        mock_context = Mock()
        mock_context_class.return_value = mock_context

        mock_run_experiment.return_value = [
            {"datapoint_id": "dp-1", "outputs": {"result": "A"}},
        ]

        mock_result = Mock()
        mock_get_result.return_value = mock_result

        # Execute with explicit server_url
        result = evaluate(
            function=simple_function,
            dataset=[{"inputs": {"x": 1}}],
            api_key="test-key",
            server_url="https://staging.honeyhive.com",  # NEW parameter
        )

        # Verify HoneyHive client was initialized with explicit server_url
        # The code converts server_url -> base_url when calling HoneyHive client
        mock_honeyhive_class.assert_called_once()
        call_kwargs = mock_honeyhive_class.call_args[1]
        assert call_kwargs["base_url"] == "https://staging.honeyhive.com"
        assert result == mock_result


class TestAsyncFunctionSupport:
    """Test suite for async function support in run_experiment."""

    @pytest.fixture
    def mock_tracer(self) -> Mock:
        """Create a mock HoneyHiveTracer."""
        tracer = Mock()
        tracer.project = "test-project"
        mock_span = Mock()
        tracer.start_span.return_value.__enter__ = Mock(return_value=mock_span)
        tracer.start_span.return_value.__exit__ = Mock(return_value=False)
        return tracer

    @pytest.fixture
    def experiment_context(self) -> ExperimentContext:
        """Create a test experiment context."""
        return ExperimentContext(
            run_id="run-123",
            dataset_id="ds-456",
        )

    @patch("honeyhive.experiments.core.force_flush_tracer")
    @patch("honeyhive.experiments.core.HoneyHiveTracer")
    def test_async_function_execution(
        self,
        mock_tracer_class: Mock,
        mock_flush: Mock,
        experiment_context: ExperimentContext,
        mock_tracer: Mock,
    ) -> None:
        """Test that async functions are detected and executed correctly."""
        mock_tracer_class.return_value = mock_tracer

        async def async_function(datapoint: Dict[str, Any]) -> Dict[str, Any]:
            """Async test function."""
            inputs = datapoint.get("inputs", {})
            return {"output": f"async-processed-{inputs.get('query', 'default')}"}

        dataset = [{"inputs": {"query": "test"}, "ground_truth": {"answer": "a1"}}]
        datapoint_ids = ["dp-1"]

        results = run_experiment(
            function=async_function,
            dataset=dataset,
            datapoint_ids=datapoint_ids,
            experiment_context=experiment_context,
            api_key="test-key",
            max_workers=1,
            verbose=False,
        )

        assert len(results) == 1
        assert results[0]["datapoint_id"] == "dp-1"
        assert results[0]["status"] == "success"
        assert results[0]["outputs"] == {"output": "async-processed-test"}
        assert results[0]["error"] is None

    @patch("honeyhive.experiments.core.force_flush_tracer")
    @patch("honeyhive.experiments.core.HoneyHiveTracer")
    def test_async_function_with_tracer_parameter(
        self,
        mock_tracer_class: Mock,
        mock_flush: Mock,
        experiment_context: ExperimentContext,
        mock_tracer: Mock,
    ) -> None:
        """Test async function with tracer parameter."""
        mock_tracer_class.return_value = mock_tracer

        async def async_function_with_tracer(
            datapoint: Dict[str, Any], tracer: Any
        ) -> Dict[str, Any]:
            """Async test function with tracer parameter."""
            inputs = datapoint.get("inputs", {})
            return {"output": f"async-with-tracer-{inputs.get('query', 'default')}"}

        dataset = [{"inputs": {"query": "test"}, "ground_truth": {"answer": "a1"}}]
        datapoint_ids = ["dp-1"]

        results = run_experiment(
            function=async_function_with_tracer,
            dataset=dataset,
            datapoint_ids=datapoint_ids,
            experiment_context=experiment_context,
            api_key="test-key",
            max_workers=1,
            verbose=False,
        )

        assert len(results) == 1
        assert results[0]["datapoint_id"] == "dp-1"
        assert results[0]["status"] == "success"
        assert results[0]["outputs"] == {"output": "async-with-tracer-test"}

    @patch("honeyhive.experiments.core.force_flush_tracer")
    @patch("honeyhive.experiments.core.HoneyHiveTracer")
    def test_async_function_error_handling(
        self,
        mock_tracer_class: Mock,
        mock_flush: Mock,
        experiment_context: ExperimentContext,
        mock_tracer: Mock,
    ) -> None:
        """Test error handling when async function raises exception."""
        mock_tracer_class.return_value = mock_tracer

        async def failing_async_function(datapoint: Dict[str, Any]) -> Dict[str, Any]:
            """Async function that raises an error."""
            raise ValueError("Async test error")

        dataset = [{"inputs": {"query": "test"}}]
        datapoint_ids = ["dp-1"]

        results = run_experiment(
            function=failing_async_function,
            dataset=dataset,
            datapoint_ids=datapoint_ids,
            experiment_context=experiment_context,
            api_key="test-key",
            max_workers=1,
        )

        assert len(results) == 1
        assert results[0]["status"] == "failed"
        assert results[0]["error"] == "Async test error"
        assert results[0]["outputs"] is None

    @patch("honeyhive.experiments.core.force_flush_tracer")
    @patch("honeyhive.experiments.core.HoneyHiveTracer")
    def test_multiple_async_datapoints(
        self,
        mock_tracer_class: Mock,
        mock_flush: Mock,
        experiment_context: ExperimentContext,
        mock_tracer: Mock,
    ) -> None:
        """Test async function execution with multiple datapoints."""
        mock_tracer_class.return_value = mock_tracer

        async def async_function(datapoint: Dict[str, Any]) -> Dict[str, Any]:
            """Async test function."""
            inputs = datapoint.get("inputs", {})
            return {"output": f"async-{inputs.get('query', 'default')}"}

        dataset = [
            {"inputs": {"query": "test1"}, "ground_truth": {"answer": "a1"}},
            {"inputs": {"query": "test2"}, "ground_truth": {"answer": "a2"}},
            {"inputs": {"query": "test3"}, "ground_truth": {"answer": "a3"}},
        ]
        datapoint_ids = ["dp-1", "dp-2", "dp-3"]

        results = run_experiment(
            function=async_function,
            dataset=dataset,
            datapoint_ids=datapoint_ids,
            experiment_context=experiment_context,
            api_key="test-key",
            max_workers=2,
            verbose=False,
        )

        assert len(results) == 3
        result_ids = {r["datapoint_id"] for r in results}
        assert result_ids == {"dp-1", "dp-2", "dp-3"}
        # All should be successful
        for result in results:
            assert result["status"] == "success"

    def test_async_function_detection(self) -> None:
        """Test that asyncio.iscoroutinefunction correctly detects async functions."""
        import asyncio

        def sync_function(datapoint: Dict[str, Any]) -> Dict[str, Any]:
            return {"output": "sync"}

        async def async_function(datapoint: Dict[str, Any]) -> Dict[str, Any]:
            return {"output": "async"}

        assert not asyncio.iscoroutinefunction(sync_function)
        assert asyncio.iscoroutinefunction(async_function)


class TestInstrumentorsSupport:
    """Test suite for instrumentors parameter in run_experiment and evaluate."""

    @pytest.fixture
    def mock_tracer(self) -> Mock:
        """Create a mock HoneyHiveTracer with provider attribute."""
        tracer = Mock()
        tracer.project = "test-project"
        tracer.provider = Mock()
        mock_span = Mock()
        tracer.start_span.return_value.__enter__ = Mock(return_value=mock_span)
        tracer.start_span.return_value.__exit__ = Mock(return_value=False)
        return tracer

    @pytest.fixture
    def experiment_context(self) -> ExperimentContext:
        """Create a test experiment context."""
        return ExperimentContext(
            run_id="run-123",
            dataset_id="ds-456",
        )

    @pytest.fixture
    def simple_function(self) -> Any:
        """Simple test function."""

        def func(datapoint: Dict[str, Any]) -> Dict[str, Any]:
            inputs = datapoint.get("inputs", {})
            return {"output": f"processed-{inputs.get('query', 'default')}"}

        return func

    @patch("honeyhive.experiments.core.force_flush_tracer")
    @patch("honeyhive.experiments.core.HoneyHiveTracer")
    def test_instrumentors_called_with_tracer_provider(
        self,
        mock_tracer_class: Mock,
        mock_flush: Mock,
        experiment_context: ExperimentContext,
        simple_function: Any,
        mock_tracer: Mock,
    ) -> None:
        """Test that instrumentor factories are called and instrument() is invoked."""
        mock_tracer_class.return_value = mock_tracer

        mock_instrumentor = Mock()
        instrumentor_factory = Mock(return_value=mock_instrumentor)

        dataset = [{"inputs": {"query": "test"}, "ground_truth": {"answer": "a1"}}]
        datapoint_ids = ["dp-1"]

        run_experiment(
            function=simple_function,
            dataset=dataset,
            datapoint_ids=datapoint_ids,
            experiment_context=experiment_context,
            api_key="test-key",
            max_workers=1,
            verbose=False,
            instrumentors=[instrumentor_factory],
        )

        instrumentor_factory.assert_called_once()
        mock_instrumentor.instrument.assert_called_once_with(
            tracer_provider=mock_tracer.provider
        )

    @patch("honeyhive.experiments.core.force_flush_tracer")
    @patch("honeyhive.experiments.core.HoneyHiveTracer")
    def test_multiple_instrumentors(
        self,
        mock_tracer_class: Mock,
        mock_flush: Mock,
        experiment_context: ExperimentContext,
        simple_function: Any,
        mock_tracer: Mock,
    ) -> None:
        """Test that multiple instrumentor factories are all called."""
        mock_tracer_class.return_value = mock_tracer

        mock_instrumentor1 = Mock()
        mock_instrumentor2 = Mock()
        factory1 = Mock(return_value=mock_instrumentor1)
        factory2 = Mock(return_value=mock_instrumentor2)

        dataset = [{"inputs": {"query": "test"}}]
        datapoint_ids = ["dp-1"]

        run_experiment(
            function=simple_function,
            dataset=dataset,
            datapoint_ids=datapoint_ids,
            experiment_context=experiment_context,
            api_key="test-key",
            max_workers=1,
            instrumentors=[factory1, factory2],
        )

        factory1.assert_called_once()
        factory2.assert_called_once()
        mock_instrumentor1.instrument.assert_called_once()
        mock_instrumentor2.instrument.assert_called_once()

    @patch("honeyhive.experiments.core.force_flush_tracer")
    @patch("honeyhive.experiments.core.HoneyHiveTracer")
    def test_instrumentor_factory_called_once_per_experiment(
        self,
        mock_tracer_class: Mock,
        mock_flush: Mock,
        experiment_context: ExperimentContext,
        simple_function: Any,
        mock_tracer: Mock,
    ) -> None:
        """Each factory is invoked once per run_experiment(), not once per
        datapoint.

        The factory used to be called per datapoint so that each datapoint
        could bind a fresh instrumentor to its own tracer provider. That
        design raced against itself because BaseInstrumentor is a singleton
        and its instrument() is non-atomic — see
        ``test_instrumentor_lifecycle_runs_once_per_experiment`` for the
        regression test. Now the factory fires exactly once for the whole
        experiment, regardless of dataset size.
        """
        mock_tracer_class.return_value = mock_tracer

        call_count = {"count": 0}

        def instrumentor_factory() -> Mock:
            call_count["count"] += 1
            return Mock()

        dataset = [
            {"inputs": {"query": "test1"}},
            {"inputs": {"query": "test2"}},
            {"inputs": {"query": "test3"}},
        ]
        datapoint_ids = ["dp-1", "dp-2", "dp-3"]

        run_experiment(
            function=simple_function,
            dataset=dataset,
            datapoint_ids=datapoint_ids,
            experiment_context=experiment_context,
            api_key="test-key",
            max_workers=1,
            instrumentors=[instrumentor_factory],
        )

        assert call_count["count"] == 1

    @patch("honeyhive.experiments.core.force_flush_tracer")
    @patch("honeyhive.experiments.core.HoneyHiveTracer")
    def test_instrumentor_error_handling(
        self,
        mock_tracer_class: Mock,
        mock_flush: Mock,
        experiment_context: ExperimentContext,
        simple_function: Any,
        mock_tracer: Mock,
    ) -> None:
        """Test that instrumentor errors are caught and logged."""
        mock_tracer_class.return_value = mock_tracer

        def failing_factory() -> Mock:
            raise ValueError("Instrumentor creation failed")

        dataset = [{"inputs": {"query": "test"}}]
        datapoint_ids = ["dp-1"]

        results = run_experiment(
            function=simple_function,
            dataset=dataset,
            datapoint_ids=datapoint_ids,
            experiment_context=experiment_context,
            api_key="test-key",
            max_workers=1,
            instrumentors=[failing_factory],
        )

        assert len(results) == 1
        assert results[0]["status"] == "success"

    @patch("honeyhive.experiments.core.force_flush_tracer")
    @patch("honeyhive.experiments.core.HoneyHiveTracer")
    def test_no_instrumentors_works(
        self,
        mock_tracer_class: Mock,
        mock_flush: Mock,
        experiment_context: ExperimentContext,
        simple_function: Any,
        mock_tracer: Mock,
    ) -> None:
        """Test that run_experiment works without instrumentors."""
        mock_tracer_class.return_value = mock_tracer

        dataset = [{"inputs": {"query": "test"}}]
        datapoint_ids = ["dp-1"]

        results = run_experiment(
            function=simple_function,
            dataset=dataset,
            datapoint_ids=datapoint_ids,
            experiment_context=experiment_context,
            api_key="test-key",
            max_workers=1,
        )

        assert len(results) == 1
        assert results[0]["status"] == "success"

    @patch("honeyhive.experiments.core.force_flush_tracer")
    @patch("honeyhive.experiments.core.HoneyHiveTracer")
    def test_empty_instrumentors_list(
        self,
        mock_tracer_class: Mock,
        mock_flush: Mock,
        experiment_context: ExperimentContext,
        simple_function: Any,
        mock_tracer: Mock,
    ) -> None:
        """Test that empty instrumentors list works."""
        mock_tracer_class.return_value = mock_tracer

        dataset = [{"inputs": {"query": "test"}}]
        datapoint_ids = ["dp-1"]

        results = run_experiment(
            function=simple_function,
            dataset=dataset,
            datapoint_ids=datapoint_ids,
            experiment_context=experiment_context,
            api_key="test-key",
            max_workers=1,
            instrumentors=[],
        )

        assert len(results) == 1
        assert results[0]["status"] == "success"


class TestUpdateRunWithResults:
    """Which failed run updates stop ``evaluate()``."""

    @staticmethod
    def update(error: Exception, project_id: Any) -> None:
        """Run the update against a client whose update raises ``error``."""
        client = Mock()
        client.experiments._update_run.side_effect = error
        _update_run_with_results(
            "run-1",
            run_name="run",
            execution_results=[],
            external_dataset_id="dataset-1",
            client=client,
            verbose=False,
            project_id=project_id,
        )

    @pytest.mark.parametrize("status_code", [401, 403, 404])
    def test_a_refused_data_plane_key_raises(self, status_code: int) -> None:
        """With project_id, a refusal reaches the caller and names the permission."""
        with pytest.raises(HTTPException) as exc_info:
            self.update(HTTPException(status_code, "refused"), PROJECT_ID)

        assert exc_info.value.status_code == status_code
        (note,) = exc_info.value.__notes__
        assert "run-1" in note
        assert "project.experiment_run.put" in note

    @pytest.mark.parametrize(
        "error",
        [
            HTTPException(400, "bad request"),
            HTTPException(503, "service unavailable"),
            httpx.ConnectError("connection refused"),
        ],
    )
    def test_another_failure_with_project_id_is_swallowed(
        self, error: Exception
    ) -> None:
        """A failure that is not a refusal leaves the run pending and returns."""
        self.update(error, PROJECT_ID)

    @pytest.mark.parametrize("status_code", [401, 403, 404])
    def test_without_project_id_nothing_raises(self, status_code: int) -> None:
        """The project key's update keeps swallowing every failure."""
        self.update(HTTPException(status_code, "refused"), None)


class TestResultsBackwardCompatibility:
    """Positional project_id must remain at its original index.

    Every client here holds no data plane API key, which is the client these
    calls were written against: ``project_id`` is ignored with a warning and
    the project key's request is sent.
    """

    def test_get_run_result_positional_project_and_aggregate(self) -> None:
        """Legacy 4-arg positional call still routes aggregate_function correctly."""
        mock_client = Mock()
        mock_client.data_plane_api_key = ""
        mock_client.experiments._get_result.return_value = {
            "status": "completed",
            "success": True,
            "passed": [],
            "failed": [],
            "metrics": {},
            "datapoints": [],
        }

        with pytest.warns(DeprecationWarning, match="project_id.*ignored"):
            get_run_result(mock_client, "run-123", "my-project", "median")

        mock_client.experiments._get_result.assert_called_once_with(
            run_id="run-123", aggregate_function="median", project_id=None
        )

    def test_get_run_result_three_arg_positional_project(self) -> None:
        """Legacy 3-arg call passes project_id positionally, not aggregate_function."""
        mock_client = Mock()
        mock_client.data_plane_api_key = ""
        mock_client.experiments._get_result.return_value = {
            "status": "completed",
            "success": True,
            "passed": [],
            "failed": [],
            "metrics": {},
            "datapoints": [],
        }

        with pytest.warns(DeprecationWarning, match="project_id.*ignored"):
            get_run_result(mock_client, "run-123", "my-project")

        mock_client.experiments._get_result.assert_called_once_with(
            run_id="run-123", aggregate_function="average", project_id=None
        )

    def test_compare_runs_positional_project_and_aggregate(self) -> None:
        """Legacy positional compare_runs(project_id, aggregate_function) still works."""
        mock_client = Mock()
        mock_client.data_plane_api_key = ""
        mock_client.experiments._compare_runs.return_value = {
            "commonDatapoints": [],
            "metrics": [],
        }

        with pytest.warns(DeprecationWarning, match="project_id.*ignored"):
            compare_runs(mock_client, "run-new", "run-old", "my-project", "median")

        mock_client.experiments._compare_runs.assert_called_once_with(
            new_run_id="run-new",
            old_run_id="run-old",
            aggregate_function="median",
            project_id=None,
        )

    def test_get_run_metrics_positional_project(self) -> None:
        """Legacy 3-arg get_run_metrics(client, run_id, project_id) still works."""
        mock_client = Mock()
        mock_client.data_plane_api_key = ""
        mock_client.experiments._get_result.return_value = {"metrics": {}}

        with pytest.warns(DeprecationWarning, match="project_id.*ignored"):
            get_run_metrics(mock_client, "run-123", "my-project")

        mock_client.experiments._get_result.assert_called_once_with(
            run_id="run-123", project_id=None
        )


def _versioned_client() -> Mock:
    """A client whose dataset ds-123 holds dp-1 and dp-2."""
    mock_client = Mock()
    dataset = Dataset(id="ds-123", name="Dataset", datapoints=["dp-1", "dp-2"])
    mock_client.datasets._list.return_value = Mock(datasets=[dataset])
    mock_client.datasets._list_version_datapoints.return_value = [
        Mock(inputs={"x": 1}, ground_truth={"y": 2}, id="dp-1"),
        Mock(inputs={"x": 3}, ground_truth=None, id="dp-2"),
    ]
    mock_client.datapoints._get.side_effect = [
        Mock(datapoint=[Mock(inputs={"x": 9}, ground_truth=None, id="dp-1")]),
        Mock(datapoint=[Mock(inputs={"x": 8}, ground_truth=None, id="dp-2")]),
    ]
    mock_client.experiments._create_run.return_value = Mock(run_id="run-1")
    mock_client.experiments._update_run.return_value = None
    return mock_client


@patch("honeyhive.experiments.core._get_run_result")
@patch("honeyhive.experiments.core.run_experiment")
@patch("honeyhive.experiments.core.ExperimentContext")
@patch("honeyhive.experiments.core.prepare_run_request_data")
@patch("honeyhive.experiments.core.HoneyHive")
class TestEvaluateDatasetVersion:
    """evaluate() reads one dataset version and pins the run to it."""

    @staticmethod
    def _function(inputs: Dict[str, Any]) -> Dict[str, Any]:
        return {"output": inputs}

    def _setup(
        self,
        mock_honeyhive_class: Mock,
        mock_prepare_run: Mock,
        mock_run_experiment: Mock,
    ) -> Mock:
        mock_client = _versioned_client()
        mock_honeyhive_class.return_value = mock_client
        mock_prepare_run.return_value = {"name": "exp", "event_ids": []}
        mock_run_experiment.return_value = []
        return mock_client

    def test_reads_requested_version_and_pins_the_run(
        self,
        mock_honeyhive_class: Mock,
        mock_prepare_run: Mock,
        mock_context_class: Mock,
        mock_run_experiment: Mock,
        mock_get_result: Mock,
    ) -> None:
        mock_client = self._setup(
            mock_honeyhive_class, mock_prepare_run, mock_run_experiment
        )

        evaluate(
            function=self._function,
            dataset_id="ds-123",
            dataset_version=2,
            project_id="project-1",
            api_key="k",
        )

        mock_client.datasets._list_version_datapoints.assert_called_once_with(
            "project-1", "ds-123", 2
        )
        mock_client.datapoints._get.assert_not_called()
        run_request = mock_client.experiments._create_run.call_args[0][0]
        assert run_request.dataset_version == 2
        assert mock_prepare_run.call_args.kwargs["datapoint_ids"] == ["dp-1", "dp-2"]
        dataset = mock_run_experiment.call_args.kwargs["dataset"]
        assert dataset == [
            {"inputs": {"x": 1}, "ground_truth": {"y": 2}, "id": "dp-1"},
            {"inputs": {"x": 3}, "ground_truth": None, "id": "dp-2"},
        ]

    def test_without_version_reads_current_datapoints_and_sends_no_version(
        self,
        mock_honeyhive_class: Mock,
        mock_prepare_run: Mock,
        mock_context_class: Mock,
        mock_run_experiment: Mock,
        mock_get_result: Mock,
    ) -> None:
        mock_client = self._setup(
            mock_honeyhive_class, mock_prepare_run, mock_run_experiment
        )

        evaluate(function=self._function, dataset_id="ds-123", api_key="k")

        mock_client.datasets._list_version_datapoints.assert_not_called()
        assert mock_client.datapoints._get.call_count == 2
        run_request = mock_client.experiments._create_run.call_args[0][0]
        assert "dataset_version" not in run_request.model_dump(exclude_none=True)

    def test_rejects_a_version_the_data_plane_does_not_find(
        self,
        mock_honeyhive_class: Mock,
        mock_prepare_run: Mock,
        mock_context_class: Mock,
        mock_run_experiment: Mock,
        mock_get_result: Mock,
    ) -> None:
        mock_client = self._setup(
            mock_honeyhive_class, mock_prepare_run, mock_run_experiment
        )
        mock_client.datasets._list_version_datapoints.side_effect = HTTPException(
            404, "listDatasetVersionDatapoints failed with status code: 404"
        )

        with pytest.raises(
            ValueError,
            match="Cannot read version 5 of dataset ds-123.*project.datapoint.list",
        ):
            evaluate(
                function=self._function,
                dataset_id="ds-123",
                dataset_version=5,
                project_id="project-1",
                api_key="k",
            )

        mock_client.experiments._create_run.assert_not_called()

    def test_raises_other_errors_from_the_version_read(
        self,
        mock_honeyhive_class: Mock,
        mock_prepare_run: Mock,
        mock_context_class: Mock,
        mock_run_experiment: Mock,
        mock_get_result: Mock,
    ) -> None:
        mock_client = self._setup(
            mock_honeyhive_class, mock_prepare_run, mock_run_experiment
        )
        mock_client.datasets._list_version_datapoints.side_effect = HTTPException(
            403, "listDatasetVersionDatapoints failed with status code: 403"
        )

        with pytest.raises(HTTPException) as raised:
            evaluate(
                function=self._function,
                dataset_id="ds-123",
                dataset_version=2,
                project_id="project-1",
                api_key="k",
            )

        assert raised.value.status_code == 403
        mock_client.experiments._create_run.assert_not_called()

    def test_rejects_a_version_below_1_before_sending_anything(
        self,
        mock_honeyhive_class: Mock,
        mock_prepare_run: Mock,
        mock_context_class: Mock,
        mock_run_experiment: Mock,
        mock_get_result: Mock,
    ) -> None:
        with pytest.raises(ValueError, match="'dataset_version' must be 1 or greater"):
            evaluate(
                function=self._function,
                dataset_id="ds-123",
                dataset_version=0,
                project_id="project-1",
                api_key="k",
            )

        mock_honeyhive_class.assert_not_called()

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"dataset": [{"inputs": {"x": 1}}], "project_id": "project-1"},
            {"dataset_id": "ds-123"},
        ],
    )
    def test_version_requires_dataset_id_and_project_id(
        self,
        mock_honeyhive_class: Mock,
        mock_prepare_run: Mock,
        mock_context_class: Mock,
        mock_run_experiment: Mock,
        mock_get_result: Mock,
        kwargs: Dict[str, Any],
    ) -> None:
        with pytest.raises(
            ValueError, match="'dataset_version' requires 'dataset_id' and 'project_id'"
        ):
            evaluate(function=self._function, dataset_version=1, api_key="k", **kwargs)

        mock_honeyhive_class.assert_not_called()


def _update_statuses(mock_client: Mock) -> list[Any]:
    """The status of every run update the client received, in order."""
    return [
        update.args[1].status
        for update in mock_client.experiments._update_run.call_args_list
    ]


@patch("honeyhive.experiments.core._get_run_result")
@patch("honeyhive.experiments.core.run_experiment")
@patch("honeyhive.experiments.core.ExperimentContext")
@patch("honeyhive.experiments.core.HoneyHive")
class TestEvaluateRunStatus:
    """evaluate() ends every run it creates, unless the process is killed."""

    @staticmethod
    def _function(inputs: Dict[str, Any]) -> Dict[str, Any]:
        return {"output": inputs}

    def _evaluate(self, **keys: Any) -> None:
        evaluate(
            function=self._function, dataset_id="ds-123", **(keys or {"api_key": "k"})
        )

    def test_creates_the_run_pending_and_completes_it(
        self,
        mock_honeyhive_class: Mock,
        mock_context_class: Mock,
        mock_run_experiment: Mock,
        mock_get_result: Mock,
    ) -> None:
        mock_client = _versioned_client()
        mock_honeyhive_class.return_value = mock_client
        mock_run_experiment.return_value = []

        self._evaluate()

        run_request = mock_client.experiments._create_run.call_args[0][0]
        assert run_request.status == "pending"
        assert _update_statuses(mock_client) == ["completed"]

    @pytest.mark.parametrize(
        ("error", "status"),
        [
            (KeyboardInterrupt(), "cancelled"),
            (RuntimeError("instrumentor setup failed"), "failed"),
            (SystemExit(1), "failed"),
        ],
    )
    @pytest.mark.parametrize(
        ("keys", "project_id"),
        [
            ({"api_key": "k"}, None),
            (
                {
                    "project_id": PROJECT_ID,
                    "data_plane_api_key": DATA_PLANE_KEY,
                    "ingestion_api_key": INGESTION_KEY,
                },
                PROJECT_ID,
            ),
        ],
    )
    def test_an_experiment_that_stops_early_ends_the_run(
        self,
        mock_honeyhive_class: Mock,
        mock_context_class: Mock,
        mock_run_experiment: Mock,
        mock_get_result: Mock,
        error: BaseException,
        status: str,
        keys: Dict[str, str],
        project_id: Any,
    ) -> None:
        mock_client = _versioned_client()
        mock_honeyhive_class.return_value = mock_client
        mock_run_experiment.side_effect = error

        with pytest.raises(type(error)):
            self._evaluate(**keys)

        assert _update_statuses(mock_client) == [status]
        mock_client.experiments._update_run.assert_called_once_with(
            "run-1", ANY, project_id=project_id
        )
        mock_get_result.assert_not_called()

    def test_a_failure_to_end_the_run_keeps_the_original_error(
        self,
        mock_honeyhive_class: Mock,
        mock_context_class: Mock,
        mock_run_experiment: Mock,
        mock_get_result: Mock,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        mock_client = _versioned_client()
        mock_client.experiments._update_run.side_effect = httpx.ConnectError(
            "connection refused"
        )
        mock_honeyhive_class.return_value = mock_client
        mock_run_experiment.side_effect = RuntimeError("instrumentor setup failed")

        with pytest.raises(RuntimeError, match="instrumentor setup failed"):
            self._evaluate()

        assert "Could not mark run run-1 as failed" in caplog.text

    def test_an_error_before_the_run_exists_sends_no_update(
        self,
        mock_honeyhive_class: Mock,
        mock_context_class: Mock,
        mock_run_experiment: Mock,
        mock_get_result: Mock,
    ) -> None:
        mock_client = _versioned_client()
        mock_client.experiments._create_run.side_effect = HTTPException(
            503, "service unavailable"
        )
        mock_honeyhive_class.return_value = mock_client

        with pytest.raises(HTTPException):
            self._evaluate()

        mock_client.experiments._update_run.assert_not_called()
