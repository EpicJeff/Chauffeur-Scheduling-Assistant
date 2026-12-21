import { snapTo, joinTarget } from './snap.js';
import { planRenderKey } from '../scene_parity.js';
import { hostPoint } from '../twin_hosts.js';
import { applyLocal, LocalMissing, moveGesture, movePreview, moveProblem } from './local_ops.js';

const dot = (a, b) => a[0] * b[0] + a[1] * b[1];
const delta = (a, b) => a.map((v, i) => v - b[i]);
const shifted = (p, by) => p.map((v, i) => v + by[i]);

export { piecesOnMovedJoints } from './local_ops.js';

// Flat-plan preview only. The op response supplies authoritative topology on release.
export function createDrag({ view, model, onPreview, onCommit, onSettle }) {
  let gesture = null, lastDragFrameMs = null;
  const flat = () => typeof model === 'function' ? model() : model;
  const settle = () => onSettle ? onSettle() : view.settle?.(flat());
  function begin(selection, start) {
    if (gesture || !start) return false;
    const source = flat();
    let move;
    try { move = moveGesture(source, selection); }
    catch (error) { if (error instanceof LocalMissing) return false; throw error; }
    if (['wall', 'side'].includes(selection.kind) && !move.normal) return false;
    lastDragFrameMs = null;
    gesture = { source, ...move, selection, start: [...start], by: [0, 0], preview: null };
    return true;
  }
  function update(point, { free = false } = {}) {
    if (!gesture || !point) return false;
    const started = performance.now(), g = gesture, b = g.building;
    let by = delta(point, g.start);
    const level = b.levels.find(l => l.id === g.piece.level);
    const below = b.levels.filter(l => l.elevation < level.elevation).sort((a, c) => c.elevation - a.elevation)[0];
    const walls = b.walls.filter(w => w.level === level.id && !w.joints?.some(id => g.moved.has(id)));
    const joints = b.joints.filter(j => j.level === level.id && !g.moved.has(j.id));
    const anchors = (b.anchors || []).flatMap(a => {
      try { return [hostPoint(b, a.host).slice(0, 2)]; } catch { return []; }
    });
    const origin = g.origin || (g.normal ? g.piece.from.map((v, i) => (v + g.piece.to[i]) / 2)
      : g.piece.at || b.joints.find(j => j.id === g.piece.joints[0]).at);
    if (g.normal) by = g.normal.map(v => v * dot(by, g.normal));
    g.direction = [...by];
    const destination = shifted(origin, by);
    const key = `${b.id}:${level.id}`;
    const screen = view.screenOfFloor(...destination, key);
    const nearby = screen && view.floorAt(screen[0] + 12, screen[1], key);
    const reach = Math.max(.25, Math.min(1, nearby ? Math.hypot(...delta(nearby, destination)) : 1));
    const join = !free && g.selection.kind === 'joint' && joinTarget(g.source, b.id, level.id, g.piece.id, destination);
    const snap = free ? { point: destination } : join ? { point: join.at } : snapTo(destination, { joints, walls, anchors, reach,
      below: b.walls.filter(w => w.level === below?.id) });
    // A wall or room side has one degree of freedom. Reject tangential snaps.
    const correction = delta(snap.point, destination);
    if (!g.normal || Math.abs(correction[0] * g.normal[1] - correction[1] * g.normal[0]) < 1e-5)
      by = delta(snap.point, origin);
    else if (g.normal) by = g.normal.map(v => v * Math.round(dot(by, g.normal) * 12) / 12);
    const preview = movePreview(g.source, g, by);
    // Snapping onto a joint can collapse an attached wall to nothing (a wall
    // dragged onto its neighbour's corner). That shape has no direction and
    // would deform the scene into NaN, so keep the last drawn frame instead.
    if (!preview) return true;
    g.by = by; g.preview = preview;
    view.rebuildLevel(b.id, level.id, preview, g.touched);
    // The server stays the judge: a problem is shown, the release still sends.
    onPreview?.(preview, g.selection, moveProblem(g.source, preview, b.id) || (join ? 'Joins the corner' : null));
    lastDragFrameMs = Math.max(.001, performance.now() - started);
    return true;
  }
  async function finish(cancel = false, typed) {
    if (!cancel && Number.isFinite(typed) && gesture) {
      const g = gesture, length = Math.hypot(...(g.direction || [0, 0]));
      const axis = g.normal || (length ? g.direction.map(v => v / length) : [1, 0]);
      update(shifted(g.start, axis.map(v => v * typed)), { free: true });
    }
    const g = gesture; gesture = null;
    if (!g) return;
    // Clear the advisory before the server answers, keeping the released plan.
    if (g.preview) onPreview?.(g.preview, g.selection, null);
    if (cancel || !g.preview || Math.hypot(...g.by) < .001) {
      if (g.preview) {
        const restored = flat();
        view.rebuildLevel(g.building.id, g.piece.level, restored, g.touched); onPreview?.(restored, g.selection);
        await settle();
      }
      return;
    }
    const { kind, id, building } = g.selection;
    const operation = kind === 'side' ? { op: 'move_joints', building,
      joints: g.building.joints.filter(j => g.moved.has(j.id)).map(j => ({ joint: j.id, to: shifted(j.at, g.by) })) }
      : kind === 'joint' ? { op: 'move_joint', building, joint: id, to: shifted(g.piece.at, g.by) }
      : { op: kind === 'wall' ? 'move_wall' : 'move_room', building, [kind]: id, by: g.by };
    // Release the complete local contract (roof/host follows and room caches),
    // as well as welded joints. Pointer frames only carry the cheap preview.
    const releaseResult = applyLocal(g.source, operation), released = releaseResult?.plan;
    const touched = releaseResult?.touched ?? g.touched;
    const local = released && planRenderKey(released) !== planRenderKey(g.preview) ? released : g.preview;
    if (local !== g.preview) {
      // A stair refit needs a full settle for the flight and both floor holes.
      // Keep view.plan at the pointer preview so the editor's commit gate pays
      // that work immediately; rebuildLevel would stamp local without stairs.
      if (!(releaseResult?.level===null&&releaseResult?.touched?.stairs?.length))
        view.rebuildLevel(building, g.piece.level, local, touched);
      onPreview?.(local, g.selection);
    }
    try { await onCommit(operation, { local }); }
    catch (error) {
      if (error.refused) {
        // The queue has replayed any later edits by now. Pay remaining debt
        // against that restored model, never overwrite it with the old source.
        await settle();
      } else if (!error.dropped) {
        const restored = flat();
        view.rebuildLevel(building, g.piece.level, restored, g.touched); onPreview?.(restored, g.selection);
        await settle();
      }
      throw error;
    }
  }
  return { begin, update, finish, active: () => !!gesture,
    value: () => gesture ? (gesture.normal ? dot(gesture.by, gesture.normal) : Math.hypot(...gesture.by)) : 0,
    clearDragFrame() { lastDragFrameMs = null; },
    get lastDragFrameMs() { return lastDragFrameMs; } };
}
