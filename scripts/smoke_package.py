"""Smoke-test a built .difypkg through the official Dify plugin CLI.

The package is loaded with ``dify plugin run <pkg> -m stdio -r json`` and
``weather_lookup`` is invoked over the CLI's stdio JSON protocol. Each
invocation must satisfy the output contract and match the pinned expectations
in ``CASES``. The cases exercise deterministic error paths, so they need no
network access. The CLI's local runtime requires Linux (it bootstraps the
plugin virtual environment as ``.venv/bin/python``), so the script runs in
the ``Package smoke`` CI job on ubuntu-latest rather than on Windows.

Usage:
    python scripts/smoke_package.py dist/myweather-0.1.5.difypkg
"""

from __future__ import annotations

import argparse
import json
import math
import os
import queue
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Self, TextIO

PROVIDER = "myweather"
TOOL = "weather_lookup"
EXPECTED_VARIABLES = (
    "source",
    "source_display",
    "language",
    "location",
    "condition",
    "temperature",
    "temperature_unit",
    "feels_like",
    "humidity",
    "wind_speed",
    "wind_speed_unit",
    "summary",
    "open_meteo_compliance_notice",
    "rate_limit_notice",
)
EXPECTED_JSON_FIELDS = EXPECTED_VARIABLES
MAX_LOCATION_LENGTH = 200
EXPECTED_MESSAGE_COUNT = len(EXPECTED_VARIABLES) + 2
DEFAULT_TIMEOUT = 300.0
STDERR_TAIL_LINES = 40


class SmokeError(Exception):
    """The package smoke test failed."""


@dataclass(frozen=True)
class SmokeCase:
    """One invocation with its pinned expected result."""

    name: str
    tool_parameters: dict[str, Any]
    expected_fields: dict[str, Any]
    expected_text: str


def _error_fields(language: str, location: str, summary: str) -> dict[str, Any]:
    return {
        "source": "",
        "source_display": "",
        "language": language,
        "location": location,
        "condition": "",
        "temperature": None,
        "temperature_unit": "",
        "feels_like": None,
        "humidity": None,
        "wind_speed": None,
        "wind_speed_unit": "",
        "summary": summary,
        "open_meteo_compliance_notice": "",
        "rate_limit_notice": "",
    }


_OVERSIZED_LOCATION = "A" * 5000
_TRUNCATED_LOCATION = "A" * MAX_LOCATION_LENGTH
_MISSING_LOCATION_SUMMARY = "天气查询失败：Location is required."
_OVERSIZED_LOCATION_SUMMARY = (
    f"Weather lookup failed for '{_TRUNCATED_LOCATION}': "
    f"Location is too long. Use at most {MAX_LOCATION_LENGTH} characters."
)
_UNSUPPORTED_UNITS_SUMMARY = (
    "Weather lookup failed for 'London': "
    "Unsupported units 'kelvin'. Use 'metric' or 'uscs'."
)

CASES: tuple[SmokeCase, ...] = (
    SmokeCase(
        name="missing-location-zh-hans",
        tool_parameters={"location": "   ", "language": "zh-Hans"},
        expected_fields=_error_fields("zh-Hans", "", _MISSING_LOCATION_SUMMARY),
        expected_text=_MISSING_LOCATION_SUMMARY,
    ),
    SmokeCase(
        name="oversized-location",
        tool_parameters={"location": _OVERSIZED_LOCATION, "language": "en-US"},
        expected_fields=_error_fields(
            "en-US", _TRUNCATED_LOCATION, _OVERSIZED_LOCATION_SUMMARY
        ),
        expected_text=_OVERSIZED_LOCATION_SUMMARY,
    ),
    SmokeCase(
        name="unsupported-units",
        tool_parameters={"location": "London", "units": "kelvin"},
        expected_fields=_error_fields("en-US", "London", _UNSUPPORTED_UNITS_SUMMARY),
        expected_text=_UNSUPPORTED_UNITS_SUMMARY,
    ),
)


