import * as THREE from 'three';
import { LOD_NEAR_RADII, LOD_FAR_RADII } from '../model_lods.js';

const STACK_WIDTH = 480;
const USE_RADII = [LOD_NEAR_RADII / 2, LOD_NEAR_RADII, LOD_FAR_RADII, LOD_FAR_RADII];

export function comparePanes(width, height) {
  if (width < STACK_WIDTH) {
    const split = Math.floor(height / 2);
    return [[0, split, width, height - split], [0, 0, width, split]];
  }
  const split = Math.floor(width / 2);
  return [[0, 0, split, height], [split, 0, width - split, height]];
}

export function compareCaption(level, radius) {
  const feet = metres => Number((metres / .3048).toPrecision(3)).toLocaleString();
  const near = feet(radius * LOD_NEAR_RADII), far = feet(radius * LOD_FAR_RADII);
  return [
    `High and Medium use this nearer than ${near} ft.`,
    `High uses this from ${near} to ${far} ft; Medium from ${near} ft on.`,
    `High uses this beyond ${far} ft; Low uses it at every distance.`,
    'Low uses this at every distance.',
  ][level];
}

export function createModelComparison({ renderer, scene, camera, controls, original, right, surroundings, fitCamera }) {
  let bounds = null, options = {}, saved = null;
  let panes, width, height;
  const viewport = new THREE.Vector4(), scissor = new THREE.Vector4();
  const direction = new THREE.Vector3();
  const surroundingsBounds = new THREE.Box3();
  const frontCorner = new THREE.Vector3();

  function updateNearPlane() {
    const distance = camera.position.distanceTo(controls.target);
    direction.subVectors(camera.position, controls.target).normalize();
    // The corner furthest toward the camera bounds the floor and scale
    // figure for every orbit angle, including when they extend past the model.
    const { min, max } = surroundingsBounds;
    frontCorner.set(direction.x >= 0 ? max.x : min.x, direction.y >= 0 ? max.y : min.y,
      direction.z >= 0 ? max.z : min.z).sub(controls.target);
    const closest = distance - Math.max(bounds.radius, frontCorner.dot(direction));
    camera.near = Math.max(Math.min(.05, distance / 10), closest * .95);
  }

  function restoreCamera() {
    if (!saved) return;
    camera.position.copy(saved.position);
    controls.target.copy(saved.target);
    Object.assign(camera, saved.projection);
    Object.assign(controls, saved.limits);
    saved = null;
    controls.update();
  }

  function resize(w, h, useDirection) {
    width = w; height = h;
    panes = bounds ? comparePanes(w, h) : null;
    const [, , paneWidth, paneHeight] = panes?.[1] || [0, 0, w, h];
    camera.aspect = paneWidth / Math.max(1, paneHeight);
    if (bounds && options.distance === 'use') {
      saved ||= {
        position: camera.position.clone(), target: controls.target.clone(),
        projection: { fov: camera.fov, near: camera.near, far: camera.far },
        limits: { minDistance: controls.minDistance, maxDistance: controls.maxDistance,
          enableZoom: controls.enableZoom, enablePan: controls.enablePan },
      };
      if (useDirection) direction.copy(useDirection);
      else direction.subVectors(camera.position, controls.target).normalize();
      const distance = USE_RADII[options.level] * bounds.radius;
      controls.target.copy(bounds.center);
      camera.position.copy(controls.target).addScaledVector(direction, distance);
      controls.minDistance = controls.maxDistance = distance;
      controls.enableZoom = controls.enablePan = false;
      updateNearPlane();
      camera.far = Math.max(100, distance + bounds.radius * 2);
      camera.fov = THREE.MathUtils.radToDeg(2 * Math.atan(Math.tan(19 * Math.PI / 180) * paneHeight / 1080));
      controls.update();
    } else restoreCamera();
    camera.updateProjectionMatrix();
    if (bounds) options.onLayout?.(w < STACK_WIDTH, bounds.radius);
  }

  function set(object, next = {}) {
    options = next;
    const box = object && new THREE.Box3().setFromObject(object);
    bounds = box ? box.getBoundingSphere(new THREE.Sphere()) : null;
    let useDirection;
    if (bounds) {
      bounds.radius = Math.max(.01, bounds.radius);
      if (options.refit) {
        if (saved && options.distance === 'use') useDirection = new THREE.Vector3().subVectors(camera.position, controls.target).normalize();
        restoreCamera();
        fitCamera(box);
      }
      if (options.distance === 'use') {
        surroundingsBounds.makeEmpty();
        surroundings.forEach(object => surroundingsBounds.expandByObject(object));
      }
    }
    resize(width, height, useDirection);
  }

  function rightRect(rect) {
    if (!panes) return rect;
    const [x, y, w, h] = panes[1];
    const left = rect.left + x / width * rect.width;
    const top = rect.top + (height - y - h) / height * rect.height;
    const paneWidth = w / width * rect.width, paneHeight = h / height * rect.height;
    return { left, top, right: left + paneWidth, bottom: top + paneHeight, width: paneWidth, height: paneHeight };
  }

  function draw() {
    if (!panes) return false;
    renderer.getViewport(viewport);
    renderer.getScissor(scissor);
    const scissorTest = renderer.getScissorTest();
    const visibility = right.map(object => object.visible);
    const originalVisible = original.visible, aspect = camera.aspect;
    if (options.distance === 'use') updateNearPlane();
    try {
      renderer.setScissorTest(true);
      for (const [index, pane] of panes.entries()) {
        original.visible = index === 0;
        right.forEach((object, i) => { object.visible = index === 1 && !rightHidden() && visibility[i]; });
        renderer.setViewport(...pane);
        renderer.setScissor(...pane);
        camera.aspect = pane[2] / Math.max(1, pane[3]);
        camera.updateProjectionMatrix();
        renderer.render(scene, camera);
      }
    } finally {
      original.visible = originalVisible;
      right.forEach((object, i) => { object.visible = visibility[i]; });
      renderer.setViewport(viewport);
      renderer.setScissor(scissor);
      renderer.setScissorTest(scissorTest);
      camera.aspect = aspect;
      camera.updateProjectionMatrix();
    }
    return true;
  }

  const rightHidden = () => !!bounds && options.showRight === false;
  return { set, resize, rightRect, draw, rightHidden };
}
