"""CLI: python -m modelador ..."""

import argparse
import json
import os
import sys
from datetime import datetime
from math import isfinite
from pathlib import Path

from .adapters.ollama import Ollama
from .adapters.openrouter import OpenRouter, OpenRouterError
from .adapters.postgres import validate_postgres
from .evaluation import load_cases, run_benchmark
from .pipeline import design, probe_openrouter


def main(argv=None):
    parser = argparse.ArgumentParser(prog="modelador", description="Modelado autónomo y evaluación 3FN")
    parser.add_argument("--model", default=None, help="Identificador del modelo para el proveedor seleccionado")
    parser.add_argument("--provider", choices=["ollama", "openrouter"], default=os.getenv("LLM_PROVIDER", "ollama"))
    parser.add_argument("--ollama-url", default=None)
    subs = parser.add_subparsers(dest="command", required=True)
    one = subs.add_parser("design", help="Diseñar desde un archivo de requisitos")
    one.add_argument("input")
    one.add_argument("--mode", choices=["multi", "single"], default="multi")
    one.add_argument("--output", default="runs")
    one.add_argument("--postgres-dsn", default=None)
    one.add_argument("--timeout", type=float, default=240, help="Segundos máximos por consulta al proveedor")
    batch = subs.add_parser("benchmark", help="Evaluar casos JSON")
    batch.add_argument("cases")
    batch.add_argument("--case", dest="case_id", help="Ejecutar solo el caso con este identificador")
    batch.add_argument("--mode", choices=["multi", "single", "both"], default="both")
    batch.add_argument("--output", default="runs/benchmark")
    batch.add_argument("--postgres-dsn", default=None)
    batch.add_argument("--timeout", type=float, default=240, help="Segundos máximos por consulta al proveedor")
    web = subs.add_parser("serve", help="Abrir interfaz local")
    web.add_argument("--host", default="127.0.0.1")
    web.add_argument("--port", type=int, default=8765)
    web.add_argument("--output", default="runs/web")
    web.add_argument("--timeout", type=float, default=240, help="Segundos máximos por consulta al proveedor")
    probe = subs.add_parser("probe", help="Probar JSON Schema en OpenRouter con un solo intento HTTP")
    probe.add_argument("--output", default="runs/fase1-openrouter-probe")
    probe.add_argument("--timeout", type=float, default=120)
    args = parser.parse_args(argv)
    if not isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout debe ser finito y mayor que cero")
    if args.command == "probe" and args.provider != "openrouter":
        parser.error("probe requiere --provider openrouter")
    try:
        client = OpenRouter.from_env(args.model, args.timeout) if args.provider == "openrouter" else Ollama(args.model, args.ollama_url, args.timeout)
    except (OpenRouterError, ValueError) as exc:
        parser.error(str(exc))

    def progress(event):
        kind = event["event"]
        if kind == "started":
            attempt = f" (intento {event['attempt']})" if event.get("attempt", 1) > 1 else ""
            print(f"[{event['agent']}] iniciando consulta a {args.provider}{attempt}...", file=sys.stderr, flush=True)
        elif kind == "waiting":
            response = event.get("response_chars", event.get("characters", 0))
            thinking = event.get("thinking_chars", 0)
            print(f"  {event['elapsed']:.1f} s · razonamiento: {thinking} caracteres · respuesta: {response} caracteres", file=sys.stderr, flush=True)
        elif kind == "completed":
            print(f"[{event['agent']}] completado en {event['seconds']:.1f} s", file=sys.stderr, flush=True)
        elif kind == "rejected":
            print(f"[{event['agent']}] respuesta rechazada: {event['reason']}", file=sys.stderr, flush=True)
        elif kind == "retrying":
            print(f"[{event['agent']}] reintentando la salida JSON: {event['reason']}", file=sys.stderr, flush=True)
        elif kind == "fallback":
            print(f"[{event['agent']}] DDL generado desde el diccionario; el agente no produjo una salida válida", file=sys.stderr, flush=True)
        elif kind == "case":
            print(f"Caso {event['case_id']} · {event['mode']}", file=sys.stderr, flush=True)

    if args.command == "probe":
        result = probe_openrouter(client, progress)
        output = Path(args.output)
        output.mkdir(parents=True, exist_ok=True)
        target = output / f"probe_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.json"
        target.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({key: result.get(key) for key in ("status", "error_code", "error")}
                         | {"path": str(target)}, ensure_ascii=False))
        return {"ok": 0, "cancelled": 130, "error": 1}[result["status"]]

    if args.command == "design":
        requirements = Path(args.input).read_text(encoding="utf-8")
        result = design(requirements, client, args.mode, progress=progress)
        if result["status"] == "ok":
            result["postgres"] = validate_postgres(result["artifact"]["ddl"], args.postgres_dsn)
            if result["artifact"].get("coder_status") == "fallback":
                print("Advertencia: se usó recuperación del codificador; revise coder_error en el JSON.", file=sys.stderr, flush=True)
        output = Path(args.output)
        output.mkdir(parents=True, exist_ok=True)
        target = output / f"design_{args.mode}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        target.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"status": result["status"], "path": str(target), "seconds": result["seconds"], "error": result.get("error"),
                          "error_code": result.get("error_code"),
                          "coder_status": result.get("artifact", {}).get("coder_status"), "postgres": result.get("postgres")}, ensure_ascii=False))
        return 0 if result["status"] == "ok" else (130 if result["status"] == "cancelled" else 1)
    if args.command == "benchmark":
        cases = load_cases(args.cases)
        if args.case_id:
            cases = [case for case in cases if case["id"] == args.case_id]
            if not cases:
                parser.error(f"No se encontró el caso {args.case_id!r} en {args.cases}")
        modes = ("multi", "single") if args.mode == "both" else (args.mode,)
        rows, run_dir = run_benchmark(cases, args.output, client, args.postgres_dsn, progress, modes=modes, cases_path=args.cases)
        print(json.dumps({"cases": len({row['case_id'] for row in rows}), "runs": len(rows), "summary": str(run_dir / "summary.csv")}, ensure_ascii=False))
        return 130 if any(row.get("error") == "Ejecución cancelada por el usuario" for row in rows) else 0
    database_url = os.getenv("DATABASE_URL")
    if os.getenv("APP_ENV", "development") not in ("development", "production"):
        parser.error("APP_ENV debe ser development o production")
    served_securely = (os.getenv("APP_ENV") == "production" or os.getenv("RENDER") == "true"
                       or bool(os.getenv("APP_PASSWORD") or os.getenv("SESSION_SECRET")))
    if served_securely and not database_url:
        parser.error("El servidor con autenticación requiere DATABASE_URL y FastAPI")
    if not served_securely and args.host not in ("127.0.0.1", "::1", "localhost"):
        parser.error("Configura autenticación para escuchar fuera de loopback")
    if not 1 <= args.port <= 65535:
        parser.error("El puerto debe estar entre 1 y 65535")
    if database_url:
        try:
            import uvicorn

            from .webapp.auth import production_mode
            from .webapp.main import create_app
            from .webapp.providers import configured_clients
        except ImportError:
            parser.error("Instala el extra web para servir con PostgreSQL")
        try:
            profiles = configured_clients(client, database_url=database_url, timeout=args.timeout, ollama_url=args.ollama_url)
            app = create_app(client, database_url, os.getenv("VALIDATION_DATABASE_URL"), clients=profiles,
                             max_requirements_chars=int(os.getenv("MAX_REQUIREMENTS_CHARS", "6000")))
        except (OpenRouterError, ValueError) as exc:
            parser.error(str(exc))
        uvicorn.run(app,
                    host=args.host, port=args.port, proxy_headers=not production_mode(),
                    workers=1, timeout_graceful_shutdown=25)
    else:
        from .web import serve
        serve(args.host, args.port, args.output, client)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
