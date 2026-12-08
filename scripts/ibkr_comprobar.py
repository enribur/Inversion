"""Comprueba la conexión con la cuenta paper de IBKR (hito 2.5), SIN ENVIAR NADA.

Conexión de solo lectura (`readonly=True`: la API no admite órdenes). Comprueba:
1. que IB Gateway responde en local y la sesión está iniciada (el titular hace el login y el 2FA);
2. que la cuenta es paper (prefijo permitido) y única;
3. que cada instrumento del sistema se identifica por su ISIN con un único contrato en EUR, en su
   bolsa;
4. que esos contratos admiten la orden limitada del día (LMT; 2.7d: IBKR no admite LOC por la API en
   XETRA ni en Madrid, comprobado el 2026-12-08);
5. la tabla de ticks de cada uno.
El número de cuenta se muestra enmascarado.

Uso:  uv run python scripts/ibkr_comprobar.py
"""

from __future__ import annotations

import os
import sys

import sqlalchemy as sa

from inversion.broker.ibkr import IbkrBroker, connect, load_ibkr_config
from inversion.risk.system import load_system
from inversion.runtime.submit import BrokerDown


def _isins(symbols: list[str]) -> dict[str, str]:
    """ISIN vigente de cada símbolo del sistema, de la base de datos."""
    q = sa.text("""SELECT DISTINCT ON (m.provider_symbol) m.provider_symbol, a.isin
                   FROM instrument_identifier_map m JOIN instrument_attribute_history a USING
                   (instrument_id) WHERE m.provider_symbol = ANY(:s) AND a.isin IS NOT NULL
                   ORDER BY m.provider_symbol, a.valid_from DESC, a.known_at DESC""")
    with sa.create_engine(os.environ["INVERSION_DATABASE_URL"]).connect() as conn:
        return {str(r[0]): str(r[1]) for r in conn.execute(q, {"s": symbols})}


def main() -> int:
    cfg = load_ibkr_config()
    symbols = list(load_system().instruments.values())
    isins = _isins(symbols)
    try:
        ib = connect(cfg, readonly=True)
    except BrokerDown as err:
        print(f"✘ {err}. ¿Está IB Gateway abierto, con la sesión iniciada y la API activa en el "
              f"puerto {cfg.port}?")  # fmt: skip
        return 1
    ok = True
    try:
        b = IbkrBroker(ib, cfg, symbols, isins=isins)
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
            lmt = "LMT" in str(det.orderTypes).split(",")
            eur = c.currency == cfg.currency
            ok &= lmt and eur
            print(f"{'✔' if lmt and eur else '✘'} {sym} ({isins.get(sym, 'sin ISIN')}): conId "
                  f"{c.conId}, {c.localSymbol or c.symbol} en {c.exchange}, {c.currency}, "
                  f"LMT {'sí' if lmt else 'NO'}, {len(ticks)} tramos de tick")  # fmt: skip
        try:
            snap = b.snapshot()
            print(f"✔ foto: {len(snap.positions)} posiciones, caja del bróker {snap.cash:,.2f} EUR"
                  f" (sin el desfase de la subcuenta virtual)")  # fmt: skip
        except BrokerDown as err:
            print(f"✘ foto de la cuenta: {err}")
            ok = False
    finally:
        ib.disconnect()
    print("TODO CORRECTO" if ok else "HAY QUE REVISAR LO MARCADO CON ✘ ANTES DE OPERAR")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
