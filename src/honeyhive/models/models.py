"""Canonical re-export hub for generated Pydantic models.

Import public generated models here so ``honeyhive.models`` and SDK helpers
share the same types and overrides.

When the canonical spec drifts from what we want to expose publicly, add the
override here as a subclass or alias of the generated model — never modify
``_generated/`` (it gets clobbered on regeneration).
"""

from honeyhive._generated.models import (
    AddDatapointsResponse,
    AddDatapointsToDatasetRequest,
    BatchCreateDatapointsRequest,
    BatchCreateDatapointsResponse,
    ChartQueryRequest,
    ChartQueryResponse,
    ConfigurationItem,
    CreateChartRequest,
    CreateChartResponse,
    CreateConfigurationRequest,
    CreateConfigurationResponse,
    CreateDatapointRequest,
    CreateDatapointResponse,
    CreateDatasetRequest,
    CreateDatasetResponse,
    CreateEvaluatorRequest,
    CreateEvaluatorResponse,
    CreateMetricRequest,
    CreateMetricResponse,
    CreateMetricVersionRequest,
    CreateMetricVersionResponse,
    DatapointMapping,
    DeleteChartResponse,
    DeleteConfigurationResponse,
    DeleteDatapointParams,
    DeleteDatapointResponse,
    DeleteDatasetParams,
    DeleteDatasetResponse,
    DeleteEvaluatorResponse,
    DeleteExperimentRunParams,
    DeleteExperimentRunResponse,
    DeleteMetricResponse,
    DeployMetricVersionResponse,
    EvaluationsAggregation,
    Evaluator,
    EvaluatorCodeExecution,
    EvaluatorDefinition,
    EvaluatorFilters,
    EvaluatorLLMExecution,
    EvaluatorMetadata,
    EvaluatorModel,
    EvaluatorSampling,
    EvaluatorTestCriteria,
    Event,
    ExperimentDatapointScore,
    ExperimentScoreAggregate,
    ExperimentScoreComparison,
    GetChartResponse,
    GetChartsResponse,
    GetConfigurationsQuery,
    GetConfigurationsResponse,
    GetDatapointParams,
    GetDatapointResponse,
    GetDatapointsQuery,
    GetDatapointsResponse,
    GetDatasetsResponse,
    GetEvaluatorResponse,
    GetEventsQuery,
    GetEventsResponse,
    GetEventsSchemaResponse,
    GetExperimentCompareEventsResponse,
    GetExperimentRunMetricsQuery,
    GetExperimentRunParams,
    GetExperimentRunResponse,
    GetExperimentRunsQuery,
    GetExperimentRunsResponse,
    GetMetricsQuery,
    GetMetricsResponse,
    GetMetricVersionsResponse,
    HumanEvaluatorConfig,
    HumanEvaluatorDefinition,
    HumanScoreForm,
    LegacyDeleteDatasetQuery,
    LegacyEvent,
    LegacyGetEventsSchemaQuery,
    LegacyGetExperimentRunCompareEventsQuery,
    LegacyGetExperimentRunCompareParams,
    LegacyGetExperimentRunCompareQuery,
    LegacyGetExperimentRunResultQuery,
    LegacyPostEventBatchRequest,
    LegacyPostEventRequest,
    LegacyRemoveDatapointFromDatasetParams,
    LegacyStartSessionRequest,
    LegacyUpdateDatasetRequest,
    LegacyUpdateEventRequest,
    LegacyUpdateMetricRequest,
    ListEvaluatorsResponse,
    ListEvaluatorVersionsResponse,
    LLMEvaluatorConfig,
    LLMEvaluatorDefinition,
    MetricItem,
    MetricVersion,
    MetricVersionContent,
    MetricVersionContentRequest,
    Pagination,
    PatchDatasetVersionResponse,
    PostEventBatchResponse,
    PostEventResponse,
    PostExperimentRunRequest,
    PostExperimentRunResponse,
    PostSessionRequest,
    PostSessionStartResponse,
    PublishEvaluatorResponse,
    PutExperimentRunRequest,
    PutExperimentRunResponse,
    PythonEvaluatorConfig,
    PythonEvaluatorDefinition,
    RemoveDatapointResponse,
    ReplaceUpdateEvaluatorRequest,
    ReplaceUpdateEvaluatorResponse,
    RunMetricRequest,
    RunMetricResponse,
    ScoreSchema,
    TODOSchema,
    UnpublishEvaluatorResponse,
    UpdateChartRequest,
    UpdateChartResponse,
    UpdateConfigurationRequest,
    UpdateConfigurationResponse,
    UpdateDatapointParams,
    UpdateDatapointRequest,
    UpdateDatapointResponse,
    UpdateDatasetResponse,
    UpdateMetricResponse,
)


