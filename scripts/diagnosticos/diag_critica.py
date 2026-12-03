import os
from datetime import UTC, datetime
import numpy as np, pandas as pd, sqlalchemy as sa
from inversion.db.schema import metadata
from inversion.pit.api import SqlPitReader
from inversion.simulation.inputs import load_history, CLASSES
eng = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
h = load_history(eng, SqlPitReader(eng, metadata), datetime.now(UTC))
R = h.returns[list(CLASSES)]
print("historia", R.index[0], "→", R.index[-1], len(R), "meses; columnas", list(R.columns))
w = pd.Series({"rv": .27, "es": .03, "bonos": .35, "oro": .15, "mon": .20})
port = R @ w
# (1) ¿Qué hace el oro cuando caen las acciones?
eq = R["rv"]
worst = eq <= eq.quantile(0.05)
print("\n(1) Meses del 5 % peor de la renta variable:", int(worst.sum()))
for c in ["rv", "bonos", "oro", "mon"]:
    print(f"   {c:6s} media {R.loc[worst, c].mean()*100:+.2f} %  (resto {R.loc[~worst, c].mean()*100:+.2f} %)")
# Contribución de cada clase a la pérdida de la cartera en su 5 % peor de meses (Euler histórico, toda la muestra)
tail = port <= port.quantile(0.05)
contrib = -(R.loc[tail] * w).mean()
print("   contribución a la cola de la cartera (5 % peores meses, 1972-2026):",
      {k: f"{v*100:.2f}" for k, v in contrib.items()}, "total", f"{contrib.sum()*100:.2f} %")
# (2) Episodios de caída de la cartera moderada (constante, reequilibrio mensual)
lvl = (1 + port).cumprod(); dd = lvl / lvl.cummax() - 1
eps = []; inside = False
for t, v in dd.items():
    if v < -0.08 and not inside: inside, start = True, t
    if inside and v == 0: inside = False; seg = dd[start:t]; eps.append((seg.idxmin(), seg.min(), start, t))
if inside: seg = dd[start:]; eps.append((seg.idxmin(), seg.min(), start, None))
print("\n(2) Caídas de la moderada > 8 % (mensual):")
for trough, v, s, e in eps:
    pk = dd[:s].index[-1]
    months = len(dd[pk:trough])
    gold = (1 + R.loc[pk:trough, "oro"]).prod() - 1
    rv = (1 + R.loc[pk:trough, "rv"]).prod() - 1
    bon = (1 + R.loc[pk:trough, "bonos"]).prod() - 1
    print(f"   {str(pk)[:7]} → {str(trough)[:7]}: {v*100:.1f} % en {months} meses | rv {rv*100:+.0f} %, bonos {bon*100:+.0f} %, oro {gold*100:+.0f} %")
# (3) Pérdida de supervivencia S(w): peor caída máxima con estos pesos en cualquier ventana histórica de 36 meses
def survival(wv, H=36):
    x = (R @ wv).to_numpy(); worst = 0
    for i in range(len(x)):
        l = np.cumprod(1 + x[i:i+H]); l = np.concatenate([[1], l])
        worst = max(worst, (1 - l / np.maximum.accumulate(l)).max())
    return worst
S = survival(w)
print(f"\n(3) Pérdida de supervivencia del moderado (peor caída en 36 meses, 1972-2026): {S*100:.1f} %")
for alt, ww in {"oro → monetario": w.add(pd.Series({"oro": -.15, "mon": .15}), fill_value=0),
                "bonos → monetario": w.add(pd.Series({"bonos": -.35, "mon": .35}), fill_value=0),
                "rv mínima 30 %, resto monetario": pd.Series({"rv": .27, "es": .03, "bonos": 0, "oro": 0, "mon": .70})}.items():
    print(f"   {alt:32s} {survival(ww)*100:.1f} %")
print("\n   Colchón = 1 − 0,75 / (1 − caída):")
for d in [0, .05, .10, .15, .20]:
    print(f"   caída {d*100:4.0f} %: colchón {(1-0.75/(1-d))*100:5.1f} %  → {'cabe' if S <= 1-0.75/(1-d) else 'NO cabe: hay que reducir'}")
