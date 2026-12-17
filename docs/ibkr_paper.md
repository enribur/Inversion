# Conectar la cuenta paper de IBKR (hito 2.5)

Lo hace el titular; Claude no ve ni introduce credenciales, ni toca la doble autenticación.

## Cuando IBKR apruebe la cuenta

1. **Seguridad de la cuenta** (Portal del cliente → Configuración):
   - activa la llave de acceso o IBKR Mobile como segundo factor;
   - si la cuenta lo permite, crea un usuario aparte para la API **sin permiso de retiradas ni
     transferencias** (solo operar y consultar).
2. **Cuenta paper:** Portal del cliente → Configuración → Cuenta paper. Anota el usuario paper (su
   número de cuenta empieza por `DU`). Es dinero ficticio.
3. **IB Gateway** (versión estable) desde la web de IBKR. Ábrelo, elige **IB API** (no «FIX CTCI») y
   **Negociación simulada**, y entra con tu usuario. Confirma el 2FA en el móvil. Hecho el
   2026-12-08 (IB Gateway 10.50).
4. En IB Gateway → Configure → Settings → API → Settings:
   - Enable ActiveX and Socket Clients: activado;
   - Socket port: **4002**;
   - Allow connections from localhost only: activado;
   - Read-Only API: activado; se desactiva solo durante el simulacro de órdenes (abajo);
   - Master API client ID: vacío.
   - En **API → Precautions** (Precauciones): «Bypass Order Precautions for API Orders» (Ignorar
     precauciones de órdenes para las órdenes API) y «Bypass Redirect Order warning for Stock API
     Orders» (Advertencia para desestimar la redirección de la orden para órdenes API de acciones),
     activadas. Sin la segunda, IB Gateway cancela cada orden enviada directamente a la bolsa del
     sistema (error 10311 + 201), porque no tiene ventana para pedir confirmación (2026-12-09).
5. **Reinicio diario de IB Gateway:** Configure → Settings → Lock and Exit → «Auto restart» a una
   hora fuera de mercado (p. ej., 05:00). Así la sesión dura la semana sin volver a meter el 2FA
   cada día (IBKR pide confirmarlo de nuevo una vez por semana, normalmente el domingo). Si se
   deja el «Auto log off» de fábrica, el Gateway se cierra cada noche y el envío de las 11:00 no
   sale (pasó el 2026-12-10); el aviso de las 10:05 lo detecta a tiempo.
6. **Extracto Flex** (Portal del cliente con el usuario **paper** → Rendimiento e informes → Flex
   Queries):
   - crea una **Activity Flex Query** con estas secciones y opciones:
     - Open Positions: nivel **Summary**;
     - Trades: nivel **Execution** (campos por defecto, incluido Order Reference e ISIN);
     - Cash Report con la opción **Currency Breakout** (Punto de ruptura de divisa): sin ella el
       extracto solo trae el resumen en la divisa base y el sistema no puede leer la caja en EUR
       (ahora se para y avisa; antes la tomaba como 0). Corregido en la consulta el 2026-12-09;
     - Cash Transactions (con ISIN y Action ID);
   - Format **XML**; Period **Last Business Day**; Date Format **yyyyMMdd**; Time Format
     **HHmmss**; Date/Time Separator **; (semicolon)**; incluir los encabezados por defecto;
   - anota el **Query ID**;
   - en «Flex Web Service Configuration» activa el servicio y genera un **token** (caduca: pon
     la duración máxima y apunta cuándo caduca).
7. Pon en `.env` (nunca en el chat):
   ```
   IBKR_FLEX_TOKEN=<token>
   IBKR_FLEX_QUERY=<query id>
   ```
   y reinicia Dagster: `docker compose up -d dagster-webserver dagster-daemon`. Los horarios
   `ibkr_manana` e `ibkr_envio` salen de la pausa solos.
8. Avisa a Claude: ejecutará `uv run python scripts/ibkr_comprobar.py`, que **no envía nada** y
   comprueba la cuenta paper, los contratos de los cinco ETF (por ISIN), que admiten la orden
   limitada (LMT) y las tablas de ticks. Hecho el 2026-12-08: todo correcto.

## Lo comprobado con la cuenta (2026-12-08)

- La cuenta paper nace con **1.000.000 EUR ficticios**. El sistema opera dentro una **subcuenta
  virtual** (100 € + 250 €/mes, como la sombra): esos flujos están en el libro, no en el bróker, y la
  caja del bróker se concilia restándole el colchón (`subcuenta_virtual` en `config/ibkr.yaml`).
  No ingreses dinero en la cuenta paper: un ingreso real no se apunta y el sistema avisa.
- **IBKR no admite la subasta de cierre (LOC) por la API** en XETRA ni en Madrid. El titular eligió
  la **limitada del día en sesión** (11:00), con el mismo collar del 3 % y reenvío hasta 5 sesiones.
