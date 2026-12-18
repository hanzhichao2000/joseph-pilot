"""Admission rules for guided dataset symbols."""

from collections.abc import Mapping, Sequence

from joseph_api.symbol_utils import (
    Exchange,
    parse_internal_symbol,
    validate_symbol_contract,
)


def validate_symbol(symbol: str) -> str:
    try:
        if any(ch.isspace() for ch in symbol):
            raise ValueError
        validate_symbol_contract(symbol)
        exchange, suffix = parse_internal_symbol(symbol)
        if exchange == Exchange.UNKNOWN or not suffix.strip():
            raise ValueError
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Invalid symbol: {symbol}") from exc
    return symbol


def validate_universe(
    symbols: Sequence[str], roles: Mapping[str, str] | None = None, *,
    pool: Mapping[str, str], complete: bool = False,
) -> None:
    seen = set()
    for symbol in symbols:
        validate_symbol(symbol)
        if symbol in seen:
            raise ValueError(f"Duplicate symbol: {symbol}")
        if symbol not in pool:
            raise ValueError(f"Symbol outside dataset: {symbol}")
        seen.add(symbol)
    for symbol in (roles or {}).values():
        if symbol not in seen:
            raise ValueError(f"Role symbol outside universe: {symbol}")
    if complete and seen != set(pool):
        raise ValueError(f"Missing dataset symbols: {', '.join(sorted(set(pool) - seen))}")
