# GitHub Actions Log Parser CLI

Python CLI for parsing GitHub Actions run logs into a structured JSON failure summary.

Built for the WorkProtocol job:

https://workprotocol.ai/jobs/f82a9ca9-4b7f-4bdf-91c1-b5ae0516b4eb

## Features

- Accepts a GitHub Actions run URL.
- Downloads the run log archive through the GitHub REST API.
- Extracts the failing step name, error message, stack trace excerpt, failure type, and suggested fix category.
- Handles pytest/Jest test failures, TypeScript build errors, and common linting errors.
- Uses only the Python standard library.
- Includes unit tests with mocked GitHub API responses.

## Installation

```bash
python -m pip install .
```

For private repositories or rate-limit relief, set a GitHub token:

```bash
set GITHUB_TOKEN=ghp_xxx
```

## Usage

```bash
gha-log-parser https://github.com/example/project/actions/runs/123456789
```

Equivalent module invocation:

```bash
python -m gha_log_parser.cli https://github.com/example/project/actions/runs/123456789
```

## Example Output

```json
{
  "confidence": 0.94,
  "error_message": "src/index.ts(4,10): error TS2305: Module has no exported member",
  "failing_step_name": "npm run build",
  "failure_type": "build",
  "source_log": "2_build.txt",
  "stack_trace": [
    "##[group]Run npm run build",
    "src/index.ts(4,10): error TS2305: Module has no exported member"
  ],
  "suggested_fix_category": "typescript-build"
}
```

## Failure Categories

| Failure type | Suggested fix category | Examples |
| --- | --- | --- |
| `test` | `test-failure` | pytest failures, Jest failures, assertion errors |
| `build` | `typescript-build` | `error TS2305`, `TS2322`, compilation output |
| `lint` | `linting` | ESLint, Pylint, Ruff, Flake8 |
| `unknown` | `unknown` | generic `##[error]`, traceback, command failure |

## Tests

```bash
python -m unittest discover -s tests -v
```

## Pylint

The code is typed and stdlib-only. To run the requested pylint gate locally:

```bash
python -m pip install pylint
pylint gha_log_parser
```
