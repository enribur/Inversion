# Conectar la cuenta paper de IBKR (hito 2.5)

Lo hace el titular; Claude no ve ni introduce credenciales, ni toca la doble autenticación.

## Cuando IBKR apruebe la cuenta

1. **Seguridad de la cuenta** (Portal del cliente → Configuración):
   - activa la llave de acceso o IBKR Mobile como segundo factor;
   - si la cuenta lo permite, crea un usuario aparte para la API **sin permiso de retiradas ni
     transferencias** (solo operar y consultar).
2. **Cuenta paper:** Portal del cliente → Configuración → Cuenta paper. Anota el usuario paper (su
   número de cuenta empieza por `DU`). Es dinero ficticio.
3. **IB Gateway** (versión estable) desde la web de IBKR. Ábrelo, elige **IB API** y **Paper
   Trading**, y entra con el usuario paper. Confirma el 2FA en el móvil.
4. En IB Gateway → Configure → Settings → API → Settings:
   - Enable ActiveX and Socket Clients: activado;
   - Socket port: **4002**;
   - Allow connections from localhost only: activado;
   - Read-Only API: actívalo para la primera comprobación; desactívalo después solo si el titular
     autoriza la semana de órdenes de prueba en paper;
   - Master API client ID: vacío.
5. Avisa a Claude: ejecutará `uv run python scripts/ibkr_comprobar.py`, que **no envía nada** y
   comprueba la cuenta paper, los contratos de los cinco ETF, que XETRA y Madrid admiten la subasta
   de cierre con límite (LOC) y las tablas de ticks.

## Qué hace el sistema y qué no

- Solo se conecta a `127.0.0.1:4002` (`config/ibkr.yaml`); cualquier cuenta que no sea paper → se
  abstiene. La cuenta real está prohibida hasta la Fase 5.
- Si IB Gateway está cerrado o la sesión no está confirmada: se abstiene y avisa; no reintenta en bucle
  ni intenta iniciar sesión.
- Pendiente con la cuenta: extracto Flex (conciliación al céntimo), importación diaria de ejecuciones y
  la semana de órdenes de prueba (puerta del 2.5).
