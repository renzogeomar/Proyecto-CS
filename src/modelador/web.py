"""Interfaz web local sin dependencias externas."""

import json
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock, Thread
from uuid import uuid4

from .adapters.postgres import validate_postgres
from .pipeline import design
from .presentation import present_design

HTML = r'''<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Modelador 3FN</title><style>
:root{font-family:system-ui,sans-serif;color:#192b32;background:#f4f6f5}*{box-sizing:border-box}body{margin:0}header{background:#123b42;color:white;padding:2rem max(2rem,calc((100vw - 1120px)/2))}header h1{margin:0 0 .4rem;font-size:2rem}header p{margin:0;color:#cce3e1}main{max-width:1120px;margin:2rem auto;padding:0 1.5rem;display:grid;grid-template-columns:1fr 1fr;gap:1.4rem}.card{background:white;border:1px solid #d7e1df;border-radius:14px;padding:1.4rem;box-shadow:0 3px 15px #173b4010}.wide{grid-column:1/-1}label{font-weight:700;display:block;margin-bottom:.5rem}textarea{width:100%;min-height:320px;border:1px solid #adc1bd;border-radius:8px;padding:1rem;font:inherit;resize:vertical}button,select{font:inherit}button{background:#087b72;color:white;border:0;border-radius:8px;padding:.8rem 1.2rem;font-weight:700;cursor:pointer}button:disabled{opacity:.5}select{padding:.7rem;border:1px solid #adc1bd;border-radius:8px;margin-right:.6rem}.row{display:flex;align-items:center;gap:.5rem;margin-top:1rem;flex-wrap:wrap}.muted{color:#58706f}pre{white-space:pre-wrap;overflow:auto;background:#eef4f3;padding:1rem;border-radius:8px;font-size:.86rem}table{border-collapse:collapse;width:100%;font-size:.9rem}td,th{text-align:left;padding:.55rem;border-bottom:1px solid #dbe5e3}h2{margin-top:0;font-size:1.25rem}.ok{color:#087b72}.bad{color:#a33}details{border-top:1px solid #dbe5e3;padding:.7rem 0}@media(max-width:750px){main{grid-template-columns:1fr}.wide{grid-column:auto}}
</style></head><body data-storage="local"><header><h1>Modelador autónomo 3FN</h1><p>Requisitos → agentes → dependencias → diccionario → PostgreSQL</p></header><main>
<section id="quota-panel" class="card wide" hidden aria-live="polite">
<h2>Cuota de OpenRouter</h2><p id="quota-today"></p><p id="quota-tokens" class="muted"></p></section>
<section class="card"><h2>Nuevo diseño</h2><label for="req">Requisitos de negocio</label><textarea id="req" placeholder="Describa entidades, relaciones y reglas de negocio..."></textarea>
<details><summary>Aclarar requisitos</summary>
<p>Agrega al texto las reglas que puedas confirmar antes de diseñar.</p>
<ul>
<li>¿Qué dato o combinación identifica un registro de forma única? Indica el alcance de esa unicidad.</li>
<li>¿Cuántos registros pueden relacionarse en cada sentido? Indica si la relación es obligatoria.</li>
<li>¿Qué datos dependen de cada identificador y cuáles pertenecen a un detalle repetible?</li>
</ul></details>
<div class="row"><select id="mode" aria-label="Modo de diseño"><option value="multi">Sistema multiagente</option><option value="single">Un solo agente</option></select><button id="run">Diseñar</button><button id="cancel" hidden>Cancelar</button></div><p id="status" class="muted">La ejecución puede tardar varios minutos con un modelo local.</p></section>
<section class="card"><h2>Resultado</h2><div id="overview" class="muted">Ingrese requisitos y ejecute el diseño.</div><div id="tables"></div></section>
<section id="history" class="card wide" hidden><h2>Diseños recientes</h2><ul id="designs"></ul></section>
<section id="version-tools" class="card wide" hidden>
<h2>Versiones del diseño</h2>
<div class="row"><label for="stored-version">Versión</label><select id="stored-version"></select><span id="version-exports"></span></div>
<ul id="version-changes" hidden></ul>
<details id="edit-dependencies"><summary>Editar dependencias funcionales</summary>
<p class="muted">Usa comas para separar los atributos de cada lado.</p>
<div id="dependency-rows"></div>
<div class="row"><button id="add-dependency">Agregar dependencia</button><button id="save-version">Guardar nueva versión</button></div>
<p id="version-status" role="status"></p></details></section>
<section class="card wide"><h2>Auditoría y trazabilidad</h2><div id="audit"></div><details><summary>Respuestas de los agentes</summary><pre id="trace"></pre></details></section>
<section class="card wide"><h2>Diccionario de datos</h2><div id="dictionary"></div></section>
<section class="card wide"><h2>DDL PostgreSQL</h2>
<button id="copy-ddl" disabled>Copiar DDL</button><span id="copy-status" role="status"></span>
<pre id="ddl"></pre></section>
</main><script>
const $=id=>document.getElementById(id);const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
function describeProgress(event){
    if(event.event==='retrying') return `${event.agent}: reintentando la salida JSON · ${event.reason}`;
    if(event.event==='started' && event.attempt>1) return `${event.agent}: intento ${event.attempt}`;
    const parts=[`${event.agent||'Modelo'}: ${event.event}`];
    if(event.event==='waiting'){
        parts.push(`${event.elapsed} s`, `Razonamiento: ${event.thinking_chars??0} caracteres`, `Respuesta: ${event.response_chars??event.characters??0} caracteres`);
    }
    return parts.join(' · ');
}
function showResult(result) {
    const artifact = result.artifact;
    const checks = result.checks;
    const audit = artifact?.audit ?? result.trace?.findLast(entry => entry.design_audit)?.design_audit;
    const checksList = [
        ['Generación', checks.generation, {completed: 'Completada', error: 'Fallida', cancelled: 'Cancelada'}],
        ['DDL en PostgreSQL', checks.ddl, {passed: 'Válido', failed: 'Rechazado', unavailable: 'Validación no disponible', not_run: 'Sin validar'}],
        ['Normalización', checks.normalization, {passed: 'Aprobada', failed: 'No aprobada', not_run: 'Sin evaluar'}]
    ];
    $('overview').innerHTML = `<dl>${checksList.map(([label, state, names]) =>
        `<dt>${label}</dt><dd class="${['completed', 'passed'].includes(state) ? 'ok' : ['error', 'failed'].includes(state) ? 'bad' : 'muted'}">${names[state] ?? 'Pendiente'}</dd>`).join('')}</dl>`;
    if (result.model) {
        $('overview').insertAdjacentHTML('beforeend', `<p>${esc(result.model)} · ${esc(result.seconds)} s</p>`);
    }
    if (result.error) {
        const code = result.error_code ? ` <code>${esc(result.error_code)}</code>` : '';
        $('overview').insertAdjacentHTML('beforeend', `<p class="bad">${esc(result.error)}${code}</p>`);
    }
    if (result.postgres?.detail && checks.ddl !== 'passed') {
        $('overview').insertAdjacentHTML('beforeend', `<p>${esc(result.postgres.detail)}</p>`);
    }
    const review = result.requirements_review;
    if (review.warnings.length || review.assumptions.length) {
        const list = values => `<ul>${values.map(value => `<li>${esc(value)}</li>`).join('')}</ul>`;
        $('overview').insertAdjacentHTML('beforeend', `<h3>Advertencias del diseño</h3>${list(review.warnings)}
            ${review.assumptions.length ? `<details><summary>Supuestos del agente</summary>${list(review.assumptions)}</details>` : ''}`);
    }
    $('trace').textContent = JSON.stringify(result.trace ?? [], null, 2);
    $('audit').innerHTML = audit ? displayAudit(audit) : '';
    $('tables').innerHTML = artifact ? '<h3>Tablas</h3>' + artifact.tables.map(table =>
        `<p><b>${esc(table.name)}</b>${table.auto_named ? ' <small>(nombre automático)</small>' : ''}<br>
        ${table.columns.map(esc).join(', ')}<br><small>PK: ${table.primary_key.map(esc).join(', ')}</small></p>`).join('') : '';
    $('dictionary').innerHTML = artifact ? '<table><tr><th>Atributo</th><th>Tipo</th><th>Nulo</th><th>Descripción</th></tr>'
        + artifact.dictionary.map(column => `<tr><td>${esc(column.name)}</td><td>${esc(column.type)}</td>
            <td>${column.nullable ? 'Sí' : 'No'}</td><td>${esc(column.description)}</td></tr>`).join('') + '</table>' : '';
    $('ddl').textContent = artifact?.ddl ?? '';
    $('copy-ddl').disabled = !$('ddl').textContent;
    $('copy-status').textContent = '';
    if (artifact?.coder_status === 'fallback') {
        $('overview').insertAdjacentHTML('beforeend', '<p class="bad">Falló el codificador. Se usó el generador de SQL de respaldo.</p>');
    }
    if (result.saved_as) {
        $('overview').insertAdjacentHTML('beforeend', `<p class="muted">Archivo: ${esc(result.saved_as)}</p>`);
    }
}

function displayAudit(audit) {
    const counts = `<p>Atributos faltantes: ${audit.missing_attributes.length} · Dependencias no preservadas: ${audit.unpreserved_dependencies.length}</p>`;
    const details = audit.tables.map(table => {
        const determinant = columns => columns.map(esc).join(', ');
        const keys = table.candidate_keys.map(columns => '(' + determinant(columns) + ')').join(', ');
        const mismatch = table.primary_key_is_candidate === false ? ' · La PK declarada no es candidata.' : '';
        const missing = table.primary_key_missing_attributes?.length
            ? ' La PK no determina ' + determinant(table.primary_key_missing_attributes) + '.' : '';
        const violations = table.violations.map(fd => `<li>${determinant(fd.determinant)} → ${esc(fd.dependent)}</li>`).join('');
        return `<div><p>${esc(table.table)} · Claves candidatas: ${keys}${mismatch}${missing}</p>
            ${violations ? '<ul>' + violations + '</ul>' : ''}</div>`;
    }).join('');
    return counts + `<p class="muted">${esc(audit.note)}</p>` + details;
}
$('copy-ddl').onclick = async () => {
    try {
        await navigator.clipboard.writeText($('ddl').textContent);
        $('copy-status').textContent = ' DDL copiado.';
    } catch (_error) {
        $('copy-status').textContent = ' Selecciona el DDL para copiarlo.';
    }
};
const persistent = document.body.dataset.storage === 'postgres';
let activeId = null;
let currentVersion = null;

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

async function refreshUsage() {
    if (!persistent) return;
    try {
        const quota = await requestJson('/admin/usage');
        $('quota-panel').hidden = !quota.enabled;
        if (!quota.enabled) return;
        const format = new Intl.NumberFormat('es-PE');
        const counts = (name, data) => name + ' ' + data.used + '/' + data.limit + ' (' + data.remaining + ' disponibles)';
        $('quota-today').textContent = quota.utc_day + ' UTC · ' + counts('Llamadas', quota.calls) + ' · ' + counts('Diseños', quota.designs);
        $('quota-tokens').textContent = 'Tokens acumulados · Entrada ' + format.format(quota.tokens.input_tokens)
            + ' · Salida ' + format.format(quota.tokens.output_tokens)
            + ' · Razonamiento reportado ' + format.format(quota.tokens.reasoning_tokens);
    } catch (_error) {
        if (!$('quota-panel').hidden) $('quota-today').textContent = 'Cuota temporalmente no disponible.';
    }
}

function addDependency(determinant = [], dependent = []) {
    const row = document.createElement('div');
    row.className = 'row';
    for (const [label, attributes] of [['Determinante', determinant], ['Dependiente', dependent]]) {
        const input = document.createElement('input');
        input.setAttribute('aria-label', label);
        input.placeholder = label;
        input.value = attributes.join(', ');
        row.append(input);
    }
    const remove = document.createElement('button');
    remove.textContent = 'Quitar';
    remove.onclick = () => row.remove();
    row.append(remove);
    $('dependency-rows').append(row);
}

async function presentResult(result) {
    showResult(result);
    currentVersion = null;
    $('version-tools').hidden = true;
    if (!persistent || result.status !== 'ok' || !result.version) return;
    const id = encodeURIComponent(result.id);
    const versions = await requestJson('/api/designs/' + id + '/versions');
    const select = $('stored-version');
    select.replaceChildren(...versions.map(item => new Option('Versión ' + item.version, item.version)));
    select.value = result.version;
    $('version-exports').replaceChildren(...[
        ['ddl', 'SQL'], ['dictionary.csv', 'CSV'], ['dictionary.md', 'Markdown'], ['json', 'JSON'], ['er', 'Mermaid ER']
    ].map(([kind, label]) => {
        const link = document.createElement('a');
        link.href = '/designs/' + id + '/export/' + kind + '?version=' + result.version;
        link.textContent = label;
        link.style.marginInlineEnd = '0.75rem';
        return link;
    }));
    const changes = [
        ['Tablas añadidas', 'tables_added'], ['Tablas eliminadas', 'tables_removed'],
        ['Tablas modificadas', 'tables_changed'], ['Atributos nuevos con tipo TEXT', 'attributes_with_default_type']
    ].map(([label, key]) => [label, result.artifact.manual_edit?.[key] ?? []])
        .filter(([, values]) => values.length);
    $('version-changes').replaceChildren(...changes.map(([label, values]) => {
        const item = document.createElement('li');
        item.textContent = label + ': ' + values.join(', ');
        return item;
    }));
    $('version-changes').hidden = changes.length === 0;
    $('edit-dependencies').hidden = versions[0].version !== result.version;
    $('dependency-rows').replaceChildren();
    result.artifact.analysis.functional_dependencies.forEach(fd => addDependency(fd.determinant, fd.dependent));
    $('version-status').textContent = '';
    $('version-tools').hidden = false;
    currentVersion = result;
}

$('stored-version').onchange = async () => {
    if (!currentVersion) return;
    const id = encodeURIComponent(currentVersion.id);
    const version = $('stored-version').value;
    try {
        await presentResult(await requestJson('/api/designs/' + id + '/versions/' + version));
        window.history.replaceState(null, '', '/designs/' + id + '?version=' + version);
    } catch (error) {
        showRequestError(error);
    }
};

$('add-dependency').onclick = () => addDependency();
$('save-version').onclick = async () => {
    if (!currentVersion) return;
    const id = encodeURIComponent(currentVersion.id);
    const dependencies = [...$('dependency-rows').children].map(row => {
        const [determinant, dependent] = [...row.querySelectorAll('input')].map(
            input => input.value.split(',').map(name => name.trim()).filter(Boolean)
        );
        return {determinant, dependent};
    });
    $('save-version').disabled = true;
    try {
        const result = await requestJson('/designs/' + id + '/versions', {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({base_version: currentVersion.version, functional_dependencies: dependencies})
        });
        await presentResult(result);
        window.history.replaceState(null, '', '/designs/' + id + '?version=' + result.version);
        $('version-status').textContent = 'Versión guardada.';
    } catch (error) {
        $('version-status').textContent = error.message;
    } finally {
        $('save-version').disabled = false;
    }
};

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
                await presentResult(job.result);
                await refreshUsage();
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
if (persistent) {
    refreshHistory().catch(showRequestError);
    refreshUsage();
    const id = location.pathname.split('/').at(2);
    const version = new URLSearchParams(location.search).get('version');
    if (id && version) {
        requestJson('/api/designs/' + encodeURIComponent(id) + '/versions/' + encodeURIComponent(version))
            .then(result => {
                $('req').value = result.requirements;
                $('mode').value = result.mode;
                return presentResult(result);
            }).catch(showRequestError);
    } else if (id) {
        follow(encodeURIComponent(id)).catch(showRequestError);
    }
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
                    snapshot = {"status": job["status"], "events": list(job["events"]),
                                "result": present_design(job["result"]) if "result" in job else None} if job else None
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
