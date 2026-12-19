"""The hold-every-scored-fund benchmark plugin for the China ETF composed Batch."""

import importlib.util
import inspect
from datetime import UTC, datetime
from pathlib import Path

import pytest

pytest.importorskip("joseph_alpha")

from joseph_alpha.components import TopK
from joseph_alpha.signals import SignalValue

SOURCE = Path(__file__).resolve().parents[1] / "src/joseph_pilot/strategies/china_rotation"


@pytest.fixture(scope="module")
def plugin():
    spec = importlib.util.spec_from_file_location(
        "china_rotation_eligible_universe", SOURCE / "eligible_universe.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_registers_one_strategy_class(plugin):
    assert plugin.STRATEGIES == {"EligibleUniverse": plugin.EligibleUniverse}
    assert isinstance(plugin.EligibleUniverse, type)


def test_constructor_and_publish_match_the_topk_contract(plugin):
    strategy = plugin.EligibleUniverse("trend", 5)
    assert (strategy.factor, strategy.rebalance_interval) == ("trend", 5)
    ours = inspect.signature(plugin.EligibleUniverse.publish).parameters
    theirs = inspect.signature(TopK.publish).parameters
    assert [(name, p.kind) for name, p in ours.items()] == [
        (name, p.kind) for name, p in theirs.items()
    ]
    assert list(inspect.signature(plugin.EligibleUniverse).parameters) == [
        "factor",
        "rebalance_interval",
    ]


@pytest.mark.parametrize(
    "factor,interval", [("", 5), ("trend", 0), ("trend", True), ("trend", 2.5)]
)
def test_constructor_rejects_invalid_bindings(plugin, factor, interval):
    with pytest.raises(ValueError):
        plugin.EligibleUniverse(factor, interval)


def test_selects_every_scored_instrument_in_declared_order(plugin):
    strategy = plugin.EligibleUniverse("trend", 5)
    scores = {"SSE.512100": -0.2, "SSE.510300": 0.0, "SSE.510050": 0.3, "OTHER": 9.0}
    universe = ["SSE.510300", "SSE.512100", "SSE.510500", "SSE.510050"]
    assert strategy.select(scores, granularity="asset", universe=universe) == [
        "SSE.510300",
        "SSE.512100",
        "SSE.510050",
    ]
    assert strategy.select({}, granularity="asset", universe=universe) == []
    assert strategy.select({"SSE.510500": -1.0}, granularity="asset", universe=universe) == [
        "SSE.510500"
    ]
    assert strategy.select({"SSE.510050": 0.1}, granularity="asset", universe=["SSE.510050"]) == [
        "SSE.510050"
    ]


def test_publishes_long_intents_with_constant_strength(plugin):
    strategy = plugin.EligibleUniverse("trend", 5)
    as_of = datetime(2014, 12, 31, 15, 0, tzinfo=UTC)
    signal = SignalValue(
        {"SSE.510050": 0.4, "SSE.510300": -0.1, "SSE.510500": 0.0}, as_of, "trend", "ratio"
    )
    snapshot = strategy.publish(
        signal,
        universe=["SSE.510300", "SSE.510050", "SSE.510500"],
        strategy_id="Equal_weight",
        granularity="asset",
    )
    assert (snapshot.source, snapshot.as_of) == ("Equal_weight", as_of)
    assert [(i.asset, i.rank, i.direction, i.strength, i.as_of) for i in snapshot.intents] == [
        ("SSE.510300", 1, 1, plugin.STRENGTH, as_of),
        ("SSE.510050", 2, 1, plugin.STRENGTH, as_of),
        ("SSE.510500", 3, 1, plugin.STRENGTH, as_of),
    ]
    empty = strategy.publish(
        SignalValue({}, as_of, "trend", "ratio"),
        universe=["SSE.510050"],
        strategy_id="Equal_weight",
        granularity="asset",
    )
    assert empty.intents == ()
    single = strategy.publish(
        signal, universe=["SSE.510050"], strategy_id="SSE.510050", granularity="asset"
    )
    assert [i.asset for i in single.intents] == ["SSE.510050"]


def test_rejects_foreign_sources_and_invalid_inputs(plugin):
    strategy = plugin.EligibleUniverse("trend", 5)
    as_of = datetime(2014, 12, 31, 15, 0, tzinfo=UTC)
    with pytest.raises(ValueError, match="signal source"):
        strategy.publish(
            SignalValue({"SSE.510050": 0.1}, as_of, "risk", "ratio"),
            universe=["SSE.510050"],
            strategy_id="x",
        )
    with pytest.raises(ValueError, match="strategy_id"):
        strategy.publish(
            SignalValue({"SSE.510050": 0.1}, as_of, "trend", "ratio"),
            universe=["SSE.510050"],
            strategy_id=" ",
        )
    with pytest.raises(ValueError, match="declared universe"):
        strategy.select({"SSE.510050": 0.1})
    with pytest.raises(ValueError, match="finite"):
        strategy.select({"SSE.510050": float("nan")}, granularity="asset", universe=["SSE.510050"])
    with pytest.raises(ValueError, match="unique"):
        strategy.select(
            {"SSE.510050": 0.1}, granularity="asset", universe=["SSE.510050", "SSE.510050"]
        )
    with pytest.raises(TypeError):
        strategy.select([("SSE.510050", 0.1)], granularity="asset", universe=["SSE.510050"])
