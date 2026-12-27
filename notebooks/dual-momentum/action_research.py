"""Explicit, low-quality corporate-action research inputs; never publication facts."""

import json
import math
from bisect import bisect_right
from hashlib import sha256


def derive(rows, *, tolerance, input_digest, sessions):
    """Derive cash candidates from adjacent valid sessions; split days are ambiguous."""
    if not math.isfinite(tolerance) or tolerance < 0 or not input_digest:
        raise ValueError("tolerance and input digest required")
    sessions = list(sessions)
    if not sessions or sessions != sorted(set(sessions)):
        raise ValueError("sessions must be nonempty, sorted and unique")
    session_index = {day: index for index, day in enumerate(sessions)}
    candidates, warnings = [], ["WARNING: derived events have low quality and simulated time"]
    previous_by_symbol = {}
    for row in rows:
        symbol, day = row["symbol"], row["date"]
        previous = previous_by_symbol.get(symbol)
        close, adjusted = row.get("close"), row.get("adjusted_close")
        if close is None or adjusted is None:
            warnings.append(f"{symbol} {day}: missing price")
            previous_by_symbol.pop(symbol, None)
            continue
        if not all(math.isfinite(x) and x > 0 for x in (close, adjusted)):
            raise ValueError("invalid price")
        if day not in session_index:
            raise ValueError("date outside calendar")
        if previous and previous["symbol"] == symbol:
            if day <= previous["date"]:
                raise ValueError("dates must be strictly increasing")
            if session_index[day] != session_index[previous["date"]] + 1:
                warnings.append(f"{symbol} {day}: missing adjacent session")
                previous_by_symbol[symbol] = row
                continue
            split = row.get("conversion_ratio", 1)
            if not math.isfinite(split) or split <= 0:
                raise ValueError("invalid split")
            if split != 1:
                warnings.append(f"{symbol} {day}: split makes cash derivation ambiguous")
            else:
                amount = previous["close"] * adjusted / previous["adjusted_close"] - close
                if amount < -tolerance:
                    warnings.append(f"{symbol} {day}: negative derived cash")
                elif amount > tolerance:
                    key = [symbol, day, "cash"]
                    candidates.append(
                        {
                            "symbol": symbol,
                            "ex_date": day,
                            "cash_dividend": amount,
                            "event_id": sha256(json.dumps(key).encode()).hexdigest(),
                            "quality": "low",
                            "derived": True,
                            "input_digest": input_digest,
                            "algorithm": "total-return-v1",
                            "tolerance": tolerance,
                            "source": "research-derived",
                            "time_semantics": "simulated; publication time unknown",
                        }
                    )
        previous_by_symbol[symbol] = row
    return candidates, warnings


def reconcile(native, derived, *, tolerance):
    """Match by economic key; isolate duplicate or conflicting keys."""
    if not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError("invalid tolerance")
    groups = {}
    for source, events in (("native", native), ("derived", derived)):
        for event in events:
            event = dict(event)
            split = event.get("conversion_ratio") not in (None, 1)
            cash = event.get("cash_dividend") not in (None, 0)
            kind = event.get("type", "split" if split else "cash")
            if split == cash or kind != ("split" if split else "cash"):
                raise ValueError("unsupported or ambiguous action type")
            field = "conversion_ratio" if kind == "split" else "cash_dividend"
            value = event[field]
            if not math.isfinite(value) or value <= 0:
                raise ValueError("invalid event value")
            if kind == "cash":
                shares = event.pop("cash_per_shares", 1)
                if not math.isfinite(shares) or shares <= 0:
                    raise ValueError("invalid cash unit")
                event[field] = value / shares
            key = (event["symbol"], event["ex_date"], kind)
            other = "cash" if split else "split"
            if (event["symbol"], event["ex_date"], other) in groups:
                raise ValueError("same-day split and cash actions require independent verification")
            groups.setdefault(key, {"native": [], "derived": []})[source].append(event)
    accepted, differences = [], []
    for key, group in sorted(groups.items()):
        n, d = group["native"], group["derived"]
        if len(n) > 1 or len(d) > 1:
            differences.append((key, "ambiguous"))
        elif n and d:
            field = "conversion_ratio" if key[2] == "split" else "cash_dividend"
            if abs(n[0][field] - d[0][field]) > tolerance:
                differences.append((key, "conflict", n[0][field], d[0][field]))
            else:
                if "event_id" in d[0]:
                    n[0]["matched_derived_id"] = d[0]["event_id"]
                accepted.append(n[0])
        else:
            differences.append((key, "native_only" if n else "derived_only"))
            accepted.extend(n or d)
    return accepted, differences


def payment_scenarios(events, sessions):
    """Return independent payment assumptions and a summary, preserving facts."""
    sessions = list(sessions)
    if not sessions or sessions != sorted(set(sessions)):
        raise ValueError("sessions must be nonempty, sorted and unique")
    events = list(events)
    assumptions, symbols = [], set()
    for event in events:
        if (event.get("type") == "split" or event.get("conversion_ratio")) and not event.get(
            "cash_dividend"
        ):
            continue
        ex = event["ex_date"]
        if ex not in sessions:
            raise ValueError("ex date outside calendar")
        real_payment = event.get("payment_date")
        if real_payment:
            if real_payment < ex:
                raise ValueError("payment date precedes ex date")
            payment = real_payment
        else:
            index = bisect_right(sessions, ex) + 4
            if index >= len(sessions):
                raise ValueError("insufficient calendar window")
            payment = sessions[index]
            symbols.add(event["symbol"])
        available_index = bisect_right(sessions, payment)
        if available_index >= len(sessions):
            raise ValueError("insufficient calendar window")
        assumptions.append(
            {
                "event_id": event["event_id"],
                "payment_date": payment,
                "available_date": sessions[available_index],
                "assumed": not bool(real_payment),
                "payment_date_basis": "provided" if real_payment else "assumed_default",
                "payment_date_evidence": event.get("payment_date_evidence", "provided")
                if real_payment
                else "unavailable",
                "quality": event.get("quality", "unknown") if real_payment else "low",
            }
        )
    identity = sha256(
        json.dumps(
            {
                "rule": "fifth-session-v1",
                "assumptions": assumptions,
                "events": events,
                "sessions": sessions,
            },
            sort_keys=True,
        ).encode()
    ).hexdigest()
    return assumptions, {
        "scenario_digest": identity,
        "rule": "fifth-session-v1",
        "assumed_count": sum(a["assumed"] for a in assumptions),
        "symbols": sorted(symbols),
        "warning": "WARNING: low-quality assumed payment dates" if symbols else None,
    }
