"""One research decision using verified local inputs. See SOURCE.md."""

from datetime import date, datetime
from itertools import pairwise
from zoneinfo import ZoneInfo

PRODUCTS = (
    "SHFE.rb",
    "SHFE.cu",
    "SHFE.au",
    "SHFE.ag",
    "SHFE.al",
    "SHFE.zn",
    "DCE.i",
    "DCE.m",
    "DCE.y",
    "DCE.p",
    "CZCE.MA",
    "CZCE.TA",
)


def decision_window(calendar, as_of):
    """Use the following calendar session solely to establish a completed week."""
    if not isinstance(as_of, datetime) or as_of.utcoffset() is None:
        raise ValueError("Supply an offset-aware decision time.")
    day = as_of.astimezone(ZoneInfo("Asia/Shanghai")).date()
    sessions = tuple(calendar)
    if any(type(d) is not date for d in sessions) or any(a >= b for a, b in pairwise(sessions)):
        raise ValueError("Use strictly increasing exchange session dates.")
    if day not in sessions or day == sessions[-1]:
        raise ValueError("Need the decision session and the following calendar session.")
    end = sessions.index(day) + 1
    if day.isocalendar()[:2] == sessions[end].isocalendar()[:2]:
        raise ValueError("The requested session is not the last of the week.")
    if end < 253:
        raise ValueError("Need at least 253 sessions through the requested date.")
    return sessions[end - 253 : end]


def weekly_selection(*, calendar, as_of, markets, contract_products):
    """Return one Alpha portfolio and its physical evidence. No execution or I/O."""
    sessions = decision_window(calendar, as_of)
    if set(markets) != set(PRODUCTS):
        raise ValueError("Supply market evidence for the twelve declared products.")

    from joseph_alpha.components import EqualWeight, Momentum
    from joseph_alpha.multifactor import Carry, LongShort, MeanFactorRank, Skew
    from joseph_dal.ranked_futures import far_leg, point_in_time_window

    columns = {name: {} for name in ("long_mom", "short_mom", "carry", "skew")}
    evidence = {}
    for product in PRODUCTS:
        key = product + "%1"
        result = point_in_time_window(
            sessions,
            markets[product],
            rank=1,
            rule="ratio",
            contract_products=contract_products,
            open_interest_min_days=15,
        )
        near = result.window.decisions[-1]
        if near.product != product or result.available_after > as_of:
            raise ValueError(f"Wrong product or unavailable window for {product}.")
        far = far_leg(near, target_days=365, tolerance_days=90, min_gap_days=60)
        closes = [row[3] for row in result.window.values]
        columns["long_mom"][key] = Momentum(230).compute(closes[-231:])
        columns["short_mom"][key] = Momentum(20).compute(closes[-21:])
        columns["carry"][key] = (
            None if far is None else Carry().compute((near.bar.close, far.close))
        )
        columns["skew"][key] = Skew(252).compute(closes)
        evidence[key] = (result, far)

    signal = MeanFactorRank(invert=["skew"]).generate(columns, as_of=as_of, source="score")
    pool = sorted(evidence, key=lambda key: evidence[key][0].physical_bar.symbol)
    snapshot = LongShort(min_valid=10, per_side=5).publish(
        signal,
        universe=pool,
        strategy_id="decision",
        as_of=as_of,
    )
    portfolio = EqualWeight(gross=1.0).compose(
        {"decision": snapshot},
        universe=pool,
        as_of=as_of,
    )
    return portfolio, evidence
