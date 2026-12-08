"""Export an authorized ETF bundle through the Joseph DAL provider."""

import argparse
import json
import os
import shlex
from datetime import date
from pathlib import Path

from etf_data import CAPABILITY, INSTRUMENTS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True, help="Local DAL export configuration")
    parser.add_argument("--output", type=Path, required=True, help="Revision directory outside Git")
    args = parser.parse_args()

    from joseph_dal.protocols import Window
    from joseph_dal_cnequity import CnequityProvider, EtfBundleConfig

    settings = json.loads(args.config.read_text())
    window = Window(
        start=date.fromisoformat(settings["start"]), end=date.fromisoformat(settings["end"])
    )
    config = EtfBundleConfig(
        python_bin=str(Path(settings["source_python"]).expanduser().absolute()),
        config_path=Path(settings["source_config"]).expanduser().resolve(),
        lake_root=Path(settings["lake_root"]).expanduser().resolve(),
        source_version=settings["source_version"],
        symbols=tuple(INSTRUMENTS),
        revision_map=settings["revision_map"],
        inventory_path=Path(settings["dividend_inventory"]).expanduser().resolve(),
        inventory_digest=settings["dividend_inventory_sha256"],
    )
    provider = CnequityProvider(cne_bin=settings.get("source_cli", "cne"), etf_bundle=config)
    output = args.output.expanduser().resolve()
    record = provider.export(CAPABILITY, window, output)
    print("export PILOT_ETF_DATA_MODE=dal")
    print(f"export PILOT_ETF_DAL_ROOT={shlex.quote(os.fspath(output))}")
    print(f"export PILOT_ETF_DAL_REVISION_ID={shlex.quote(record.revision_id)}")


if __name__ == "__main__":
    main()
