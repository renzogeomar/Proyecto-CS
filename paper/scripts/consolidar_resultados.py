"""Consolidación de solo las ejecuciones registradas en la matriz definitiva.

No realiza inferencias ni conexiones a bases. El manifiesto fija el corte inicial.
"""
import argparse
import csv
import hashlib
import json
import math
import os
import statistics
from pathlib import Path

PAPER = Path(__file__).resolve().parents[1]
ROOT = Path(os.environ.get('PAPER_REPO_ROOT', PAPER.parent)).resolve()
if not (ROOT/'runs/benchmark-definitivo').is_dir():
    ROOT = PAPER/'supplementary/evidencias'
METRICS = ('generation_success', 'structural_success', 'ddl_success', 'integral_success',
           'schema_success', 'success', 'agents_completed', 'fd_precision', 'fd_recall',
           'inferred_3nf', 'gold_3nf', 'lossless_join')
USAGE = ('load_seconds', 'prompt_eval_seconds', 'generation_seconds', 'input_tokens',
         'output_tokens', 'response_chars', 'thinking_chars')
RESOURCE = ('cpu_percent', 'ram_used_mib', 'gpu_percent', 'vram_used_mib')


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def read_csv(path):
    with path.open(newline='', encoding='utf-8') as handle:
        return list(csv.DictReader(handle))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_csv(path, rows):
    if not rows:
        return
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with path.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fields)
        writer.writeheader()
        writer.writerows(rows)


def aggregate(values):
    present = [v for v in values if v is not None]
    return sum(present) if present else None


