# Operación diaria (hito 2.6): lo que configura el titular

El ciclo diario corre solo en Dagster (http://localhost:3000). Opera la **cuenta sombra**: datos
reales, aportaciones como las tuyas (100 € al inicio, 250 € al mes) y ejecuciones simuladas al
cierre, sin dinero y sin bróker. Desde el 2026-12-09 corre además la **cuenta paper de IBKR**
(dinero ficticio; guía en `docs/ibkr_paper.md`): primero el simulacro de órdenes de 5 sesiones y,
al terminar, la subcuenta del sistema.

| Hora (Madrid) | Trabajo | Qué hace |
|---|---|---|
| 23:00 L-V | eodhd_diario | descarga los cierres del día |
| 03:30 | copia_seguridad | base de datos, raw y MLflow al disco externo |
| 06:00 | salud | espacio libre en el disco del Mac, el de Docker y el de copias; MLflow responde (aviso < 15 % o 20 GB, urgente < 5 % o 5 GB) |
| 06:15 L-V | calidad_datos | controles de calidad de toda la base (unos 4 min): abre las incidencias nuevas, resuelve las que el proveedor corrigió y avisa si bloquea un dato de las ETFs del sistema |
| 07:30 L-V | sombra_manana | cierra la sesión anterior y decide el plan; señal de vida |
| 07:00-10:30 L-V, cada 30 min | ibkr_manana | descarga el extracto Flex de IBKR de la víspera, lo archiva, lo apunta en el libro y decide (avisa si en el último intento no ha llegado) |
| 11:00 L-V | sombra_envio | envía el plan por el circuito real (verificador incluido) |
| 11:00 L-V | ibkr_envio | concilia con el extracto y envía a la cuenta paper por IB Gateway (abierto en el Mac, sesión iniciada por ti) |
| cada 10 min | avisos_urgentes | email si hay alertas urgentes |
| 21:00 L-V | resumen_diario | email con el día |
| día 1, 08:00 | resumen_mensual | email con el mes |
| día 1, 08:30 | informe_mensual | informe de evaluación del mes (y del trimestre en enero, abril, julio y octubre): rentabilidad frente a la mezcla de referencia y su intervalo esperado, costes, fidelidad paper/sombra y decisiones del titular |
| domingo 05:00 | prueba_restauracion | restaura la última copia en una base temporal y la comprueba |
| miércoles 12:30 | simulacro_recuperacion | simulacro de recuperación completa (hito 3.5): restaura la última copia en una base aparte, la migra al esquema del código y repite sin red la mañana de las dos cuentas; falla y avisa si la decisión, el libro o la conciliación no coinciden con producción (unos 2 min) |
| 10:05 L-V | ibkr_gateway | comprueba (solo lectura) que IB Gateway tiene la sesión iniciada antes del envío |
| domingo 19:00 | ibkr_semana | comprueba la sesión de IB Gateway para el lunes (IBKR pide iniciarla cada semana) y avisa 30 días antes de que caduque el token del Flex |

Pon en `.env` la fecha de caducidad del token del Flex (no es secreta), con una línea
`IBKR_FLEX_TOKEN_CADUCA=aaaa-mm-dd`; sin ella, el aviso del domingo te lo recordará. Cada correo
de alerta trae, por tipo, qué ha pasado y qué hacer.

Las claves van solo en `.env` (permisos 600), que no está en git. Claude no las ve ni las escribe.

## 1. Correo de avisos

Con Gmail (o cualquier proveedor SMTP con STARTTLS en el puerto 587):

1. Activa la verificación en dos pasos de la cuenta de Google desde la que saldrán los avisos.
2. Crea una **contraseña de aplicación** (Cuenta de Google → Seguridad → Contraseñas de aplicaciones).
   No uses la contraseña normal.
3. Añade a `.env`:
   ```
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_USER=<la cuenta que envía>
   SMTP_PASSWORD=<la contraseña de aplicación>
   ALERT_TO=<dónde quieres recibirlos>
   ```

## 2. Señal de vida externa (healthchecks.io)

1. Crea una cuenta gratuita en healthchecks.io y una comprobación llamada `inversion`.
2. Horario: cron `30 7 * * 1-5`, zona `Europe/Madrid`, margen (grace) **2 horas**.
3. Copia la URL de ping (`https://hc-ping.com/...`) y añádela a `.env`:
   ```
   HEALTHCHECK_URL=https://hc-ping.com/<tu-uuid>
   ```
4. Si un día no llega la señal (Mac apagado, sin red, Docker parado o un fallo), healthchecks.io te
   avisa por email. Solo recibe un ping vacío.

## 3. Disco externo para las copias

1. Formatéalo como **APFS (cifrado)**: las copias contienen tu cartera y datos con licencia.
2. Crea una carpeta, por ejemplo `inversion-copias`, y dentro el fichero marca:
   ```
   mkdir -p /Volumes/<disco>/inversion-copias
   touch /Volumes/<disco>/inversion-copias/.inversion-backup
   ```
3. Añade a `.env`: `INVERSION_BACKUP_DIR=/Volumes/<disco>/inversion-copias`
4. Espacio: unos 15 GB hoy (cada copia de la base ocupa ≈ 0,45 GB comprimida; se guardan 14 diarias
   y 12 mensuales; el raw y MLflow, ≈ 0,7 GB, con enlaces duros entre días). Probado el 2026-12-04:
   copia y restauración completas en ≈ 3 minutos. Si el disco no está conectado, no se copia nada y llega un aviso.

## 4. Aplicar los cambios

```
docker compose up -d --build dagster-webserver dagster-daemon
```

Los horarios de correo y de copias arrancan en pausa mientras falte su configuración; después de
añadirla y reiniciar, se activan solos.

## Puerta del 2.6

Dos semanas de ejecución diaria sin intervención, **en paper** (con la cuenta de IBKR). La cuenta
sombra sirve para llegar a ese momento con la operación ya probada.

## Panel (hito 3.3)

Abre **http://127.0.0.1:8501** en el navegador del Mac (servicio `panel` de docker-compose; no se ve desde fuera
del Mac). Páginas: Cartera, Riesgos, Rendimiento (siempre con su intervalo esperado), Diario, Operación y
Simulador de límites. Es de solo lectura: el simulador prueba cambios de `config/risk_limits.yaml` sobre una copia
y dice qué cambiar; aplicarlos sigue siendo un cambio del fichero, con commit revisado.
