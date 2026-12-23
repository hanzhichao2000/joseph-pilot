"""The standard score-bound benchmark used by the China ETF Batch lesson."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

components = pytest.importorskip("joseph_alpha.components")
if not hasattr(components, "SelectAll"):
    pytest.skip("SelectAll requires a compatible Alpha build", allow_module_level=True)
from joseph_alpha.signals import SignalValue

SelectAll = components.SelectAll
POOL = ["SSE.510050", "SSE.510300", "SSE.510500", "SSE.512100"]
WHEN = datetime(2014, 12, 31, 15, tzinfo=UTC)
CONFIG = Path(__file__).resolve().parents[1] / "notebooks/dual-momentum/china-etf/batch.yaml"


def score(values, source="trend"):
    return SignalValue(values, WHEN, source, "ratio")


def publish(strategy, signal, universe, strategy_id="Equal_weight"):
    return strategy.publish(signal, universe=universe, strategy_id=strategy_id, granularity="asset")


def test_score_bound_select_all_keeps_order_zero_negative_and_subset():
    strategy = SelectAll("trend", 5)
    signal = score({POOL[0]: 0.3, POOL[1]: 0.0, POOL[3]: -0.2, "OTHER": 9.0})
    order = [POOL[1], POOL[3], POOL[2], POOL[0]]
    snapshot = publish(strategy, signal, order)
    assert (snapshot.source, snapshot.as_of) == ("Equal_weight", WHEN)
    assert [(i.asset, i.rank, i.direction, i.strength) for i in snapshot.intents] == [
        (POOL[1], 1, 1, 1.0),
        (POOL[3], 2, 1, 1.0),
        (POOL[0], 3, 1, 1.0),
    ]
    assert publish(strategy, signal, [POOL[0]]).intents[0].asset == POOL[0]
    assert publish(strategy, score({}), POOL).intents == ()
    assert publish(strategy, signal, []).intents == ()


@pytest.mark.parametrize(
    "factor,interval", [("", 5), ("trend", 0), ("trend", True), ("trend", 2.5)]
)
def test_rejects_invalid_bindings(factor, interval):
    with pytest.raises(ValueError):
        SelectAll(factor, interval)


def test_rejects_invalid_score_and_published_scope():
    strategy = SelectAll("trend", 5)
    with pytest.raises(ValueError, match="source"):
        publish(strategy, score({POOL[0]: 0.1}, "risk"), POOL)
    with pytest.raises(ValueError):
        publish(strategy, None, POOL)
    with pytest.raises(ValueError):
        publish(strategy, score({POOL[0]: 0.1}), POOL, " ")
    with pytest.raises(ValueError, match="unique"):
        publish(strategy, score({POOL[0]: 0.1}), [POOL[0], POOL[0]])
    with pytest.raises(ValueError, match="finite"):
        score({POOL[0]: float("nan")})
    with pytest.raises(TypeError):
        score([(POOL[0], 0.1)])
    with pytest.raises(ValueError, match="granularity"):
        strategy.publish(score({}), universe=POOL, strategy_id="x", granularity="contract")


def test_config_inherits_complete_scope_and_rejects_explicit_empty_scope(monkeypatch):
    module = pytest.importorskip("joseph_mini.batch_config")
    import joseph_dal_cnequity

    # Upstream cnequity still lists unbound cnequity_futures in DAL_PROVIDERS with the
    # retired futures_bars capability (no canonical replacement in DAL), which Mini's
    # plugin_declarations rejects even though this config uses only spot-bar and
    # trading-calendar. Filter it here until the joseph-dal declaration fix lands.
    monkeypatch.setattr(
        joseph_dal_cnequity,
        "DAL_PROVIDERS",
        {
            name: provider
            for name, provider in joseph_dal_cnequity.DAL_PROVIDERS.items()
            if name != "cnequity_futures"
        },
    )
    data = yaml.safe_load(CONFIG.read_text())
    # The notebook binds these paths before validation. This test never opens the files.
    dal = data["dal"]
    with pytest.raises(ValueError, match="pinned spot-bar"):
        module.validate_batch_config(data)
    dal["revisions"] = {name: [name] for name in dal["sources"]}
    dal["expected_records"] = {name: f"expected/{name}.json" for name in dal["sources"]}
    config = module.validate_batch_config(data)
    for component in [*config.factors, *config.signal_generators, *config.strategies[:4]]:
        assert component.instruments == POOL
    assert [strategy.instruments for strategy in config.strategies[4:]] == [
        [symbol] for symbol in POOL
    ]
    assert all(rule.signals == ["score"] for rule in config.strategies)
    data["strategies"][0]["instruments"] = []
    with pytest.raises(ValueError):
        module.validate_batch_config(data)
