# Instalación en el Mac mini (producción)

El desarrollo actual se hace en otra máquina. Esta guía describe cómo trasladar y poner en marcha el
proyecto en el Mac mini definitivo. Nada del código depende de rutas fijas: todo se configura con
variables de entorno (`.env`).

## 1. Preparación del sistema (una vez)

1. **Usuario dedicado** sin permisos de administrador para ejecutar el sistema.
2. **FileVault** activado (Ajustes del Sistema → Privacidad y seguridad).
3. **Sin reposo**: Ajustes del Sistema → Energía: impedir el reposo automático y activar *Arrancar automáticamente tras un corte de luz*.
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
docker compose up -d      # PostgreSQL + TimescaleDB y MLflow (imágenes arm64)
set -a; source .env; set +a
uv run alembic upgrade head
uv run pytest -q          # con INVERSION_TEST_DATABASE_URL apuntando a una base de pruebas
```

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

- Dagster (orquestación) en el hito 0.3.
- IB Gateway y vigilancia externa (heartbeat) en la Fase 2.
