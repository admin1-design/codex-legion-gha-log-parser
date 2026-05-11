"""Parse GitHub Actions logs into structured failure summaries."""

from __future__ import annotations

import io
import json
import re
import zipfile
from dataclasses import asdict, dataclass
from typing import Iterable
from urllib import request


RUN_URL_RE = re.compile(
    r"https?://github\.com/(?P<owner>[^/\s]+)/(?P<repo>[^/\s]+)/actions/runs/"
    r"(?P<run_id>\d+)"
)

ERROR_PATTERNS = (
    (
        "test",
        "pytest",
        re.compile(r"(::.*\bFAILED\b|\bFAILED\b.*::|AssertionError|^E\s+)", re.I),
    ),
    ("test", "jest", re.compile(r"(\bFAIL\b|expect\(.*\)|Jest)", re.I)),
    ("build", "typescript", re.compile(r"(error TS\d+|TS\d+:)", re.I)),
    (
        "lint",
        "lint",
        re.compile(r"(eslint|pylint|ruff|flake8|lint failed|no-unused-vars)", re.I),
    ),
    ("unknown", "error", re.compile(r"(##\[error\]|Traceback|Error:)", re.I)),
)

CATEGORY_BY_FAILURE_TYPE = {
    "test": "test-failure",
    "build": "typescript-build",
    "lint": "linting",
    "unknown": "unknown",
}


@dataclass(frozen=True)
class FailureSummary:
    """Structured summary for the most relevant CI failure."""

    failing_step_name: str
    error_message: str
    stack_trace: list[str]
    suggested_fix_category: str
    failure_type: str
    source_log: str
    confidence: float

    def to_json(self) -> str:
        """Return a stable JSON representation."""

        return json.dumps(asdict(self), indent=2, sort_keys=True)


def parse_run_url(run_url: str) -> tuple[str, str, str]:
    """Extract owner, repo, and run id from a GitHub Actions run URL."""

    match = RUN_URL_RE.search(run_url.strip())
    if match is None:
        raise ValueError("Expected a GitHub Actions run URL")

    return match.group("owner"), match.group("repo"), match.group("run_id")


def build_logs_api_url(run_url: str) -> str:
    """Build the GitHub REST API URL for a run log archive."""

    owner, repo, run_id = parse_run_url(run_url)
    return f"https://api.github.com/repos/{owner}/{repo}/actions/runs/{run_id}/logs"


def download_log_archive(run_url: str, token: str | None = None) -> bytes:
    """Download the GitHub Actions log archive for a run URL."""

    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "gha-log-parser/0.1.0",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    http_request = request.Request(build_logs_api_url(run_url), headers=headers)
    with request.urlopen(http_request, timeout=30) as response:
        return response.read()


def iter_log_files(archive_bytes: bytes) -> list[tuple[str, str]]:
    """Return text files from a GitHub Actions log zip archive."""

    files: list[tuple[str, str]] = []
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        for member in archive.infolist():
            if member.is_dir():
                continue
            with archive.open(member) as handle:
                text = handle.read().decode("utf-8", errors="replace")
            files.append((member.filename, text))
    return files


def analyze_logs(log_files: Iterable[tuple[str, str]]) -> FailureSummary:
    """Analyze log text and return the strongest failure summary."""

    candidates = []
    for file_name, log_text in log_files:
        lines = log_text.splitlines()
        for line_number, line in enumerate(lines):
            for failure_type, subtype, pattern in ERROR_PATTERNS:
                if not pattern.search(line):
                    continue
                confidence = _confidence_for_match(failure_type, subtype, line)
                candidates.append(
                    _build_summary(
                        file_name=file_name,
                        lines=lines,
                        line_number=line_number,
                        failure_type=failure_type,
                        confidence=confidence,
                    )
                )

    if not candidates:
        return FailureSummary(
            failing_step_name="unknown",
            error_message="No failure marker found in logs",
            stack_trace=[],
            suggested_fix_category="unknown",
            failure_type="unknown",
            source_log="",
            confidence=0.0,
        )

    return max(candidates, key=lambda summary: summary.confidence)


def analyze_archive(archive_bytes: bytes) -> FailureSummary:
    """Analyze a GitHub Actions log archive."""

    return analyze_logs(iter_log_files(archive_bytes))


def analyze_run(run_url: str, token: str | None = None) -> FailureSummary:
    """Download and analyze a GitHub Actions run log archive."""

    return analyze_archive(download_log_archive(run_url, token=token))


def _confidence_for_match(failure_type: str, subtype: str, line: str) -> float:
    confidence = {
        "test": 0.82,
        "build": 0.9,
        "lint": 0.86,
        "unknown": 0.55,
    }[failure_type]
    if "##[error]" in line:
        confidence += 0.08
    if subtype in {"pytest", "typescript", "lint"}:
        confidence += 0.04
    return min(confidence, 0.98)


def _build_summary(
    *,
    file_name: str,
    lines: list[str],
    line_number: int,
    failure_type: str,
    confidence: float,
) -> FailureSummary:
    step_name = _infer_step_name(file_name, lines, line_number)
    stack_trace = _extract_stack_trace(lines, line_number)
    message = _clean_error_message(lines[line_number])

    return FailureSummary(
        failing_step_name=step_name,
        error_message=message,
        stack_trace=stack_trace,
        suggested_fix_category=CATEGORY_BY_FAILURE_TYPE[failure_type],
        failure_type=failure_type,
        source_log=file_name,
        confidence=round(confidence, 2),
    )


def _infer_step_name(file_name: str, lines: list[str], line_number: int) -> str:
    for idx in range(line_number, max(-1, line_number - 30), -1):
        line = lines[idx].strip()
        if line.startswith("##[group]Run "):
            return line.replace("##[group]Run ", "", 1).strip()
        if line.startswith("Run "):
            return line.replace("Run ", "", 1).strip()

    stem = file_name.rsplit("/", maxsplit=1)[-1].rsplit(".", maxsplit=1)[0]
    return re.sub(r"^\d+[_\-\s]*", "", stem).strip() or "unknown"


def _extract_stack_trace(lines: list[str], line_number: int) -> list[str]:
    start = max(0, line_number - 8)
    end = min(len(lines), line_number + 18)
    excerpt = [line.rstrip() for line in lines[start:end]]
    return [line for line in excerpt if line.strip()]


def _clean_error_message(line: str) -> str:
    message = line.strip()
    message = message.replace("##[error]", "").strip()
    message = re.sub(r"^\d{4}-\d{2}-\d{2}T[^ ]+\s+", "", message)
    return message or "Unknown error"
