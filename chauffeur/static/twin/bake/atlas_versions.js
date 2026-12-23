// Atlas cache versions. The atlas worker imports only this file from the key
// side: key_inputs.js reaches Library modules whose bare 'three' imports a
// module worker cannot resolve (workers get no import map).
export const ATLAS_VERSION = 'reach-atlas-13';
export const ATLAS_WORKER_VERSION = 'atlas-worker-reach-13';

export const chimneyFeetStamp = plan => (plan?.buildings || []).some(b =>
  b.chimneys?.some(c => !['ghost','proposal'].includes(c.state))) ? '+chimney-feet-1' : '';
