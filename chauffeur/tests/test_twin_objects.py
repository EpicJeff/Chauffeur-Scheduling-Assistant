"""Slice 4a object contracts and real import HTTP requests; no browser/network."""
import base64
from copy import deepcopy
import io
import json
import math
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

os.environ.setdefault('CHAUFFEUR_DATA_DIR', tempfile.mkdtemp(prefix='twin_objects_'))
os.environ.pop('HA_BASE_URL', None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import auth, storage, twin_imports, twin_objects, twin_model_ops, twin_model_bridge, twin_store, twin_edit, twin_plan


def triangle():
    buffer = struct.pack('<9f', -1, 0, 0, 1, 0, 0, 0, 2, 0)
    return {'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': [0]}], 'nodes': [{'mesh': 0}],
            'meshes': [{'primitives': [{'attributes': {'POSITION': 0}}]}],
            'buffers': [{'uri': 'data:application/octet-stream;base64,' + base64.b64encode(buffer).decode(), 'byteLength': len(buffer)}],
            'bufferViews': [{'buffer': 0, 'byteLength': len(buffer)}],
            'accessors': [{'bufferView': 0, 'componentType': 5126, 'count': 3, 'type': 'VEC3', 'min': [-1, 0, 0], 'max': [1, 2, 0]}]}


def glb():
    data = json.dumps(triangle()).encode()
    data += b' ' * (-len(data) % 4)
    return b'glTF' + struct.pack('<IIII', 2, len(data) + 20, len(data), 0x4E4F534A) + data


