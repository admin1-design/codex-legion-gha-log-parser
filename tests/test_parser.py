from __future__ import annotations

import io
import json
import unittest
import zipfile
from unittest.mock import patch

from gha_log_parser.parser import (
    analyze_archive,
    analyze_logs,
    build_logs_api_url,
    download_log_archive,
    parse_run_url,
)


def zipped_logs(entries: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, text in entries.items():
            archive.writestr(name, text)
    return buffer.getvalue()


class FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self) -> bytes:
        return self.payload


class ParserTests(unittest.TestCase):
    def test_parse_run_url(self) -> None:
        owner, repo, run_id = parse_run_url(
            "https://github.com/example/project/actions/runs/123456?check_suite_focus=true"
        )

        self.assertEqual((owner, repo, run_id), ("example", "project", "123456"))
        self.assertEqual(
            build_logs_api_url("https://github.com/example/project/actions/runs/123"),
            "https://api.github.com/repos/example/project/actions/runs/123/logs",
        )

    def test_rejects_non_run_url(self) -> None:
        with self.assertRaises(ValueError):
            parse_run_url("https://github.com/example/project/pulls/1")

    def test_extracts_pytest_failure(self) -> None:
        summary = analyze_logs(
            [
                (
                    "3_test.txt",
                    "\n".join(
                        [
                            "##[group]Run pytest",
                            "tests/test_app.py::test_login FAILED",
                            "E   AssertionError: expected 200, got 500",
                        ]
                    ),
                )
            ]
        )

        self.assertEqual(summary.failing_step_name, "pytest")
        self.assertEqual(summary.failure_type, "test")
        self.assertEqual(summary.suggested_fix_category, "test-failure")
        self.assertIn("FAILED", summary.error_message)

    def test_extracts_typescript_build_error(self) -> None:
        summary = analyze_archive(
            zipped_logs(
                {
                    "2_build.txt": "\n".join(
                        [
                            "##[group]Run npm run build",
                            "src/index.ts(4,10): error TS2305: Module has no exported member",
                        ]
                    )
                }
            )
        )

        self.assertEqual(summary.failing_step_name, "npm run build")
        self.assertEqual(summary.failure_type, "build")
        self.assertEqual(summary.suggested_fix_category, "typescript-build")
        self.assertIn("TS2305", summary.error_message)

    def test_extracts_lint_error(self) -> None:
        summary = analyze_archive(
            zipped_logs(
                {
                    "lint.txt": "\n".join(
                        [
                            "##[group]Run npm run lint",
                            "error  'unused' is assigned a value but never used  no-unused-vars",
                        ]
                    )
                }
            )
        )

        self.assertEqual(summary.failing_step_name, "npm run lint")
        self.assertEqual(summary.failure_type, "lint")
        self.assertEqual(summary.suggested_fix_category, "linting")

    def test_outputs_json_summary(self) -> None:
        summary = analyze_logs([("job.txt", "##[error]Error: command failed")])
        payload = json.loads(summary.to_json())

        self.assertEqual(payload["error_message"], "Error: command failed")
        self.assertEqual(payload["suggested_fix_category"], "unknown")
        self.assertEqual(payload["source_log"], "job.txt")

    def test_download_uses_github_logs_endpoint(self) -> None:
        archive = zipped_logs({"test.txt": "##[error]boom"})

        with patch(
            "gha_log_parser.parser.request.urlopen",
            return_value=FakeResponse(archive),
        ) as urlopen:
            payload = download_log_archive(
                "https://github.com/example/project/actions/runs/999",
                token="token-123",
            )

        self.assertEqual(payload, archive)
        request_obj = urlopen.call_args.args[0]
        self.assertEqual(
            request_obj.full_url,
            "https://api.github.com/repos/example/project/actions/runs/999/logs",
        )
        self.assertEqual(request_obj.headers["Authorization"], "Bearer token-123")


if __name__ == "__main__":
    unittest.main()
