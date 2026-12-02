# Comprobación de las clases para la Fase 1 (hito 1.1, 2026-12-02)

Empalmes de `config/empalmes.yaml` con los datos conocidos el 2026-12-02. Solo meses cerrados. "Empalmado" = mes que no viene del instrumento (ETF).

| Clase | Mensual desde | Tramos (naturaleza) | Instrumento desde | 1973-74 | 2000-03 | 2008 | 2022 |
|---|---|---|---|---|---|---|---|
| Renta variable global | 1971-02 | French EE. UU. 1971-1990 (hecho) · French desarrollados 1990-2009 (hecho) · EUNL | 2010-01 | Sí | Sí | Sí | Sí |
| Renta variable España | 1991-10 | IBEX + dividendo supuesto 4,3 % 1991-2011 (**estimación**) · IBEX con dividendos 2011-2012 (hecho) · LYXIB | 2012-06 | **No** | Sí | Sí | Sí |
| Bonos 1-3 años | 1972-10 | Cupón cero Bund 1972-2004 (**estimación**) · curva euro 2004-2011 (**estimación**) · ETF, con 69 meses de hueco rellenados con la curva | 2012-01 | Sí | Sí | Sí | Sí |
| Bonos 3-7 años | 1972-10 | Cupón cero Bund 1972-2004 (**estimación**) · curva euro 2004-2010 (**estimación**) · SXRP, con 29 meses de hueco rellenados | 2010-10 | Sí | Sí | Sí | Sí |
| Oro | **1971-08** (antes, 1979-12) | Fráncfort en DM 1971-1998 (hecho) · XAUUSD 1999-2008 (hecho) · 4GLD | 2008-02 | **Sí** (antes, no) | Sí | Sí | Sí |
| Liquidez | 1959-12 | Dinero a un día en Fráncfort, EONIA, €STR | — | Sí | Sí | Sí | Sí |
| Tendencia (no entra en la Fase 1) | 1985-01 | AQR TSMOM + liquidez (**estimación**) | — | No | Sí | Sí | Sí |

**Periodo común** de las clases de la Fase 1, sin España: desde 1972-10, por los bonos. Con España: desde 1991-10. Como dice el plan, antes de 1991 la renta variable se simula solo con la global, y queda declarado.

**Notas:**
- **Oro:** el control de saltos marca el 23-01-1980 (−17 % en un día). Es real: el desplome tras el máximo de enero de 1980 aparece igual en XAUUSD (de 835 a 695 $ en tres sesiones).
- **España:** el dividendo supuesto pasa del 3 % al 4,3 %, por la regla de `docs/plan_hito_1_1.md` §2. Media real 2011-2026: 4,34 %. Puede sobrestimar 1991-2011, porque 2012-2014 tuvo dividendos de crisis.
- **Antes de 1999** la renta variable y los bonos dependen del tipo de cambio en media mensual. El oro ya no: viene en DM, a tipo fijo con el euro. El riesgo se mide también solo con 1999-2026 y manda el peor resultado (`docs/plan_hito_1_1.md`, corrección 2).
- **Bonos:** el tramo largo es una estimación (curva ajustada, sin costes de negociación del bono). Es el sesgo más importante que queda en las clases.
