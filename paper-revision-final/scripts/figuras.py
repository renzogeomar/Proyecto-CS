"""Regenera las figuras vectoriales desde indicadores públicos, sin proveedores."""
import json
from pathlib import Path
from statistics import median

import matplotlib.pyplot as plt
import numpy as np

root = Path(__file__).resolve().parents[1]
rows = json.loads((root/'generated/indicadores.json').read_text())
plt.rcParams.update({'font.size':9,'pdf.fonttype':42})
def save(fig,name):
    fig.tight_layout()
    fig.savefig(root/'figures'/f'{name}.pdf',bbox_inches='tight',metadata={'CreationDate':None})
    plt.close(fig)

p = [r for r in rows if r['group'].startswith('preliminar')]
fixed = [r['fixed'] for r in p if r.get('fixed') is not None]
scores = list(map(sum,zip(*fixed)))
assert len(fixed)==12 and scores==[6,12]
fig,ax=plt.subplots(figsize=(3.5,1.5))
ax.barh(['Propuesta directa','Síntesis'],scores,color=['#777777','#246888'])
ax.set_xticks(range(0,len(fixed)+1,2))
ax.set(xlim=(0,len(fixed)),xlabel='Propuestas que aprueban con las mismas DF')
save(fig,'sintesis')
quality=[r for r in rows if r['load']=='quality' and r['group']!='campana-rschema-muestra']
models=['qwen4b','qwen9b','gemma3-4b','llama31-8b','ministral3-3b']
matrix=[[sum(r['integral'] is True for r in quality if (r['model'],r['mode'],r['seed'])==(m,mode,s))
         for mode in ['single','multi'] for s in [42,11,23]] for m in models]
fig,ax=plt.subplots(figsize=(4,2.35))
ax.imshow(matrix,cmap='Blues',vmin=0,vmax=3,aspect='auto')
for (i,j),n in np.ndenumerate(matrix):
    ax.text(j,i,str(n),ha='center',va='center',color='white' if n>=2 else 'black')
ax.set_xticks(range(6),['S42','S11','S23','M42','M11','M23'])
ax.set_yticks(range(5),['Qwen 4B','Qwen 9B','Gemma','Llama','Ministral'])
save(fig,'semillas')
pairs={}
for r in p:
    if r['load'] in ('cold','warm'):
        pairs.setdefault((r['model'],r['mode'],r['case'],r['pair']),{})[r['load']]=r
deltas=sorted(v['warm']['seconds']-v['cold']['seconds'] for v in pairs.values() if all(t['integral'] for t in v.values()))
assert len(deltas)==13
fig,ax=plt.subplots(figsize=(3.5,1.75))
ax.scatter(deltas,range(1,len(deltas)+1),color='#246888');ax.axvline(0,color='black',lw=.7)
ax.set(xlabel='Warm menos cold (s)',ylabel='Par ordenado')
save(fig,'latencia')
ext=[r for r in rows if r['group']=='campana-rschema-muestra']
fig,ax=plt.subplots(figsize=(3.5,1.6))
values=[sum(r['formal'] for r in ext),sum(r['ddl'] for r in ext),sum(r['integral'] is True for r in ext)]
ax.barh(['Auditoría local /60','DDL /60','Integral /30'],values,color='#246888')
for i,n in enumerate(values): ax.text(n+.6,i,str(n),va='center')
ax.set(xlim=(0,60),xlabel='Intentos aprobados')
save(fig,'externos')
print('Pares, mediana y extremos',len(deltas),median(deltas),min(deltas),max(deltas), 'externos',values)

from collections import Counter

def tabla(caption, spec, header, lines):
    return '\n'.join([r'\begin{table}[t]\caption{'+caption+r'}\centering\footnotesize',
                      r'\begin{tabular}{'+spec+r'}\toprule',header+r'\\\midrule',
                      *(line+r'\\' for line in lines),r'\bottomrule\end{tabular}\end{table}'])
formats={'ok':'Esquema devuelto','error':'Otro error registrado','attributes_duplicate':'Atributo repetido',
         'attributes_outside_universe':'Atributo fuera del universo','ollama_output_limit':'Límite de salida',
         'inconsistent_primary_key':'PK incompatible'}
counts=Counter(r['outcome'] for r in ext)
fail=tabla('Desenlace por intento externo','lr','Desenlace & Intentos',
           [f'{formats[key]} & {n}' for key,n in counts.most_common()])
def externas(label,records):
    fk=[r for r in records if r['fk_precision'] is not None]
    eq=[r['fd_equivalent'] for r in records if r['fd_equivalent'] is not None]
    return f"{label} & {sum(eq)}/{len(eq)} & {len(fk)} & {np.mean([r['fk_precision'] for r in fk]):.3f} & {np.mean([r['fk_recall'] for r in fk]):.3f}".replace('.',',')
metrics=tabla('Acuerdo con la referencia por bloque. DF equivalentes sobre evaluables y medias de FK',
              'lrrrr','Bloque & DF & $n$ FK & Prec. & Cob.',
              [externas('Calidad',[r for r in p if r['load']=='quality']),
               externas('Semillas',[r for r in rows if r['group']=='campana-semillas']),
               externas('RSchema',ext)])
(root/'generated/tablas-auditadas.tex').write_text(metrics+'\n'+fail+'\n')
def successes(records):
    return sum(r['integral'] is True for r in records)

seeds = [r for r in rows if r['group']=='campana-semillas']
pilot = [r for r in p if r['load']=='quality']
params = {'RunCount':len(p),'QualityCount':len(pilot)}
key=lambda r:(r['case'],r['model'],r['mode'])
matched={key(r):{} for r in seeds}
for row in seeds:
    matched[key(row)][row['seed']]=row['integral']
assert all(set(pair)=={11,23} for pair in matched.values())
def macros(name, mapping):
    (root/'generated'/name).write_text(''.join(r'\newcommand{\%s}{%s}'%(key,val)+'\n' for key,val in mapping.items()))
macros('conteo.tex',params)
macros('estado-campana.tex',{'SeedPassCount':successes(seeds),'SeedRunCount':len(seeds),
      'ChangedSeedPairs':sum(v[11]!=v[23] for v in matched.values()),'TotalSeedPairs':len(matched),
      'ExternalRunCount':len(ext),'ExternalDDLCount':values[1],'ExternalIntegralCount':values[2],
      'ExternalEligibleCount':sum(r['integral'] is not None for r in ext),
      'PilotSuccess':successes(pilot),'FixedDirect':scores[0],'FixedSynth':scores[1]})
