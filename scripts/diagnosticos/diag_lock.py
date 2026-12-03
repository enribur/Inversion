import os, sys
sys.path.insert(0, "/Users/enriqueburgos/Inversion/scripts")
from dataclasses import replace
from datetime import UTC, datetime
import numpy as np, sqlalchemy as sa, yaml
import operativa_fase1 as OP
from inversion.db.schema import metadata
from inversion.pit.api import SqlPitReader
from inversion.risk.survival import ladder, survival_table
from inversion.simulation import run as R
from inversion.simulation.allocation import specs
from inversion.simulation.inputs import CLASSES
from inversion.simulation.operativa import Variant
from inversion.simulation.policy import SimLadder
from inversion.simulation.selection import load_prereg
from inversion.core.config import config_dir
eng = sa.create_engine(os.environ["INVERSION_DATABASE_URL"]); rd = SqlPitReader(eng, metadata)
pr14 = load_prereg(config_dir() / "preregistro_1_4.yaml")
st = OP.build_state(eng, rd, datetime.now(UTC), pr14)
sysc = yaml.safe_load((config_dir() / "sistema_fase1.yaml").read_text())
lad = sysc["riesgo"]["regla_supervivencia"]["escalera"]
steps = ladder(sysc["mezcla"], CLASSES, lad["renta_variable"], lad["conservar_no_monetario"], caps=lad["topes_por_clase"])
s = survival_table(st.history.returns[list(CLASSES)].to_numpy(), steps, 36)
ov = SimLadder(tuple(tuple(map(float, w)) for w in steps), tuple(map(float, s)), 0.25, 0.10)
rv2 = pr14["revision_2"]["variante"]
t0 = replace(OP.task_of(Variant("ibkr_fija", 500.0, "monetario"), pr14), money=float(rv2["monetario"]), min_liquidity=0.0)
mix, risk, wealth = specs(t0, st)
c = float(pr14["prima_central"])
for block in ("12-24", "36"):
    kw = dict(block=block, n_paths=10000, months=120, seed=20261202)
    a = R.simulate_mix(st.history, st.annual[c], st.estr, mix, wealth, **kw)
    b = R.simulate_mix(st.history, st.annual[c], st.estr, mix, replace(wealth, risk_overlay=ov), **kw)
    act = b.reduced_months > 0
    gap = b.final_net / a.final_net - 1
    print(f"bloque {block}: actúa en {act.mean()*100:.1f} % de trayectorias")
    if act.any():
        m = b.reduced_months[act]
        print(f"  meses por debajo del escalón 0: mediana {np.median(m):.0f}, p90 {np.percentile(m,90):.0f}, máx {m.max():.0f}")
        print(f"  escalón máximo alcanzado: mediana {np.median(b.max_step[act]):.0f}, p90 {np.percentile(b.max_step[act],90):.0f}")
        print(f"  patrimonio final vs sin regla en esas trayectorias: mediana {np.median(gap[act])*100:+.1f} %, p10 {np.percentile(gap[act],10)*100:+.1f} %, p90 {np.percentile(gap[act],90)*100:+.1f} %")
        still = (b.reduced_months[act] > 0)
    print(f"  coste mediano en todas: {np.median(gap)*100:+.2f} %")
