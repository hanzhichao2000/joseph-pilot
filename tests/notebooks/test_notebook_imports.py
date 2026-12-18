"""Static checks for imports of local notebook modules."""

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2] / "notebooks/dual-momentum"


def bindings(tree):
    names = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update(a.asname or a.name.split(".")[0] for a in node.names)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                names.update(n.id for n in ast.walk(target) if isinstance(n, ast.Name))
    return names


@pytest.mark.parametrize(
    "notebook", sorted(ROOT.rglob("*.ipynb")), ids=lambda p: str(p.relative_to(ROOT))
)
def test_local_notebook_imports(notebook):
    for cell in json.loads(notebook.read_text())["cells"]:
        if cell["cell_type"] != "code":
            continue
        tree = ast.parse("".join(cell["source"]))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom) or not node.module:
                continue
            for folder in (notebook.parent, ROOT):
                module = folder / (node.module.replace(".", "/") + ".py")
                if module.is_file():
                    available = bindings(ast.parse(module.read_text()))
                    for alias in node.names:
                        if alias.name != "*":
                            assert alias.name in available, f"{notebook}: {module}: {alias.name}"
                    break


def test_notebooks_have_no_undefined_names():
    ruff = Path(sys.executable).with_name("ruff")
    if not ruff.exists():
        pytest.skip("ruff is not installed beside the test interpreter")
    notebooks = sorted(ROOT.rglob("*.ipynb")) + sorted(
        (ROOT.parent / "commodity-multifactor").rglob("*.ipynb")
    )
    result = subprocess.run(
        [
            str(ruff),
            "check",
            "--no-cache",
            "--isolated",
            "--target-version",
            "py311",
            "--select",
            "F821",
            *map(str, notebooks),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    helpers = sorted(ROOT.rglob("*.py")) + sorted(
        (ROOT.parent / "commodity-multifactor").rglob("*.py")
    )
    result = subprocess.run(
        [
            str(ruff),
            "check",
            "--no-cache",
            "--isolated",
            "--target-version",
            "py311",
            *map(str, helpers),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("name", ["02_independent_replication", "03_joseph_dal", "04_joseph_full"])
def test_china_download_cell(name, tmp_path, monkeypatch):
    import io
    import urllib.request

    folder = ROOT / "china-etf"
    notebook = json.loads((folder / f"{name}.ipynb").read_text())
    cell = next(
        "".join(c["source"])
        for c in notebook["cells"]
        if "notice_location(symbol, events)" in "".join(c.get("source", []))
    )
    config = tmp_path / "config"
    config.touch()
    monkeypatch.setenv("CNE_CONFIG", str(config))
    monkeypatch.setenv("ETF_EVENTS", str(tmp_path / "events"))
    monkeypatch.chdir(folder)
    real_run = subprocess.run
    commands = []

    def run(args, *a, **kwargs):
        if Path(args[0]).name == "cne" or "backfill" in args:
            commands.append(args)
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
        return real_run(args, *a, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)
    urls = []

    def urlopen(url, timeout):
        urls.append(url)
        return io.BytesIO(b"fixture")

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    exec(  # noqa: S102
        compile(cell.replace("download = False", "download = True"), str(folder / name), "exec"), {}
    )
    assert len(commands) == 1
    argv = commands[0]
    assert argv[argv.index("--symbols") + 1] == "510050.SH,510300.SH,510500.SH,512100.SH"
    assert (
        subprocess.run(
            [sys.executable, "-c", "print('forwarded')"], capture_output=True, text=True, check=True
        ).stdout.strip()
        == "forwarded"
    )
    tickers = ["510050", "510300", "510500", "512100"]
    assert len(set(urls)) == 4
    assert all(any(f"fhsp_{ticker}.html" in url for url in urls) for ticker in tickers)
    assert {p.name for p in (tmp_path / "events").iterdir()} == {f"{t}.html" for t in tickers}
    assert all(p.read_bytes() == b"fixture" for p in (tmp_path / "events").iterdir())


def test_reference_notebook_local_modules_without_joseph():
    notebooks = [
        ROOT / lesson / f"{name}.ipynb"
        for lesson in ("china-etf", "gem")
        for name in ("01_strategy_idea", "02_independent_replication")
    ]
    modules = set()
    for notebook in notebooks:
        for cell in json.loads(notebook.read_text())["cells"]:
            if cell["cell_type"] != "code":
                continue
            for node in ast.walk(ast.parse("".join(cell["source"]))):
                if (
                    isinstance(node, ast.ImportFrom)
                    and node.module
                    and (ROOT / f"{node.module}.py").is_file()
                ):
                    modules.add(node.module)
    script = "import importlib, sys; sys.modules['joseph_api'] = None; sys.modules['joseph_api.symbol_utils'] = None; [importlib.import_module(m) for m in sys.argv[1:]]"
    result = subprocess.run(
        [sys.executable, "-c", script, *sorted(modules)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"{sorted(modules)}: {result.stderr}"


@pytest.mark.parametrize("name", ["03_joseph_dal", "04_joseph_full", "batch"])
def test_provider_boundary(name, tmp_path, monkeypatch):
    import types
    from datetime import date

    import china_history
    import dual_momentum_batch as batch
    import pandas as pd

    calls = []
    observed = []
    symbols = ["510050.SH", "510300.SH", "510500.SH", "512100.SH"]

    class Provider:
        def __init__(self, **kwargs):
            pass

        def daily(self, **kwargs):
            calls.append(kwargs)
            return [{"symbol": s, "date": "2015-04-15", "close": 1, "volume": 1} for s in symbols]

    def history(raw, folder):
        observed.extend(raw.symbol.tolist())
        return raw

    monkeypatch.setitem(
        sys.modules, "joseph_dal_cnequity", types.SimpleNamespace(CnequityProvider=Provider)
    )
    monkeypatch.setattr(china_history, "history", history)
    monkeypatch.setenv("ETF_EVENTS", str(tmp_path))
    if name == "batch":
        batch.load_inputs("cnequity")
    else:
        notebook = json.loads((ROOT / "china-etf" / f"{name}.ipynb").read_text())
        cell = next(
            "".join(c["source"])
            for c in notebook["cells"]
            if "provider.daily(" in "".join(c.get("source", []))
        )
        from china_history import SYMBOLS

        exec(  # noqa: S102
            compile(cell, name, "exec"),
            {
                "SYMBOLS": SYMBOLS,
                "events": tmp_path,
                "cne": "cne",
                "sys": sys,
                "pd": pd,
                "history": history,
            },
        )
    assert calls[0]["symbols"] == symbols
    excluded = calls[0]["excluded"]
    assert ("510500.SH", date(2015, 4, 13)) in excluded
    assert ("510500.SH", date(2015, 4, 14)) in excluded
    assert ("512100.SH", date(2015, 4, 13)) in excluded
    assert not any(s.startswith("SSE.") for s, _ in excluded)
    assert observed == ["SSE.510050", "SSE.510300", "SSE.510500", "SSE.512100"]


@pytest.mark.parametrize("name", ["02_independent_replication", "03_joseph_dal"])
def test_direct_read_boundary(name, tmp_path, monkeypatch):
    import types

    import pandas as pd
    from china_history import SYMBOLS

    calls, observed = [], []
    vendors = ["510050.SH", "510300.SH", "510500.SH", "512100.SH"]

    class Stop(Exception):
        pass

    def load(*args, **kwargs):
        calls.append(kwargs)
        frame = pd.DataFrame({"symbol": vendors})
        return types.SimpleNamespace(frame=types.SimpleNamespace(to_pandas=lambda: frame))

    def history(raw, folder):
        observed.extend(raw.symbol.tolist())
        raise Stop

    monkeypatch.setitem(sys.modules, "cnequity", types.ModuleType("cnequity"))
    monkeypatch.setitem(
        sys.modules, "cnequity.config", types.SimpleNamespace(load_config=lambda c: c)
    )
    monkeypatch.setitem(
        sys.modules, "cnequity.query", types.SimpleNamespace(load_with_receipt=load)
    )
    notebook = json.loads((ROOT / "china-etf" / f"{name}.ipynb").read_text())
    cell = next(
        "".join(c["source"])
        for c in notebook["cells"]
        if "load_with_receipt(" in "".join(c.get("source", []))
    )
    with pytest.raises(Stop):
        exec(  # noqa: S102
            compile(cell, name, "exec"),
            {
                "SYMBOLS": SYMBOLS,
                "events": tmp_path,
                "config": tmp_path,
                "START": "2014-01-01",
                "END": "2024-12-31",
                "history": history,
            },
        )
    assert calls[0]["symbols"] == vendors
    assert observed == ["SSE.510050", "SSE.510300", "SSE.510500", "SSE.512100"]


def test_china_readme_lake_initialization_native_instruments(tmp_path, monkeypatch):
    import types

    import pandas as pd

    readme = (ROOT / "china-etf/README.md").read_text()
    block = readme.split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
    published = []
    filtered = []

    class Frame:
        def __init__(self, data):
            self.data = pd.DataFrame(data)

        def filter(self, expression):
            result = Frame(self.data.loc[expression(self.data)])
            filtered.append(result.data.symbol.tolist())
            return result

        def __getitem__(self, key):
            return self.data[key]

    def col(name):
        return types.SimpleNamespace(is_in=lambda values: lambda frame: frame[name].isin(values))

    polars = types.ModuleType("polars")
    polars.read_parquet = lambda path: Frame(pd.read_parquet(path))
    polars.col = col
    polars.DataFrame = Frame
    monkeypatch.setitem(sys.modules, "polars", polars)
    for module in ("cnequity", "cnequity.domain", "cnequity.storage"):
        monkeypatch.setitem(sys.modules, module, types.ModuleType(module))
    monkeypatch.setitem(
        sys.modules,
        "cnequity.config",
        types.SimpleNamespace(
            load_config=lambda path: types.SimpleNamespace(data_root=tmp_path / "new-lake")
        ),
    )
    monkeypatch.setitem(
        sys.modules,
        "cnequity.domain.schemas",
        types.SimpleNamespace(with_provenance=lambda frame, **kwargs: frame),
    )
    monkeypatch.setitem(
        sys.modules,
        "cnequity.storage.layout",
        types.SimpleNamespace(init_data_layout=lambda cfg: None),
    )
    monkeypatch.setitem(
        sys.modules,
        "cnequity.storage.lake_write",
        types.SimpleNamespace(
            publish_frames=lambda cfg, frames, **kwargs: published.append(frames)
        ),
    )
    monkeypatch.syspath_prepend(str(ROOT))
    monkeypatch.setenv("CNE_CONFIG", str(tmp_path / "config.toml"))
    path = tmp_path / "instruments.parquet"
    monkeypatch.setenv("ETF_INSTRUMENTS", str(path))
    vendors = ["510050.SH", "510300.SH", "510500.SH", "512100.SH"]
    pd.DataFrame({"symbol": [*vendors, "EXTRA1.SH", "EXTRA2.SH"]}).to_parquet(path)
    exec(compile(block, "china-etf/README.md", "exec"), {})  # noqa: S102
    assert sorted(published[0]["instruments"].data.symbol.tolist()) == sorted(vendors)
    pd.DataFrame({"symbol": vendors[:-1]}).to_parquet(path)
    with pytest.raises(ValueError, match="^Check the ETF instrument list\\.$"):
        exec(compile(block, "china-etf/README.md", "exec"), {})  # noqa: S102
    assert len(published) == 1
    tree = ast.parse(block)
    guarded = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Compare)
        or (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "is_in"
        )
    ]
    assert not any(
        isinstance(child, ast.Name) and child.id == "SYMBOLS"
        for node in guarded
        for child in ast.walk(node)
    )


@pytest.mark.parametrize("interval", [5, 10])
def test_china_reader_rebuilds_each_strategy_before_nav(monkeypatch, interval):
    monkeypatch.syspath_prepend(str(ROOT))
    import numpy as np
    import pandas as pd
    from china_history import SYMBOLS
    from compare import compare

    path = ROOT / "china-etf/03_joseph_dal.ipynb"
    cells = ["".join(c["source"]) for c in json.loads(path.read_text())["cells"]]
    signal = next(c for c in cells if "def strategy_plans(" in c)
    check = next(c for c in cells if "inputs = compare(native" in c)
    check = check[check.index("inputs = compare(native") :]
    days = pd.bdate_range("2014-01-01", "2015-03-31")
    t = np.arange(len(days))
    prices = pd.DataFrame(
        {
            s: 1 + slope * t + 0.001 * np.sin(t)
            for s, slope in zip(SYMBOLS, [0.003, 0.002, 0.002, 0.001], strict=True)
        },
        index=days,
    )
    bars = prices.stack().rename("total").to_frame()
    nav = pd.DataFrame({"nav": 100.0}, index=days)
    calls = []
    ns = {
        "pd": pd,
        "bars": bars,
        "SYMBOLS": SYMBOLS,
        "interval": interval,
        "display": lambda x: None,
        "native": bars.copy(),
        "compare": compare,
        "fee_bp": 5,
        "run": lambda *a, **kw: nav,
        "strategy": nav,
        "schedules": {},
        "marks": prices,
        "funded_basket": lambda data, dates, plan, fee: calls.append(plan) or nav.nav,
    }
    exec(signal, ns)  # noqa: S102
    ns["paths"] = dict.fromkeys(ns["plans"], nav.nav)
    ns["orders"] = {
        name: dict(zip(ns["entries"], plan.values(), strict=True))
        for name, plan in ns["plans"].items()
    }
    exec(check, ns)  # noqa: S102
    assert len(calls) == 3
    for actual, other in zip(calls, ns["orders"].values(), strict=True):
        assert actual == other and actual is not other
        assert all(actual[d] is not other[d] for d in actual)
    # Within input tolerance, the second-ranked fund changes while Top1 stays put.
    ns["native"].loc[(pd.Timestamp("2014-12-31"), SYMBOLS[2]), "total"] += 5e-13
    calls.clear()
    with pytest.raises(ValueError, match="Top2 equal target weights: First difference 2015-01-01"):
        exec(check, ns)  # noqa: S102
    assert not calls
