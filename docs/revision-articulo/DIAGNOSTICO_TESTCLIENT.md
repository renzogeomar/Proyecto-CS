# Diagnóstico del bloqueo de TestClient

Fecha: 2026-12-06. La prueba `WebSecurityTests.test_container_entry_reads_port_and_timeout` se bloquea en `setUp`, antes del cuerpo, durante `TestClient.__enter__`. Un ejemplo mínimo con `FastAPI()`, ruta `/` y `with TestClient(app)` también agotó ocho segundos. Por tanto el bloqueo no requiere código del modelador. No se ha demostrado si procede de Starlette/AnyIO, Python 3.14 o restricciones del sandbox.

Entorno observado en `.venv`: Python 3.14.10, pytest 9.2.0, FastAPI 0.165.0, Starlette 1.10.0, httpx 0.28.1, AnyIO 4.16.0. `pip check`: sin requisitos rotos. El Dockerfile usa Python 3.12. El ejemplo mínimo emitió advertencia de deprecación de httpx en `starlette.testclient`; esa advertencia no prueba causalidad. El volcado previo de `faulthandler` mostró el hilo principal esperando al portal de TestClient y el hilo del portal en `select`.

Reproducción segura:

```bash
cd /home/renzo/Documents/articulo
timeout 20 .venv/bin/python -m pytest -vv -s tests/test_web_security.py::WebSecurityTests::test_container_entry_reads_port_and_timeout
timeout 10 .venv/bin/python - <<'PY'
from fastapi import FastAPI
from fastapi.testclient import TestClient
app = FastAPI()
@app.get('/')
def root(): return {'ok': True}
with TestClient(app) as client: print(client.get('/').json())
PY
```

Siguiente aislamiento manual: repetir el ejemplo mínimo fuera del sandbox y, si persiste, en un entorno temporal Python 3.12 con `requirements.txt`. No modificar `.venv` ni los fixtures de autenticación hasta identificar la causa.

En la fase de integración se repitieron ambos controles: el mínimo agotó 10 s y el test específico 12 s con `faulthandler_timeout=4`. El servidor PostgreSQL también rechazó una conexión local de solo lectura con `Operation not permitted` desde el sandbox. Esto apoya investigar las restricciones del entorno, pero no demuestra que sean la causa de `TestClient`. `python3.12` no está instalado localmente; el Dockerfile usa Python 3.12. Para un control aislado fuera del sandbox, el investigador puede usar una imagen temporal basada en el Dockerfile existente y repetir el ejemplo mínimo dentro de ella, sin alterar `.venv`.
