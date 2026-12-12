"""Extrae únicamente indicadores numéricos de las campañas de pares."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument('repo', type=Path)
parser.add_argument('revision', type=Path, help='Carpeta privada .revision')
args = parser.parse_args()
sys.path[:0] = [str(args.repo.resolve()/'src'), str(args.repo.resolve()/'scripts/revision')]
from ablation import evaluate

rows = []
for group in ['preliminar-gpu-libre-20261206', 'preliminar-tres-modelos', 'campana-semillas', 'campana-rschema-muestra']:
    folder = args.revision/group
    plan = json.loads((folder/'manifest.json').read_bytes())['tasks']
    for path in sorted((folder/'runs').glob('*.json')):
        data = path.read_bytes()
        record = json.loads(data)
        i = int(path.stem)-1
        task = record['task']
        assert task == plan[i]
        metric = record['metrics']
        row = dict(group=group, index=i+1, sha256=hashlib.sha256(data).hexdigest(),
                   model=task['configuration'], mode=task['method'], load=task['load'],
                   case=task['case'], pair=task['pair'], seed=task['seed'],
                   seconds=record['run']['seconds'], integral=metric['integral_v2'],
                   ddl=record['postgres']['status']=='passed', formal=metric['structural_success'])
        row['outcome'] = record['run'].get('error_code') or record['run']['status']
        row['fk_precision'] = (metric['foreign_keys'] or {}).get('precision')
        row['fk_recall'] = (metric['foreign_keys'] or {}).get('recall')
        row['fd_equivalent'] = (metric['functional_dependencies'] or {}).get('equivalent')
        if group.startswith('preliminar') and row['load']=='quality' and row['mode']=='single':
            ablation = evaluate(record)
            row['fixed'] = ([all(ablation[k].values()) for k in ('direct','synthetic')]
                            if ablation['status']=='compared' else None)
        rows.append(row)
dest = Path(__file__).resolve().parents[1]/'generated'
(dest/'indicadores.json').write_text(json.dumps(rows, indent=1)+'\n')
