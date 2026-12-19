# Chinese commodity futures · Four-factor selection

Open [the decision notebook](01_strategy_idea.ipynb) to see a weekly selection, change
the number of products on each side and inspect how a missing distant contract affects
the eligible pool. Saved outputs use invented observations. No credentials are needed.

From the Pilot repository root, run `uv sync --locked --extra ux` and select the project
Python kernel in your notebook editor. Restart the kernel and run all cells.
The notebook uses the installed Joseph symbol utilities, pandas and IPython.

## Scope

The example starts with a single synthetic cross-section of daily factor exposures.
Each product has one illustrative physical contract. Securities use exchange-qualified
identifiers throughout. The eligible pool requires all four factors. With fewer than
ten eligible products the published five-per-side rule cannot form a portfolio.

[Source and assumptions](SOURCE.md) separates the reported ranking rule from the
teaching choices. Historical returns and funded account performance are outside this example.

The pure-pandas module [factors.py](factors.py) documents its input contracts. From the repository
root run `.venv/bin/pytest tests/notebooks/test_commodity_multifactor.py -q` for synthetic tests.
`pair_contracts` records missing-leg reasons; `basket` guards both notebook and historical selection against non-finite factors and duplicates; `select_date` reports exclusions.
A real-data run is pending data access and execution support.

## Run the weekly decision through Batch

[Lesson 05](05_joseph_batch.ipynb) builds an explicitly synthetic daily panel,
ranks ten products, and calls the installed `joseph batch` with
[batch.yaml](batch.yaml). Open the notebook in this directory with a kernel
that has pandas, matplotlib, PyYAML and pyarrow. Put the matching Mini CLI
with fixed-contract daily support on PATH. The local `synthetic_futures`
module supplies invented inputs. Each strategy trades one configured contract
in the same account. Compare the five long and five short selections with
the next session's fills. This example has no contract rolls.
