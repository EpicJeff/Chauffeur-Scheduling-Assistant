export function loadingBakeStatus(phase, {done = 0, total = 0} = {}) {
  const countStatus = total ? ` (${done} of ${total})` : '';
  if (phase === 'cooked:house') return 'Loading the published house on the PC';
  if (phase === 'cooked:light') return 'Checking the finished light';
  if (phase === 'cooked:write') return 'Cooking the house on the PC' + countStatus;
  if (phase === 'cooked:upload') return 'Saving the cooked house' + countStatus;
  if (phase === 'baked:house') return 'Loading the house for finished light';
  if (phase === 'baked:export') return 'Preparing the finished light scene on the PC';
  if (phase === 'baked:light') return 'Baking finished light on the PC' + countStatus;
  if (phase === 'baked:upload') return 'Saving finished light from the PC' + countStatus;
  if (phase === 'preparing') return 'Preparing lighting on the PC';
  if (phase === 'loading') return 'Loading the house on the PC';
  const count = /^loading:(\d+)$/.exec(phase)?.[1];
  return count && `Loading the house on the PC (${count} ${count === '1' ? 'file' : 'files'} requested)`;
}