- Los contratos se piden **por ISIN** (los ETF de XETRA están en `IBIS2`; IBKR registra algunos con
  otro símbolo, p. ej. EUNL como IWDA).
- Consulta Flex `inversion_diario` creada; token en `.env` (caduca a un año: renovarlo antes).

## Lo comprobado en el simulacro (2026-12-09)

- El **primer extracto real** se lee bien (depósito de 1 M€, sin posiciones), pero su Cash Report
  no traía la fila EUR: se activó «Currency Breakout» en la consulta y se volvió a pedir el extracto
  del 08 (el anterior queda en el archivo con su hora de generación). El lector ahora exige la caja
  en EUR y nunca la toma como 0.
- El **paso 1 de las 11:00 fue rechazado**: IB Gateway cancela las órdenes con enrutado directo
  (error 10311) si no se ignora ese aviso (arriba). El adaptador guardaba solo el último mensaje de
  la orden, que llegó vacío; ahora guarda el código y el texto de cada error de IBKR (desplegado
  solo ese cambio). Con la casilla marcada, el paso 1 se relanzó a mano a petición del titular a
  las 11:24: las cinco compras se ejecutaron.
- **Comisión real del enrutado directo: 4 € por orden** (consultas what-if, que no crean órdenes;
  se confirmará con el extracto). Con el enrutador SMART de IBKR: 3 € en Madrid y 3–3,75 € en
  XETRA según dónde ejecute. El modelo de costes suponía 3 € (`costes.yaml`, `ibkr_fija`).
  Decidido el mismo día (preregistro 2.7e, aprobado por el titular): ver «Envío por SMART» abajo.

## Importes de ejecución al céntimo (desde el 2026-12-16)

- IBKR redondea el importe de **cada ejecución** al céntimo con el medio hacia arriba (`tradeMoney`):
  1 × 133,515 € = 133,52 €. El sistema hacía `round()` sobre el binario (133,51499… → 133,51) y el
  libro del simulacro tuvo 1 céntimo de más desde el 09. Ahora cada ejecución se calcula en decimal
  sobre el número escrito, con el medio hacia arriba, y se contrasta con el importe del Flex
  (`proceeds`): si difiere, no se apunta nada y salta una alerta urgente «flex».
- El apunte erróneo se corrigió con altas (anulación más el apunte bueno, referencia `…#c1`); la
  reconciliación de las cinco sesiones del simulacro quedó a +0,00 €.

## Importación y envío robustos (desde el 2026-12-16)

- **Extracto por fecha:** la mañana pide a Flex la sesión exacta (`fd` = `td`), no el «último día
  hábil» de la consulta; si quedó alguna sesión sin importar, la recupera antes de decidir (hasta 3
  por intento, por el límite de 10 peticiones por minuto de IBKR).
- **Movimientos de caja no admitidos** (intereses fuera de la subcuenta, retiradas, tipos nuevos):
  se apartan con alerta urgente «flex» y el resto del día se apunta. Si descuadran la caja, la
  conciliación de las 11:00 congela y se revisan a mano.
- **Intereses de la cuenta paper:** son del colchón ficticio; no entran en el libro y se suman al
  desfase de la subcuenta (`cushion_income`).
- **Órdenes:** una orden del día caducada se consulta al bróker antes de reenviarla (si sigue viva,
  aviso «orden_viva» y no se duplica); con su bolsa cerrada (Xetra el 24 y 31 de diciembre) no sale
  ese día.

## Envío por SMART (desde el 2026-12-09, preregistro 2.7e)

- **Qué cambia:** las órdenes salen con `exchange=SMART` y la bolsa del sistema (XETRA o BME) como
  bolsa principal del contrato, que se identifica por ISIN. SMART puede ejecutar en otra bolsa o
  plataforma si hay mejor precio; la orden sigue siendo limitada y del día, con el mismo límite.
- **Por qué:** el enrutado directo cuesta 4 € por orden (comprobado con el extracto del 09: las
  cinco compras del paso 1, 4,00 € cada una) y obliga a desactivar el aviso de redirección del
  Gateway. Con SMART, IBKR cobra la tarifa fija sin recargo: el modelo pasa a un mínimo de 3,75 €
  por orden (`costes.yaml`, `ibkr_fija.min_eur`), el peor caso de XETRA; la sexta ejecución de la
  puerta validó el sistema con ese coste y con 4 € y más deslizamiento (variantes A3 y B).
- El adaptador tiene una consulta what-if (`IbkrBroker.preview`: IBKR evalúa la orden tal como se
  enviaría, con margen y comisión, sin crearla) para comprobar la ruta y la comisión sin operar; el
  envío diario no la usa.