def _message_parts(response: object, index: int) -> tuple[str, dict[str, Any]]:
    if not isinstance(response, dict):
        raise SmokeError(f"response {index} is not an object")
    kind = response.get("type")
    message = response.get("message")
    if not isinstance(kind, str) or not kind:
        raise SmokeError(f"response {index} has no message type")
    if not isinstance(message, dict):
        raise SmokeError(f"response {index} ({kind}) has no message object")
    return kind, message


def validate_responses(
    responses: list[dict[str, Any]],
    case: SmokeCase,
) -> dict[str, Any]:
    """Validate one invocation's messages against the case expectations."""
    if not isinstance(responses, list) or len(responses) != EXPECTED_MESSAGE_COUNT:
        count = (
            len(responses) if isinstance(responses, list) else type(responses).__name__
        )
        raise SmokeError(
            f"expected {EXPECTED_MESSAGE_COUNT} response messages, got {count}"
        )

    texts: list[str] = []
    variables: dict[str, Any] = {}
    json_objects: list[dict[str, Any]] = []

    for index, response in enumerate(responses):
        kind, message = _message_parts(response, index)
        if kind == "text":
            value = message.get("text")
            if not isinstance(value, str):
                raise SmokeError(f"response {index} text message has no string text")
            texts.append(value)
        elif kind == "variable":
            name = message.get("variable_name")
            if not isinstance(name, str) or not name:
                raise SmokeError(f"response {index} variable message has no name")
            if name in variables:
                raise SmokeError(f"duplicate variable message: {name}")
            if "variable_value" not in message:
                raise SmokeError(f"variable message {name} has no value")
            variables[name] = message["variable_value"]
        elif kind == "json":
            json_object = message.get("json_object")
            if not isinstance(json_object, dict):
                raise SmokeError(f"response {index} json message has no object")
            json_objects.append(json_object)
        else:
            raise SmokeError(f"unexpected response message type: {kind}")

    if len(texts) != 1:
        raise SmokeError(f"expected exactly 1 text message, got {len(texts)}")
    if len(json_objects) != 1:
        raise SmokeError(f"expected exactly 1 json message, got {len(json_objects)}")

    expected_names = set(EXPECTED_VARIABLES)
    if set(variables) != expected_names:
        missing = sorted(expected_names - set(variables))
        extra = sorted(set(variables) - expected_names)
        details = []
        if missing:
            details.append(f"missing {', '.join(missing)}")
        if extra:
            details.append(f"unexpected {', '.join(extra)}")
        raise SmokeError(
            f"variable messages do not match the output contract ({'; '.join(details)})"
        )

    mismatched = [
        f"{name}={variables[name]!r} (expected {case.expected_fields[name]!r})"
        for name in EXPECTED_VARIABLES
        if variables[name] != case.expected_fields[name]
    ]
    if mismatched:
        raise SmokeError(
            "variable messages do not match the expected result: "
            + "; ".join(mismatched)
        )

    output = texts[0]
    if output != case.expected_text:
        raise SmokeError(f"text message does not match the expected text: {output!r}")

    json_object = json_objects[0]
    if set(json_object) != set(EXPECTED_JSON_FIELDS):
        raise SmokeError("json message fields do not match the output contract")
    for field in EXPECTED_VARIABLES:
        if json_object.get(field) != variables[field]:
            raise SmokeError(
                f"json message {field} does not match the variable message"
            )

    return {
        "language": variables["language"],
        "location": variables["location"],
        "summary": variables["summary"],
    }


def _request_payload(invoke_id: str, case: SmokeCase) -> dict[str, Any]:
    return {
        "invoke_id": invoke_id,
        "type": "tool",
        "action": "invoke_tool",
        "request": {
            "provider": PROVIDER,
            "tool": TOOL,
            "credentials": {},
            "tool_parameters": dict(case.tool_parameters),
        },
    }