# Public name for dataset update requests. The canonical spec renamed this
# to the new PUT /datasets/{dataset_id} shape (no dataset_id in the body),
# but the Python SDK still calls the legacy PUT /datasets endpoint to avoid
# breaking customers.
class UpdateDatasetRequest(LegacyUpdateDatasetRequest):
    pass


# Public name for metric update requests. It carries the metric's `id`, which
# `MetricsAPI.update` sends in the URL path, with the other fields as the
# body. It extends the body-id model because the path-id body model has no
# `id` and types `threshold` and `categories` as models, while callers read
# those fields back as the dicts and lists they set.
class UpdateMetricRequest(LegacyUpdateMetricRequest):
    pass


# Public name kept pointing at the legacy events-schema query model. The
# canonical spec forked GET /events/schema into GET /v1/runs/{run_id}/schema
# and GET /v1/runs/schema. The generated GetRunSchemaQuery and
# GetRunsSchemaQuery models target those new routes and use `.strict()`,
# but the Python SDK still calls the legacy /v1/events/schema endpoint, so
# existing customer imports keep resolving to a model that mirrors the wire
# shape we actually send (dateRange + evaluation_id, non-strict).
class GetEventsSchemaQuery(LegacyGetEventsSchemaQuery):
    pass


# Back-compat aliases preserved from the earlier GET /runs/schema → GET /events/schema
# rename (#3440); kept importable here so customer code that still uses the
# old names continues to resolve.
GetExperimentRunsSchemaQuery = GetEventsSchemaQuery
GetExperimentRunsSchemaResponse = GetEventsSchemaResponse


# Public name preserved for backwards compatibility — was the query schema
# for the legacy DELETE /datasets endpoint, retained here so existing imports
# continue to resolve after the schema fork.
class DeleteDatasetQuery(LegacyDeleteDatasetQuery):
    pass


# Public name kept pointing at the legacy params schema. The new
# RemoveDatapointFromDatasetParams in the generated module is `.strict()`,
# but on the Python side both shapes are field-identical so existing
# customer imports keep working unchanged.
class RemoveDatapointFromDatasetParams(LegacyRemoveDatapointFromDatasetParams):
    pass


# Public names kept pointing at the legacy compare-with schemas. The new
# GetExperimentRunCompare* generated models target /v1/runs/{new_run_id}/compare/{old_run_id}
# and add `.strict()`. The Python SDK still calls the legacy compare-with
# endpoint (compare_runs / compare_runs_async) so existing customer imports
# keep resolving to a model that mirrors the wire shape we actually send.
class GetExperimentRunCompareParams(LegacyGetExperimentRunCompareParams):
    pass


class GetExperimentRunCompareQuery(LegacyGetExperimentRunCompareQuery):
    pass


# Public name kept pointing at the legacy compare/events query schema. The new
# GetExperimentRunCompareEventsQuery generated model targets
# /v1/runs/{new_run_id}/compare/{old_run_id}/events (no run_ids, `.strict()`),
# but the Python SDK still calls the legacy /v1/runs/compare/events endpoint
# so existing customer imports keep resolving to a model that mirrors the
# wire shape we actually send (run_id_1 / run_id_2 in the query string).
class GetExperimentRunCompareEventsQuery(LegacyGetExperimentRunCompareEventsQuery):
    pass


