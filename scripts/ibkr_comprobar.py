"""Comprueba la conexión con la cuenta paper de IBKR (hito 2.5), SIN ENVIAR NADA.

Conexión de solo lectura (`readonly=True`: la API no admite órdenes). Comprueba:
1. que IB Gateway responde en local y la sesión está iniciada (el titular hace el login y el 2FA);
2. que la cuenta es paper (prefijo permitido) y única;
3. que cada instrumento del sistema se identifica con un único contrato en EUR, en su bolsa;
4. que XETRA y Madrid admiten la subasta de cierre con límite (LOC) para esos contratos (2.7d);
5. la tabla de ticks de cada uno.
El número de cuenta se muestra enmascarado.

Uso:  uv run python scripts/ibkr_comprobar.py
"""

from __future__ import annotations

import sys

from inversion.broker.ibkr import IbkrBroker, connect, load_ibkr_config
from inversion.risk.system import load_system
from inversion.runtime.submit import BrokerDown


def main() -> int:
    cfg = load_ibkr_config()
    symbols = list(load_system().instruments.values())
    try:
        ib = connect(cfg, readonly=True)
    except BrokerDown as err:
        print(f"✘ {err}. ¿Está IB Gateway abierto, con la sesión iniciada y la API activa en el "
              f"puerto {cfg.port}?")  # fmt: skip
        return 1
    ok = True
    try:
        b = IbkrBroker(ib, cfg, symbols)
        try:
            acct = b._ready()
        except BrokerDown as err:
            print(f"✘ {err}")
            return 1
        print(f"✔ conectado; cuenta paper {acct[:2]}****{acct[-3:]}")
        for sym in symbols:
            try:
                c = b._contract(sym)
                det = ib.reqContractDetails(c)[0]
                ticks = b._tick_table(sym)
            except BrokerDown as err:
                print(f"✘ {sym}: {err}")
                ok = False
                continue
            loc = "LOC" in str(det.orderTypes).split(",")
            eur = c.currency == cfg.currency
            ok &= loc and eur
            print(f"{'✔' if loc and eur else '✘'} {sym}: conId {c.conId}, {c.exchange}, "
                  f"{c.currency}, LOC {'sí' if loc else 'NO'}, ticks {ticks}")  # fmt: skip
        try:
            snap = b.snapshot()
            print(f"✔ foto: {len(snap.positions)} posiciones, caja {snap.cash:,.2f} EUR")
        except BrokerDown as err:
            print(f"✘ foto de la cuenta: {err}")
            ok = False
    finally:
        ib.disconnect()
    print("TODO CORRECTO" if ok else "HAY QUE REVISAR LO MARCADO CON ✘ ANTES DE OPERAR")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