def consolidate():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, default=PAPER/'data/corte_68.json')
    parser.add_argument('--new-cut', action='store_true', help='Crear otro manifiesto, sin sobrescribir uno existente')
    args = parser.parse_args()
    if args.new_cut and args.manifest.exists():
        raise ValueError('El manifiesto de un corte nuevo ya existe. Conservarlo y elegir otro nombre.')
    base = ROOT/'runs/benchmark-definitivo'
    protocol = read(base/'protocolo.json')
    available = sorted(base.glob('repeticion-*/*/estado.json'))
    included = [p for p in available if read(p)['state'] == 'recorded']
    if not args.manifest.exists():
        if args.manifest.name != 'corte_68.json' and not args.new_cut:
            raise ValueError('Crear un corte nuevo requiere --new-cut')
        if args.manifest.name == 'corte_68.json':
            assert len(included) == 68, 'El corte inicial requiere las 68 ejecuciones verificadas'
        manifest = {'description': 'Corte por pertenencia explícita, sin selección por resultado',
                    'states': {str(p.relative_to(ROOT)): digest(p) for p in included}}
        args.manifest.write_text(json.dumps(manifest, indent=2)+'\n')
    manifest = read(args.manifest)
    records, files, excluded, calls, resource_quality = [], {}, [], [], []
    identities, run_ids = set(), set()
    for relative, sha in manifest['states'].items():
        state_path = ROOT/relative
        assert digest(state_path) == sha, f'Estado modificado: {relative}'
        state = read(state_path)
        assert state['state'] == 'recorded'
        slot = state['slot']
        folder = state_path.parent/'evidencia'
        if not folder.exists():
            folder = ROOT/state['original_evidence']
        exp_path = folder/'experiment.json'
        experiment = read(exp_path)
        summaries = list(folder.glob('run*/summary.csv'))
        assert len(summaries) == 1
        summary_path = summaries[0]
        summary_rows = read_csv(summary_path)
        assert len(summary_rows) == 1
        summary = summary_rows[0]
        assert summary == state['summary'], f'Summary distinto: {relative}'
        result_path = summary_path.parent/f"{slot['case']}_{slot['mode']}.json"
        data = read(result_path)
        run, metrics = data['run'], data['metrics']
        provenance_path = summary_path.parent/'provenance.json'
        provenance = read(provenance_path)
        assert provenance == data['provenance'] == protocol['provenance']
        assert run['status'] in ('ok', 'error'), 'Interrupción no elegible'
        identity = tuple(slot[k] for k in ('repetition','configuration','case','mode','thermal'))
        assert identity not in identities
        identities.add(identity)
        assert experiment['run_id'] not in run_ids
        run_ids.add(experiment['run_id'])
        for key in ('model','case','mode','thermal'):
            assert experiment[key] == slot[key]
        assert run['model'] == slot['model']
        assert run['ollama_options'].get('deepseek_profile', '') == slot['profile']
        for key, value in protocol['options'].items():
            assert experiment['ollama_options'][key] == run['ollama_options'][key] == value
        assert experiment['ollama_limits'] == run['ollama_limits'] == protocol['limits']
        assert experiment['model_digest'] == protocol['model_digests'][slot['model']]
        assert experiment['ollama_version'] == protocol['ollama_version']
        residents = experiment['residents_before_benchmark']
        if slot['thermal'] == 'cold':
            assert residents == []
        else:
            assert len(residents) == 1 and residents[0]['digest'] == experiment['model_digest']
            assert residents[0]['context_length'] == protocol['options']['num_ctx']
        for key in METRICS:
            if key in metrics:
                assert str(metrics[key]) == summary[key], (identity, key)
        assert float(summary['seconds']) == run['seconds']
        trace = [t for t in run['trace'] if 'usage' in t]
        artifact = run.get('artifact', {})
        audit = artifact.get('audit')
        if audit is None:
            audit = next((t['design_audit'] for t in run['trace'] if 'design_audit' in t), None)
        row = dict(run_id=experiment['run_id'], repetition=slot['repetition'],
                   configuration=slot['configuration'], model=slot['model'], profile=slot['profile'] or 'standard',
                   case=slot['case'], mode=slot['mode'], load_state=slot['thermal'], status=run['status'],
                   seconds=run['seconds'], **{key: metrics.get(key) for key in METRICS},
                   postgres_status=data['postgres']['status'], coder_status=summary['coder_status'],
                   error_code=run.get('error_code'), error=run.get('error'),
                   evidence=str(result_path.relative_to(ROOT)), **provenance,
                   model_digest=experiment['model_digest'], ollama_version=experiment['ollama_version'],
                   options_json=json.dumps(run['ollama_options'],sort_keys=True),
                   limits_json=json.dumps(run['ollama_limits'],sort_keys=True),
                   first_chunk_seconds=trace[0]['usage'].get('first_chunk_seconds') if trace else None,
                   first_response_seconds=trace[0]['usage'].get('first_response_seconds') if trace else None,
                   agents_json=json.dumps([{k:t[k] for k in ('agent','status','attempt','error_code') if k in t} for t in run['trace']]),
                   local_audit_available=audit is not None,
                   local_3nf=audit.get('valid_3nf') if audit else None,
                   local_lossless=audit.get('lossless_join') if audit else None,
                   local_preservation=not audit['unpreserved_dependencies'] if audit else None,
                   local_missing_attributes=json.dumps(audit['missing_attributes']) if audit else None,
                   local_unpreserved=json.dumps(audit['unpreserved_dependencies']) if audit else None,
                   reference_preservation=(not metrics['gold_audit']['unpreserved_dependencies']) if metrics.get('gold_audit') else None,
                   reference_lossless=(metrics['gold_audit'].get('lossless_join')) if metrics.get('gold_audit') else None)
        for key in USAGE:
            row[key] = aggregate([t['usage'].get(key) for t in trace])
            if summary.get(key):
                assert math.isclose(float(summary[key]), row[key], abs_tol=1e-5)
        row['done_reasons'] = '|'.join(t['usage'].get('done_reason','not_recorded') for t in trace)
        row['failure_category'] = ('none' if metrics['integral_success'] else
                                   run.get('error_code') or ('missing_attributes_and_dependencies' if audit and audit['missing_attributes'] else 'other'))
        for t in trace:
            calls.append({'run_id':row['run_id'], 'configuration':row['configuration'],
                          'agent':t['agent'], 'attempt':t['attempt'], 'status':t['status'],
                          'seconds':t['seconds'], 'error_code':t.get('error_code'), **t['usage']})
        resources_path = folder/'resources.csv'
        samples = read_csv(resources_path)
        assert len(samples) == state['sample_count'] and len(samples) > 1
        times = [float(s['seconds']) for s in samples]
        assert all(b>a for a,b in zip(times,times[1:])), 'Tiempos no crecientes'
        assert all(s['model'] == slot['model'] and s['run_id'] == row['run_id'] for s in samples)
        assert {s['gpu_index'] for s in samples} == {'0'}, 'Revisar agregación multi-GPU'
        gaps = [b-a for a,b in zip(times,times[1:])]
        row.update(resource_samples=len(samples), resource_duration=times[-1]-times[0],
                   resource_max_gap_seconds=max(gaps), ram_total_mib=float(samples[0]['ram_total_mib']),
                   vram_total_mib=float(samples[0]['vram_total_mib']))
        for key in RESOURCE:
            values = [float(s[key]) for s in samples if s[key] != '']
            assert all(math.isfinite(v) and v>=0 for v in values)
            if key.endswith('percent'):
                assert all(v<=100 for v in values)
            row[key+'_mean'] = statistics.mean(values) if values else None
            row[key+'_max'] = max(values) if values else None
            row[key+'_n'] = len(values)
        stable_cpu=[float(s['cpu_percent']) for s in samples[1:] if s['cpu_percent']!='']
        row['cpu_after_first_mean']=statistics.mean(stable_cpu) if stable_cpu else None
        row['cpu_after_first_max']=max(stable_cpu) if stable_cpu else None
        row['cpu_after_first_n']=len(stable_cpu)
        resource_quality.append({k:row[k] for k in ('run_id','resource_samples','resource_duration','seconds','resource_max_gap_seconds',*[k+'_n' for k in RESOURCE])})
        records.append(row)
        for p in (state_path,exp_path,summary_path,provenance_path,result_path,resources_path):
            files[str(p.relative_to(ROOT))] = digest(p)
        original = ROOT/state['original_evidence']
        if original.exists() and original.resolve() != folder.resolve():
            for p in (exp_path,summary_path,provenance_path,result_path,resources_path):
                counterpart = original/p.relative_to(folder)
                assert counterpart.exists() and digest(counterpart)==digest(p), f'Copia divergente {p}'
    for p in available:
        if str(p.relative_to(ROOT)) not in manifest['states']:
            s = read(p)
            excluded.append({'evidence':str(p.relative_to(ROOT)), 'state':s['state'], 'reason':s.get('issue','fuera_del_corte')})
    for p in (ROOT/'runs/benchmark-incidencias').glob('*/estado.json'):
        s = read(p)
        excluded.append({'evidence':str(p.relative_to(ROOT)), 'state':s['state'], 'reason':s.get('issue')})
    write_csv(PAPER/'data/resultados_consolidados.csv', records)
    write_csv(PAPER/'data/intentos.csv', calls)
    write_csv(PAPER/'evidencias/calidad_recursos.csv',resource_quality)
    write_csv(PAPER/'evidencias/exclusiones.csv', excluded)
    (PAPER/'evidencias/sha256_archivos.json').write_text(json.dumps(files,indent=2)+'\n')
    (PAPER/'data/protocolo_publico.json').write_text(json.dumps(protocol,indent=2)+'\n')
    print(f'{len(records)} diseños consolidados; {len(files)} archivos verificados; {len(excluded)} exclusiones')


if __name__ == '__main__':
    consolidate()
