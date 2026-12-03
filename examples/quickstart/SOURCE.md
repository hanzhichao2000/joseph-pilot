# Sample source

The six observations in `definition.json` are invented for this software example; they are not derived from a publication, market feed, or real securities. The frozen expected record is never derived from the revision under test at runtime.

To independently reproduce its file digest and content digest, run the following from the repository root in an environment with the base dependencies installed. It generates a separate temporary Parquet file, not the Quickstart revision or its receipt:

```sh
python - <<'PY'
import hashlib
import json
import tempfile
from datetime import date
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from joseph_api import RevisionFile, RevisionRecord

assert pa.__version__ == '26.0.1'
rows = json.loads(Path('examples/quickstart/definition.json').read_text())['rows']
for row in rows:
    row['date'] = date.fromisoformat(row['date'])
schema = pa.schema([('date', pa.date32()), ('symbol', pa.string()), ('close', pa.float64())])
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / 'independent.parquet'
    pq.write_table(pa.Table.from_pylist(rows, schema=schema), path, version='2.6',
                   compression='NONE', use_dictionary=False, write_statistics=True)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    entry = RevisionFile(path='quickstart-closes/data.parquet', digest=digest,
                         size=path.stat().st_size)
    content = RevisionRecord.compute_content_digest(
        'quickstart-closes', 'quickstart-1', 'synthetic-1', (entry,))
    print('size:', entry.size, 'sha256:', digest, 'content_digest:', content)
PY
```

Expected: size `999`; SHA-256 `cafe9c62c3dd8791218a7475c5963e958a52b384bd969236c71d7ec3a14dfa22`; content digest `4ac8c6b1f368d74283ced16aaec75f5ee821beeb096754e659400915fbee58da`. Compare these with `expected.revision.json` before changing the frozen record.

The synthetic definition is provided under the repository's Apache License 2.0; this statement concerns the sample itself, not the licenses of software dependencies. It does not confer rights to any real market data.
