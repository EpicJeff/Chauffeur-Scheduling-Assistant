// Pad and porch flights share the same settings and material row builders.
// Hosts own persistence and field presentation; one commit is one domain op.
export function drawRailFields({ value, latest, change, field, number, slot, railLabel = 'Railing', heightLabel = 'Railing height (in)' }) {
  field(railLabel, value.rail?.style || '', style => change({ rail: style ? { ...latest().rail, style } : null }),
    [['', 'None'], ['pickets', 'Pickets'], ['cable', 'Cable'], ['panel', 'Panel']]);
  if (value.rail) {
    number(heightLabel, value.rail.height_in ?? 36, 24, 48, height_in => change({ rail: { ...latest().rail, height_in } }));
    slot('Railing material', 'rail', 'Black metal', true);
  }
}

export function drawStairFields({ value, latest, change, number, checkbox, field, slot, afterRise,
  treadsLabel = 'Treads', railLabel, heightLabel, alwaysTreadSlot = false }) {
  number('Step height (in)', value.riser_in ?? 7, 4, 8, riser_in => change({ riser_in }));
  afterRise?.();
  number('Tread depth (in)', value.tread_in ?? 11, 9, 24, tread_in => change({ tread_in }));
  checkbox(treadsLabel, value.treads !== false, treads => change({ treads }));
  slot('Risers', 'riser', 'Concrete');
  if (alwaysTreadSlot || value.treads !== false) slot('Treads material', 'tread', 'Concrete');
  drawRailFields({ value, latest, change, field, number, slot, railLabel, heightLabel });
}
