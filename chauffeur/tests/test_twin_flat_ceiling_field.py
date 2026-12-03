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
