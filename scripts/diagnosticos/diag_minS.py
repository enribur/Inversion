import os, itertools
from datetime import UTC, datetime
import numpy as np, pandas as pd, sqlalchemy as sa
from inversion.db.schema import metadata
from inversion.pit.api import SqlPitReader
from inversion.simulation.inputs import load_history, CLASSES
eng = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
R = load_history(eng, SqlPitReader(eng, metadata), datetime.now(UTC)).returns[list(CLASSES)]
X = R.to_numpy()
def S(wv, rows, H=36):
    x = X[rows] @ wv; worst = 0.0
    for i in range(len(x)):
        l = np.concatenate([[1], np.cumprod(1 + x[i:i+H])])
        worst = max(worst, (1 - l / np.maximum.accumulate(l)).max())
    return worst
n = len(X); half = R.index.get_indexer([pd.Timestamp("2000-01-01")])[0]
A, B, ALL = np.arange(half), np.arange(half, n), np.arange(n)
mixes = []
for rv, bon, gold in itertools.product(np.arange(.30, .51, .05), np.arange(0, .61, .05), np.arange(0, .151, .05)):
    mon = 1 - rv - bon - gold
    if mon < 0.05 - 1e-9 or mon > 0.70 + 1e-9: continue
    mixes.append(np.array([rv*.9, rv*.1, bon, gold, mon]))
mod = np.array([.27, .03, .35, .15, .20])
sa_ = np.array([S(m, A) for m in mixes]); sb = np.array([S(m, B) for m in mixes]); sall = np.array([S(m, ALL) for m in mixes])
fmt = lambda m: f"rv {m[0]+m[1]:.2f} bonos {m[2]:.2f} oro {m[3]:.2f} mon {m[4]:.2f}"
print("moderado: S 1972-99", f"{S(mod,A)*100:.1f}", "| 2000-26", f"{S(mod,B)*100:.1f}", "| todo", f"{S(mod,ALL)*100:.1f}")
ia, ib, iall = sa_.argmin(), sb.argmin(), sall.argmin()
print("mín. en 1972-99:", fmt(mixes[ia]), f"S={sa_[ia]*100:.1f} → en 2000-26 S={sb[ia]*100:.1f}")
print("mín. en 2000-26:", fmt(mixes[ib]), f"S={sb[ib]*100:.1f} → en 1972-99 S={sa_[ib]*100:.1f}")
print("mín. en todo   :", fmt(mixes[iall]), f"S={sall[iall]*100:.1f}")
# ¿Cuántas mezclas con rv = 0,30 tienen S menor que el moderado en las DOS mitades?
better = [i for i in range(len(mixes)) if sa_[i] < S(mod, A) and sb[i] < S(mod, B)]
print("mezclas mejores que el moderado en las dos mitades:", len(better))
for i in sorted(better, key=lambda i: max(sa_[i], sb[i]))[:5]:
    print("   ", fmt(mixes[i]), f"S 72-99 {sa_[i]*100:.1f}, 00-26 {sb[i]*100:.1f}")
