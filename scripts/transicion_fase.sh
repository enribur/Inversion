#!/bin/bash
# Rutina de transición de fase (forma de trabajar del titular, 2026-12-17): copia, revisión de todo,
# nuevo análisis y mejora del proceso. Uso: scripts/transicion_fase.sh 4   (cierre de la 4 → 5)
# No cierra la fase: la decide el titular. Prepara la evidencia y se detiene ante cualquier fallo.
set -euo pipefail
cd "$(dirname "$0")/.."
N="${1:?uso: scripts/transicion_fase.sh <fase que se cierra>}"
M=$((N + 1)); NAME="fase${N}-a-fase${M}"; TAG="fase${N}-cierre"
OUT="docs/transiciones/${NAME}.md"
mask() { sed -E 's/(U|DU)[A-Z0-9]{5,}/[cuenta]/g'; }

echo "1/6 Árbol limpio y subido"
[ -z "$(git status --porcelain)" ] || { echo "hay cambios sin commit: se detiene"; exit 1; }
git fetch -q && [ "$(git rev-parse HEAD)" = "$(git rev-parse '@{u}')" ] || { echo "HEAD sin subir: se detiene"; exit 1; }
git rev-parse -q --verify "refs/tags/$TAG" >/dev/null && { echo "la etiqueta $TAG ya existe: se detiene"; exit 1; }
[ -e "$OUT" ] && { echo "$OUT ya existe: se detiene"; exit 1; }

echo "2/6 Calidad: lint, tipos y la suite completa (incluida la integración)"
set -a; . ./.env; set +a
uv run ruff check -q src tests
uv run mypy src | tail -1
TESTS=$(uv run pytest -q -p no:logging -m "integration or not integration" 2>&1 | tail -1)
echo "$TESTS"; case "$TESTS" in *failed*|*error*) echo "suite con fallos: se detiene"; exit 1;; esac

echo "3/6 Base de datos en la última migración y revisión desplegada = HEAD"
ALEMBIC=$(uv run alembic current 2>/dev/null | tail -1); HEADS=$(uv run alembic heads 2>/dev/null | tail -1)
[ "${ALEMBIC%% *}" = "${HEADS%% *}" ] || { echo "migraciones pendientes ($ALEMBIC frente a $HEADS): se detiene"; exit 1; }
DEPLOYED=$(docker inspect -f '{{ index .Config.Labels "org.opencontainers.image.revision" }}' inversion-dagster:local)
[ "$DEPLOYED" = "$(git rev-parse HEAD)" ] || { echo "lo desplegado ($DEPLOYED) no es HEAD: se detiene"; exit 1; }

echo "4/6 Copia de transición aparte, con prueba de restauración"
COPY=$(docker compose exec -T dagster-daemon python -m inversion.ops.transition "$NAME" | tail -1)
echo "$COPY"

echo "5/6 Etiqueta git"
git tag -a "$TAG" -m "Cierre de la Fase $N: copia transiciones/$NAME" && git push -q origin "$TAG"

echo "6/6 Lista de revisión con el estado de hoy: $OUT"
mkdir -p docs/transiciones
ALERTS=$(uv run python -m inversion.journal ver --dias 30 --sin-diarias 2>/dev/null | grep -ci "urgente" || true)
{
  echo "# Transición Fase $N → Fase $M ($(date +%Y-%m-%d))"
  echo
  echo "Generado por scripts/transicion_fase.sh. La fase la cierra el titular; esto es la evidencia y la lista."
  echo
  echo "## Estado al preparar la transición (hechos)"
  echo "- Revisión: \`$(git rev-parse --short HEAD)\` (desplegada), etiqueta \`$TAG\`"
  echo "- Suite: $TESTS"
  echo "- Base de datos: $ALEMBIC"
  echo "- Copia: \`transiciones/$NAME\` → $(echo "$COPY" | mask)"
  echo "- Entradas «urgente» en el diario de los últimos 30 días: $ALERTS"
  echo
  echo "## Revisión de todo (marcar al hacerlo)"
  echo "- [ ] Puerta de la fase: cada criterio con su evidencia (docs/puerta_fase${N}.md)"
  echo "- [ ] Pendientes de la puerta: cada uno con dueño, comprobación y fecha en la Fase $M"
  echo "- [ ] Revisión independiente del código de la fase (agente revisor sin mis conclusiones)"
  echo "- [ ] Preregistros de la fase: se cumplió lo escrito; desviaciones anotadas"
  echo "- [ ] Registro de ensayos (MLflow / trial_ledger): todo lo probado cuenta para el Deflated Sharpe"
  echo "- [ ] Diario: decisiones del titular de la fase apuntadas"
  echo "- [ ] Copias: restauración probada (arriba) y simulacro de recuperación reciente"
  echo
  echo "## Nuevo análisis"
  echo "- [ ] Qué supuestos de la fase resultaron falsos o sin medir"
  echo "- [ ] Riesgos de sobreajuste o sesgo introducidos en la fase"
  echo "- [ ] Qué medidas de la fase cambian el plan de la Fase $M"
  echo
  echo "## Mejora del proceso"
  echo "- [ ] Qué falló o se repitió a mano y cómo se automatiza o se evita"
  echo "- [ ] Cambios a esta misma lista para la próxima transición"
} > "$OUT"
echo "Hecho. Revisa $OUT, complétalo y haz commit."