# Public name kept pointing at the legacy summary query schema. The new
# GetExperimentRunSummaryQuery generated model targets
# /v1/runs/{run_id}/summary and adds `.strict()`, but the Python SDK still
# calls the legacy /v1/runs/{run_id}/result endpoint (get_result /
# get_result_async) so existing customer imports keep resolving to a model
# matching the wire shape we send.
class GetExperimentRunResultQuery(LegacyGetExperimentRunResultQuery):
    pass


# Public name kept pointing at the legacy event-create schema. The new
# generated PostEventRequest targets POST /v1/events with a bare event-object
# body and drops the deprecated `project` field. The Python SDK still calls
# the legacy POST /events endpoint (events.create / events.create_async) so
# existing customer code that constructs PostEventRequest(event={...}) keeps
# resolving to the wrapped wire shape we send.
class PostEventRequest(LegacyPostEventRequest):
    pass


# Public name kept pointing at the legacy session-create schema. The new
# generated StartSessionRequest targets POST /v1/sessions with a bare
# session-object body and drops the `{session: {...}}` wrapper. The Python
# SDK still calls the legacy POST /session/start endpoint
# (sessions.start / sessions.start_async) so existing customer code that
# constructs StartSessionRequest(session={...}) keeps resolving to the
# wrapped wire shape we send.
class StartSessionRequest(LegacyStartSessionRequest):
    pass


# Public name kept pointing at the legacy event-batch schema. The new
# generated PostEventBatchRequest (in _generated/models/) targets
# POST /v1/events/batch with a body that, on the Zod / TypeScript-SDK side,
# is `.strict()` and drops the deprecated `is_single_session` and `session`
# aliases at the top level and the deprecated `project` field per event. The
# strictness is a TS-SDK-boundary contract; this Pydantic alias inherits
# `model_config["extra"] = "allow"` from LegacyPostEventBatchRequest and so
# does NOT reject `is_single_session=True` or `session={...}` at construction
# time. That's by design — the public Python alias is a back-compat shim, not
# a v1-strict enforcer. The Python SDK still calls the legacy
# POST /events/batch endpoint (events.create_batch / events.create_batch_async)
# so existing customer code that constructs
# PostEventBatchRequest(events=[...], is_single_session=True, session={...})
# keeps resolving to the legacy wire shape we send.
class PostEventBatchRequest(LegacyPostEventBatchRequest):
    pass


# Public name kept pointing at the legacy event-update schema. The new
# generated UpdateEventRequest targets PUT /v1/events/{event_id} (event_id in
# the URL path, not the body). The Python SDK still calls the legacy
# PUT /events endpoint (events.update / events.update_async) so existing
# customer code that constructs UpdateEventRequest(event_id=..., metadata=...)
# keeps resolving to the wire shape we actually send.
class UpdateEventRequest(LegacyUpdateEventRequest):
    pass