class ObjectTests(unittest.TestCase):
    def test_free_tilt_single_change_and_host_transitions(self):
        fixture = json.loads((Path(__file__).parent / 'fixtures/twin_poolhouse.plan.json').read_text())
        model = twin_model_bridge.assemble(twin_plan.normalize(fixture)[0])[0]
        b = model['buildings'][0]
        b['items'].append({'id': 'free-tilt', 'asset': 'chair', 'position': [1, 2, 0]})
        model['site']['furniture'] = [{'id': 'yard-tilt', 'asset': 'chair', 'at': [1, 2]}]
        properties = {'pitch': 90, 'rotation': 37.123456, 'roll': -22.5}
        for target, collection in [({'building': b['id'], 'id': 'free-tilt'}, 'items'),
                                   ({'list': 'furniture', 'id': 'yard-tilt'}, 'furniture')]:
            changed, _ = twin_model_ops.apply(model, {'op': 'set_object', **target, 'properties': properties})
            rows = changed['buildings'][0]['items'] if collection == 'items' else changed['site']['furniture']
            self.assertEqual({k: rows[-1][k] for k in properties}, properties)
        tilted, _ = twin_model_ops.apply(model, {'op': 'set_object', 'building': b['id'], 'id': 'free-tilt', 'properties': properties})
        host = {'floor': b['rooms'][0]['id'], 'u': .5, 'v': .5}
        before = deepcopy(tilted)
        with self.assertRaisesRegex(twin_model_ops.Refused, 'pitch and roll|Pitch and roll'):
            twin_model_ops.apply(tilted, {'op': 'move_hosted', 'building': b['id'], 'id': 'free-tilt', 'host': host})
        self.assertEqual(tilted, before)
        # Move to Site deletes the old owner and re-adds the copy without its
        # host. Its three orientation values survive that atomic transition.
        legacy = deepcopy(model)
        legacy['buildings'][0]['items'][-1].update(host=host, **properties)
        released, _ = twin_model_ops.apply(legacy, {'op': 'batch', 'ops': [
            {'op': 'delete', 'building': b['id'], 'id': 'free-tilt'},
            {'op': 'add_site_item', 'list': 'furniture', 'id': 'free-tilt', 'asset': 'chair', 'at': [1, 2], **properties}]})
        free = next(p for p in released['site']['furniture'] if p['id'] == 'free-tilt')
        self.assertNotIn('host', free)
        self.assertEqual({k: free[k] for k in properties}, properties)
        # Exercise the entry point and prove one persisted round for one tilt.
        with patch.object(twin_store, 'current_model', return_value=model), patch.object(twin_store, 'current', return_value=twin_model_bridge.flatten(model)):
            with patch.object(twin_store, 'update_model', return_value=(123, tilted, {})) as save, patch.object(twin_store, 'round_lighting', return_value={}):
                result = twin_edit.save({'op': 'set_object', 'building': b['id'], 'id': 'free-tilt', 'properties': properties}, 'parent')
                self.assertEqual(result['round'], 123)
                save.assert_called_once()
                saved = save.call_args.args[0](model)['buildings'][0]['items'][-1]
                self.assertEqual({k: saved[k] for k in properties}, properties)
        with self.assertRaisesRegex(twin_model_ops.Refused, 'pitch and roll|Pitch and roll'):
            twin_model_ops.apply(model, {'op': 'add_item', 'building': b['id'], 'asset': 'chair', 'host': host, **properties})
        hosted, _ = twin_model_ops.apply(model, {'op': 'move_hosted', 'building': b['id'], 'id': 'free-tilt', 'host': host})
        with self.assertRaisesRegex(twin_model_ops.Refused, 'Pitch and roll belong to free objects'):
            twin_model_ops.apply(hosted, {'op': 'set_object', 'building': b['id'], 'id': 'free-tilt', 'properties': properties})
        from services import agent_tools_v2
        description = agent_tools_v2.TOOL_SCHEMAS['house_design']['properties']['edit']['description']
        for word in ('set_object', 'pitch', 'roll', 'degrees', 'free objects only'):
            self.assertIn(word, description)

    def test_mirror_properties_all_placements_and_add_paths(self):
        fixture = json.loads((Path(__file__).parent / 'fixtures/twin_poolhouse.plan.json').read_text())
        model = twin_model_bridge.assemble(twin_plan.normalize(fixture)[0])[0]
        b = model['buildings'][0]
        host = {'floor': b['rooms'][0]['id'], 'u': .5, 'v': .5}
        b['items'].append({'id': 'mirror-item', 'asset': 'chair', 'host': host})
        b['anchors'].extend([{'id': 'mirror-anchor', 'kind': 'switch', 'device': None, 'host': host},
                             {'id': 'linked-anchor', 'kind': 'switch', 'device': 'device', 'host': host}])
        model['site'].update(planting=[{'id': 'plant', 'at': [1, 2]}], furniture=[{'id': 'chair', 'at': [3, 4]}])
        for target, collection, identity in [({'building': b['id'], 'id': 'mirror-item'}, 'items', 'mirror-item'),
                ({'building': b['id'], 'id': 'mirror-anchor'}, 'anchors', 'mirror-anchor'),
                ({'list': 'planting', 'index': 0}, 'planting', 'plant'), ({'list': 'furniture', 'index': 0}, 'furniture', 'chair')]:
            def piece(m):
                rows = m['site'][collection] if 'list' in target else m['buildings'][0][collection]
                return next(p for p in rows if p['id'] == identity)
            op = {'op': 'set_object', **target, 'properties': {'mirror_x': True, 'mirror_y': True}}
            changed = twin_model_ops.apply(model, op)[0]
            self.assertTrue(piece(changed)['mirror_x']); self.assertTrue(piece(changed)['mirror_y'])
            self.assertNotIn('mirror_x', piece(model))
            cleared = twin_model_ops.apply(changed, {**op, 'properties': {'mirror_x': False}})[0]
            self.assertNotIn('mirror_x', piece(cleared)); self.assertTrue(piece(cleared)['mirror_y'])
            for properties in [{'mirror_x': 'yes'}, {'mirror_y': 1}, {'mirror_z': True}, {'scale': -1}, {'scale_axes': [-1, 1, 1]}]:
                with self.subTest(target=target, properties=properties), self.assertRaises(twin_model_ops.Refused):
                    twin_model_ops.apply(model, {**op, 'properties': properties})
        with self.assertRaises(twin_model_ops.Refused):
            twin_model_ops.apply(model, {'op': 'set_object', 'building': b['id'], 'id': 'linked-anchor', 'properties': {'mirror_x': True}})
        for op, collection in [('add_item', 'items'), ('add_anchor', 'anchors')]:
            added = twin_model_ops.apply(model, {'op': op, 'building': b['id'], 'asset': 'chair', 'kind': 'switch',
                                                'host': host, 'mirror_x': True, 'mirror_y': False})[0]
            self.assertTrue(added['buildings'][0][collection][-1]['mirror_x'])
            self.assertNotIn('mirror_y', added['buildings'][0][collection][-1])

    def test_defaults_preserve_legacy_and_schema_is_single_source(self):
        before = {'id': 'old', 'kind': 'tree', 'height': 22, 'rotation': 65, 'scale': .7, 'elevation': 3}
        saved = deepcopy(before)
        read = twin_objects.defaults(before, 'planting')
        self.assertEqual(before, saved)
        self.assertEqual(read['scale'], .7)
        self.assertEqual(read['rotation'], 65)
        self.assertTrue(read['casts_shadow'])
        self.assertEqual(read['visible_in'], ['viewer', 'editor'])
        self.assertEqual(read['height'], 22)
        self.assertEqual(twin_objects.SCHEMA, json.loads((Path(__file__).parents[1] / 'static/twin/object_schema.json').read_text()))

    def test_every_property_validates_and_update_is_atomic(self):
        piece = {'id': 'free', 'object_kind': 'lamp'}
        values = {'name': 'Garden lamp', 'rotation': 450, 'pitch': -15, 'roll': 30, 'scale': .05, 'scale_axes': [1, 2, 3],
                  'tint': '#123456', 'casts_shadow': False, 'visible_in': ['editor'], 'elevation': 4,
                  'emissive': True, 'emissive_color': '#ffffff', 'light_entity': 'light.garden'}
        twin_objects.update(piece, values)
        self.assertEqual(piece['rotation'], 90)
        for field, value in [('scale', .049), ('scale', 20.01), ('scale', True), ('scale', float('nan')), ('scale_axes', [1, 2]),
                             ('scale_axes', [1, 2, 21]), ('rotation', float('inf')), ('tint', 'red'), ('casts_shadow', 1),
                             ('visible_in', ['visitor']), ('visible_in', ['editor', 'editor']), ('light_entity', 'switch.lamp'),
                             ('emissive', 'yes'), ('name', 'x' * 101), ('object_kind', 'pool'), ('nonsense', 1)]:
            before = deepcopy(piece)
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                twin_objects.update(piece, {'name': 'Not saved', field: value})
            self.assertEqual(piece, before)
        with self.assertRaises(ValueError):
            twin_objects.update({'host': {'floor': 'room'}}, {'pitch': 15})
        with self.assertRaises(ValueError):
            twin_objects.update({}, {'emissive': True})

    def test_site_and_hosted_ops_and_history_roundtrip(self):
        fixture = json.loads((Path(__file__).parent / 'fixtures/twin_poolhouse.plan.json').read_text())
        model = twin_model_bridge.assemble(twin_plan.normalize(fixture)[0])[0]
        model['site']['furniture'] = [{'id': 'chair', 'at': [1, 2], 'scale': .7}]
        changed, _ = twin_model_ops.apply(model, {'op': 'set_object', 'list': 'furniture', 'index': 0, 'properties': {'scale': 20, 'rotation': 90}})
        self.assertEqual(changed['site']['furniture'][0]['scale'], 20)
        self.assertEqual(model['site']['furniture'][0]['scale'], .7)
        b = changed['buildings'][0]
        b['items'].append({'id': 'test-chair', 'asset': 'chair', 'host': {'floor': b['rooms'][0]['id'], 'u': .5, 'v': .5}, 'scale': 1})
        updated, _ = twin_model_ops.apply(changed, {'op': 'set_object', 'building': b['id'], 'id': 'test-chair', 'properties': {'name': 'Chair', 'tint': '#112233'}})
        item = next(p for p in updated['buildings'][0]['items'] if p['id'] == 'test-chair')
        self.assertEqual(item['host'], b['items'][-1]['host'])
        self.assertEqual(item['name'], 'Chair')
        with patch.object(twin_store, 'current_model', return_value=changed), patch.object(twin_store, 'current', return_value=twin_model_bridge.flatten(changed)):
            with patch.object(twin_store, 'update_model', return_value=(123, changed)) as save:
                twin_edit.save({'op': 'set_object', 'building': b['id'], 'id': 'test-chair', 'properties': {'scale': 1.5}}, 'parent')
                self.assertEqual(save.call_args.args[1], 'edit')
                saved = save.call_args.args[0](changed)
                self.assertEqual(next(p for p in saved['buildings'][0]['items'] if p['id'] == 'test-chair')['scale'], 1.5)

    def test_opening_models_and_hinges_validate(self):
        entry = twin_imports.create({'window.glb': glb()}, 'Window', 'window')
        opening = {'kind': 'window'}
        twin_objects.update(opening, {'model': entry['id'], 'hinge': 'right', 'swing': 'fixed'}, opening=True)
        self.assertEqual(opening['model'], entry['id'])
        for values in [{'model': 'missing'}, {'swing': 'sideways'}, {'hinge': 2}]:
            with self.assertRaises(ValueError):
                twin_objects.update(opening, values, opening=True)
        with self.assertRaises(ValueError):
            twin_objects.update({'kind': 'door'}, {'model': entry['id']}, opening=True)

    def test_composed_plant_properties_survive_recomposition(self):
        from services import twin_compose, twin_library
        plan = twin_plan.normalize(json.loads((Path(__file__).parent / 'fixtures/twin_poolhouse.plan.json').read_text()))[0]
        kit = twin_library.kit('modern_farmhouse')
        plan = twin_compose.compose(plan, kit)[0]
        plant = next(p for p in plan['site']['planting'] if p.get('by') == 'compose')
        model = twin_model_bridge.assemble(plan)[0]
        index = next(i for i, p in enumerate(model['site']['planting']) if p['id'] == plant['id'])
        changed = twin_model_ops.apply(model, {'op': 'set_object', 'list': 'planting', 'index': index,
                                             'properties': {'scale': 1.5, 'rotation': 90, 'tint': '#abcdef', 'name': 'My tree'}})[0]
        recomposed = twin_compose.compose(twin_model_bridge.flatten(changed), kit)[0]
        final = next(p for p in recomposed['site']['planting'] if p['id'] == plant['id'])
        self.assertEqual((final['scale'], final['rotation'], final['tint'], final['name']), (1.5, 90, '#abcdef', 'My tree'))

    def test_glb_zip_resources_and_budgets(self):
        entry = twin_imports.create({'model.glb': glb()}, 'Small', 'furniture')
        self.assertEqual(entry['triangles'], 1)
        self.assertEqual((twin_imports.root() / entry['id'] / 'model.glb').read_bytes(), glb())
        doc = triangle(); doc['buffers'][0]['uri'] = 'mesh.bin'
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, 'w') as z:
            z.writestr('folder/model.gltf', json.dumps(doc)); z.writestr('folder/mesh.bin', struct.pack('<9f', *range(9)))
        bundled = twin_imports.create({'model.zip': archive.getvalue()}, 'Bundle', 'decor')
        self.assertIn('model.zip', bundled['files'])
        self.assertIn('folder/mesh.bin', bundled['files'])
        for files in [{'../bad.glb': glb()}, {'model.gltf': json.dumps(doc).encode()}, {'model.dae': b'<xml/>'}, {'model.kmz': b'bad'}]:
            with self.assertRaises(ValueError):
                twin_imports.create(files, 'Bad', 'other')
        doc = triangle(); doc['buffers'][0]['uri'] = 'https://example.invalid/tracker.bin'
        with self.assertRaises(ValueError):
            twin_imports.create({'model.gltf': json.dumps(doc).encode()}, 'Remote', 'other')
        doc = triangle(); doc['accessors'][0]['count'] = 3000003
        with self.assertRaises(ValueError):
            twin_imports.create({'model.gltf': json.dumps(doc).encode()}, 'Huge', 'other')
        with patch.object(twin_imports, 'limit_mb', return_value=1), self.assertRaises(ValueError):
            twin_imports.create({'model.glb': b'x' * (1024 * 1024 + 1)}, 'Huge', 'other')

    def test_import_routes_auth_size_serving_rename_and_placed_delete(self):
        from fastapi.testclient import TestClient
        import main
        storage.add_member({'id': 'objects-parent', 'name': 'Parent', 'role': 'parent'})
        storage.add_member({'id': 'objects-child', 'name': 'Child', 'role': 'child'})
        parent = {'X-Member-Token': storage.create_member_token('objects-parent')}
        child = {'X-Member-Token': storage.create_member_token('objects-child')}
        real = storage.get_settings
        client = TestClient(main.app)
        with patch.object(storage, 'get_settings', side_effect=lambda: {**real(), 'auth_enforce': True}):
            for headers in ({}, child):
                self.assertIn(client.post('/api/house/editor/imports', headers=headers, files={'files': ('chair.glb', glb())}, data={'name': 'Chair', 'kind': 'furniture'}).status_code, (401, 403))
            response = client.post('/api/house/editor/imports', headers=parent, files={'files': ('chair.glb', glb())}, data={'name': 'Chair', 'kind': 'furniture'})
            self.assertEqual(response.status_code, 200, response.text)
            asset = response.json()['id']; route = '/api/house/twin/imports/' + asset + '/chair.glb'
            self.assertEqual(client.get(route, headers=parent).content, glb())
            self.assertIn(client.get(route, headers={'CF-Connecting-IP': '203.0.113.9'}).status_code, (401, 403))
            self.assertEqual(client.get(route, headers=child).status_code, 200)
            self.assertEqual(client.get('/api/house/twin/imports/' + asset + '/.asset.json', headers=parent).status_code, 404)
            self.assertEqual(client.patch('/api/house/editor/imports/' + asset, headers=parent, json={'name': 'New chair'}).json()['name'], 'New chair')
            placed = {'site': {'furniture': [{'id': 'chair', 'asset': asset}]}}
            with patch.object(twin_store, 'current_model', return_value=placed):
                response = client.delete('/api/house/editor/imports/' + asset, headers=parent)
                self.assertEqual(response.status_code, 400, response.text)
                self.assertIn('Yard: chair', response.text)
            with patch.object(twin_store, 'current_model', return_value=None), patch.object(twin_store, '_state', return_value={'rounds': []}):
                self.assertEqual(client.delete('/api/house/editor/imports/' + asset, headers=parent).status_code, 200)
            self.assertEqual(client.get(route, headers=parent).status_code, 404)
            self.assertEqual(client.put('/api/house/editor/import-settings', headers=parent, json={'limit_mb': 1}).status_code, 200)
            response = client.post('/api/house/editor/imports', headers=parent, files={'files': ('large.glb', b'x' * (1024 * 1024 + 1))}, data={'name': 'Large', 'kind': 'furniture'})
            self.assertEqual(response.status_code, 400)
            self.assertIn('1 MB', response.text)
        self.assertEqual(auth.resolve('GET', '/api/house/twin/imports/{asset_id}/{name:path}'), auth.WALL_OR_SERVICE)

    def test_import_route_takes_gltf_folders_and_zips_and_never_answers_bare_500(self):
        """User 2026-11-12: a glTF zip or loose files gave "The house could not answer" (a
        non-JSON reply). Real glTF shapes import through the route, and any unexpected failure
        is a JSON reason the editor can show."""
        import io, struct, zipfile
        from fastapi.testclient import TestClient
        import main
        storage.add_member({'id': 'gltf-parent', 'name': 'Parent', 'role': 'parent'})
        parent = {'X-Member-Token': storage.create_member_token('gltf-parent')}
        positions = [0, 0, 0, 1, 0, 0, 1, 1, 0]
        binary = struct.pack('<9f', *positions)
        doc = {'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': [0]}], 'nodes': [{'mesh': 0}],
               'meshes': [{'primitives': [{'attributes': {'POSITION': 0}}]}],
               'buffers': [{'uri': 'scene.bin', 'byteLength': len(binary)}],
               'bufferViews': [{'buffer': 0, 'byteLength': len(binary)}],
               'accessors': [{'bufferView': 0, 'componentType': 5126, 'count': 3, 'type': 'VEC3', 'min': [0, 0, 0], 'max': [1, 1, 0]}]}
        loose = {'scene.gltf': json.dumps(doc).encode(), 'scene.bin': binary}
        client = TestClient(main.app, raise_server_exceptions=False)
        response = client.post('/api/house/editor/imports', headers=parent, data={'name': 'Loose', 'kind': 'other'},
                               files=[('files', (n, d, 'application/octet-stream')) for n, d in loose.items()])
        self.assertEqual(response.status_code, 200, response.text)
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, 'w') as archive:
            for n, d in loose.items():
                archive.writestr('chair/' + n, d)
        response = client.post('/api/house/editor/imports', headers=parent, data={'name': 'Zipped', 'kind': 'other'},
                               files={'files': ('chair.zip', packed.getvalue(), 'application/zip')})
        self.assertEqual(response.status_code, 200, response.text)
        with patch.object(twin_imports, 'create', side_effect=KeyError('images')):
            response = client.post('/api/house/editor/imports', headers=parent, data={'name': 'Broken', 'kind': 'other'},
                                   files=[('files', (n, d, 'application/octet-stream')) for n, d in loose.items()])
        self.assertEqual(response.status_code, 500)
        self.assertIn('could not be imported', response.json()['detail'])
        self.assertIn('KeyError', response.json()['detail'])

    def test_hosted_wall_and_ceiling_lamp_add_move_follow_delete_and_argyle(self):
        from services import agent_tools_v2, twin_model_hosts
        entry = twin_imports.create({'sconce.glb': glb()}, 'Wall sconce', 'lamp')
        fixture = json.loads((Path(__file__).parent / 'fixtures/twin_poolhouse.plan.json').read_text())
        model = twin_model_bridge.assemble(twin_plan.normalize(fixture)[0])[0]
        b = model['buildings'][0]
        wall = next(w for w in b['walls'] if w.get('state') != 'ghost' and w.get('kind') != 'separator')
        room = next(r for r in b['rooms'] if r.get('state') != 'ghost')

        wall_host = {'wall': wall['id'], 'side': 'left', 'at': 2.0, 'z': 5.5}
        m1, _ = twin_model_ops.apply(model, {
            'op': 'add_item', 'building': b['id'], 'asset': entry['id'],
            'object_kind': 'lamp', 'emissive': True, 'emissive_color': '#ffd89a',
            'rotation': 45, 'host': wall_host,
        })
        wall_lamp = m1['buildings'][0]['items'][-1]
        self.assertEqual(wall_lamp['asset'], entry['id'])
        self.assertEqual(wall_lamp['object_kind'], 'lamp')
        self.assertEqual(wall_lamp['host'], wall_host)
        self.assertTrue(wall_lamp['emissive'])

        ceil_host = {'ceiling': room['id'], 'u': 0.5, 'v': 0.5}
        m2, _ = twin_model_ops.apply(m1, {
            'op': 'add_item', 'building': b['id'], 'asset': entry['id'],
            'object_kind': 'lamp', 'emissive': True, 'host': ceil_host,
        })
        ceil_lamp = m2['buildings'][0]['items'][-1]
        self.assertEqual(ceil_lamp['object_kind'], 'lamp')
        self.assertEqual(ceil_lamp['host'], ceil_host)

        # Wall lamp slides along wall and up/down via move_hosted; follows wall move; deletes cleanly.
        m3, _ = twin_model_ops.apply(m2, {
            'op': 'move_hosted', 'building': b['id'], 'id': wall_lamp['id'],
            'host': {'wall': wall['id'], 'side': 'left', 'at': 3.5, 'z': 6.5},
        })
        moved = next(p for p in m3['buildings'][0]['items'] if p['id'] == wall_lamp['id'])
        self.assertEqual((moved['host']['at'], moved['host']['z']), (3.5, 6.5))

        before_pt = twin_model_hosts.world_point(m3['buildings'][0], moved['host'])
        m4, _ = twin_model_ops.apply(m3, {'op': 'move_wall', 'building': b['id'], 'wall': wall['id'], 'by': 1.0})
        followed = next(p for p in m4['buildings'][0]['items'] if p['id'] == wall_lamp['id'])
        after_pt = twin_model_hosts.world_point(m4['buildings'][0], followed['host'])
        self.assertAlmostEqual(math.dist(before_pt[:2], after_pt[:2]), 1.0, places=3)

        m5, _ = twin_model_ops.apply(m4, {'op': 'delete', 'building': b['id'], 'id': wall_lamp['id']})
        self.assertFalse(any(p['id'] == wall_lamp['id'] for p in m5['buildings'][0]['items']))

        # Unknown import id refused.
        with self.assertRaises(twin_model_ops.Refused):
            twin_model_ops.apply(model, {
                'op': 'add_item', 'building': b['id'], 'asset': 'import-' + '0' * 32,
                'object_kind': 'lamp', 'host': wall_host,
            })

        # Argyle house_design tool path accepts add_item with lamp asset + object_kind 'lamp' + wall/ceiling host.
        twin_store.push_round(twin_plan.normalize(fixture)[0], 'build')
        live_b = twin_store.current_model()['buildings'][0]
        live_wall = next(w for w in live_b['walls'] if w.get('state') != 'ghost' and w.get('kind') != 'separator')
        live_room = next(r for r in live_b['rooms'] if r.get('state') != 'ghost')
        storage.add_member({'id': 'lamp-parent', 'name': 'Parent', 'role': 'parent'})
        parent = storage.get_member('lamp-parent')
        for host in ({'wall': live_wall['id'], 'side': 'left', 'at': 2.0, 'z': 5.5},
                     {'ceiling': live_room['id'], 'u': 0.5, 'v': 0.5}):
            res = agent_tools_v2.execute_tool('house_design', {'action': 'edit', 'edit': {
                'op': 'add_item', 'building': live_b['id'], 'asset': entry['id'],
                'object_kind': 'lamp', 'emissive': True, 'host': host,
            }}, actor=parent)
            self.assertEqual(res.get('status'), 'ok', res)
            added = twin_store.current_model()['buildings'][0]['items'][-1]
            self.assertEqual(added['object_kind'], 'lamp')
            self.assertEqual(added['host'], host)
        desc = agent_tools_v2.TOOL_SCHEMAS['house_design']['properties']['edit']['description']
        self.assertIn('object_kind', desc)


if __name__ == '__main__':
    unittest.main()
