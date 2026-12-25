export const PRESET_SEASONS=Object.freeze({
  'Ash Small':'deciduous','Ash Medium':'deciduous','Ash Large':'deciduous',
  'Aspen Small':'deciduous','Aspen Medium':'deciduous','Aspen Large':'deciduous',
  'Bush 1':'deciduous','Bush 2':'deciduous','Bush 3':'deciduous',
  'Oak Small':'deciduous','Oak Medium':'deciduous','Oak Large':'deciduous',
  'Pine Small':'evergreen','Pine Medium':'evergreen','Pine Large':'evergreen','Trellis':'deciduous',
});
export function plantSeason(preset,kind='tree',season) {
  if(season==='evergreen'||season==='deciduous')return season;
  // A known evergreen kind also tags an otherwise generic shrub preset.
  if(/\b(pine|spruce|fir|juniper|boxwood|holly)\b/i.test(kind))return 'evergreen';
  return PRESET_SEASONS[preset] || (/\b(pine|spruce|fir|juniper|boxwood|holly)\b/i.test(preset)?'evergreen':'deciduous');
}
