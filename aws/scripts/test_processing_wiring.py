#!/usr/bin/env python3
"""Offline unit tests for aws/lambda/processing_entrypoint.py using mocked boundaries.

Runs with Python stdlib `unittest` only (zero AWS credentials, zero boto3 calls,
zero network access). Stubs Member 2, Member 3, and boto3 imports so wiring logic
can be verified independently before merging branches.

Run locally:
  python -m unittest aws/scripts/test_processing_wiring.py -v
"""

from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import UUID

ENTRYPOINT_PATH = Path(__file__).resolve().parents[1] / "lambda" / "processing_entrypoint.py"


def _load_entrypoint_with_stubs():
    """Load processing_entrypoint.py with lightweight stubs for boto3, M2, and M3."""
    stubs: dict[str, types.ModuleType] = {}

    def _mod(name: str) -> types.ModuleType:
        m = types.ModuleType(name)
        stubs[name] = m
        return m

    boto3_mod = _mod("boto3")
    boto3_mod.client = MagicMock()
    boto3_mod.resource = MagicMock()

    core_cfg = _mod("core.config")
    class FakeAIServiceConfig:
        def __init__(self, env):
            self.env = env
            self.aws_region = env.get("AWS_REGION", "ap-south-1")
            self.upload_bucket = env.get("UPLOAD_BUCKET")
            self.weather_api_key = env.get("WEATHER_API_KEY")
        @classmethod
        def from_env(cls, env):
            return cls(env)
    core_cfg.AIServiceConfig = FakeAIServiceConfig

    ports_mod = _mod("handlers.ports")
    @dataclass(frozen=True)
    class PersistResult:
        persisted: bool
        idempotent_skip: bool = False
        reason: str | None = None
    ports_mod.PersistResult = PersistResult

    ph_mod = _mod("handlers.processing_handler")
    ph_mod.create_handler = MagicMock()

    rek_mod = _mod("inference.rekognition_client")
    rek_mod.RekognitionAdapter = MagicMock()

    inputs_mod = _mod("schemas.inputs")
    @dataclass
    class ReportContext:
        report_id: str
        image_key: str
        latitude: float
        longitude: float
        description: str
        status: str
        animal_type: str
    inputs_mod.ReportContext = ReportContext

    results_mod = _mod("schemas.results")
    @dataclass
    class ProcessingOutcome:
        report_id: str | None
        processing_status: SimpleNamespace
        result: object | None = None
        error_message: str | None = None
        error_code: str | None = None
    results_mod.ProcessingOutcome = ProcessingOutcome

    wf_mod = _mod("weather.factory")
    wf_mod.build_weather_provider = MagicMock()

    repo_mod = _mod("app.repositories.dynamodb.report_repository")
    repo_mod.DynamoDBReportRepository = MagicMock()

    svc_mod = _mod("app.services.processing_service")
    svc_mod.ProcessingResultService = MagicMock()

    with patch.dict(sys.modules, stubs):
        spec = importlib.util.spec_from_file_location("processing_entrypoint_under_test", ENTRYPOINT_PATH)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module, ph_mod, boto3_mod


SAMPLE_S3_EVENT = {
    "Records": [
        {
            "eventName": "ObjectCreated:Put",
            "s3": {
                "bucket": {"name": "pawshield-images-dev-example"},
                "object": {
                    "key": "reports/550e8400-e29b-41d4-a716-446655440000/abc123.jpg",
                    "size": 12345,
                },
            },
        }
    ]
}


