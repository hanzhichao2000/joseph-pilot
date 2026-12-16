# Guided ETF research

Start with [GEM](gem/README.md) or try the [China adaptation](china/README.md).
GEM uses fictional weekdays. China supports an authorized [native download and plugin comparison](china/README.md) or an offline export. Never treat a synthetic
comparison as historical evidence or investment advice.

## Standalone reference boundary

The independent China 02 reads CNE directly. In 03 the native query supplies
only the 02 control. The experiment reads daily prices through the Joseph DAL
CNE plugin. Both lessons offer an explicit CNE backfill before the read.
Verify network access, retention and display rights before enabling it. Never pass credentials into a notebook. If storage is forbidden,
do not run a saving notebook, cache results or persist outputs. The China notebooks
support offline diagnosis. Historical Pilot runs still require verified DAL
revisions, exchange calendars, availability timestamps and corporate actions.
Stop if any are missing. Never substitute sample data for a failed request.

## Run in a clean workspace

Use Python 3.12, Git and uv on Linux or macOS. Keep this entire Pilot checkout
including `src`. Run from its root in a fresh directory. Environment names are
local. Do not install the Pilot distribution alongside Mini because their DAL
pins differ. The last notebook imports just the pure signal function from this
checkout. The following commands use the public Mini cash batch review snapshot
from [#70](https://github.com/hanzhichao2000/joseph-mini/pull/70).

```sh
uv venv --python 3.12 .venv-reference
uv pip install --python .venv-reference/bin/python pandas pyarrow matplotlib ipykernel
uv venv --python 3.12 .venv-guided
uv pip install --python .venv-guided/bin/python matplotlib ipykernel jupyterlab \
  "git+https://github.com/hanzhichao2000/joseph-mini.git@9dd920fe2f1975b3b8e3feed396d60a0955fb416" \
  "git+https://github.com/hanzhichao2000/joseph-copilot.git@d011615d9335f6899bc99b8f642a04df0bec7496"
.venv-reference/bin/python -m ipykernel install --prefix="$PWD/.venv-guided" --name reference
.venv-guided/bin/python -m ipykernel install --prefix="$PWD/.venv-guided" --name full
.venv-guided/bin/jupyter lab notebooks/guided
```

Open a strategy folder, select **reference** for 01 and 02, **full** for 03
and 04. Restart Kernel and Run All separately in each notebook. Start kernels
in the notebook's directory. Synthetic mode needs no prior output or downloaded data.
Save each lesson after a fresh Run All. China 02 and 03 require the extra
[ten-year setup](china/README.md). Publish only authorized summaries, annual
returns, unit NAV and drawdown charts. Keep raw observations, individual
fills and credentials outside Git. Record `git rev-parse HEAD`, the printed synthetic
digest and parameter cells before comparing runs. Mini supplies DAL
`bba8aaaa347a1b9c3ee5d8a88629fd063060a9b8`. The digest identifies generated
bytes for this run. It does not certify a vendor or a historical snapshot.

## Adapt the lesson

Keep the four files and source notes together. Declare the universe, synthetic
calendar and actions in `sample.py`. Write independent selection in
`reference.py` and `replay.py`. Reuse the ledger comparison and metrics.
Compare a full rotation and an action day before interpreting aggregate returns.