class _PluginRun:
    """A ``dify plugin run`` process driven over the stdio JSON protocol."""

    def __init__(self, cli: str, package: Path, *, timeout: float) -> None:
        self._timeout = timeout
        self._deadline = time.monotonic() + timeout
        popen_kwargs: dict[str, Any] = {}
        if os.name == "posix":
            popen_kwargs["start_new_session"] = True
        try:
            self._proc = subprocess.Popen(
                [cli, "plugin", "run", str(package), "-m", "stdio", "-r", "json"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                **popen_kwargs,
            )
        except OSError as exc:
            raise SmokeError(f"could not start the Dify plugin CLI: {exc}") from exc
        self._events: queue.Queue[tuple[str, str | None]] = queue.Queue()
        self._stderr_tail: deque[str] = deque(maxlen=STDERR_TAIL_LINES)
        self._stdout_tail: deque[str] = deque(maxlen=STDERR_TAIL_LINES)
        self._closed_streams = 0
        stdout = self._proc.stdout
        stderr = self._proc.stderr
        assert stdout is not None
        assert stderr is not None
        threading.Thread(
            target=self._pump, args=(stdout, "stdout"), daemon=True
        ).start()
        threading.Thread(
            target=self._pump, args=(stderr, "stderr"), daemon=True
        ).start()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def _pump(self, stream: TextIO, label: str) -> None:
        try:
            for line in stream:
                self._events.put((label, line.rstrip("\r\n")))
        finally:
            self._events.put((label, None))

    def _diagnostics(self) -> str:
        returncode = self._proc.poll()
        state = "running" if returncode is None else f"exited with code {returncode}"
        lines = list(self._stderr_tail)
        lines.extend(f"[stdout] {line}" for line in self._stdout_tail)
        if not lines:
            return f"CLI {state}; no output captured"
        return f"CLI {state}; output tail:\n" + "\n".join(lines)

    def _error(self, message: str) -> SmokeError:
        return SmokeError(f"{message}\n{self._diagnostics()}")

    @staticmethod
    def _error_text(event: dict[str, Any]) -> str:
        response = event.get("response")
        if isinstance(response, dict) and "error" in response:
            return str(response["error"])
        return repr(response)

    def _next_event(self) -> dict[str, Any]:
        exited_at: float | None = None
        while True:
            remaining = self._deadline - time.monotonic()
            if remaining <= 0:
                raise self._error(
                    f"timed out after {self._timeout:g}s waiting for the plugin CLI"
                )
            try:
                label, line = self._events.get(timeout=min(remaining, 0.2))
            except queue.Empty:
                if self._proc.poll() is not None:
                    if exited_at is None:
                        exited_at = time.monotonic()
                    elif time.monotonic() - exited_at >= 1.0:
                        raise self._error(
                            "the plugin CLI exited with code "
                            f"{self._proc.returncode} before responding"
                        ) from None
                continue
            if line is None:
                self._closed_streams += 1
                if self._closed_streams >= 2:
                    raise self._error(
                        "the plugin CLI closed its output before responding"
                    )
                continue
            if label == "stderr":
                self._stderr_tail.append(line)
                continue
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                self._stdout_tail.append(line)
                continue
            if not isinstance(event, dict):
                self._stdout_tail.append(line)
                continue
            return event

    def wait_ready(self) -> None:
        while True:
            event = self._next_event()
            kind = event.get("type")
            if kind == "plugin_ready":
                return
            if kind == "error":
                raise self._error(
                    f"the plugin CLI failed to start: {self._error_text(event)}"
                )
            if kind == "info":
                continue
            raise self._error(f"unexpected event before plugin_ready: {event!r}")

    def invoke(self, invoke_id: str, case: SmokeCase) -> list[dict[str, Any]]:
        payload = _request_payload(invoke_id, case)
        stdin = self._proc.stdin
        if stdin is None:
            raise self._error("the plugin CLI has no stdin pipe")
        try:
            stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            stdin.flush()
        except OSError as exc:
            raise self._error(f"could not send invocation {invoke_id}: {exc}") from exc

        responses: list[dict[str, Any]] = []
        while True:
            event = self._next_event()
            kind = event.get("type")
            if kind == "info":
                continue
            if kind == "error":
                raise self._error(
                    f"the plugin CLI reported an error: {self._error_text(event)}"
                )
            if kind not in ("plugin_response", "plugin_invoke_end"):
                raise self._error(f"unexpected plugin CLI event: {event!r}")
            event_id = event.get("invoke_id")
            if event_id != invoke_id:
                raise self._error(
                    f"received {kind} for unexpected invocation {event_id!r}"
                )
            if kind == "plugin_invoke_end":
                return responses
            response = event.get("response")
            if not isinstance(response, dict):
                raise self._error(
                    f"plugin_response has no object response: {response!r}"
                )
            responses.append(response)

    def _stop(self, *, force: bool = False) -> None:
        if os.name == "posix":
            signum = signal.SIGKILL if force else signal.SIGTERM
            try:
                os.killpg(self._proc.pid, signum)
            except ProcessLookupError:
                pass
            return
        if force:
            self._proc.kill()
        else:
            self._proc.terminate()

    def close(self) -> None:
        proc = self._proc
        if proc.stdin is not None:
            try:
                proc.stdin.close()
            except OSError:
                pass
        if proc.poll() is not None:
            return
        self._stop()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self._stop(force=True)
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass


def run_smoke(
    cli: str,
    package: Path,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    cases: Sequence[SmokeCase] = CASES,
) -> list[tuple[SmokeCase, dict[str, Any]]]:
    """Load the package and validate every smoke case in one CLI session."""
    results: list[tuple[SmokeCase, dict[str, Any]]] = []
    with _PluginRun(cli, package, timeout=timeout) as run:
        run.wait_ready()
        for index, case in enumerate(cases, start=1):
            try:
                responses = run.invoke(f"smoke-{index}", case)
                result = validate_responses(responses, case)
            except SmokeError as exc:
                raise SmokeError(f"{case.name}: {exc}") from exc
            results.append((case, result))
    return results


def _shorten(value: str, limit: int = 40) -> str:
    return value if len(value) <= limit else value[: limit - 3] + "..."


def main(argv: list[str] | None = None) -> int:
    description = (__doc__ or "Smoke-test a built .difypkg.").splitlines()[0]
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("package", type=Path, help="the built .difypkg to test")
    parser.add_argument(
        "--cli",
        help="path to the Dify plugin CLI (default: dify on PATH)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help=f"total timeout in seconds (default: {DEFAULT_TIMEOUT:g})",
    )
    args = parser.parse_args(argv)

    if not args.package.is_file():
        print(f"package not found: {args.package}", file=sys.stderr)
        return 2
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        print("--timeout must be a positive number", file=sys.stderr)
        return 2

    cli = args.cli or shutil.which("dify")
    if not cli:
        print(
            "Dify plugin CLI not found on PATH; install it or pass --cli",
            file=sys.stderr,
        )
        return 2
    resolved_cli = shutil.which(cli) or cli
    if not Path(resolved_cli).is_file():
        print(f"Dify plugin CLI not found: {cli}", file=sys.stderr)
        return 2

    try:
        results = run_smoke(resolved_cli, args.package, timeout=args.timeout)
    except SmokeError as exc:
        print(f"package smoke test failed: {exc}", file=sys.stderr)
        return 1

    for case, result in results:
        location = result["location"] or "<empty>"
        print(
            f"  {case.name}: language={result['language']} "
            f"location={_shorten(location)!r} "
            f"summary_chars={len(result['summary'])}"
        )
    print(f"package smoke test passed ({len(results)} invocations)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
