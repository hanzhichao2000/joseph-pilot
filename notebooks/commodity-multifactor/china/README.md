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
teaching choices. Historical contract selection, factor estimation, next-close
execution and funded account performance are outside this example.
