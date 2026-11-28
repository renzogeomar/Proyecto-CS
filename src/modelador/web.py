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
:root{font-family:system-ui,sans-serif;color:#172f37;background:#eff4f3;--ink:#172f37;--muted:#526a70;--line:#d7e3e1;--teal:#086d66;--panel:#fff}
*{box-sizing:border-box}
[hidden]{display:none!important}
body{margin:0;line-height:1.55}
header{background:#10383e;color:#fff;padding:2.25rem max(1.25rem,calc((100% - 1200px)/2));border-bottom:4px solid #68beb0}
header h1{margin:0;font-size:clamp(1.55rem,4vw,2.45rem);letter-spacing:-.04em}
header p{margin:.25rem 0 0;color:#cfe9e4}
main{max-width:1240px;margin:1.5rem auto 3rem;padding:0 1.25rem;display:grid;grid-template-columns:minmax(280px,2fr) minmax(0,3fr);gap:1rem;align-items:start}
.card{min-width:0;background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:1.25rem;box-shadow:0 4px 16px #16383c09}
.wide{grid-column:1/-1}
h2,h3{line-height:1.25;margin:0 0 .8rem}
h2{font-size:1.2rem;letter-spacing:-.02em}h3{font-size:1rem}
p{margin:.5rem 0 .8rem}a{color:#075e60;text-underline-offset:.22em}
label{font-weight:650;display:block;margin-bottom:.25rem}
textarea,input,button,select{font:inherit}
textarea,input,select{color:var(--ink);border:1px solid #aebfbe;border-radius:8px;background:#fff;padding:.65rem .75rem;min-width:0}
textarea{width:100%;min-height:11rem;resize:vertical}
select{width:100%}
button{background:var(--teal);color:#fff;border:1px solid transparent;border-radius:8px;padding:.6rem .9rem;font-weight:650;cursor:pointer}
button:disabled{opacity:.5;cursor:default}
button.secondary{background:#fff;color:var(--teal);border-color:#a9c3bf}
:focus-visible{outline:3px solid #167268;outline-offset:3px}
.row{display:flex;align-items:center;gap:.55rem;margin-top:.7rem;flex-wrap:wrap}
.profile-grid{display:grid;grid-template-columns:minmax(100px,1fr) minmax(0,2fr);gap:.65rem;margin-bottom:.65rem}
.muted{color:var(--muted)}
pre{white-space:pre-wrap;overflow:auto;overflow-wrap:anywhere;background:#f0f5f4;padding:1rem;border-radius:8px;font-size:.85rem}
table{border-collapse:collapse;width:100%;font-size:.9rem}
td,th{text-align:left;vertical-align:top;padding:.55rem;border-bottom:1px solid var(--line)}
th{background:#f0f5f4}
.scroll{overflow:auto}
.metrics,.checks{display:grid;grid-template-columns:repeat(auto-fit,minmax(155px,1fr));gap:.6rem;margin:.65rem 0}
.metric,.check{background:#f4f8f7;border:1px solid var(--line);border-radius:9px;padding:.65rem .7rem}
.metric strong,.check dd{display:block;margin:.15rem 0 0;font-weight:700;overflow-wrap:anywhere}
.metric p{margin:0;font-size:.85rem}.check dt,.metric small{color:var(--muted);font-size:.83rem}
.ok{color:#086151}.bad{color:#a22936}
.error-box{background:#fdf3f3;border-left:4px solid #a22936;border-radius:6px;padding:.65rem .85rem}
details{border-top:1px solid var(--line);padding:.6rem 0;margin-top:.65rem}
summary{cursor:pointer;color:var(--teal);font-weight:650}
.export-link{display:inline-block;background:#eaf4f1;border-radius:7px;padding:.3rem .55rem;font-weight:650}
#req[aria-invalid=true]{border-color:#a22936}
#status[aria-busy=true]::before{content:"";display:inline-block;width:.7rem;height:.7rem;margin-right:.5rem;border:2px solid #adc8c5;border-top-color:var(--teal);border-radius:50%;animation:spin 1s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}
@media(prefers-reduced-motion:reduce){#status[aria-busy=true]::before{animation:none}}
#diagram{display:block;background:#f4f8f7;border:1px solid var(--line);border-radius:9px}
#designs li,#relations li{margin:.25rem 0;overflow-wrap:anywhere}
@media(max-width:780px){main{grid-template-columns:1fr;padding:0 .85rem}.card{padding:1rem}.wide{grid-column:auto}.profile-grid{grid-template-columns:1fr}}
</style></head><body data-storage="local"><header><h1>Modelador autónomo 3FN</h1><p>Requisitos → agentes → dependencias → diccionario → PostgreSQL</p>
<button id="logout" class="secondary" hidden>Cerrar sesión</button></header><main>
<section id="quota-panel" class="card wide" hidden aria-labelledby="quota-title">
<h2 id="quota-title">Consumo de OpenRouter</h2>
<p id="quota-active" class="muted"></p>
<div id="quota-metrics" class="metrics"></div>
<p id="quota-today" class="muted" role="status"></p>
<p id="quota-external" class="muted" hidden>Los límites internos se cuentan en PostgreSQL. OpenRouter y su proveedor aplican límites externos independientes que pueden devolver HTTP 429. Su saldo no se consulta.
<a href="https://openrouter.ai/docs/api/reference/limits" target="_blank" rel="noopener noreferrer">Límites externos</a></p>
</section>
<section class="card"><h2>Nuevo diseño</h2>
<div id="profile-picker" class="profile-grid" hidden>
<div><label for="provider">Proveedor</label><select id="provider"></select></div>
<div><label for="model">Modelo</label><select id="model"></select></div>
</div>
<div id="effective-limits" class="muted"></div>
<label for="req">Requisitos de negocio</label>
<textarea id="req" placeholder="Describe las entidades, relaciones y reglas de negocio que quieras modelar"></textarea>
<details id="clarify-requirements"><summary>Aclarar requisitos</summary>
<p>Agrega al texto las reglas que puedas confirmar antes de diseñar.</p>
<ul>
<li>¿Qué dato o combinación identifica un registro de forma única? Indica el alcance de esa unicidad.</li>
<li>¿Cuántos registros pueden relacionarse en cada sentido? Indica si la relación es obligatoria.</li>
<li>¿Qué datos dependen de cada identificador y cuáles pertenecen a un detalle repetible?</li>
</ul></details>
<label for="mode">Modo de diseño</label>
<select id="mode"><option value="multi">Sistema multiagente</option><option value="single">Un solo agente</option></select>
<div class="row"><button id="run" disabled>Diseñar</button><button id="cancel" class="secondary" hidden>Cancelar</button></div>
<p id="status" class="muted" role="status">Preparando la interfaz…</p>
</section>
<section class="card"><h2>Resultado</h2><div id="overview">Elige la configuración e ingresa tus requisitos.</div></section>
<section id="history" class="card wide" hidden><h2>Diseños recientes</h2><ul id="designs"></ul></section>
<section id="version-tools" class="card wide" hidden>
<h2>Versiones del diseño</h2>
<div class="row"><label for="stored-version">Versión</label><select id="stored-version"></select><span id="version-exports"></span></div>
<ul id="version-changes" hidden></ul>
<details id="edit-dependencies"><summary>Editar dependencias funcionales</summary>
<p class="muted">Usa comas para separar los atributos de cada lado.</p>
<div id="dependency-rows"></div>
<div class="row"><button id="add-dependency" class="secondary">Agregar dependencia</button><button id="save-version">Guardar nueva versión</button></div>
<p id="version-status" role="status"></p></details></section>
<section class="card wide"><h2>Auditoría y trazabilidad</h2><div id="audit"></div><details><summary>Respuestas de los agentes</summary><pre id="trace"></pre></details></section>
<section id="schema-panel" class="card wide" hidden>
<h2>Esquema relacional</h2>
<div class="scroll" tabindex="0" aria-label="Vista desplazable del diagrama">
<canvas id="diagram" role="img" aria-label="Diagrama entidad-relación. El detalle de claves y referencias aparece debajo."></canvas>
</div>
<div id="tables" class="scroll"></div><p id="relations-source" class="muted"></p><ul id="relations"></ul>
<h3>Dependencias funcionales</h3><ul id="functional-dependencies"></ul>
</section>
<section id="dictionary-panel" class="card wide" hidden><h2>Diccionario de datos</h2><div id="dictionary" class="scroll"></div></section>
<section id="ddl-panel" class="card wide" hidden><h2>DDL PostgreSQL</h2>
<button id="copy-ddl" class="secondary" disabled>Copiar DDL</button><span id="copy-status" role="status"></span>
<pre id="ddl"></pre></section>
</main><script>
const $=id=>document.getElementById(id);const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
function describeProgress(event){
    if(event.event==='retrying') return `${event.agent}: reintentando la salida JSON${event.reason ? " · " + event.reason : ""}`;
    if(event.event==='started' && event.attempt>1) return `${event.agent}: intento ${event.attempt}`;
    const parts=[`${event.agent||'Modelo'}: ${event.event}`];
    if(event.event==='waiting'){
        parts.push(`${event.elapsed} s`, `Razonamiento: ${event.thinking_chars??0} caracteres`, `Respuesta: ${event.response_chars??event.characters??0} caracteres`);
    }
    return parts.join(' · ');
}
const errorTitles = {
    ollama_output_limit: 'Presupuesto de salida agotado', content_truncated: 'Salida truncada',
    ollama_context_limit: 'Ventana de contexto agotada', ollama_json_incomplete: 'JSON incompleto',
    ollama_length_limit: 'Límite de longitud sin identificar', ollama_json_invalid: 'JSON malformado',
    content_invalid_json: 'JSON malformado', ollama_timeout: 'Tiempo agotado', provider_timeout: 'Tiempo agotado',
    ollama_schema_mismatch: 'La salida incumple el esquema', schema_mismatch: 'La salida incumple el esquema',
    ollama_degenerate_output: 'Generación repetitiva detenida',
    ollama_array_limit: 'La respuesta supera el límite de elementos',
    attributes_duplicate: 'La respuesta contiene atributos duplicados',
    attributes_outside_universe: 'La respuesta usa atributos sin declarar',
    ollama_design_time_limit: 'Plazo global del diseño agotado',
    ollama_design_call_limit: 'Límite de consultas del diseño agotado',
    ollama_design_token_limit: 'Presupuesto global de tokens agotado',
    case_attribute_limit: 'El caso supera el límite de atributos', table_attribute_limit: 'La tabla supera el límite de atributos',
    quota_exhausted: 'Cuota interna agotada', http_rate_limited: 'Límite externo de OpenRouter',
    ollama_error: 'Ollama no pudo responder', ollama_stream_incomplete: 'Conexión interrumpida con Ollama',
    transport_error: 'OpenRouter no está disponible', http_error: 'OpenRouter rechazó la solicitud',
    provider_refusal: 'El proveedor rechazó la respuesta'
};
const outcomes = {
    completed: 'Completada', error: 'Fallida', cancelled: 'Cancelada', passed: 'Verificado',
    failed: 'No cumple', unavailable: 'No disponible', not_run: 'Sin evaluar',
    not_applicable: 'No aplica', unverified: 'Sin verificar'
};
function showResult(result) {
    const artifact = result.artifact;
    const checks = result.checks;
    const audit = artifact?.audit ?? result.trace?.findLast(entry => entry.design_audit)?.design_audit;
    const checksList = [
        ['Generación', checks.generation], ['JSON', checks.json], ['Estructura y PK', checks.structure],
        ['Tercera forma normal', checks.normalization], ['Cobertura de atributos', checks.attributes],
        ['Preservación de dependencias', checks.dependencies], ['Unión sin pérdida', checks.lossless_join],
        ['DDL en PostgreSQL', checks.ddl]
    ];
    $('overview').innerHTML = `<p class="muted">${esc(result.provider)} · ${esc(result.model)} · ${esc(result.mode)} · ${esc(result.seconds)} s</p>
        <dl class="checks">${checksList.map(([label, state]) =>
            `<div class="check"><dt>${label}</dt><dd class="${['completed', 'passed'].includes(state) ? 'ok' : ['error', 'failed'].includes(state) ? 'bad' : 'muted'}">${outcomes[state] ?? 'Pendiente'}</dd></div>`).join('')}</dl>`;
    if (result.error) {
        const title = Object.hasOwn(errorTitles, result.error_code) ? errorTitles[result.error_code] : 'La ejecución terminó con un error';
        const code = result.error_code ? ` <code>${esc(result.error_code)}</code>` : '';
        $('overview').insertAdjacentHTML('beforeend', `<div class="error-box" role="alert"><strong>${title}</strong>${code}<p>${esc(result.error)}</p></div>`);
        if (['case_attribute_limit', 'table_attribute_limit'].includes(result.error_code)) {
            $('overview').insertAdjacentHTML('beforeend', '<button id="refine-requirements" class="secondary">Acotar requisitos</button>');
            $('refine-requirements').onclick = () => {
                $('clarify-requirements').open = true;
                $('req').focus();
            };
        }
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
    for (const panel of ['schema-panel', 'dictionary-panel', 'ddl-panel']) $(panel).hidden = !artifact;
    if (artifact) displaySchema(artifact, result.references);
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

function displaySchema(artifact, references) {
    const tables = artifact.tables;
    const keys = references.foreign_keys;
    const foreignColumns = new Map(tables.map(table => [table.name, new Set()]));
    for (const key of keys) {
        for (const attr of key.columns) foreignColumns.get(key.source_table)?.add(attr);
    }
    const tags = (table, attr) => [table.primary_key.includes(attr) ? 'PK' : '',
        foreignColumns.get(table.name)?.has(attr) ? 'FK' : ''].filter(Boolean).join(' · ');
    drawDiagram(tables, keys, tags);
    $('tables').innerHTML = '<table><thead><tr><th>Tabla</th><th>Columnas</th><th>Clave primaria</th></tr></thead><tbody>'
        + tables.map(table => `<tr><th scope="row">${esc(table.name)}${table.auto_named ? ' <small>(nombre automático)</small>' : ''}</th>
            <td>${table.columns.map(esc).join(', ')}</td><td>${table.primary_key.map(esc).join(', ')}</td></tr>`).join('') + '</tbody></table>';
    $('relations').innerHTML = keys.map(fk => `<li><code>${esc(fk.source_table)} (${fk.columns.map(esc).join(', ')})</code>
        → <code>${esc(fk.target_table)} (${fk.referenced_columns.map(esc).join(', ')})</code></li>`).join('');
    $('relations-source').textContent = !keys.length ? 'Sin referencias en esta vista.'
        : references.source === 'inferred' ? 'Referencias inferidas para visualizar esta versión histórica.'
            : 'Referencias guardadas con el artefacto.';
    $('functional-dependencies').innerHTML = artifact.analysis.functional_dependencies.map(fd =>
        `<li><code>${fd.determinant.map(esc).join(', ')} → ${fd.dependent.map(esc).join(', ')}</code></li>`).join('');
    $('dictionary').innerHTML = '<table><thead><tr><th>Atributo</th><th>Tipo</th><th>Nulo</th><th>Descripción</th></tr></thead><tbody>'
        + artifact.dictionary.map(column => `<tr><td>${esc(column.name)}</td><td>${esc(column.type)}</td>
            <td>${column.nullable ? 'Sí' : 'No'}</td><td>${esc(column.description)}</td></tr>`).join('') + '</tbody></table>';
}

function drawDiagram(tables, keys, tags) {
    const canvas = $('diagram');
    const ctx = canvas.getContext('2d');
    if (!ctx || !tables.length) return;
    const columns = Math.min(tables.length, 3);
    const width = 246, gap = 48, inset = 25, row = 20;
    const height = Math.max(...tables.map(table => table.columns.length)) * row + 52;
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    const surfaceWidth = columns * (width + gap) - gap + inset * 2;
    const surfaceHeight = Math.ceil(tables.length / columns) * (height + gap) - gap + inset * 2;
    canvas.width = surfaceWidth * ratio;
    canvas.height = surfaceHeight * ratio;
    canvas.style.width = surfaceWidth + 'px';
    canvas.style.height = surfaceHeight + 'px';
    ctx.scale(ratio, ratio);
    const boxes = new Map(tables.map((table, index) => [table.name, {
        x: inset + (index % columns) * (width + gap),
        y: inset + Math.floor(index / columns) * (height + gap)
    }]));
    ctx.strokeStyle = '#277d76';
    ctx.lineWidth = 1.5;
    for (const fk of keys) {
        const a = boxes.get(fk.source_table), b = boxes.get(fk.target_table);
        if (!a || !b) continue;
        const fromX = a.x === b.x ? a.x + width : a.x < b.x ? a.x + width : a.x;
        const toX = a.x === b.x ? b.x + width : a.x < b.x ? b.x : b.x + width;
        const fromY = a.y + 22, toY = b.y + 22;
        const bend = a.x === b.x ? fromX + gap / 2 : (fromX + toX) / 2;
        ctx.beginPath();
        ctx.moveTo(fromX, fromY);
        ctx.bezierCurveTo(bend, fromY, bend, toY, toX, toY);
        ctx.stroke();
        ctx.beginPath();
        ctx.arc(toX, toY, 3, 0, Math.PI * 2);
        ctx.fillStyle = '#277d76';
        ctx.fill();
    }
    for (const table of tables) {
        const {x, y} = boxes.get(table.name);
        ctx.fillStyle = '#fff';
        ctx.fillRect(x, y, width, table.columns.length * row + 42);
        ctx.strokeStyle = '#a6c1bc';
        ctx.strokeRect(x, y, width, table.columns.length * row + 42);
        ctx.fillStyle = '#14524e';
        ctx.fillRect(x, y, width, 30);
        ctx.fillStyle = '#fff';
        ctx.font = 'bold 13px system-ui';
        ctx.fillText(table.name, x + 10, y + 20, width - 20);
        ctx.font = '12px monospace';
        table.columns.forEach((attr, index) => {
            const baseline = y + 48 + index * row;
            ctx.fillStyle = '#23454a';
            ctx.fillText(attr, x + 10, baseline, width - 75);
            ctx.fillStyle = '#146057';
            ctx.fillText(tags(table, attr), x + width - 60, baseline, 55);
        });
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

const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content;
async function requestJson(url, options) {
    const headers = new Headers(options?.headers);
    if (csrfToken && options?.method === 'POST') headers.set('X-CSRF-Token', csrfToken);
    const response = await fetch(url, {...options, headers, referrerPolicy: 'same-origin'});
    if (response.status === 401 && csrfToken) location.assign('/login');
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
        const detail = data.error || data.detail;
        const error = Error(typeof detail === 'string' ? detail : 'No se pudo completar la solicitud.');
        error.code = data.error_code;
        throw error;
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
        const label = ({ok: 'generado', error: 'fallido', cancelled: 'cancelado', queued: 'en cola', running: 'en curso'})[design.status];
        link.textContent = new Date(design.created_at).toLocaleString('es-PE') + ' · ' + design.model + ' · ' + design.mode + ' · ' + label;
        listItem.append(link);
        return listItem;
    }));
}

let profiles = [];
let usageRevision = 0;

function activeProfile() {
    return profiles.find(profile => profile.provider === $('provider').value && profile.model === $('model').value);
}

function setModels(preferred) {
    const available = profiles.filter(profile => profile.provider === $('provider').value);
    $('model').replaceChildren(...available.map(profile => new Option(profile.model, profile.model)));
    if (available.some(profile => profile.model === preferred)) $('model').value = preferred;
    showLimits();
}
function syncProfile(profile) {
    if (profile && profiles.some(item => item.provider === profile.provider && item.model === profile.model)) {
        $('provider').value = profile.provider;
        setModels(profile.model);
    }
}
function showLimits() {
    const profile = activeProfile();
    if (!profile) return;
    const lim = profile.limits;
    const output = lim.output_tokens ?? 'según el modelo';
    const caps = lim.agent_output_tokens;
    const outputLabel = caps && $('mode').value === 'multi'
        ? `Salida por agente ${caps.analyst} / ${caps.dictionary} / ${caps.coder} tokens (analista / diccionario / codificador)`
        : `Salida ${output}`;
    const limits = [
        `Contexto ${lim.context_tokens ?? 'sin dato del proveedor'}`, outputLabel,
        `Tiempo por consulta ${lim.timeout_seconds ?? 'sin dato'} s`,
        `${lim.case_attributes} atributos por síntesis multi`, `${lim.table_attributes} por tabla`,
        ...(lim.calls_per_run == null ? [] : [`${lim.calls_per_run} llamadas por diseño`]),
        ...(lim.design_output_tokens == null ? [] : [`${lim.design_output_tokens} tokens de salida por diseño`]),
        ...(lim.design_seconds == null ? [] : [`${lim.design_seconds} s por diseño`]),
        ...(lim.retry_output_tokens == null ? [] : [`Reintento hasta ${lim.retry_output_tokens} tokens según el contexto`])
    ];
    $('effective-limits').textContent = limits.join(' · ');
    $('req').maxLength = lim.requirements_chars;
}

async function loadProfiles() {
    const config = await requestJson('/api/generation-options');
    profiles = config.profiles;
    $('provider').replaceChildren(...[...new Set(profiles.map(profile => profile.provider))]
        .map(name => new Option(({ollama: 'Ollama', openrouter: 'OpenRouter'})[name] ?? name, name)));
    $('provider').value = config.default.provider;
    setModels(config.default.model);
    $('profile-picker').hidden = false;
    $('run').disabled = false;
    $('status').textContent = '';
}

$('provider').onchange = () => { setModels(); refreshUsage(); };
$('model').onchange = () => { showLimits(); refreshUsage(); };
$('mode').onchange = showLimits;

async function refreshUsage(profile = activeProfile()) {
    if (!persistent) return;
    const revision = ++usageRevision;
    const allowed = profile && profiles.some(item => item.provider === profile.provider && item.model === profile.model);
    const params = allowed ? '?' + new URLSearchParams({provider: profile.provider, model: profile.model}) : '';
    try {
        const quota = await requestJson('/admin/usage' + params, {cache: 'no-store', signal: AbortSignal.timeout(4000)});
        if (revision !== usageRevision) return;
        $('quota-panel').hidden = false;
        $('quota-active').textContent = `Proveedor activo ${quota.active.provider} · ${quota.active.model}`;
        $('quota-external').hidden = !quota.enabled;
        if (!quota.enabled) {
            $('quota-metrics').replaceChildren();
            $('quota-today').textContent = 'OpenRouter no está habilitado en este servidor.';
            return;
        }
        const number = new Intl.NumberFormat('es-PE');
        const item = (label, value, detail) => `<div class="metric"><small>${label}</small><strong>${esc(value)}</strong><p>${esc(detail)}</p></div>`;
        const count = (label, data) => item(label, `${data.used} de ${data.limit}`, `${data.remaining} disponibles hoy`);
        $('quota-metrics').innerHTML = count('Diseños', quota.designs) + count('Llamadas', quota.calls)
            + item('Tokens de entrada', number.format(quota.tokens.input_tokens), 'Acumulados')
            + item('Tokens de salida', number.format(quota.tokens.output_tokens), 'Acumulados')
            + item('Tokens de razonamiento', number.format(quota.tokens.reasoning_tokens), 'Reportados');
        const renewal = new Intl.DateTimeFormat('es-PE', {dateStyle: 'medium', timeStyle: 'short', timeZone: 'UTC'}).format(new Date(quota.renews_at));
        $('quota-today').textContent = `Renovación interna ${renewal} ${quota.timezone}${quota.active.provider === 'ollama' ? ' · Ollama no consume este saldo.' : ''}`;
    } catch (_error) {
        if (revision !== usageRevision) return;
        $('quota-panel').hidden = false;
        $('quota-today').textContent = 'Consumo temporalmente no disponible.';
    }
}

function setBusy(busy) {
    $('run').disabled = busy || (persistent && !activeProfile());
    $('status').setAttribute('aria-busy', String(busy));
    for (const id of ['provider', 'model', 'mode']) $(id).disabled = busy;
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
        link.className = 'export-link';
        link.style.marginInlineEnd = '.35rem';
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
    $('stored-version').disabled = true;
    try {
        await presentResult(await requestJson('/api/designs/' + id + '/versions/' + version));
        window.history.replaceState(null, '', '/designs/' + id + '?version=' + version);
    } catch (error) {
        showRequestError(error);
    } finally {
        $('stored-version').disabled = false;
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
    $('stored-version').disabled = true;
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
        $('stored-version').disabled = false;
    }
};

async function follow(id) {
    activeId = id;
    setBusy(true);
    const url = persistent ? '/api/designs/' + id + '/status' : '/api/jobs/' + id;
    try {
        while (true) {
            const job = await requestJson(url, {cache: 'no-store'});
            if (job.result) {
                if (persistent) {
                    $('req').value = job.result.requirements;
                    $('mode').value = job.result.mode;
                    syncProfile(job.profile);
                }
                await presentResult(job.result);
                if (persistent) await refreshUsage(job.profile);
                $('status').textContent = '';
                break;
            }
            $('cancel').hidden = !persistent;
            $('cancel').disabled = Boolean(job.cancel_requested);
            if (persistent) refreshUsage(job.profile);
            const last = job.events.at(-1);
            $('status').textContent = job.cancel_requested ? 'Cancelación solicitada…'
                : last ? describeProgress(last) : 'Preparando consulta…';
            await pause(1000);
        }
    } finally {
        activeId = null;
        setBusy(false);
        $('cancel').hidden = true;
    }
}

function showRequestError(error) {
    $('status').textContent = error.message;
}

$('run').onclick = async () => {
    const requirements = $('req').value.trim();
    if (!requirements) {
        $('status').textContent = 'Escribe los requisitos.';
        $('req').setAttribute('aria-invalid', 'true');
        $('req').focus();
        return;
    }
    const profile = activeProfile();
    $('req').removeAttribute('aria-invalid');
    setBusy(true);
    $('status').textContent = 'Iniciando diseño…';
    try {
        const start = await requestJson(persistent ? '/designs' : '/api/design', {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({requirements, mode: $('mode').value,
                ...(profile ? {provider: profile.provider, model: profile.model} : {})})
        });
        if (persistent) window.history.replaceState(null, '', '/designs/' + start.job_id);
        await follow(start.job_id);
        await refreshHistory();
    } catch (error) {
        showRequestError(error);
    } finally {
        setBusy(false);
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
$('logout').onclick = async () => {
    try {
        await requestJson('/logout', {method: 'POST'});
        location.assign('/login');
    } catch (error) {
        showRequestError(error);
    }
};
async function initialize() {
    if (!persistent) {
        setBusy(false);
        $('status').textContent = '';
        return;
    }
    await loadProfiles();
    refreshHistory().catch(showRequestError);
    refreshUsage();
    const id = location.pathname.split('/').at(2);
    const version = new URLSearchParams(location.search).get('version');
    if (id && version) {
        requestJson('/api/designs/' + encodeURIComponent(id) + '/versions/' + encodeURIComponent(version))
            .then(result => {
                $('req').value = result.requirements;
                $('mode').value = result.mode;
                syncProfile(result);
                refreshUsage();
                return presentResult(result);
            }).catch(showRequestError);
    } else if (id) {
        follow(encodeURIComponent(id)).catch(showRequestError);
    }
}
initialize().catch(showRequestError);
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
