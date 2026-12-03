"""OpenTelemetry spans for each pipeline stage, and Prometheus counters for operators."""

import os

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from prometheus_client import Counter, Histogram

SERVICE = "p45-cost-attribution"
tracer = trace.get_tracer(SERVICE, "1.0.0")
batches_total = Counter("p45_batches", "Ingest batch outcomes by status", ["status"])
events_total = Counter("p45_events", "Events by ingest disposition", ["disposition"])
priced_total = Counter("p45_priced_events", "Priced events by reason", ["status", "reason"])
cost_usd_total = Counter("p45_cost_usd", "Attributed cost in USD (fixture prices)")
stage_seconds = Histogram(
    "p45_stage_seconds",
    "Duration of each pipeline stage",
    ["stage"],
    buckets=(0.0005, 0.001, 0.005, 0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5),
)


def configure_tracing() -> TracerProvider:
    provider = TracerProvider(resource=Resource.create({"service.name": SERVICE}))
    trace.set_tracer_provider(provider)
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    if endpoint:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces")))
    return provider
