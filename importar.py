#!/usr/bin/env python3
"""Importa los flujos en tu n8n y enlaza IDs y credenciales. Solo usa la librería estándar.

Variables: N8N_URL, N8N_API_KEY, PG_CRED_ID, TG_CRED_ID
Ejecutar UNA sola vez: python3 importar.py
"""
import json, os, sys, urllib.request, urllib.error
from pathlib import Path

try:
    URL, KEY = os.environ["N8N_URL"].rstrip("/"), os.environ["N8N_API_KEY"]
    CRED = {"__PG__": os.environ["PG_CRED_ID"], "__TG__": os.environ["TG_CRED_ID"]}
except KeyError as e:
    sys.exit(f"Falta la variable {e}")

def api(method, path, body=None):
    req = urllib.request.Request(f"{URL}/api/v1{path}", method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"X-N8N-API-KEY": KEY, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        sys.exit(f"Error {e.code} en {method} {path}: {e.read().decode()[:500]}")

# El orden importa: primero las alertas y los subflujos, al final quien los llama
ORDEN = [("90_alertas", "__ERR__"), ("00_setup_base_datos", None), ("01_gerente", None),
         ("03_guionista", "__WF03__"), ("04_creador", "__WF04__"), ("05_editor", "__WF05__"),
         ("07_publicador", "__WF07__"), ("06_aprobacion_telegram", None), ("08_metricas", None),
         ("02_coordinador", None)]
ids = dict(CRED)
for archivo, marcador in ORDEN:
    texto = (Path(__file__).parent / "workflows" / f"{archivo}.json").read_text(encoding="utf-8")
    for k, v in ids.items():
        texto = texto.replace(k, v)
    creado = api("POST", "/workflows", json.loads(texto))
    if marcador:
        ids[marcador] = creado["id"]
    print(f"OK  {archivo}  ->  {creado['id']}")
print("\nListo. Ejecuta 'Nexa 00' una vez y luego publica los demás (ver LEEME).")
