# Arelle contributor instructions

## Testing

Run the existing offline checks from the repository root:

- uv run --no-sync python -m pytest -q
- uv run --no-sync ruff check src tests examples
- uv run --no-sync ruff format --check src tests examples
- uv run --no-sync python -m mypy src

Tests live in tests/ and use pytest. See the README's Verification section for coverage and execution limits.