# Note: models prefixed with Legacy are intentionally not re-exported — they are
# implementation details of the aliases above
__all__ = [
    "AddDatapointsResponse",
    "AddDatapointsToDatasetRequest",
    "BatchCreateDatapointsRequest",
    "BatchCreateDatapointsResponse",
    "ChartQueryRequest",
    "ChartQueryResponse",
    "ConfigurationItem",
    "CreateChartRequest",
    "CreateChartResponse",
    "CreateConfigurationRequest",
    "CreateConfigurationResponse",
    "CreateDatapointRequest",
    "CreateDatapointResponse",
    "CreateDatasetRequest",
    "CreateDatasetResponse",
    "CreateEvaluatorRequest",
    "CreateEvaluatorResponse",
    "CreateMetricRequest",
    "CreateMetricResponse",
    "CreateMetricVersionRequest",
    "CreateMetricVersionResponse",
    "DatapointMapping",
    "DeleteChartResponse",
    "DeleteConfigurationResponse",
    "DeleteDatapointParams",
    "DeleteDatapointResponse",
    "DeleteDatasetParams",
    "DeleteDatasetQuery",
    "DeleteDatasetResponse",
    "DeleteEvaluatorResponse",
    "DeleteExperimentRunParams",
    "DeleteExperimentRunResponse",
    "DeleteMetricResponse",
    "DeployMetricVersionResponse",
    "Evaluator",
    "EvaluatorCodeExecution",
    "EvaluatorDefinition",
    "EvaluatorFilters",
    "EvaluatorLLMExecution",
    "EvaluatorMetadata",
    "EvaluatorModel",
    "EvaluatorSampling",
    "EvaluatorTestCriteria",
    "Event",
    "EvaluationsAggregation",
    "ExperimentDatapointScore",
    "ExperimentScoreAggregate",
    "ExperimentScoreComparison",
    "GetChartResponse",
    "GetChartsResponse",
    "GetConfigurationsQuery",
    "GetConfigurationsResponse",
    "GetDatapointParams",
    "GetDatapointResponse",
    "GetDatapointsQuery",
    "GetDatapointsResponse",
    "GetDatasetsResponse",
    "GetEvaluatorResponse",
    "GetEventsQuery",
    "GetEventsResponse",
    "GetEventsSchemaQuery",
    "GetEventsSchemaResponse",
    "GetExperimentCompareEventsResponse",
    "GetExperimentRunCompareEventsQuery",
    "GetExperimentRunCompareParams",
    "GetExperimentRunCompareQuery",
    "GetExperimentRunMetricsQuery",
    "GetExperimentRunParams",
    "GetExperimentRunResponse",
    "GetExperimentRunResultQuery",
    "GetExperimentRunsQuery",
    "GetExperimentRunsResponse",
    "GetExperimentRunsSchemaQuery",
    "GetExperimentRunsSchemaResponse",
    "GetMetricVersionsResponse",
    "GetMetricsQuery",
    "GetMetricsResponse",
    "HumanEvaluatorConfig",
    "HumanEvaluatorDefinition",
    "HumanScoreForm",
    "LLMEvaluatorConfig",
    "LLMEvaluatorDefinition",
    "LegacyEvent",
    "ListEvaluatorVersionsResponse",
    "ListEvaluatorsResponse",
    "MetricItem",
    "MetricVersion",
    "MetricVersionContent",
    "MetricVersionContentRequest",
    "Pagination",
    "PatchDatasetVersionResponse",
    "PostEventBatchRequest",
    "PostEventBatchResponse",
    "PostEventRequest",
    "PostEventResponse",
    "PostExperimentRunRequest",
    "PostExperimentRunResponse",
    "PostSessionRequest",
    "PostSessionStartResponse",
    "PublishEvaluatorResponse",
    "PutExperimentRunRequest",
    "PutExperimentRunResponse",
    "PythonEvaluatorConfig",
    "PythonEvaluatorDefinition",
    "RemoveDatapointFromDatasetParams",
    "RemoveDatapointResponse",
    "ReplaceUpdateEvaluatorRequest",
    "ReplaceUpdateEvaluatorResponse",
    "RunMetricRequest",
    "RunMetricResponse",
    "ScoreSchema",
    "StartSessionRequest",
    "TODOSchema",
    "UnpublishEvaluatorResponse",
    "UpdateChartRequest",
    "UpdateChartResponse",
    "UpdateConfigurationRequest",
    "UpdateConfigurationResponse",
    "UpdateDatapointParams",
    "UpdateDatapointRequest",
    "UpdateDatapointResponse",
    "UpdateDatasetRequest",
    "UpdateDatasetResponse",
    "UpdateEventRequest",
    "UpdateMetricRequest",
    "UpdateMetricResponse",
]
