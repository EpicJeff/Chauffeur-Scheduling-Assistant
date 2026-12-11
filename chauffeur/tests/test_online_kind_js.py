"""Online model kind from catalogue words, categories, search and size; the size check fixes."""
import sys

from twin_live_node_rig import run


DRIVER = r'''
const m = await import(file('static/twin/online_kind.js'));
const F = .3048, I = .0254;
const near = (a, b, eps = 1e-6) => assert.ok(Math.abs(a - b) <= eps, `${a} != ${b}`);

// words_beat_categories
assert.deepEqual(m.onlineKind({ name: 'Newtyle Church Door', categories: ['architecture'] }), { kind: 'door', from: 'name' });
assert.deepEqual(m.onlineKind({ name: 'Old oak', tags: ['door', 'wood'], categories: ['furniture-home'] }), { kind: 'door', from: 'tags' });
assert.deepEqual(m.onlineKind({ name: 'Casement unit', categories: ['architecture'] }), { kind: 'window', from: 'name' });
assert.deepEqual(m.onlineKind({ name: 'Brass_Wall-Sconce' }), { kind: 'lamp', from: 'name' });
assert.deepEqual(m.onlineKind({ name: 'Robot lawn mower' }), { kind: 'mower', from: 'name' }, 'mower before car or plant');
assert.deepEqual(m.onlineKind({ name: 'Potted fern' }), { kind: 'plant', from: 'name' });
assert.deepEqual(m.onlineKind({ name: 'Indoor' }).from, 'size');
console.log('ok words_beat_categories');

// categories_then_search_then_size
assert.deepEqual(m.onlineKind({ name: 'Arm Chair 01', categories: ['Furniture/Seating/Chairs'] }), { kind: 'furniture', from: 'category' });
assert.deepEqual(m.onlineKind({ name: 'Thing', categories: ['furniture-home'] }), { kind: 'furniture', from: 'category' });
assert.deepEqual(m.onlineKind({ name: 'Vase', categories: ['decorative'] }), { kind: 'decor', from: 'category' });
assert.deepEqual(m.onlineKind({ name: 'Unit 4', query: 'windows' }), { kind: 'window', from: 'search' });
assert.deepEqual(m.onlineKind({ name: 'Unit 4', chip: 'Doors', query: 'oak' }), { kind: 'door', from: 'search' });
assert.deepEqual(m.onlineKind({ name: 'Unit 4', size: [3 * F, 7 * F, .2 * F] }), { kind: 'door', from: 'size' });
assert.deepEqual(m.onlineKind({ name: 'Unit 4', size: [3 * F, 3 * F, 3 * F] }), { kind: 'furniture', from: 'size' });
console.log('ok categories_then_search_then_size');

// size_check
assert.equal(m.sizeCheck('door', [.9, 80 * I, .05]), null);
assert.equal(m.sizeCheck('other', [100, 100, 100]), null, 'unlisted kinds are not checked');
{
  const cm = m.sizeCheck('door', [90, 203, 5]);
  assert.equal(cm.fixes[0].label, 'Scale to 6 ft 8 in');
  near(203 * cm.fixes[0].scale, 80 * I);
  assert.ok(cm.fixes.some(f => f.label === 'Model is in centimetres'));
  assert.ok(!cm.fixes.some(f => f.label === 'Model is in millimetres'), 'only fixes that land in range');
}
{
  const inches = m.sizeCheck('furniture', [30, 36, 30]);  // 36 m tall: authored in inches
  assert.ok(inches.fixes.some(f => f.label === 'Model is in inches'));
  assert.ok(!inches.fixes.some(f => f.label.startsWith('Scale to')));
}
{
  const mm = m.sizeCheck('furniture', [848, 765, 1065]);
  assert.deepEqual(mm.fixes.map(f => f.label), ['Model is in millimetres']);
}
assert.equal(m.sizeCheck('door', [1, 0, 1]), null, 'no height, no check');
console.log('ok size_check');
'''


if __name__ == '__main__':
    sys.exit(run(DRIVER, {}, prefix='.online_kind_', timeout=60))
