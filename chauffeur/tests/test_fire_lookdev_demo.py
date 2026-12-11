"""Fire look-dev seed through real ops, bridge, fake HA and isolated store."""
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class FireLookdevDemoTests(unittest.TestCase):
    def test_seed_guard_roundtrip_and_invented_states(self):
        code = r'''
import os
from tools import demo_seed as seed
from tools.demo_capture import isolated_data
os.environ.pop('CHAUFFEUR_DATA_DIR',None)
try: seed.seed_fire_lookdev(None)
except RuntimeError: pass
else: raise AssertionError('must refuse normal storage before importing services')
with isolated_data():
    data,fake=seed.seed()
    seed.seed_fire_lookdev(fake)
    from services import twin_store,twin_model_bridge as bridge,twin_effect_fixtures as effects,ha_api
    model=twin_store.current_model()
    pits=model['site']['fire_pit']
    assert isinstance(pits,list) and len(pits)==3
    assert [p['fuel'] for p in pits]==['wood','gas','gas']
    assert pits[0]['shape']=='round' and pits[1]['shape']=='round'
    assert pits[1]['glass']=='amber' and len(pits[2]['polygon'])==4
    assert {p['entity'] for p in pits}==set(seed.DEMO_FIRE_ENTITIES[:3])
    fixtures=model['effect_fixtures']
    assert len(fixtures)==1
    f=effects.validate(fixtures[0])
    assert f['type']=='fire' and f['shape']=='line' and f['entity']==seed.DEMO_FIRE_ENTITIES[3]
    assert f['size_min']==.5 and f['size_max']==1.5
    assert sum((a-b)**2 for a,b in zip(*f['path']))==16
    porch=next(p for p in model['buildings'][0]['porches_detail'] if p['id']=='front-porch')
    assert len(porch['fireplaces'])==1 and porch['fireplaces'][0]['fire']['on'] is True
    # Footprints are disjoint and wholly south of the porch/house; no pool in this seed.
    boxes=[]
    for p in pits:
        if p['shape']=='round':
            x,y=p['at'];r=p['radius'];box=(x-r,y-r,x+r,y+r)
        else:
            xs,ys=zip(*p['polygon']);box=(min(xs),min(ys),max(xs),max(ys))
        assert box[3]<-10 and box[1]>-30
        boxes.append(box)
    for i,a in enumerate(boxes):
        for b in boxes[i+1:]: assert a[2]<b[0] or b[2]<a[0] or a[3]<b[1] or b[3]<a[1]
    assert not model['site'].get('pool')
    restored=bridge.assemble(bridge.flatten(model))[0]
    assert restored['site']['fire_pit']==pits and restored['effect_fixtures']==fixtures
    for entity in seed.DEMO_FIRE_ENTITIES:
        row=ha_api.get_state(entity)
        assert row['state']=='on' and row['attributes']['friendly_name'] in seed.INVENTED_TEXT
    assert not fake.calls
print('fire look-dev guard, model, store, bridge and demo switches passed')
'''
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
