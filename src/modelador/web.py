"""Interfaz web local sin dependencias externas."""

import json
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock, Thread
from uuid import uuid4

from .adapters.postgres import validate_postgres
from .pipeline import design

HTML = r'''<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Modelador 3FN</title><style>
:root{font-family:system-ui,sans-serif;color:#192b32;background:#f4f6f5}*{box-sizing:border-box}body{margin:0}header{background:#123b42;color:white;padding:2rem max(2rem,calc((100vw - 1120px)/2))}header h1{margin:0 0 .4rem;font-size:2rem}header p{margin:0;color:#cce3e1}main{max-width:1120px;margin:2rem auto;padding:0 1.5rem;display:grid;grid-template-columns:1fr 1fr;gap:1.4rem}.card{background:white;border:1px solid #d7e1df;border-radius:14px;padding:1.4rem;box-shadow:0 3px 15px #173b4010}.wide{grid-column:1/-1}label{font-weight:700;display:block;margin-bottom:.5rem}textarea{width:100%;min-height:320px;border:1px solid #adc1bd;border-radius:8px;padding:1rem;font:inherit;resize:vertical}button,select{font:inherit}button{background:#087b72;color:white;border:0;border-radius:8px;padding:.8rem 1.2rem;font-weight:700;cursor:pointer}button:disabled{opacity:.5}select{padding:.7rem;border:1px solid #adc1bd;border-radius:8px;margin-right:.6rem}.row{display:flex;align-items:center;gap:.5rem;margin-top:1rem;flex-wrap:wrap}.muted{color:#58706f}pre{white-space:pre-wrap;overflow:auto;background:#eef4f3;padding:1rem;border-radius:8px;font-size:.86rem}table{border-collapse:collapse;width:100%;font-size:.9rem}td,th{text-align:left;padding:.55rem;border-bottom:1px solid #dbe5e3}h2{margin-top:0;font-size:1.25rem}.ok{color:#087b72}.bad{color:#a33}details{border-top:1px solid #dbe5e3;padding:.7rem 0}@media(max-width:750px){main{grid-template-columns:1fr}.wide{grid-column:auto}}
</style></head><body data-storage="local"><header><h1>Modelador autónomo 3FN</h1><p>Requisitos → agentes → dependencias → diccionario → PostgreSQL</p></header><main>
<section class="card"><h2>Nuevo diseño</h2><label for="req">Requisitos de negocio</label><textarea id="req" placeholder="Describa entidades, relaciones y reglas de negocio..."></textarea><div class="row"><select id="mode"><option value="multi">Sistema multiagente</option><option value="single">Un solo agente</option></select><button id="run">Diseñar</button><button id="cancel" hidden>Cancelar</button></div><p id="status" class="muted">La ejecución puede tardar varios minutos con un modelo local.</p></section>
<section class="card"><h2>Resultado</h2><div id="overview" class="muted">Ingrese requisitos y ejecute el diseño.</div><div id="tables"></div></section>
<section id="history" class="card wide" hidden><h2>Diseños recientes</h2><ul id="designs"></ul></section>
<section class="card wide"><h2>Auditoría y trazabilidad</h2><div id="audit"></div><details><summary>Respuestas de los agentes</summary><pre id="trace"></pre></details></section>
<section class="card wide"><h2>Diccionario de datos</h2><div id="dictionary"></div></section>
<section class="card wide"><h2>DDL PostgreSQL</h2><pre id="ddl"></pre></section>
</main><script>
const $=id=>document.getElementById(id);const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
function describeProgress(event){
    const parts=[`${event.agent||'Modelo'}: ${event.event}`];
    if(event.event==='waiting'){
        parts.push(`${event.elapsed} s`, `Razonamiento: ${event.thinking_chars??0} caracteres`, `Respuesta: ${event.response_chars??event.characters??0} caracteres`);
    }
    return parts.join(' · ');
}
function showResult(r){$('overview').innerHTML=r.status==='ok'?`<p class="ok"><b>Diseño generado</b> en ${esc(r.seconds)} s</p><p>Modelo: ${esc(r.model)} · PostgreSQL: ${esc(r.postgres?.status)}</p>${r.id?'<p><a href="/designs/'+encodeURIComponent(r.id)+'">Enlace al diseño</a> · <a href="/designs/'+encodeURIComponent(r.id)+'/export/er?version='+encodeURIComponent(r.version||1)+'">Mermaid ER</a></p>':'<p class="muted">Archivo: '+esc(r.saved_as)+'</p>'}`:`<p class="bad">${esc(r.error)}</p>`;$('trace').textContent=JSON.stringify(r.trace,null,2);if(r.status==='ok'){const a=r.artifact;$('tables').innerHTML='<h3>Tablas</h3>'+a.tables.map(t=>`<p><b>${esc(t.name)}</b>${t.auto_named ? " <small>(nombre automático)</small>" : ""}<br>${t.columns.map(esc).join(', ')}<br><small>PK: ${t.primary_key.map(esc).join(', ')}</small></p>`).join('');$('audit').innerHTML=`<p class="${a.audit.valid_3nf?'ok':'bad'}">3FN: ${a.audit.valid_3nf?'Cumple':'No cumple'} · Atributos faltantes: ${a.audit.missing_attributes.length} · Dependencias no preservadas: ${a.audit.unpreserved_dependencies.length}</p><p class="muted">${esc(a.audit.note)}</p>`+a.audit.tables.map(t=>`<p>${esc(t.table)}: claves candidatas ${esc(JSON.stringify(t.candidate_keys))}; violaciones ${esc(JSON.stringify(t.violations))}</p>`).join('');$('dictionary').innerHTML='<table><tr><th>Atributo</th><th>Tipo</th><th>Nulo</th><th>Descripción</th></tr>'+a.dictionary.map(c=>`<tr><td>${esc(c.name)}</td><td>${esc(c.type)}</td><td>${c.nullable?'Sí':'No'}</td><td>${esc(c.description)}</td></tr>`).join('')+'</table>';$('ddl').textContent=a.ddl}else{$('tables').innerHTML='';$('audit').innerHTML='';$('dictionary').innerHTML='';$('ddl').textContent=''}}
const persistent = document.body.dataset.storage === 'postgres';
let activeId = null;

async function requestJson(url, options) {
    const response = await fetch(url, options);
    const data = await response.json();
    if (!response.ok) {
        const detail = data.error || data.detail;
        throw Error(typeof detail === 'string' ? detail : 'No se pudo completar la solicitud.');
    }
    return data;
}

async function refreshHistory() {
    if (!persistent) return;
    const designs = await requestJson('/api/designs');
    $('history').hidden = designs.length === 0;
    $('designs').replaceChildren(...designs.map(design => {
        const listItem = document.createElement('li');
        const link = document.createElement('a');
        link.href = '/designs/' + encodeURIComponent(design.id);
        link.textContent = new Date(design.created_at).toLocaleString() + ' · ' + design.mode + ' · ' + design.status;
        listItem.append(link);
        return listItem;
    }));
}

async function follow(id) {
    activeId = id;
    $('run').disabled = true;
    const url = persistent ? '/api/designs/' + id + '/status' : '/api/jobs/' + id;
    try {
        while (true) {
            const job = await requestJson(url);
            if (job.result) {
                if (persistent) {
                    $('req').value = job.result.requirements;
                    $('mode').value = job.result.mode;
                }
                showResult(job.result);
                $('status').textContent = '';
                break;
            }
            $('cancel').hidden = !persistent;
            $('cancel').disabled = Boolean(job.cancel_requested);
            const last = job.events.at(-1);
            $('status').textContent = job.cancel_requested ? 'Cancelación solicitada…'
                : last ? describeProgress(last) : 'Preparando consulta…';
            await pause(1000);
        }
    } finally {
        activeId = null;
        $('run').disabled = false;
        $('cancel').hidden = true;
    }
}

function showRequestError(error) {
    $('status').textContent = error.message;
}

$('run').onclick = async () => {
    const requirements = $('req').value.trim();
    if (!requirements) {
        $('status').textContent = 'Escriba los requisitos.';
        return;
    }
    $('run').disabled = true;
    $('status').textContent = 'Iniciando diseño…';
    try {
        const start = await requestJson(persistent ? '/designs' : '/api/design', {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({requirements, mode: $('mode').value})
        });
        if (persistent) window.history.replaceState(null, '', '/designs/' + start.job_id);
        await follow(start.job_id);
        await refreshHistory();
    } catch (error) {
        showRequestError(error);
    } finally {
        $('run').disabled = false;
    }
};

$('cancel').onclick = async () => {
    $('cancel').disabled = true;
    try {
        await requestJson('/designs/' + activeId + '/cancel', {method: 'POST'});
    } catch (error) {
        showRequestError(error);
        $('cancel').disabled = false;
    }
};
const originalShowResult=showResult;
showResult=function(r){originalShowResult(r);if(r.status==='ok'&&r.artifact?.coder_status==='fallback'){$('overview').insertAdjacentHTML('beforeend',`<p class="bad"><b>Advertencia:</b> el codificador falló. El DDL se generó con los tipos del diccionario. ${esc(r.artifact.coder_error)}</p>`)}};
if (persistent) {
    refreshHistory().catch(showRequestError);
    const id = location.pathname.split('/').at(2);
    if (id) follow(encodeURIComponent(id)).catch(showRequestError);
}
</script></body></html>'''