class TestProcessingEntrypointWiring(unittest.TestCase):
    def setUp(self):
        self.mod, self.ph_mod, self.boto3_mod = _load_entrypoint_with_stubs()
        self.mod._build_wired_handler.cache_clear()

    def test_report_lookup_adapter_maps_fields(self):
        fake_repo = MagicMock()
        rid = UUID("550e8400-e29b-41d4-a716-446655440000")
        fake_repo.get_report.return_value = SimpleNamespace(
            report_id=rid,
            image_key=f"reports/{rid}/abc.jpg",
            latitude=26.7606,
            longitude=83.3732,
            description="Shivering dog",
            status=SimpleNamespace(value="processing"),
            animal_type=SimpleNamespace(value="unknown"),
        )
        adapter = self.mod._BackendReportLookupAdapter(fake_repo)
        ctx = adapter.get_report(str(rid))
        self.assertEqual(ctx.report_id, str(rid))
        self.assertEqual(ctx.status, "processing")
        self.assertEqual(ctx.animal_type, "unknown")
        fake_repo.get_report.assert_called_once_with(rid)

    def test_persistence_missing_report_id_returns_no_op(self):
        svc = MagicMock()
        adapter = self.mod._BackendPersistenceAdapter(svc)
        outcome = SimpleNamespace(
            report_id=None,
            processing_status=SimpleNamespace(value="failed"),
            result=None,
            error_message="bad key",
            error_code="invalid_image_key",
        )
        res = adapter.persist_result(outcome)
        self.assertFalse(res.persisted)
        self.assertEqual(res.reason, "missing_report_id")
        svc.apply_result.assert_not_called()

    def test_persistence_maps_needs_review_to_partial_and_preserves_error(self):
        svc = MagicMock()
        svc.apply_result.return_value = SimpleNamespace(outcome="applied")
        adapter = self.mod._BackendPersistenceAdapter(svc)
        fake_result = SimpleNamespace(
            error_message="low confidence",
            to_canonical_dict=lambda: {
                "report_id": "550e8400-e29b-41d4-a716-446655440000",
                "animal_type": "unknown",
                "rekognition_labels": [],
                "weather": None,
                "vulnerability_score": None,
                "risk_level": None,
                "processing_status": "needs_review",
            },
        )
        outcome = SimpleNamespace(
            report_id="550e8400-e29b-41d4-a716-446655440000",
            processing_status=SimpleNamespace(value="needs_review"),
            result=fake_result,
            error_message=None,
            error_code=None,
        )
        res = adapter.persist_result(outcome)
        self.assertTrue(res.persisted)
        sent = svc.apply_result.call_args.args[0]
        self.assertEqual(sent["processing_status"], "partial")
        self.assertEqual(sent["error_message"], "low confidence")

    def test_duplicate_event_returns_idempotent_skip(self):
        svc = MagicMock()
        svc.apply_result.return_value = SimpleNamespace(outcome="skipped_already_processed")
        adapter = self.mod._BackendPersistenceAdapter(svc)
        outcome = SimpleNamespace(
            report_id="550e8400-e29b-41d4-a716-446655440000",
            processing_status=SimpleNamespace(value="completed"),
            result=SimpleNamespace(error_message=None, to_canonical_dict=lambda: {"report_id": "x"}),
            error_message=None,
            error_code=None,
        )
        res = adapter.persist_result(outcome)
        self.assertFalse(res.persisted)
        self.assertTrue(res.idempotent_skip)

    def test_lambda_handler_forwards_event_and_aliases_bucket_and_ssm(self):
        inner = MagicMock(return_value={"processed_count": 1})
        self.ph_mod.create_handler.return_value = inner
        ssm_client = MagicMock()
        ssm_client.get_parameter.return_value = {"Parameter": {"Value": "secret-from-ssm"}}
        self.boto3_mod.client.side_effect = lambda svc, **_: ssm_client if svc == "ssm" else MagicMock()

        env = {
            "AWS_REGION": "ap-south-1",
            "REPORTS_TABLE_NAME": "pawshield-reports-dev",
            "S3_IMAGES_BUCKET": "pawshield-images-dev-example",
            "WEATHER_API_KEY_PARAMETER_NAME": "/pawshield/dev/openweather-api-key",
        }
        with patch.dict("os.environ", env, clear=True):
            result = self.mod.lambda_handler(SAMPLE_S3_EVENT, SimpleNamespace(aws_request_id="req-1"))

        self.assertEqual(result, {"processed_count": 1})
        inner.assert_called_once()
        # Event is passed unmodified to Member 3's handler.
        self.assertIs(inner.call_args.args[0], SAMPLE_S3_EVENT)
        kwargs = self.ph_mod.create_handler.call_args.kwargs
        self.assertEqual(kwargs["config"].upload_bucket, "pawshield-images-dev-example")
        self.assertEqual(kwargs["config"].weather_api_key, "secret-from-ssm")
        self.assertTrue(kwargs["raise_on_retryable"])


if __name__ == "__main__":
    unittest.main()
