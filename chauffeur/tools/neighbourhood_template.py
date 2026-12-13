"""Compile a compact, attributed house trace into an ordinary template plan.

python tools/neighbourhood_template.py INPUT.trace.json OUTPUT.json [--house-exports DIR]
Coordinates in the trace are feet from its front-left origin. No network, store,
Library download, generated-house path or renderer-specific records are used.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.twin_plan import normalize


def compile_trace(trace):
    footprint = trace['footprint']
    x0, x1 = min(p[0] for p in footprint), max(p[0] for p in footprint)
    y0, y1 = min(p[1] for p in footprint), max(p[1] for p in footprint)
    cx, cy = (x0+x1)/2, (y0+y1)/2

    def point(p):
        return [round(p[0]-cx, 6), round(p[1]-cy, 6)]

    def polygon(p):
        return [point(v) for v in p]

    def rect(r):
        return point(r[:2]) + point(r[2:])

    b = dict(id='house', name='Demo suburban house', position=[0, 0], rotation=0,
             base=trace.get('base', 0), footprint=polygon(footprint), materials=deepcopy(trace['materials']),
             levels=[], walls=[], openings=[], porches=[], roof={'sections': [], 'extensions': []})
    if 'foundation' in trace:
        b['foundation'] = deepcopy(trace['foundation'])
    for level in trace['levels']:
        row = {k: deepcopy(v) for k, v in level.items() if k != 'outline'}
        row['outline'] = polygon(level['outline'])
        b['levels'].append(row)
    # A raised house with a sunken garage has one ground-storey datum and
    # ordinary room floor offsets. Wall loops retain the traced piece ids and
    # each wing's plate height independently of that storey's full outline.
    for loop in trace.get('wall_loops', trace['levels']):
        for i, start in enumerate(loop['outline']):
            wid = f'{loop["id"]}-w{i}'
            wall = dict(id=wid, level=loop.get('level', loop['id']), **{'from': point(start)},
                        to=point(loop['outline'][(i+1) % len(loop['outline'])]),
                        height=loop.get('height', loop.get('ceiling')), thickness=.5, exterior=True)
            if wid in trace.get('cladding_split', {}):
                wall['cladding_split'] = deepcopy(trace['cladding_split'][wid])
            b['walls'].append(wall)
    b['rooms'] = [{**deepcopy(room), 'polygon': polygon(room['polygon'])}
                  for room in trace.get('rooms', [])]
    # Shared garage/body partitions are ordinary interior walls. Short exposed
    # returns stay separate records rather than calling an entire carrier an
    # exterior surface behind its neighbour.
    for wid, pieces in trace.get('wall_segments', {}).items():
        index = next(i for i, w in enumerate(b['walls']) if w['id'] == wid)
        carrier = b['walls'][index]
        replacement = []
        for i, piece in enumerate(pieces):
            replacement.append({**carrier, 'id': wid if i == 0 else f'{wid}-{i}',
                                'from': point(piece['from']), 'to': point(piece['to']),
                                'exterior': piece['exterior']})
        b['walls'][index:index+1] = replacement
    for wall, openings in trace['openings'].items():
        b['openings'].extend({**deepcopy(o), 'wall': wall} for o in openings)
    for s in trace['roof_sections']:
        s = deepcopy(s)
        s['rect'] = rect(s['rect'])
        if 'dormer_of' in s:
            s['dormer_of'] = rect(s['dormer_of'])
        b['roof']['sections'].append(s)
    for porch in trace['porches']:
        porch = deepcopy(porch)
        porch['polygon'] = polygon(porch['polygon'])
        for c in porch.get('columns', []):
            c['at'] = point(c['at'])
        for s in porch.get('stairs', []):
            s['at'] = point(s['at'])
        if 'skip' in porch.get('sides', {}):
            porch['sides']['skip'] = polygon(porch['sides']['skip'])
        b['porches'].append(porch)
    for kind in ('fixtures', 'lights', 'chimneys'):
        if kind not in trace:
            continue
        b[kind] = deepcopy(trace[kind])
        for item in b[kind]:
            if 'at' in item:
                item['at'] = point(item['at'])
            if 'rect' in item:
                item['rect'] = rect(item['rect'])
    for opening in trace.get('gable_openings', []):
        opening = deepcopy(opening)
        for k, offset in [('x', cx), ('y', cy)]:
            if k in opening:
                opening[k] = round(opening[k]-offset, 6)
        b['openings'].append(opening)
    plan, notes = normalize(dict(schema='chauffeur.twin.plan/2', units='ft', materials={}, site={}, buildings=[b]))
    if notes:
        raise ValueError('Trace was repaired instead of accepted: ' + '; '.join(notes))
    return dict(version=1, id=trace['id'], **{'class': trace['class']},
                frontage_ft=x1-x0, depth_ft=y1-y0,
                stretch={k: [round(v-offset, 6) for v in trace['stretch'][k]]
                         for k, offset in [('x', cx), ('y', cy)]},
                optional=[], source=deepcopy(trace['source']), plan=plan)


def refresh_house_exports(template, directory):
    """Regenerate existing demo envelopes with the shipped JS stretch function."""
    script = r"""
import {readFileSync} from 'node:fs';
import {registerHooks} from 'node:module';
registerHooks({load(url,ctx,next){return url.startsWith('file:')&&url.endsWith('.js')
 ? {...next(url,{...ctx,format:'module'}),format:'module'} : next(url,ctx);}});
const {url,template:t}=JSON.parse(readFileSync(0,'utf8'));
const {stretchPlan}=await import(url);
console.log(JSON.stringify([0,-.2,.2].map(f=>stretchPlan(t.plan,t.stretch,[f*t.frontage_ft,0]))));
"""
    url = (Path(__file__).resolve().parents[1] / 'static/twin/neighbourhood/templates.js').as_uri()
    result = subprocess.run(['node', '--input-type=module', '-e', script],
                            input=json.dumps(dict(url=url, template=template)),
                            capture_output=True, text=True, encoding='utf-8', check=True, timeout=30)
    documents = []
    for suffix, plan in zip(('', '_s080', '_s120'), json.loads(result.stdout)):
        normalized, notes = normalize(plan)
        if notes or normalized != plan:
            raise ValueError('Stretched export needs repair: ' + '; '.join(notes))
        path = directory / f'neighbourhood_template_{template["id"]}{suffix}.house.json'
        document = json.loads(path.read_text(encoding='utf-8'))
        document['model'] = plan
        document['size'] = 0
        for _ in range(4):
            document['size'] = len(json.dumps(document, ensure_ascii=False, allow_nan=False).encode('utf-8'))
        documents.append((path, document))
    for path, document in documents:
        path.write_text(json.dumps(document, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--house-exports', type=Path,
                        help='Refresh the three existing demo house envelopes in this directory (requires Node).')
    args = parser.parse_args()
    template = compile_trace(json.loads(args.input.read_text(encoding='utf-8')))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(template, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
    if args.house_exports:
        refresh_house_exports(template, args.house_exports)


if __name__ == '__main__':
    main()