- **Primera orden por SMART:** paso 2 del simulacro, venta de 1 EUNL el 2026-12-10 (aceptada).
  Su comisión real llega con el extracto de esa sesión: si supera 3,75 €, el coste del modelo se
  revisa con validación, nunca a mano.
- La casilla «Bypass Redirect Order warning» puede quedarse marcada: con SMART no salta, y sirve si
  alguna orden vuelve a ir directa.

## Lo comprobado el 2026-12-10

- El Gateway se había **cerrado solo a las 23:45** de la víspera (cierre automático diario de la
  sesión, activo de fábrica): el envío de las 11:00 no pudo conectar y no salió ninguna orden. El
  titular abrió sesión y el paso 2 se lanzó a mano a las 11:38 con su autorización. Remedio: el
  **reinicio automático** del punto 5, en lugar del cierre de sesión automático.
- **Aviso temprano** (`ops/gateway.py`, trabajo `ibkr_gateway`, 10:05 L-V): se conecta en solo
  lectura con otro número de cliente y, si el Gateway no tiene la sesión iniciada, deja una alerta
  urgente, que llega por correo antes de las 10:15. Así queda casi una hora para abrir sesión
  antes del envío.

## Simulacro de órdenes (puerta del 2.5)

Cinco sesiones de órdenes pequeñas con dinero ficticio (`runtime/ibkr_drill.py`). Antes de empezar,
en IB Gateway → Configuración → API → Configuración, **desmarca «API solo lectura»** y pulsa
Aplicar (y comprueba las dos precauciones de arriba). El simulacro empieza solo a las 11:00 de la primera sesión con extracto Flex archivado y
termina solo (alerta «simulacro_fin»); entonces **vuelve a marcar «API solo lectura»**. Si el paso 1
se rechaza por la API de solo lectura, avisa y lo reintenta al día siguiente.

## Simulacro de repaso (ronda 2, condición 1 de la primera orden)

El mismo guion de cinco sesiones con el código final, en su propia cuenta del libro (`ibkr_repaso`),
programado en `config/ibkr.yaml` (`simulacro: {activo: true, ronda: 2, desde: AAAA-MM-DD}`): no
empieza antes de `desde`. Novedades frente a la ronda 1:

- en el paso 3 la orden fuera de mercado se **anula** y se comprueba que IBKR la da por anulada
  (estado «anulada» en `order_submission`, migración 0018);
- la subcuenta ya funciona: espera mientras dura el repaso y, al terminar, recupera los días que
  esperó; lo que el repaso deja en la caja (comisiones, diferencias de precio) se suma a su desfase,
  así que concilia sin descuadre;
- la recuperación de días pendientes limita las descargas (3 por intento), no los días: antes, con
  más de 3 sesiones pendientes, la subcuenta no volvía nunca (hallado al preparar el repaso).

Fecha propuesta: desde el **15-1-2027**, fuera de la ventana de estabilidad de la Fase 3 (18-12 al
14-1) y antes de la primera orden posible de la subcuenta (con 100 € + 250 €/mes y el umbral de
500 €, no antes de febrero). Igual que en la ronda 1: desmarcar «API solo lectura» el 14-1 por la
tarde y volver a marcarla tras la alerta «simulacro_fin» (salvo que para entonces se mantenga
desmarcada para la primera orden).

## Qué hace el sistema y qué no

- Solo se conecta a la propia máquina, puerto 4002 (`config/ibkr.yaml`; desde Docker,
  `host.docker.internal`, que también es el Mac); cualquier cuenta que no sea paper → se abstiene.
  La cuenta real está prohibida hasta la Fase 5. Si IB Gateway rechaza la conexión desde Docker
  con «localhost only» activado, se revisa entonces (no se abre la API a la red).
- Cada mañana (07:00-10:30, cada media hora hasta que IBKR tenga el extracto) descarga el Flex de
  la sesión anterior, lo archiva en `INVERSION_DATA_DIR/raw/ibkr_flex/` (permisos 600, fuera de
  git), apunta en el libro ejecuciones, aportaciones, dividendos y comisiones con la hora real de
  llegada y decide. A las 11:00 concilia el libro con ese extracto (títulos exactos; caja con tolerancia de 1 €) y,
  si cuadra, envía.
- Lo que no sabe apuntar (retiradas, intereses, otra divisa, operaciones manuales o de otros
  contratos) no lo supone: avisa y espera la revisión del titular. Un split hace que la
  conciliación no cuadre y congela el envío hasta revisarlo.
- Si IB Gateway está cerrado o la sesión no está confirmada: se abstiene y avisa; no reintenta en bucle
  ni intenta iniciar sesión.
- **Construido sin la cuenta** (2026-12-07), con extractos sintéticos según la documentación de
  IBKR: el primer extracto real valida el lector (o se corrige) al empezar el simulacro de
  órdenes, que es la puerta del 2.5.
