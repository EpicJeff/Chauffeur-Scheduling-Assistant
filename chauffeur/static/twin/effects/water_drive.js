import { createEffectDriver } from './driver.js';

export function waterDrives(plan) {
  const pool = plan?.site?.pool;
  if (!pool) return [];
  return [pool, ...(pool.features || []).filter(f => f.kind === 'spa')]
    .filter(body => body.drive != null)
    .map(body => ({bodyId: body.id || 'pool:0', drive: body.drive}));
}

export function createWaterDrive(drive, {low = false} = {}) {
  // The fixture remains mutable so an authored value edit keeps its easing.
  const fixture = {...drive}, driver = createEffectDriver(fixture, {low});
  return {
    update(states, stale, seconds, current = drive) {
      for (const key of Object.keys(fixture)) delete fixture[key];
      Object.assign(fixture, current);
      const sensor = states?.[fixture.sensor];
      const unavailable = fixture.sensor && (!sensor || sensor.stale || sensor.reachable === false
        || ['unknown', 'unavailable'].includes(sensor.state));
      const pose = driver.update(states, stale || unavailable, seconds);
      // Opacity is the shared driver's eased switch/availability gate.
      return pose.t * pose.opacity;
    },
  };
}

export function driveGains(look, drive, t) {
  const blend = (base, max) => (base + (max - base) * t) / .5;
  return {waves: blend(look.waves ?? .5, drive.waves_max ?? 1),
    caustics: blend(look.caustics ?? .5, drive.caustics_max ?? 1)};
}
