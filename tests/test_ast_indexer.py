"""Unit tests for Python AST symbol and call-graph extraction."""

from __future__ import annotations

import pytest

from repoguard.domain.exceptions import RepoIndexError
from repoguard.infrastructure.ast_indexer import extract_python_file


def test_extract_python_file_captures_symbols_and_call_edges() -> None:
    source = """
class PaymentGateway:
    def charge(self, amount: int) -> bool:
        return validate_amount(amount)

def validate_amount(amount: int) -> bool:
    return amount > 0
"""
    symbols, edges = extract_python_file("payments/gateway.py", source)
    names = {s.name for s in symbols}
    assert {"PaymentGateway", "charge", "validate_amount"} <= names
    callees = {e.callee_name for e in edges}
    assert "validate_amount" in callees


def test_extract_python_file_raises_on_syntax_error() -> None:
    with pytest.raises(RepoIndexError):
        extract_python_file("broken.py", "def bad(: pass")