def serve(host, port, output_dir, client):
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    jobs = {}
    lock = Lock()

    def run_job(job_id, requirements, mode):
        def progress(event):
            with lock:
                event = {**event, "agent": event.get("agent") or jobs[job_id].get("current_agent")}
                if event["event"] == "started":
                    jobs[job_id]["current_agent"] = event["agent"]
                jobs[job_id]["events"].append(event)
                jobs[job_id]["events"] = jobs[job_id]["events"][-100:]
        try:
            result = design(requirements, client, mode, progress=progress)
            if result["status"] == "ok":
                result["postgres"] = validate_postgres(result["artifact"]["ddl"])
            target = output_dir / f"web_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.json"
            result["saved_as"] = str(target)
            target.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as exc:
            result = {"status": "error", "error": str(exc), "trace": []}
        with lock:
            jobs[job_id]["status"] = "finished"
            jobs[job_id]["result"] = result

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/api/jobs/"):
                job_id = self.path.rsplit("/", 1)[-1]
                with lock:
                    job = jobs.get(job_id)
                    snapshot = {"status": job["status"], "events": list(job["events"]), "result": job.get("result")} if job else None
                if snapshot is None:
                    self.send_error(404)
                else:
                    self._json(200, snapshot)
                return
            if self.path != "/":
                self.send_error(404)
                return
            content = HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def do_POST(self):
            if self.path != "/api/design":
                self.send_error(404)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if size < 1 or size > 100_000:
                    raise ValueError("La solicitud debe tener entre 1 y 100 000 bytes")
                data = json.loads(self.rfile.read(size))
                requirements = data["requirements"]
                mode = data.get("mode", "multi")
                if not isinstance(requirements, str) or not requirements.strip() or mode not in ("multi", "single"):
                    raise ValueError("Requisitos o modo inválidos")
                job_id = uuid4().hex
                with lock:
                    if len(jobs) >= 50:
                        for old in list(jobs):
                            if jobs[old]["status"] == "finished":
                                del jobs[old]
                                break
                    jobs[job_id] = {"status": "running", "events": [], "current_agent": None}
                Thread(target=run_job, args=(job_id, requirements, mode), daemon=True).start()
                self._json(202, {"job_id": job_id})
            except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
                self._json(400, {"error": str(exc)})

        def _json(self, status, data):
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    print(f"Interfaz disponible en http://{host}:{port}")
    ThreadingHTTPServer((host, port), Handler).serve_forever()
