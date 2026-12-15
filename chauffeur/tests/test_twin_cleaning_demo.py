"""The opt-in cleaning shot uses real adapters over invented, isolated data."""
import sys
from pathlib import Path
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from tools import demo_seed as seed, demo_capture as demo
from tools.demo_isolation import fixed_clock
assert 'twin-cleaning-mode' in demo.OPT_IN_SHOTS
assert 'twin-cleaning-mode' not in demo.SHOTS
assert 'twin-cleaning-mode' in demo.SURFACE_LABELS
with demo.isolated_data():
    _, fake = seed.seed()
    try:
        seed.seed_cleaning_mode(fake)
        from services import twin_store, twin_objects, ha_api, cleaner_adapters
        import main
        model = twin_store.current_model()
        robots = [o for o in twin_objects.placed_objects(model) if o.get('object_kind') in twin_objects.CLEANER_KINDS]
        assert len(robots) == 2 and all(o['dock'] for o in robots)
        vacuum = next(o for o in robots if o['object_kind'] == 'robot_vacuum')
        rooms = twin_objects.cleaner_rooms(model, vacuum)
        assert {r['name'] for r in rooms} == {'Kitchen', 'Family room', 'Hall'}
        adapter = cleaner_adapters.adapter_for(vacuum['vacuum_entity'], ha_api.get_entity_registry())
        assert adapter.clean_support(vacuum['vacuum_entity'], ha_api.get_states(), ha_api.get_entity_registry())['supported']
        assert set(adapter.last_cleaned(vacuum['vacuum_entity'], ha_api.get_states(), ha_api.get_entity_registry())) == {'demo-clean-kitchen', 'demo-clean-hall'}
        assert adapter.current_area(vacuum['vacuum_entity'], ha_api.get_states(), ha_api.get_entity_registry()) == 'demo-clean-family'
        from fastapi.testclient import TestClient
        from services import storage
        headers = {'X-Member-Token': storage.create_member_token('avery')}
        with fixed_clock(seed.demo_morning()), __import__('unittest.mock', fromlist=['patch']).patch.object(twin_store, 'published_model', return_value=model):
            response = TestClient(main.app).get('/api/house/twin/cleaners/demo-cleaner-vacuum/rooms', headers=headers)
            assert response.status_code == 200, response.text
            info = response.json()
            assert info['done'] == 2 and info['of'] == 3, info
            assert sorted(r['state'] for r in info['rooms']) == ['done', 'done', 'now'], info
        assert not fake.calls
    finally:
        fake.uninstall()
print('ok cleaning demo seed and actual rooms endpoint')
