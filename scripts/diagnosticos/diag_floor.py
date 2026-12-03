import os
from datetime import UTC, datetime
import numpy as np, sqlalchemy as sa
from inversion.db.schema import metadata
from inversion.pit.api import SqlPitReader
from inversion.simulation.inputs import load_history, CLASSES
eng = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
X = load_history(eng, SqlPitReader(eng, metadata), datetime.now(UTC)).returns[list(CLASSES)].to_numpy()
def S(wv, H=36):
    x = X @ wv; worst = 0.0
    for i in range(len(x)):
        l = np.concatenate([[1], np.cumprod(1 + x[i:i+H])])
        worst = max(worst, (1 - l / np.maximum.accumulate(l)).max())
    return worst
rest = np.array([0, 0, .35, .15, .20]); rest /= rest.sum()
def mix(rv): return np.array([rv*.9, rv*.1, 0, 0, 0]) + (1 - rv) * rest
table = {round(rv, 2): S(mix(rv)) for rv in np.arange(0.0, 0.51, 0.05)}
print("rv → peor caída histórica 36 meses (resto en proporción del moderado):")
print("  ", {k: f"{v*100:.1f}" for k, v in table.items()})
for dd in [0, .10, .15, .18, .20, .22]:
    cush = 1 - 0.75 / (1 - dd)
    ok = [k for k, v in table.items() if v <= cush]
    print(f"caída {dd*100:4.0f} %: colchón {cush*100:5.1f} % → rv máxima que aguanta la peor crisis: {max(ok) if ok else 'ninguna'}")
