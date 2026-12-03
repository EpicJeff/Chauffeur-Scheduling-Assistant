"""Flat-ceiling data contract through hand, model, history and Argyle edits."""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_flat_ceiling_')
os.environ.pop('HA_BASE_URL', None)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services import storage, twin_edit, twin_model, twin_model_bridge, twin_model_ops, twin_plan, twin_store


def house(kind='room'):
    raw = json.loads((ROOT / 'tests/fixtures/twin_edit_house.plan.json').read_text(encoding='utf-8'))
    plan, _ = twin_plan.normalize(raw)
    plan['buildings'][0]['rooms'][0]['kind'] = kind
    return plan


def room(plan):
    return plan['buildings'][0]['rooms'][0]


def seed(plan):
    storage.patch_settings({'house_twin': None})
    return twin_store.push_round(plan, 'build')


def edit_for(plan, value, modern=False):
    return {'op': 'set', 'building': plan['buildings'][0]['id'],
            'id' if modern else 'piece': room(plan)['id'],
            'field': 'flat_ceiling', 'value': value}


class FlatCeilingField(unittest.TestCase):
    def test_unchanged_effective_state_is_refused_without_mutation(self):
        for kind in ('room', 'porch'):
            for modern in (False, True):
                with self.subTest(kind=kind, modern=modern):
                    before = house(kind)
                    room(before).pop('src', None)
                    if modern:
                        before, _ = twin_model_bridge.assemble(before)
                    apply = twin_model_ops.apply if modern else twin_edit.apply

                    def unchanged(plan, value):
                        snapshot = copy.deepcopy(plan)
                        with self.assertRaisesRegex(ValueError, '^Nothing changed$'):
                            apply(plan, edit_for(plan, value, modern))
                        self.assertEqual(plan, snapshot)

                    unchanged(before, True)
                    off, _ = apply(before, edit_for(before, False, modern))
                    unchanged(off, False)
                    on, _ = apply(off, edit_for(off, True, modern))
                    self.assertNotIn('flat_ceiling', room(on))
                    unchanged(on, True)

    def test_unchanged_saves_do_not_push_history(self):
        for kind in ('room', 'porch'):
            for modern in (False, True):
                with self.subTest(kind=kind, modern=modern):
                    seed(house(kind))

                    def unchanged(value):
                        before = twin_store.current_model()
                        rounds = copy.deepcopy(twin_store.rounds())
                        current_id = twin_store.current_id()
                        with self.assertRaisesRegex(ValueError, '^Nothing changed$'):
                            twin_edit.save(edit_for(before, value, modern), 'test-parent')
                        self.assertEqual(twin_store.rounds(), rounds)
                        self.assertEqual(twin_store.current_id(), current_id)
                        self.assertEqual(twin_store.current_model(), before)

                    unchanged(True)
                    twin_edit.save(edit_for(twin_store.current_model(), False, modern), 'test-parent')
                    unchanged(False)
                    twin_edit.save(edit_for(twin_store.current_model(), True, modern), 'test-parent')
                    self.assertNotIn('flat_ceiling', room(twin_store.current_model()))
                    unchanged(True)

    def test_set_removes_stray_explicit_true(self):
        plan = house()
        piece = room(plan)
        piece['flat_ceiling'] = True
        twin_edit._set('room', piece, plan['buildings'][0], 'flat_ceiling', True)
        self.assertNotIn('flat_ceiling', piece)

    def test_porch_room_edit_leaves_matching_detail_untouched(self):
        for modern in (False, True):
            with self.subTest(modern=modern):
                before, _ = twin_model_bridge.assemble(house('porch'))
                building = before['buildings'][0]
                building['porches_detail'] = [{
                    'id': room(before)['id'], 'name': 'Porch detail',
                    'level': room(before)['level'], 'polygon': copy.deepcopy(room(before)['polygon']),
                    'floor': 0, 'columns': [],
                }]
                snapshot = copy.deepcopy(before)
                details = copy.deepcopy(building['porches_detail'])
                apply = twin_model_ops.apply if modern else twin_edit.apply
                off, _ = apply(before, edit_for(before, False, modern))
                self.assertIs(room(off)['flat_ceiling'], False)
                self.assertEqual(off['buildings'][0]['porches_detail'], details)
                on, _ = apply(off, edit_for(off, True, modern))
                self.assertNotIn('flat_ceiling', room(on))
                self.assertEqual(on['buildings'][0]['porches_detail'], details)
                self.assertEqual(before, snapshot)

    def detail_only(self, modern=False):
        before = house()
        if modern:
            before, _ = twin_model_bridge.assemble(before)
        detail = {'id': 'detail-only-porch', 'name': 'Detail only',
                  'level': room(before)['level'], 'polygon': [[20, 0], [30, 0], [30, 10], [20, 10]],
                  'floor': 0, 'columns': []}
        before['buildings'][0]['porches_detail' if modern else 'porches'] = [detail]
        return before

    def test_detail_only_porch_edit_round_trip_and_noops(self):
        for modern in (False, True):
            with self.subTest(modern=modern):
                before = self.detail_only(modern)
                snapshot = copy.deepcopy(before)
                edit = edit_for(before, False, modern)
                edit['id' if modern else 'piece'] = 'detail-only-porch'
                apply = twin_model_ops.apply if modern else twin_edit._apply_legacy
                collection = 'porches_detail' if modern else 'porches'
                with self.assertRaisesRegex(ValueError, '^Nothing changed$'):
                    apply(before, {**edit, 'value': True})
                off, _ = apply(before, edit)
                self.assertIs(off['buildings'][0][collection][0]['flat_ceiling'], False)
                with self.assertRaisesRegex(ValueError, '^Nothing changed$'):
                    apply(off, edit)
                on, _ = apply(off, {**edit, 'value': True})
                self.assertNotIn('flat_ceiling', on['buildings'][0][collection][0])
                for bad in (None, 0, 1, 'false', [], {}):
                    with self.assertRaisesRegex(ValueError, 'true or false'):
                        apply(before, {**edit, 'value': bad})
                self.assertEqual(before, snapshot)

    def test_detail_only_porch_delete_saves_once_and_stays_deleted_on_reread(self):
        from services import twin_build
        for modern in (False, True):
            with self.subTest(modern=modern):
                seed(house())
                twin_store.update_model(lambda _: self.detail_only(True))
                before = twin_store.current_model()
                building = twin_model_bridge.flatten(before)['buildings'][0]
                incoming = copy.deepcopy(building['porches'][0])
                rounds = len(twin_store.rounds())
                out = twin_edit.save(
                    {'op': 'delete', 'building': building['id'],
                     'id' if modern else 'piece': incoming['id']}, 'test-parent')
                self.assertEqual(twin_store.current_model()['buildings'][0]['porches_detail'], [])
                self.assertEqual(out['model']['buildings'][0]['porches_detail'], [])
                self.assertEqual(len(twin_store.rounds()), rounds + 1)
                self.assertEqual(out['summary'], 'Deleted the porch.')
                stones = twin_store.tombstones()
                self.assertEqual(len(stones), 1, stones)
                self.assertEqual(stones[0]['kind'], 'porch')
                self.assertEqual(stones[0]['geometry'], {'polygon': incoming['polygon']})
                self.assertEqual(stones[0]['round'], out['round'])
                reread_house = twin_store.current()['buildings'][0]
                incoming.update(id='reread-porch', src={'step': 'draft'})
                args = (reread_house['porches'], [incoming], 'porch', reread_house,
                        {'existing': True}, {'id': 'draft', 'reread': True})
                self.assertEqual(len(twin_build._merge_list(*args, tombstones=[])), 1)
                self.assertEqual(twin_build._merge_list(*args, tombstones=stones), [])

    def test_detail_only_porch_legacy_accept_refuses_without_saving(self):
        seed(house())
        plan = self.detail_only(True)
        plan['buildings'][0]['porches_detail'][0]['state'] = 'ghost'
        # A supported piece before the porch must not be partly accepted either.
        opening = next(p for p in plan['buildings'][0]['openings'] if p['id'] == 'opening-1')
        opening['state'] = 'ghost'
        twin_store.update_model(lambda _: plan)
        before = twin_store.current_model()
        self.assertEqual(next(p for p in before['buildings'][0]['openings']
                              if p['id'] == opening['id'])['state'], 'ghost')
        self.assertEqual(before['buildings'][0]['porches_detail'][0]['state'], 'ghost')
        rounds = copy.deepcopy(twin_store.rounds())
        current_id = twin_store.current_id()
        fixes = twin_store.fixes()
        edit = {'op': 'accept', 'building': plan['buildings'][0]['id'],
                'pieces': [opening['id'], 'detail-only-porch']}
        with self.assertRaisesRegex(ValueError, 'Cannot accept a room-less porch'):
            twin_edit.save(edit, 'test-parent')
        self.assertEqual(twin_store.current_model(), before)
        self.assertEqual(twin_store.rounds(), rounds)
        self.assertEqual(twin_store.current_id(), current_id)
        self.assertEqual(twin_store.fixes(), fixes)
        self.assertEqual(twin_store.tombstones(), [])

    def test_detail_only_porch_registration_moves_other_pieces_and_leaves_porch_unchanged(self):
        import io
        import pypdfium2 as pdfium
        from services import twin_register
        seed(house())
        doc = pdfium.PdfDocument.new()
        doc.new_page(100, 100)
        buf = io.BytesIO()
        doc.save(buf)
        doc.close()
        source = twin_store.save_source('drawing', 'porch.pdf', buf.getvalue())
        plan = self.detail_only(True)
        building = plan['buildings'][0]
        detail = building['porches_detail'][0]
        detail['src'] = {'sheet': source, 'page': 1, 'step': 'draft'}
        room(plan)['src'] = copy.deepcopy(detail['src'])
        for wall in building['walls']:
            if wall['level'] == detail['level']:
                wall['src'] = copy.deepcopy(detail['src'])
        opening = next(p for p in building['openings'] if p['id'] == 'opening-1')
        opening['src'] = copy.deepcopy(detail['src'])
        twin_store.update_model(lambda _: plan)
        old_reg = twin_register.make(.05)
        twin_store.set_registration(source, 1, detail['level'], old_reg)
        before = twin_store.current_model()
        before_flat = twin_model_bridge.flatten(before)['buildings'][0]
        rounds = len(twin_store.rounds())
        current_id = twin_store.current_id()
        edit = {'op': 'registration', 'building': building['id'], 'source': source,
                'page': 1, 'level': detail['level'],
                'reg': twin_register.make(.05, offset=(1, 0))}
        out = twin_edit.save(edit, 'test-parent')
        after = twin_store.current_model()
        after_flat = twin_model_bridge.flatten(after)['buildings'][0]
        self.assertEqual(after['buildings'][0]['porches_detail'], before['buildings'][0]['porches_detail'])
        self.assertEqual(out['model'], after)
        for wall in before_flat['walls']:
            moved = next(w for w in after_flat['walls'] if w['id'] == wall['id'])
            if wall['level'] == detail['level']:
                for end in ('from', 'to'):
                    self.assertEqual(moved[end], [wall[end][0] + 1, wall[end][1]])
            else:
                self.assertEqual(moved, wall)
        self.assertEqual(room(after)['polygon'], [[x + 1, y] for x, y in room(before)['polygon']])

        def opening_centre(flat):
            opening = next(p for p in flat['openings'] if p['id'] == 'opening-1')
            wall = next(w for w in flat['walls'] if w['id'] == opening['wall'])
            unit, _ = twin_edit._wall_vector(wall)
            return [wall['from'][i] + unit[i] * opening['at'] for i in (0, 1)]

        x, y = opening_centre(before_flat)
        self.assertEqual(opening_centre(after_flat), [x + 1, y])
        self.assertEqual(len(twin_store.rounds()), rounds + 1)
        self.assertNotEqual(twin_store.current_id(), current_id)
        self.assertTrue(out['summary'].startswith('Lined up the drawing'))
        self.assertEqual(twin_store.tombstones(), [])
        self.assertEqual(twin_store.registration(source, 1, detail['level']),
                         {**edit['reg'], 'source': 'person'})

    def test_detail_only_porch_cleanup(self):
        for modern in (False, True):
            for value in (True, False, None, 0, 1, 'false', [], {}):
                with self.subTest(modern=modern, value=value):
                    before = self.detail_only(modern)
                    collection = 'porches_detail' if modern else 'porches'
                    before['buildings'][0][collection][0]['flat_ceiling'] = value
                    cleaned, notes = (twin_model.normalize if modern else twin_plan.normalize)(before)
                    detail = cleaned['buildings'][0][collection][0]
                    if value is False:
                        self.assertIs(detail['flat_ceiling'], False)
                    else:
                        self.assertNotIn('flat_ceiling', detail)
                    self.assertEqual(any('flat_ceiling' in note for note in notes), type(value) is not bool)
                    if type(value) is not bool:
                        self.assertIn('Porch Detail only: dropped invalid flat_ceiling.', notes)

    def test_argyle_detail_only_porch_edit_and_description(self):
        from services import agent_tools_v2
        for modern in (False, True):
            seed(house())
            fixture = self.detail_only(True)
            fixture['buildings'][0]['porches_detail'][0]['columns'] = [
                {'at': [20, 0], 'size': .5}]
            twin_store.update_model(lambda _: fixture)
            plan = twin_store.current_model()
            edit = edit_for(plan, False, modern)
            edit['id' if modern else 'piece'] = 'detail-only-porch'
            actor = {'id': 'test-parent', 'role': 'parent'}
            for value in (False, True):
                out = agent_tools_v2.handle_house_design(
                    {'action': 'edit', 'edit': {**edit, 'value': value}}, actor=actor)
                self.assertEqual(out.get('status'), 'ok', out)
                saved = twin_store.current_model()['buildings'][0]['porches_detail'][0]
                if value:
                    self.assertNotIn('flat_ceiling', saved)
                else:
                    self.assertIs(saved['flat_ceiling'], False)
                described = agent_tools_v2.handle_house_design(
                    {'action': 'describe', 'building': plan['buildings'][0]['id'],
                     'piece': 'detail-only-porch'}, actor=actor)
                self.assertEqual(described.get('status'), 'ok', described)
                self.assertIn('flat ceiling: ' + ('yes' if value else 'no'), described['summary'])
                self.assertEqual(len(described['posts']), 1)
                self.assertEqual(described['posts'][0]['at'], [20, 0])
                self.assertEqual(described['posts'][0]['size'], .5)
                self.assertTrue(described['posts'][0]['ref'])
                self.assertIn('Posts:', described['summary'])
                self.assertNotIn('columns:', described['summary'])
                history = copy.deepcopy(twin_store.rounds())
                current_id = twin_store.current_id()
                with self.assertRaisesRegex(ValueError, '^Nothing changed$'):
                    twin_edit.save({**edit, 'value': value}, 'test-parent')
                self.assertEqual(twin_store.rounds(), history)
                self.assertEqual(twin_store.current_id(), current_id)

    def test_hand_edit_false_and_true_are_sparse_and_leave_input_unchanged(self):
        for kind in ('room', 'porch'):
            with self.subTest(kind=kind):
                before = house(kind)
                after, _ = twin_edit.apply(before, edit_for(before, False))
                self.assertIs(room(after)['flat_ceiling'], False)
                self.assertNotIn('flat_ceiling', room(before))
                restored, _ = twin_edit.apply(after, edit_for(after, True))
                self.assertNotIn('flat_ceiling', room(restored))
                self.assertIs(room(after)['flat_ceiling'], False)

    def test_non_booleans_are_refused_without_mutation(self):
        for modern in (False, True):
            for bad in (None, 0, 1, 'false', [], {}):
                with self.subTest(modern=modern, bad=bad):
                    before = house()
                    if modern:
                        before, _ = twin_model_bridge.assemble(before)
                    snapshot = copy.deepcopy(before)
                    apply = twin_model_ops.apply if modern else twin_edit.apply
                    with self.assertRaisesRegex(ValueError, 'true or false'):
                        apply(before, edit_for(before, bad, modern))
                    self.assertEqual(before, snapshot)

    def test_model_set_room_and_porch_with_persisted_undo_redo(self):
        for kind in ('room', 'porch'):
            with self.subTest(kind=kind):
                initial = seed(house(kind))
                before = twin_store.current_model()
                after, _ = twin_model_ops.apply(before, edit_for(before, False, True))
                self.assertIs(room(after)['flat_ceiling'], False)
                self.assertNotIn('flat_ceiling', room(before))
                saved = twin_edit.save(edit_for(before, False, True), 'test-parent')['round']
                self.assertIs(room(twin_store.current())['flat_ceiling'], False)
                twin_store.revert(initial)
                self.assertNotIn('flat_ceiling', room(twin_store.current_model()))
                twin_store.revert(saved)
                self.assertIs(room(twin_store.current_model())['flat_ceiling'], False)
                twin_edit.save(edit_for(after, True, True), 'test-parent')
                self.assertNotIn('flat_ceiling', room(twin_store.current_model()))
                self.assertNotIn('flat_ceiling', room(twin_store.current()))

    def test_plan_cleanup_rejects_bad_values_notes_and_keeps_only_false(self):
        baseline = house()
        _, base_notes = twin_plan.normalize(baseline)
        for value in (True, False, None, 0, 1, 'false', [], {}):
            with self.subTest(value=value):
                plan = copy.deepcopy(baseline)
                room(plan)['flat_ceiling'] = value
                cleaned, notes = twin_plan.normalize(plan)
                if value is False:
                    self.assertIs(room(cleaned)['flat_ceiling'], False)
                else:
                    self.assertNotIn('flat_ceiling', room(cleaned))
                if type(value) is bool:
                    self.assertEqual(notes, base_notes)
                else:
                    self.assertTrue(any('flat_ceiling' in note for note in notes), notes)

    def test_connected_load_cleanup_matches_plan_cleanup(self):
        baseline, _ = twin_model_bridge.assemble(house())
        for value in (True, False, None, 0, 1, 'false'):
            with self.subTest(value=value):
                model = copy.deepcopy(baseline)
                room(model)['flat_ceiling'] = value
                cleaned, notes = twin_model.normalize(model)
                if value is False:
                    self.assertIs(room(cleaned)['flat_ceiling'], False)
                else:
                    self.assertNotIn('flat_ceiling', room(cleaned))
                self.assertEqual(any('flat_ceiling' in note for note in notes), type(value) is not bool)

    def test_argyle_room_edit_saves_false_then_clears_true(self):
        from services import agent_tools_v2
        for kind in ('room', 'porch'):
            for modern in (False, True):
                with self.subTest(kind=kind, modern=modern):
                    plan = house(kind)
                    seed(plan)
                    for value in (False, True):
                        out = agent_tools_v2.handle_house_design(
                            {'action': 'edit', 'edit': edit_for(plan, value, modern)},
                            actor={'id': 'test-parent', 'role': 'parent'})
                        self.assertEqual(out.get('status'), 'ok', out)
                        saved = room(twin_store.current_model())
                        if value:
                            self.assertNotIn('flat_ceiling', saved)
                        else:
                            self.assertIs(saved['flat_ceiling'], False)
                        described = agent_tools_v2.handle_house_design(
                            {'action': 'describe', 'building': plan['buildings'][0]['id'],
                             'piece': room(plan)['id']},
                            actor={'id': 'test-parent', 'role': 'parent'})
                        self.assertEqual(described.get('status'), 'ok', described)
                        self.assertIn('flat ceiling: ' + ('yes' if value else 'no'), described['summary'])


if __name__ == '__main__':
    unittest.main()
