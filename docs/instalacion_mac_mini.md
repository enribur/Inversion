# Instalación en el Mac mini (producción)

El desarrollo actual se hace en otra máquina. Esta guía describe cómo trasladar y poner en marcha el
proyecto en el Mac mini definitivo. Nada del código depende de rutas fijas: todo se configura con
variables de entorno (`.env`).

## 1. Preparación del sistema (una vez)

1. **Usuario dedicado** sin permisos de administrador para ejecutar el sistema.
2. **FileVault** activado (Ajustes del Sistema → Privacidad y seguridad).
3. **Sin reposo**: Ajustes del Sistema → Energía: impedir el reposo automático. **Arranque tras un corte de luz**: `sudo pmset -a autorestart 1` (hecho el 2026-12-02; comprobar con `pmset -g | grep autorestart`).
4. **SAI** recomendado.
5. **Actualizaciones** de macOS en modo manual o programadas fuera del horario de mercado.
6. **Acceso remoto** solo por VPN privada (p. ej., Tailscale). No abrir puertos del router.

## 2. Herramientas

```bash
# Homebrew (https://brew.sh) y después:
brew install git uv
# Contenedores: Docker Desktop, OrbStack o Colima (cualquiera con soporte arm64).
```

## 3. Código y entorno

```bash
git clone https://github.com/enribur/Inversion.git ~/Inversion
cd ~/Inversion
uv sync --locked          # mismas versiones exactas que en desarrollo (uv.lock)
cp .env.example .env      # rellenar contraseñas y claves; nunca subirlo a git
chmod 600 .env
```

Recomendado: `INVERSION_DATA_DIR` apuntando a un directorio fuera del repositorio (p. ej., `~/inversion-data`).

## 4. Servicios

```bash
docker compose up -d db mlflow   # PostgreSQL + TimescaleDB y MLflow (imágenes arm64)
set -a; source .env; set +a
docker compose exec -T db psql -U inversion -d inversion -c "CREATE DATABASE inversion_test;"  # una vez
docker compose exec -T db psql -U inversion -d inversion -c "CREATE DATABASE dagster;"         # una vez
uv run alembic upgrade head
docker compose up -d --build      # construye la imagen de Dagster y arranca todos los servicios
uv run python -m inversion.ingest.cli all --full   # primera carga completa (BCE, Eurostat, INE, BdE y FRED si hay clave)
uv run python -m inversion.quality.report          # informe de cobertura en docs/calidad/
uv run pytest -q          # con INVERSION_TEST_DATABASE_URL apuntando a la base de pruebas
```

- MLflow se publica en `127.0.0.1:5050` (`MLFLOW_PORT`): el puerto 5000 lo ocupa el Receptor AirPlay de macOS.
- Dagster se publica en `127.0.0.1:3000`. Las programaciones arrancan activas (hora de Madrid, días laborables).
  Tras cambiar el código, hay que reconstruir la imagen: `docker compose up -d --build dagster-webserver dagster-daemon`.
- El almacén raw vive en `$INVERSION_DATA_DIR/raw` (solo lectura, verificable con
  `uv run python -m inversion.ingest.cli verify-raw`) y entra en la copia de seguridad.
- La base de pruebas debe ser distinta de la de producción: los tests de integración la vacían.
- En Apple Silicon, Homebrew debe estar en `/opt/homebrew`. Un Homebrew de Intel en `/usr/local` no funciona
  sin Rosetta, y sus binarios (p. ej., `openssl`) pueden tapar los del sistema en el `PATH`.

Los contenedores tienen `restart: unless-stopped`. Configura el gestor de contenedores para arrancar
al iniciar sesión (Docker Desktop/OrbStack lo permiten en sus ajustes; con Colima, un agente launchd).

## 5. Copias de seguridad

- Time Machine en disco local.
- Copia cifrada fuera de casa de `INVERSION_DATA_DIR` (base de datos con `pg_dump`, raw y MLflow) y de `config/`.
- Prueba de restauración cada trimestre.

## 6. Traslado desde la máquina de desarrollo

- El código viaja por git. Los datos descargados **no** están en git (pueden tener licencia): o se vuelven a descargar en el Mac mini (preferible: la ingesta es reproducible e idempotente) o se copian con `pg_dump`/`pg_restore` y el directorio raw.
- Las claves de API se crean de nuevo en el `.env` del Mac mini.

## 7. Pendiente para fases posteriores

- IB Gateway y vigilancia externa (heartbeat) en la Fase 2.
