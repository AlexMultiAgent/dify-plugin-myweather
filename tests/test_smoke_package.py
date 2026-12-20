from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any, ClassVar
from unittest.mock import patch

import pytest
import requests

from tools.weather_logic import MAX_LOCATION_LENGTH
from tools.weather_lookup import _OUTPUT_FIELDS, WeatherLookupTool

ROOT = Path(__file__).resolve().parents[1]


def _load_smoke_module() -> Any:
    path = ROOT / "scripts" / "smoke_package.py"
    spec = importlib.util.spec_from_file_location("smoke_package", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


smoke: Any = _load_smoke_module()


def _make_responses(
    case: Any,
    *,
    variable_overrides: dict[str, Any] | None = None,
    json_overrides: dict[str, Any] | None = None,
    text: str | None = None,
) -> list[dict[str, Any]]:
    fields = dict(case.expected_fields)
    if variable_overrides:
        fields.update(variable_overrides)
    json_object = dict(fields)
    if json_overrides:
        json_object.update(json_overrides)
    responses: list[dict[str, Any]] = [
        {
            "type": "variable",
            "message": {
                "variable_name": name,
                "variable_value": fields[name],
                "stream": False,
            },
            "meta": None,
        }
        for name in smoke.EXPECTED_VARIABLES
    ]
    responses.append(
        {"type": "json", "message": {"json_object": json_object}, "meta": None}
    )
    responses.append(
        {
            "type": "text",
            "message": {"text": case.expected_text if text is None else text},
            "meta": None,
        }
    )
    return responses


def test_smoke_constants_match_the_tool_contract():
    assert tuple(smoke.EXPECTED_VARIABLES) == _OUTPUT_FIELDS
    assert tuple(smoke.EXPECTED_JSON_FIELDS) == _OUTPUT_FIELDS
    assert smoke.MAX_LOCATION_LENGTH == MAX_LOCATION_LENGTH


def test_smoke_cases_cover_deterministic_error_paths():
    assert [case.name for case in smoke.CASES] == [
        "missing-location-zh-hans",
        "oversized-location",
        "unsupported-units",
    ]


@pytest.mark.parametrize("case", smoke.CASES, ids=lambda case: case.name)
def test_smoke_cases_match_the_installed_tool(case):
    tool = WeatherLookupTool.from_credentials({})
    with patch.object(
        requests.Session,
        "request",
        side_effect=AssertionError("smoke cases must not use the network"),
    ):
        messages = list(tool.invoke(case.tool_parameters))

    responses = [message.model_dump(mode="json") for message in messages]
    result = smoke.validate_responses(responses, case)

    assert result == {
        "language": case.expected_fields["language"],
        "location": case.expected_fields["location"],
        "summary": case.expected_fields["summary"],
    }


@pytest.mark.parametrize("case", smoke.CASES, ids=lambda case: case.name)
def test_valid_responses_are_accepted(case):
    responses = _make_responses(case)

    result = smoke.validate_responses(responses, case)

    assert result["language"] == case.expected_fields["language"]
    assert result["location"] == case.expected_fields["location"]
    assert result["summary"] == case.expected_fields["summary"]


def test_wrong_message_count_is_rejected():
    case = smoke.CASES[0]
    responses = _make_responses(case)
    responses.pop()

    with pytest.raises(smoke.SmokeError, match="expected 16 response messages"):
        smoke.validate_responses(responses, case)


def test_unexpected_message_type_is_rejected():
    case = smoke.CASES[0]
    responses = _make_responses(case)
    responses[0] = {"type": "image", "message": {}, "meta": None}

    with pytest.raises(smoke.SmokeError, match="unexpected response message type"):
        smoke.validate_responses(responses, case)


def test_missing_variable_is_rejected():
    case = smoke.CASES[0]
    responses = _make_responses(case)
    for response in responses:
        if (
            response["type"] == "variable"
            and response["message"]["variable_name"] == "source"
        ):
            response["message"]["variable_name"] = "unexpected"
            break

    with pytest.raises(smoke.SmokeError, match="missing source"):
        smoke.validate_responses(responses, case)


def test_duplicate_variable_is_rejected():
    case = smoke.CASES[0]
    responses = _make_responses(case)
    for response in responses:
        if (
            response["type"] == "variable"
            and response["message"]["variable_name"] == "language"
        ):
            response["message"]["variable_name"] = "source"
            break

    with pytest.raises(smoke.SmokeError, match="duplicate variable message: source"):
        smoke.validate_responses(responses, case)


def test_variable_without_value_is_rejected():
    case = smoke.CASES[0]
    responses = _make_responses(case)
    for response in responses:
        if (
            response["type"] == "variable"
            and response["message"]["variable_name"] == "source"
        ):
            del response["message"]["variable_value"]
            break

    with pytest.raises(smoke.SmokeError, match="variable message source has no value"):
        smoke.validate_responses(responses, case)


def test_variable_value_mismatch_is_rejected():
    case = smoke.CASES[0]
    responses = _make_responses(case, variable_overrides={"language": "en-US"})

    with pytest.raises(smoke.SmokeError, match="language"):
        smoke.validate_responses(responses, case)


def test_text_mismatch_is_rejected():
    case = smoke.CASES[0]
    responses = _make_responses(case, text="wrong text")

    with pytest.raises(smoke.SmokeError, match="text message does not match"):
        smoke.validate_responses(responses, case)


def test_json_field_mismatch_is_rejected():
    case = smoke.CASES[0]
    responses = _make_responses(case)
    for response in responses:
        if response["type"] == "json":
            response["message"]["json_object"].pop("source")
            break

    with pytest.raises(smoke.SmokeError, match="json message fields"):
        smoke.validate_responses(responses, case)


def test_json_value_mismatch_is_rejected():
    case = smoke.CASES[0]
    responses = _make_responses(case, json_overrides={"summary": "different"})

    with pytest.raises(smoke.SmokeError, match="json message summary"):
        smoke.validate_responses(responses, case)


def test_request_payload_uses_the_plugin_identity():
    case = smoke.CASES[0]

    payload = smoke._request_payload("smoke-1", case)

    assert payload == {
        "invoke_id": "smoke-1",
        "type": "tool",
        "action": "invoke_tool",
        "request": {
            "provider": "myweather",
            "tool": "weather_lookup",
            "credentials": {},
            "tool_parameters": case.tool_parameters,
        },
    }


class FakePluginRun:
    created: ClassVar[list[FakePluginRun]] = []

    def __init__(self, cli, package, *, timeout):
        self.cli = cli
        self.package = package
        self.timeout = timeout
        self.invocations = []
        self.ready = False
        self.closed = False
        FakePluginRun.created.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.closed = True

    def wait_ready(self):
        self.ready = True

    def invoke(self, invoke_id, case):
        self.invocations.append((invoke_id, case.name))
        return _make_responses(case)


def test_run_smoke_reuses_one_cli_session():
    FakePluginRun.created.clear()

    with patch.object(smoke, "_PluginRun", FakePluginRun):
        results = smoke.run_smoke("dify", Path("pkg.difypkg"), timeout=12.5)

    assert len(FakePluginRun.created) == 1
    run = FakePluginRun.created[0]
    assert (run.cli, run.package, run.timeout) == ("dify", Path("pkg.difypkg"), 12.5)
    assert run.ready
    assert run.closed
    assert run.invocations == [
        ("smoke-1", smoke.CASES[0].name),
        ("smoke-2", smoke.CASES[1].name),
        ("smoke-3", smoke.CASES[2].name),
    ]
    assert len(results) == len(smoke.CASES)
    assert [case.name for case, _ in results] == [case.name for case in smoke.CASES]


def test_main_rejects_a_missing_package(capsys):
    code = smoke.main(["does-not-exist.difypkg"])

    captured = capsys.readouterr()
    assert code == 2
    assert "package not found" in captured.err


def test_main_rejects_non_positive_timeout(tmp_path, capsys):
    package = tmp_path / "plugin.difypkg"
    package.write_bytes(b"")

    code = smoke.main([str(package), "--timeout", "0"])

    captured = capsys.readouterr()
    assert code == 2
    assert "positive number" in captured.err


def test_main_reports_a_missing_cli(tmp_path, capsys):
    package = tmp_path / "plugin.difypkg"
    package.write_bytes(b"")

    with patch.object(smoke.shutil, "which", return_value=None):
        code = smoke.main([str(package)])

    captured = capsys.readouterr()
    assert code == 2
    assert "Dify plugin CLI not found" in captured.err


def test_main_prints_results_on_success(tmp_path, capsys):
    package = tmp_path / "plugin.difypkg"
    package.write_bytes(b"")
    cli = tmp_path / "dify"
    cli.write_text("", encoding="utf-8")
    fake_results = [
        (
            case,
            {
                "language": case.expected_fields["language"],
                "location": case.expected_fields["location"],
                "summary": case.expected_fields["summary"],
            },
        )
        for case in smoke.CASES
    ]

    with patch.object(smoke, "run_smoke", return_value=fake_results) as run_smoke:
        code = smoke.main([str(package), "--cli", str(cli)])

    captured = capsys.readouterr()
    assert code == 0
    assert run_smoke.call_count == 1
    assert "package smoke test passed (3 invocations)" in captured.out
