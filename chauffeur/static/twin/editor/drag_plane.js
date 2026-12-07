import { Plane, Vector3 } from 'three';

// A side view can make a constrained editing plane edge-on. Resolve the
// visible movement at the handle's depth, then retain its plane constraint.
export function intersectDragPlane(ray, at, normal, sideView) {
  const plane = new Plane().setFromNormalAndCoplanarPoint(normal, at);
  if (sideView && Math.abs(ray.direction.dot(normal)) < 1e-7) {
    const point = ray.at(at.clone().sub(ray.origin).dot(ray.direction), new Vector3());
    return plane.projectPoint(point, point);
  }
  return ray.intersectPlane(plane, new Vector3());
}

export const isSideView = view => /^ortho-(front|back|left|right)$/.test(view.state?.camera || '');
