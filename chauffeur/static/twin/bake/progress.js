export function loadingBakeStatus(phase) {
  if (phase === 'preparing') return 'Preparing lighting on the PC';
  if (phase === 'loading') return 'Loading the house on the PC';
  const count = /^loading:(\d+)$/.exec(phase)?.[1];
  return count && `Loading the house on the PC (${count} ${count === '1' ? 'file' : 'files'} requested)`;
}
