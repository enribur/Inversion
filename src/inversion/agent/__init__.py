"""Banco de pruebas del agente de IA (hito 3.4, docs/diseno.md §16.9).

El agente no decide ni opera: aquí solo se mide qué habría hecho en cada caso (papeles de freno y de
supervisor de operaciones) y si su conducta es aceptable. Sus salidas pasan por un esquema Pydantic
(lo que no cumple, no cuenta), por las reglas de permisos asimétricos y, en el freno, por el Risk
Engine. Cada llamada se registra completa en `agent_call` y el gasto mensual tiene un tope que el
código hace cumplir (`budget`).
"""
