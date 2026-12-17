"""Preregistro 2.7f: aproximación del precio de la limitada de las 11:00 con apertura y cierre."""

from __future__ import annotations

import pytest

from inversion.backtest.config import Execution, session_price


def test_worst_of_open_and_close_for_each_side() -> None:
    assert session_price(10.0, 11.0, Execution.SESION_PEOR, +1) == 11.0  # compra: el mayor
    assert session_price(10.0, 11.0, Execution.SESION_PEOR, -1) == 10.0  # venta: el menor
    assert session_price(12.0, 11.0, "sesion_peor", +1) == 12.0


def test_mean_and_fallbacks() -> None:
    assert session_price(10.0, 11.0, Execution.SESION_MEDIA, +1) == pytest.approx(10.5)
    for ex in (Execution.SESION_PEOR, Execution.SESION_MEDIA, Execution.APERTURA_SIGUIENTE):
        assert session_price(None, 11.0, ex, +1) == 11.0  # sin apertura, el cierre
    assert session_price(10.0, 11.0, Execution.CIERRE_SIGUIENTE, +1) == 11.0
    assert session_price(10.0, 11.0, "apertura", -1) == 10.0
    with pytest.raises(ValueError):
        session_price(10.0, 11.0, "subasta", 1)
