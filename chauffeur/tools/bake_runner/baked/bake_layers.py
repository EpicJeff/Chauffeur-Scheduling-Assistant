"""Blender --background --factory-startup --python-exit-code 1 --python bake_layers.py -- --scene DIR --out DIR"""
import argparse
from base64 import b64decode
import json
import math
import os
from pathlib import Path
import sys
from time import perf_counter
import zlib

import bpy
from mathutils import Matrix, Vector
import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pack_layers import (BakeFolder, buried_edges, check_readback_limit, clip_layer, copy_receivers,
                         correct_surface, detail_ratio, fill_gutter, gutter_map, receiver_copy_map,
                         repair_points, repair_readback, uv_double_area, with_copies)

from glow_patches import GlowGeometry, lamp_glow, solid_tree, z_up
from point_light import LUMA, filter_point_light, noisy_points, planar_point_edges, point_noise
from point_samples import BOUNDARY_INSET, boundary_inset, legacy_inset, unit
from narrow_charts import trim_narrow_charts
from surface_samples import (BASE_SAMPLES, DISPLAY_FLOOR, MAX_CHART_TEXELS, MIN_DISPLAY_ERROR, ChartCandidate,
                             bounce_batches, bounce_visibility, chart_batches, display_error, pack_rects,
                             point_batches, rect_slice, rim_level, stabilize_pool, use_pooled)

PROGRESS = sys.stdout
# Metres. Far above float32 rounding on a lot, far below any real gap.
SURFACE_LIFT = 1e-4
# The share of a lamp's bounced light that is kept. Sun and sky keep all of it.
LAMP_BOUNCE = .5
# The most a single bounced ray of a lamp may bring back. A lamp close to a ceiling
# makes a tiny, very hot spot that few rays hit, and each hit left a blotch. This
# gives up real light for a clean picture: with a lamp 4 to 30 cm from a surface
# about a quarter to a third of its bounce is lost, at 1 m nothing. A limit of 20
# loses 9 to 24 % there, but leaves faint blotches.
LAMP_BOUNCE_LIMIT = 5


class BakeError(ValueError):
    """A failure whose public message does not contain scene details."""

    def __init__(self, message, *, diagnostic=None):
        super().__init__(message)
        self.diagnostic = diagnostic


def progress(step, started, **fields):
    print(json.dumps(dict(step=step, seconds=round(perf_counter() - started, 3), **fields), allow_nan=False),
          file=PROGRESS, flush=True)


class ReadbackError(BakeError):
    """A finished bake with light values that cannot be used."""


class SceneExport:
    def __init__(self, path):
        self.info = json.loads((Path(path) / 'scene.json').read_text(encoding='utf-8'))
        self.page, self.pages = self.info['page'], self.info['pages']
        self.point_pages = self.info['vertexPages']
        count = self.info['triangles']
        if self.page < 64 or self.page % 64 or self.pages < 1 or self.point_pages < 0:
            raise ValueError('Invalid exported page layout.')

        def load(name, dtype, *shape):
            return np.fromfile(Path(path) / name, dtype=dtype).reshape(count, *shape)

        self.pos = z_up(load('pos.f32', '<f4', 3, 3))
        self.nor = z_up(load('nor.f32', '<f4', 3, 3))
        self.uv = load('uv.f32', '<f4', 3, 2)
        self.mat = load('mat.u16', '<u2')
        self.chart_ids, self.chart = load('chart.i32', '<i4', 2).T
        self.point = load('point.i32', '<i4', 3)
        geometric = np.cross(self.pos[:, 1] - self.pos[:, 0], self.pos[:, 2] - self.pos[:, 0])
        self.areas = np.linalg.norm(geometric, axis=1)
        flip = (geometric * self.nor.sum(axis=1)).sum(axis=1) < 0
        for values in (self.pos, self.nor, self.uv, self.point):
            values[flip] = values[flip, ::-1]
        self.groups = {group['name']: slice(group['first'], group['first'] + group['count'])
                       for group in self.info['groups']}

    def required_charts(self):
        faces = slice(self.groups['receivers'].start, self.groups['covers'].stop)
        # The cross product is twice the triangle's area.
        area_limit = 2 * .01 / self.page**2
        area = (self.areas[faces] > 1e-12) & (uv_double_area(self.uv[faces].astype(np.float64)) >= area_limit)
        required = set(self.chart_ids[faces][area & (self.chart[faces] >= 0)].tolist())
        required.update(target for target, _, uv, *_ in self.info.get('receiverCopies', [])
                        if uv_double_area(np.asarray(uv).reshape(3, 2)) >= area_limit)
        return required

    def point_geometry(self, inset=BOUNDARY_INSET):
        faces, corners = np.nonzero(self.point >= 0)
        if not len(faces):
            return None
        ids = self.point[faces, corners]
        length = int(ids.max()) + 1
        if length > self.point_pages * self.page ** 2:
            raise ValueError('Model points exceed the declared vertex pages.')
        areas = self.areas[faces]
        largest = np.zeros(length, np.float32)
        np.maximum.at(largest, ids, areas)
        chosen = np.full(length, len(ids), np.int64)
        candidates = np.flatnonzero(areas == largest[ids])
        np.minimum.at(chosen, ids[candidates], candidates)
        present = np.flatnonzero(chosen < len(ids))
        face, corner = faces[chosen[present]], corners[chosen[present]]
        tri = self.pos[face]
        pos = tri[np.arange(len(face)), corner]
        normal = unit(self.nor[face, corner])
        plane = unit(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]))
        missing = ~normal.any(axis=1)
        normal[missing] = plane[missing]
        toward = legacy_inset(pos, tri)
        if inset is not None:
            lookup = np.full(length, -1, np.int32)
            lookup[present] = np.arange(len(present), dtype=np.int32)
            point = np.full_like(self.point, -1)
            point[faces, corners] = lookup[ids]
            starts = sorted(model['first'] for model in self.info.get('models', ()))
            groups = np.searchsorted(starts, present, side='right') if starts else np.zeros(len(pos), np.int32)
            toward = boundary_inset(pos, normal, plane, self.pos, point, groups, toward, inset)
        pos = pos + toward + normal * .001
        tangent_axis = np.eye(3, dtype=np.float32)[np.argmin(np.abs(normal), axis=1)]
        tangent = unit(np.cross(tangent_axis, normal)) * .0001
        bitangent = np.cross(normal, tangent)
        triangles = np.stack((pos - tangent - bitangent, pos + tangent - bitangent, pos + bitangent), axis=1)
        return length, present, pos, normal, triangles


def check_chart_coverage(charts, coverage, active, factor):
    missing = []
    for chart in charts:
        if chart['id'] not in active:
            continue
        x, y, w, h = (int(v * factor) for v in chart['rect'])
        if not coverage[chart['page'], y:y+h, x:x+w].any():
            missing.append(chart['id'])
    if missing:
        raise BakeError(f'Surface bake coverage is missing from {len(missing)} layout charts.',
                        diagnostic={'missingCharts': missing, 'resolution': factor})


def lamp_sources(lamp):
    sources = {}
    for sample in lamp['samples']:
        keys = ('origin', 'axis', 'outer', 'inner', 'normal', 'piece', 'fixture', 'range')
        source = {key: sample.get(key) for key in keys}
        origin = source['origin']
        if not isinstance(origin, list) or len(origin) != 3 or not all(math.isfinite(x) for x in origin):
            raise BakeError('A lamp has an invalid source position.')
        reach = source['range']
        if reach is not None:
            try:
                if type(reach) not in (int, float) or not math.isfinite(reach):
                    raise ValueError
                source['range'] = float(reach)
            except (OverflowError, ValueError):
                raise BakeError('A lamp has an invalid source range.') from None
        outer, axis = source['outer'], source['axis']
        if sample.get('spot') or (outer is not None and outer > -1) or (axis and any(axis)):
            if not isinstance(axis, list) or len(axis) != 3 or not all(map(math.isfinite, axis)) or not any(axis):
                raise BakeError('A spot has no valid aim direction.')
            inner = source['inner']
            if outer is None or inner is None or not -1 < outer < 1 or not outer <= inner <= 1:
                raise BakeError('A spot has an invalid cone.')
        key = json.dumps(source, sort_keys=True)
        row = sources.setdefault(key, dict(source, cd=0.))
        contribution = sample['cd'] * sample['weight']
        if not math.isfinite(contribution):
            raise BakeError('A lamp has invalid source strength.')
        row['cd'] += contribution
    return [source for source in sources.values() if source['cd'] > 0]


def lamp_fade(light, reach):
    if reach is None or reach <= 0:
        return
    light.use_nodes = True
    nodes, links = light.node_tree.nodes, light.node_tree.links
    nodes.clear()

    def math_node(operation, left, right, clamp=False):
        node = nodes.new('ShaderNodeMath')
        node.operation = operation
        node.use_clamp = clamp
        for value, socket in zip((left, right), node.inputs):
            if isinstance(value, float):
                socket.default_value = value
            else:
                links.new(value, socket)
        return node.outputs[0]

    # Cycles supplies the length of the segment from the last surface to
    # the emitter, including when that surface was reached via a bounce.
    distance = nodes.new('ShaderNodeLightPath').outputs['Ray Length']
    scaled = math_node('DIVIDE', distance, float(reach))
    fade = math_node('SUBTRACT', 1., math_node('POWER', scaled, 4.), clamp=True)
    emission = nodes.new('ShaderNodeEmission')
    links.new(math_node('MULTIPLY', fade, fade), emission.inputs['Strength'])
    links.new(emission.outputs[0], nodes.new('ShaderNodeOutputLight').inputs['Surface'])


def bounce_share():
    """Return a colour group and the node holding the share of bounced light it keeps.

    A path's first bounce surface scales all light the path then brings back,
    so every bounce order gets the same share. Direct light and the baked
    surface's own albedo (ray depth 0) are untouched.
    """
    tree = bpy.data.node_groups.new('Bounced light', 'ShaderNodeTree')
    for name, side in (('Color', 'INPUT'), ('Color', 'OUTPUT')):
        tree.interface.new_socket(name, in_out=side, socket_type='NodeSocketColor')
    nodes, links = tree.nodes, tree.links
    share = nodes.new('ShaderNodeValue')
    share.outputs[0].default_value = 1
    first = nodes.new('ShaderNodeMath')
    first.operation = 'COMPARE'
    first.inputs[1].default_value = 1
    first.inputs[2].default_value = .5
    links.new(nodes.new('ShaderNodeLightPath').outputs['Ray Depth'], first.inputs[0])
    factor = nodes.new('ShaderNodeMix')
    factor.data_type = 'FLOAT'
    factor.inputs[2].default_value = 1
    links.new(first.outputs[0], factor.inputs[0])
    links.new(share.outputs[0], factor.inputs[3])
    scale = nodes.new('ShaderNodeVectorMath')
    scale.operation = 'SCALE'
    links.new(nodes.new('NodeGroupInput').outputs[0], scale.inputs[0])
    links.new(factor.outputs[0], scale.inputs['Scale'])
    links.new(scale.outputs[0], nodes.new('NodeGroupOutput').inputs[0])
    return tree, share.outputs[0]


def hide_from_rays(obj):
    for ray in ('camera', 'diffuse', 'glossy', 'transmission', 'volume_scatter', 'shadow'):
        setattr(obj, f'visible_{ray}', False)


def point_burial(positions, normal, triangles, sides=None, *, tree=None):
    # Search the forward hemisphere for first hits on the inside of a solid.
    if not len(triangles):
        return np.zeros(len(positions), bool)
    bvh = solid_tree(triangles) if tree is None else tree
    two_sided = None if sides is None else sides == 2
    buried = np.zeros(len(positions), bool)
    for i, (position, outward) in enumerate(zip(positions, normal)):
        origin, n = Vector(position), Vector(outward)
        if not n.length_squared:
            continue
        tangent = n.orthogonal().normalized()
        side = n.cross(tangent)
        inside = 0
        for index, ray in enumerate((n, n + tangent, n - tangent, n + side, n - side)):
            hit, hit_normal, face, _ = bvh.ray_cast(origin, ray)
            if two_sided is not None and hit_normal is not None and two_sided[face] and hit_normal.dot(ray) > 0:
                ray = ray.normalized()
                for _ in range(64):
                    if hit_normal is None or not two_sided[face] or hit_normal.dot(ray) <= 0:
                        break
                    epsilon = max(1e-5, 2e-7 * max(map(abs, hit)))
                    hit, hit_normal, face, _ = bvh.ray_cast(hit + ray * epsilon, ray)
            inside += (hit_normal is not None and hit_normal.dot(ray) > 0
                       and (two_sided is None or not two_sided[face]))
            if inside >= 3 or inside + 4 - index < 3:
                break
        buried[i] = inside >= 3
    return buried


class CyclesBake:
    def __init__(self, data, *, keep_solid_tree=False):
        started = perf_counter()
        self.data = data
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.scene = scene = bpy.context.scene
        scene.render.engine = 'CYCLES'
        preferences = bpy.context.preferences.addons['cycles'].preferences
        preferences.compute_device_type = 'OPTIX'
        preferences.refresh_devices()
        devices = [device for device in preferences.devices if device.type == 'OPTIX']
        if not devices:
            raise BakeError('Cycles requires a GPU available through OptiX.')
        for device in preferences.devices:
            device.use = device.type == 'OPTIX'
        cycles = scene.cycles
        cycles.device = 'GPU'
        cycles.use_adaptive_sampling = False
        cycles.max_bounces = cycles.diffuse_bounces = 4
        cycles.sample_clamp_indirect = cycles.sample_clamp_direct = 0
        cycles.denoiser = 'OPENIMAGEDENOISE'
        cycles.denoising_use_gpu = True
        scene.render.use_persistent_data = True
        scene.render.bake.margin = 0
        scene.render.bake.use_clear = True
        scene.render.bake.target = 'IMAGE_TEXTURES'
        world = bpy.data.worlds.new('White sky')
        scene.world = world
        world.use_nodes = True
        self.sky = next(node for node in world.node_tree.nodes if node.type == 'BACKGROUND')
        self.sky.inputs[0].default_value = (1, 1, 1, 1)
        self.sky.inputs[1].default_value = 0
        self.lights = []
        self.links = {}
        self.casters = []
        self.solid = data.areas > 1e-12
        self.solid[getattr(data, "narrow_original_count", len(data.pos)):] = False
        if 'fillBlockers' in data.groups:
            self.solid[data.groups['fillBlockers']] = False
        self.surface_coverage = {}
        self.surface_faces = {}, {}
        self.small_charts = None
        self.large_charts = None
        self.last_readback = {}
        self.resampled = frozenset()
        self.images = self._images('Surface', data.page, data.pages)
        self.high_images = None
        self.materials = {}
        self.bounce_group, self.bounce = bounce_share()
        self.targets = []
        first = data.groups['receivers'].start
        stop = data.groups['covers'].stop
        isolated = data.info.get('receiverOnly', 0)
        if not isinstance(isolated, int) or not 0 <= isolated <= stop - first:
            raise BakeError('Invalid receiver-only triangle count.')
        receivers = np.arange(first, stop)
        receivers = receivers[(data.areas[receivers] > 1e-12) & (data.chart[receivers] >= 0)]

        original_count = getattr(data, "narrow_original_count", len(data.pos))

        def surface_mesh(name, faces):
            corners = data.pos[faces].copy()
            copies = faces >= original_count
            if copies.any():
                normal = np.cross(corners[copies, 1]-corners[copies, 0], corners[copies, 2]-corners[copies, 0])
                normal /= np.linalg.norm(normal, axis=1, keepdims=True)
                corners[copies] += SURFACE_LIFT * normal[:, None]
            return self._mesh(name, corners, data.nor[faces], data.uv[faces], data.mat[faces],
                              data.chart[faces], self.images)

        primary, secondary = receivers[receivers < stop - isolated], receivers[receivers >= stop - isolated]
        self.receivers = surface_mesh('Surfaces', primary)
        self.casters.append((self.receivers, None, True, None))
        self.receiver_only = None
        if isolated:
            self.solid[stop-isolated:stop] = False
            self.receiver_only = surface_mesh('Receiver only', secondary)
            hide_from_rays(self.receiver_only)
        for groups, faces in zip(self.surface_faces, (primary, secondary)):
            order = np.argsort(data.chart_ids[faces], kind='stable')
            ordered = faces[order]
            ids = data.chart_ids[ordered]
            starts = np.r_[0, np.flatnonzero(ids[1:] != ids[:-1]) + 1, len(ids)]
            for start, end in zip(starts[:-1], starts[1:]):
                if end > start:
                    groups[int(ids[start])] = ordered[start:end]
        self._build_solids()
        progress('build scene', started, triangles=len(data.pos), gpuDevices=len(devices))
        started = perf_counter()
        self.probe_images = self._images('Points', data.page, data.point_pages)
        self.probe = None
        self.buried = None
        self.edges = None
        self.planar_edges = None
        self.point_coverage = None
        solid_faces = data.pos[self.solid]
        tree = solid_tree(solid_faces) if solid_faces is not None and len(solid_faces) else None
        narrow_started = perf_counter()
        looked, trimmed = trim_narrow_charts(data, self.surface_faces, tree)
        if trimmed:
            remaining = np.concatenate(list(self.surface_faces[0].values())) if self.surface_faces[0] else np.empty(0, int)
            isolated_faces = np.concatenate(list(self.surface_faces[1].values()))
            removed = np.setdiff1d(primary, remaining)
            for obj in (self.receivers, self.receiver_only):
                if obj is not None:
                    mesh = obj.data
                    bpy.data.objects.remove(obj, do_unlink=True)
                    bpy.data.meshes.remove(mesh)
            self.receivers = surface_mesh('Surfaces', remaining)
            self.casters[0] = (self.receivers, None, True, None)
            self.receiver_only = surface_mesh('Receiver only', isolated_faces)
            hide_from_rays(self.receiver_only)
            if len(removed):
                blocker = self._mesh('Surface blockers', data.pos[removed], data.nor[removed], None,
                                     data.mat[removed], -1, [])
                self.casters.append((blocker, None, True, None))
            self.solid = np.pad(self.solid, (0, len(data.pos)-len(self.solid)))
        progress('expose narrow charts', narrow_started, chartsLookedAt=looked, chartsTrimmed=trimmed,
                 chartsKept=getattr(data, 'narrow_refused', 0))
        started = perf_counter()
        self.solid_bvh = tree if keep_solid_tree else None
        geometry = data.point_geometry()
        if geometry is not None:
            length, ids, positions, normals, triangles = geometry
            self.point_ids = ids
            self.point_triangles = triangles
            start_burial = perf_counter()
            self.buried = np.zeros(length, bool)
            solid_sides = np.array([row['side'] for row in data.info['materials']], np.uint8)
            self.buried[ids] = point_burial(positions, normals, solid_faces,
                                            solid_sides[data.mat[self.solid]], tree=tree)
            progress('check burial', start_burial, buried=int(self.buried.sum()))
            self.edges = buried_edges(data.point, self.buried)
            coords, directions = np.zeros((length, 3), np.float32), np.zeros((length, 3), np.float32)
            # Keep connectivity and flatness tests on the mesh. Light was
            # measured at the probe centres, so fit gradients there too.
            coords[ids] = positions
            directions[ids] = normals
            self.planar_edges = planar_point_edges(data.point, data.pos, coords, directions, self.buried)
            self.point_coverage = np.zeros((data.point_pages, data.page, data.page), bool)
            self.point_coverage.ravel()[ids] = True
            self.probe = self._probe_mesh('Probes', triangles, ids, data.page, self.probe_images)
        progress('build points', started, points=0 if geometry is None else len(ids),
                 buried=0 if self.buried is None else int(self.buried.sum()))

    @staticmethod
    def _images(name, size, pages):
        return [bpy.data.images.new(f'{name} {i}', size, size, alpha=True, float_buffer=True, is_data=True)
                for i in range(pages)]

    def _probe_mesh(self, name, triangles, ids, size, images):
        pages, within = np.divmod(ids, size**2)
        y, x = np.divmod(within, size)
        texel = np.stack([x, y], axis=1)
        uv = (texel[:, None] + [[0, 0], [1, 0], [.5, 1]]) / size
        mats = np.full(len(ids), -1, np.int32)
        probe = self._mesh(name, triangles, None, uv, mats, pages, images)
        hide_from_rays(probe)
        return probe

    def _material(self, index, page, images):
        image = images[page] if page >= 0 else None
        key = index, image
        if key in self.materials:
            return self.materials[key]
        row = self.data.info['materials'][index] if index >= 0 else dict(rgb=[1, 1, 1], side=2)
        # A small albedo floor keeps division defined even on a black surface.
        rgb = np.clip(row['rgb'], .001, 1)
        material = bpy.data.materials.new(f'Material {index}, page {page}')
        material.use_nodes = True
        nodes, links = material.node_tree.nodes, material.node_tree.links
        nodes.clear()
        out = nodes.new('ShaderNodeOutputMaterial')
        diffuse = nodes.new('ShaderNodeBsdfDiffuse')
        bounce = nodes.new('ShaderNodeGroup')
        bounce.node_tree = self.bounce_group
        bounce.inputs[0].default_value = (*rgb, 1)
        links.new(bounce.outputs[0], diffuse.inputs['Color'])
        if row['side'] != 2:
            geometry = nodes.new('ShaderNodeNewGeometry')
            color = nodes.new('ShaderNodeMixRGB')
            color.inputs[1 if row['side'] == 0 else 2].default_value = (*rgb, 1)
            color.inputs[2 if row['side'] == 0 else 1].default_value = (0, 0, 0, 1)
            links.new(geometry.outputs['Backfacing'], color.inputs[0])
            links.new(color.outputs[0], bounce.inputs[0])
        links.new(diffuse.outputs[0], out.inputs['Surface'])
        if image is not None:
            target = nodes.new('ShaderNodeTexImage')
            target.image = image
            nodes.active = target
            if images is self.images:
                self.targets.append((target, page))
        self.materials[key] = material
        return material

    def _mesh(self, name, triangles, normals, uv, materials, pages, images):
        n = len(triangles)
        mesh = bpy.data.meshes.new(name)
        mesh.vertices.add(n * 3)
        mesh.vertices.foreach_set('co', np.ascontiguousarray(triangles, dtype=np.float32).ravel())
        mesh.loops.add(n * 3)
        mesh.loops.foreach_set('vertex_index', np.arange(n * 3, dtype=np.int32))
        mesh.polygons.add(n)
        mesh.polygons.foreach_set('loop_start', np.arange(0, n * 3, 3, dtype=np.int32))
        if uv is not None:
            mesh.uv_layers.new(name='Bake').uv.foreach_set('vector', np.ascontiguousarray(uv, dtype=np.float32).ravel())
        stride = len(images) + 1
        code, inverse = np.unique(materials.astype(np.int64) * stride + pages + 1, return_inverse=True)
        for number in code:
            index, page = divmod(int(number), stride)
            mesh.materials.append(self._material(index, page - 1, images))
        mesh.polygons.foreach_set('material_index', inverse.astype(np.int32))
        mesh.update(calc_edges=True)
        if normals is not None and normals.any():
            mesh.polygons.foreach_set('use_smooth', np.ones(n, bool))
            mesh.normals_split_custom_set(normals.reshape(-1, 3))
        obj = bpy.data.objects.new(name, mesh)
        self.scene.collection.objects.link(obj)
        return obj

    def _build_solids(self):
        data = self.data
        start = data.groups['models'].start
        stop = data.groups['blockers'].stop
        owners = data.info.get('owners') or [dict(id=None, first=start, count=stop-start, casts=True, box=None)]
        by_owner = {}
        for row in owners:
            first, end = row['first'], row['first'] + row['count']
            if not (start <= first <= end <= stop):
                raise ValueError('A solid owner range falls outside the models and blockers.')
            by_owner.setdefault((row['id'], row['casts'], tuple(row['box'] or ())), []).append(np.arange(first, end))
        for (owner, casts, box), ranges in by_owner.items():
            faces = np.concatenate(ranges)
            faces = faces[data.areas[faces] > 1e-12]
            if not len(faces):
                continue
            obj = self._mesh('Solid', data.pos[faces], data.nor[faces], None, data.mat[faces], -1, [])
            if not casts:
                # The geometry is still a bake target through its model points.
                # Suppress intersections by light-transport rays.
                for ray in ('shadow', 'diffuse', 'glossy', 'transmission', 'volume_scatter'):
                    setattr(obj, f'visible_{ray}', False)
                self.solid[faces] = False
            self.casters.append((obj, owner, casts, box))

    def _shadow_links(self, origin=None, own=None):
        blocked = []
        for obj, owner, casts, box in self.casters:
            if not casts:
                continue
            if origin is not None and owner != own and box and all(box[i] <= origin[i] <= box[i+3] for i in range(3)):
                continue
            blocked.append(obj)
        if len(blocked) == len(self.casters):
            return None
        key = tuple(blocked)
        if key not in self.links:
            collection = bpy.data.collections.new('Light blockers')
            for obj in blocked:
                collection.objects.link(obj)
            self.links[key] = collection
        return self.links[key]

    def _bulb(self, kind, origin=None):
        data = bpy.data.lights.new(kind.title(), kind)
        obj = bpy.data.objects.new(kind.title(), data)
        self.scene.collection.objects.link(obj)
        self.lights.append(obj)
        if origin is not None:
            obj.location = z_up(origin)
        return obj, data

    def light(self, kind, value=None, *, sources=None):
        for obj in self.lights:
            data = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.lights.remove(data)
        self.lights.clear()
        self.sky.inputs[1].default_value = 1 if kind == 'sky' else 0
        self.bounce.default_value = LAMP_BOUNCE if kind == 'lamp' else 1
        self.scene.cycles.sample_clamp_indirect = LAMP_BOUNCE_LIMIT if kind == 'lamp' else 0
        if kind == 'sun' and value[1] >= 0:
            lamp, data = self._bulb('SUN')
            lamp.rotation_euler = Vector(-z_up(value)).to_track_quat('-Z', 'Y').to_euler()
            data.angle = 0
            data.energy = 1
            lamp.light_linking.blocker_collection = self._shadow_links()
        elif kind == 'lamp':
            for source in lamp_sources(value) if sources is None else sources:
                origin, cd, piece, axis = (source[key] for key in ('origin', 'cd', 'piece', 'axis'))
                fixture = source['fixture']
                if piece:
                    lamp, data = self._bulb('AREA', origin)
                    x, y = Vector(z_up(piece['u'])), Vector(z_up(piece['v']))
                    z = Vector(-z_up(source['normal'])).normalized()
                    x.normalize()
                    lamp.rotation_euler = Matrix((x, z.cross(x), z)).transposed().to_euler()
                    data.shape = 'RECTANGLE'
                    data.size, data.size_y = 2 * np.linalg.norm(piece['u']), 2 * y.length
                    data.energy = math.pi * cd
                elif axis and any(axis):
                    lamp, data = self._bulb('SPOT', origin)
                    lamp.rotation_euler = Vector(z_up(axis)).to_track_quat('-Z', 'Y').to_euler()
                    outer = source['outer']
                    data.spot_size = 2 * math.acos(outer)
                    data.spot_blend = (source['inner'] - outer) / (1 - outer)
                    data.shadow_soft_size = .045
                    data.energy = 4 * math.pi * cd
                else:
                    lamp, data = self._bulb('POINT', origin)
                    data.shadow_soft_size = .045
                    data.energy = 4 * math.pi * cd
                lamp_fade(data, source.get('range'))
                lamp.light_linking.blocker_collection = self._shadow_links(origin, f'fixture:{fixture}' if fixture is not None else None)

    def _bake(self, obj, images, size, samples, mode, indirect=False, *, direct=False, expected=None, charts=(),
              factor=1, check_limit=True):
        rgb = np.zeros((len(images), size, size, 3), np.float32)
        covered = np.zeros(rgb.shape[:-1], bool)
        self.last_readback = dict(operatorSeconds=0., readbackSeconds=0., repaired=0, nonFiniteValues=0)
        if obj is None or not len(obj.data.polygons):
            return rgb, covered
        cycles = self.scene.cycles
        cycles.samples = samples
        cycles.use_denoising = mode == 'combined'
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        passes = {'DIRECT'} if direct else {'INDIRECT'} if indirect else {'DIRECT', 'INDIRECT'}
        bake_type = 'DIFFUSE'
        if mode == 'color':
            passes = {'COLOR'}
        elif mode in ('fill-contact', 'point-contact'):
            bake_type = 'AO'
            passes = set()
        elif mode in ('combined', 'fill-facing'):
            bake_type = 'COMBINED'
            passes = {'DIRECT', 'DIFFUSE', 'EMIT'} if mode == 'fill-facing' else passes | {'DIFFUSE'}
        started = perf_counter()
        try:
            if bpy.ops.object.bake(type=bake_type, pass_filter=passes) != {'FINISHED'}:
                raise BakeError('The Cycles bake operator did not finish.')
        finally:
            obj.select_set(False)
        self.last_readback['operatorSeconds'] = round(perf_counter() - started, 3)
        started = perf_counter()
        buffer = np.empty((size, size, 4), np.float32)
        bad_alpha = None
        for index, image in enumerate(images):
            image.pixels.foreach_get(buffer.ravel())
            rgb[index] = buffer[..., :3]
            alpha = buffer[..., 3]
            covered[index] = alpha > 0
            invalid = ~np.isfinite(alpha)
            if invalid.any():
                if bad_alpha is None:
                    bad_alpha = np.zeros_like(covered)
                bad_alpha[index] = invalid
                reference = expected[index] if expected is not None else np.any(rgb[index] > 0, axis=-1)
                covered[index, invalid] = reference[invalid]
        try:
            repaired, values = repair_readback(rgb, covered, bad_alpha, charts=charts, factor=factor,
                                               check_limit=check_limit)
            self.last_readback.update(repaired=repaired, nonFiniteValues=values)
        except ValueError as error:
            raise ReadbackError(str(error)) from error
        self.last_readback['readbackSeconds'] = round(perf_counter() - started, 3)
        return rgb, covered

    def surface(self, samples, mode='raw', *, high=False, indirect=False):
        if high and self.high_images is None:
            self.high_images = self._images('Detail', self.data.page * 2, self.data.pages)
        images = self.high_images if high else self.images
        for node, page in self.targets:
            node.image = images[page]
        factor = 2 if high else 1
        expected = self.surface_coverage.get((high, False))
        rgb, covered = self._bake(self.receivers, images, self.data.page * factor, samples, mode, indirect,
                                  expected=expected, charts=self.data.info['charts'], factor=factor,
                                  check_limit=self.receiver_only is None)
        if expected is not None and not np.array_equal(covered, expected):
            difference = sum(np.count_nonzero(actual != reference) for actual, reference in zip(covered, expected))
            raise BakeError(f'Surface bake coverage differs from the layout by {difference} texels.')
        first_pass = mode == 'color' and expected is None
        if first_pass:
            self.surface_coverage[high, False] = covered.copy() if self.receiver_only else covered
        if self.receiver_only:
            isolated_expected = self.surface_coverage.get((high, True))
            base_readback = self.last_readback
            extra, extra_covered = self._bake(self.receiver_only, images, self.data.page * factor, samples, mode, indirect,
                                             expected=isolated_expected, charts=self.data.info['charts'], factor=factor,
                                             check_limit=False)
            self.last_readback = {key: base_readback[key] + amount for key, amount in self.last_readback.items()}
            if isolated_expected is not None and not np.array_equal(extra_covered, isolated_expected):
                raise BakeError('Receiver-only bake coverage differs from the layout.')
            if first_pass:
                self.surface_coverage[high, True] = extra_covered
            for page, extra_page, mask, extra_mask in zip(rgb, extra, covered, extra_covered):
                np.copyto(page, extra_page, where=(extra_mask & ~mask)[..., None])
                mask |= extra_mask
            try:
                check_readback_limit(self.last_readback['repaired'], covered)
            except ValueError as error:
                raise BakeError(str(error)) from error
        return rgb, covered

    def surface_layer(self, layer, albedo=None, *, high=False, indirect=False):
        """Return corrected linear light and coverage before copying, gutters, or clipping."""
        if albedo is None:
            albedo, _ = self.surface(1, 'color', high=high)
        started = perf_counter()
        rgb, covered = self.surface(BASE_SAMPLES, 'combined', high=high, indirect=indirect)
        for page, calibration in zip(rgb, albedo):
            np.divide(page, calibration, out=page, where=calibration > 0)
            if not np.isfinite(page).all():
                raise BakeError('Albedo division produced non-finite light values.')
        progress('bake denoised', started, layer=layer, **self.last_readback)
        started = perf_counter()
        raw, _ = self.surface(BASE_SAMPLES, high=high, indirect=indirect)
        progress('bake raw', started, layer=layer, **self.last_readback)

        charts = self.data.info['charts']
        if not high:
            started = perf_counter()
            finished = self._resample_surface(rgb, raw, covered, indirect)
            progress('resample surface', started, layer=layer, **self.last_surface_resample)
            started = perf_counter()
            self.last_dim_resample = dict(charts=0, samples=0, noisyCharts=0, overBudget=0, littleBounce=0,
                                          failedPasses=0, coverageMismatches=0)
            finished.update(self._resample_dim_surface(rgb, raw, covered, indirect))
            progress('resample bounced surface', started, layer=layer, **self.last_dim_resample)
            charts = [chart for chart in charts if chart['id'] not in finished]
        started = perf_counter()
        energy = correct_surface(rgb, raw, covered, factor=2 if high else 1, charts=charts)
        progress('correct energy', started, layer=layer, **energy)
        return rgb, covered

    def _sample_charts(self, covered):
        if self.small_charts is not None:
            return
        self.small_charts, self.large_charts = [], []
        for chart in self.data.info['charts']:
            region = rect_slice(chart)
            count = int(np.count_nonzero(covered[region]))
            if count:
                charts = self.small_charts if count <= MAX_CHART_TEXELS else self.large_charts
                charts.append((chart, region, count))

    def _surface_candidate(self, chart, region, count, error):
        slots = []
        for isolated, groups in enumerate(self.surface_faces):
            faces = groups.get(chart['id'])
            if faces is not None:
                expected = self.surface_coverage[False, bool(isolated)][region]
                if expected.any():
                    slots.append((faces, expected))
        if not slots:
            return None, None
        _, _, w, h = chart['rect']
        cost = sum(int(np.count_nonzero(expected)) for _, expected in slots)
        setup = sum(8 * w * h + 2048 * len(faces) for faces, _ in slots)
        return ChartCandidate(chart['id'], count, cost, error, setup), (chart, region, slots)

    def _resample_surface(self, clean, raw, covered, indirect):
        """Add samples to noisy small charts. Return those whose light is final.

        The others still need the energy correction, for which `raw` then
        holds all the samples taken.
        """
        started = perf_counter()
        self._sample_charts(covered)
        candidates, targets = [], {}
        for chart, region, count in self.small_charts:
            base, denoised = raw[region], clean[region]
            # A denoised halo alone cannot justify spending rays on an
            # unlit chart. The unmodified correction clears zero raw energy.
            if base.max(initial=0) <= DISPLAY_FLOOR:
                continue
            mask = covered[region]
            error = display_error(base[mask], denoised[mask])
            if error <= MIN_DISPLAY_ERROR**2:
                continue
            # Match bounce_visibility's precision for stable tiers and priority.
            row, target = self._surface_candidate(chart, region, count, float(f'{error:.3g}'))
            if row is not None:
                candidates.append(row)
                targets[row.id] = target

        used, pooled = set(), set()
        mismatches = failed = 0
        passes = []
        batches, over_budget = chart_batches(candidates)
        for samples, ids in batches:
            selection = [targets[i] for i in ids]
            try:
                extra, mask, packed = self._compact_surface(selection, samples, indirect)
            except (BakeError, RuntimeError):
                extra = None
            # This pass is optional. Repairing a texel could borrow another
            # chart's light, so leave all its charts to the usual correction.
            if extra is None or self.last_readback['repaired']:
                failed += 1
                continue
            i = 0
            for chart, region, slots in selection:
                blocks = packed[i:i + len(slots)]
                i += len(slots)
                # An extra row from rounding is harmless, a missing texel is not.
                if any((expected & ~mask[rect_slice(block)]).any()
                       for block, (_, expected) in zip(blocks, slots)):
                    mismatches += 1
                    continue
                first = rect_slice(blocks[0])
                reference = extra[first]
                if len(blocks) == 2:
                    second = rect_slice(blocks[1])
                    np.copyto(reference, extra[second], where=(slots[1][1] & ~slots[0][1])[..., None])
                mask_here = covered[region]
                denoised, base, measured = clean[region][mask_here], raw[region][mask_here], reference[mask_here]
                accumulated = BASE_SAMPLES * base.astype(np.float64) + samples * measured.astype(np.float64)
                light = stabilize_pool(accumulated / (BASE_SAMPLES + samples))
                if use_pooled(denoised, base, measured, samples):
                    clean[region][mask_here] = light
                    pooled.add(chart['id'])
                else:
                    raw[region][mask_here] = light
                used.add(chart['id'])
            passes.append(dict(samples=samples, charts=len(ids)))
        self.last_surface_resample = dict(resampledCharts=len(used), pooledCharts=len(pooled),
                                          coverageMismatches=mismatches, failedPasses=failed, passes=passes,
                                          overBudget=over_budget,
                                          resampleSeconds=round(perf_counter() - started, 3))
        self.resampled = frozenset(used)
        return pooled

    def _resample_dim_surface(self, clean, raw, covered, indirect):
        self._sample_charts(covered)
        if not self.scene.cycles.diffuse_bounces:
            return set()
        candidates, targets = [], {}
        for chart, region, count in self.large_charts:
            error = bounce_visibility(raw[region], clean[region], covered[region])
            if error:
                row, target = self._surface_candidate(chart, region, count, error)
                if row is not None:
                    candidates.append(row)
                    targets[row.id] = target
        samples, ids = bounce_batches(candidates, indirect=indirect)
        stats = self.last_dim_resample
        stats.update(noisyCharts=len(candidates), overBudget=len(candidates) - len(ids))
        if not ids:
            return set()

        stats['samples'] = samples
        selection = [targets[chart_id] for chart_id in ids]
        try:
            parts, mask, packed = self._compact_surface(selection, samples, indirect, split=True)
        except (BakeError, RuntimeError):
            stats['failedPasses'] += 1
            return set()
        if not parts:
            stats['littleBounce'] = len(ids)
            return set()
        used = set()
        index = 0
        for chart, region, slots in selection:
            blocks = packed[index:index + len(slots)]
            index += len(slots)
            rects = [rect_slice(block) for block in blocks]
            if any((expected & ~mask[rect]).any() for rect, (_, expected) in zip(rects, slots)):
                stats['coverageMismatches'] += 1
                continue
            mask_here = covered[region]

            def chart_light(clean_part, raw_part):
                denoised, measured = clean_part[rects[0]], raw_part[rects[0]]
                if len(rects) == 2:
                    other = (slots[1][1] & ~slots[0][1])[..., None]
                    np.copyto(denoised, clean_part[rects[1]], where=other)
                    np.copyto(measured, raw_part[rects[1]], where=other)
                return denoised, measured

            bounced, bounce_raw = chart_light(*parts[0])
            if np.max(bounce_raw, where=mask_here[..., None], initial=0) <= DISPLAY_FLOOR:
                stats['littleBounce'] += 1
                continue
            correct_surface(bounced[None], bounce_raw[None], mask_here[None])
            rim_level(bounced, bounce_raw, mask_here)
            if not indirect:
                direct, direct_raw = chart_light(*parts[1])
                correct_surface(direct[None], direct_raw[None], mask_here[None])
                bounced += direct
            clean[region][mask_here] = stabilize_pool(bounced[mask_here])
            used.add(chart['id'])
        stats['charts'] = len(used)
        return used

    def _compact_surface(self, selection, samples, indirect, *, split=False):
        data = self.data
        size, packed = pack_rects([chart for chart, _, slots in selection for _ in slots], data.page)
        pages = max(target['page'] for target in packed) + 1
        expected = np.zeros((pages, size, size), bool)
        faces, uv, face_pages = [], [], []
        pairs = ((chart, indices, mask) for chart, _, slots in selection for indices, mask in slots)
        for target, (chart, indices, mask) in zip(packed, pairs):
            expected[rect_slice(target)] = mask
            offset = np.subtract(target['rect'][:2], chart['rect'][:2])
            uv.append((data.uv[indices].astype(np.float64) * data.page + offset) / size)
            faces.append(indices)
            face_pages.extend([target['page']] * len(indices))
        faces = np.concatenate(faces)
        # In its original place the copy lies in the surface itself, which then
        # blocks about half of the rays. Lift it clear, to the side that is lit.
        corners = data.pos[faces].astype(np.float64)
        normal = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
        normal /= np.linalg.norm(normal, axis=1, keepdims=True)
        corners += SURFACE_LIFT * normal[:, None]
        images = self._images('Surface resamples', size, pages)
        obj = None
        cycles = self.scene.cycles
        seed = cycles.seed
        try:
            obj = self._mesh('Surface resamples', corners, data.nor[faces], np.concatenate(uv),
                             data.mat[faces], np.asarray(face_pages), images)
            hide_from_rays(obj)
            if split:
                return self._compact_bounce(obj, images, size, samples, indirect, expected, packed, seed)
            cycles.seed = seed ^ 8
            rgb, covered = self._bake(obj, images, size, samples, 'raw', indirect,
                                      expected=expected, charts=packed)
        finally:
            cycles.seed = seed
            if obj is not None:
                mesh = obj.data
                bpy.data.objects.remove(obj, do_unlink=True)
                bpy.data.meshes.remove(mesh)
            targets = set(images)
            for key in list(self.materials):
                if key[1] in targets:
                    bpy.data.materials.remove(self.materials.pop(key))
            for image in images:
                bpy.data.images.remove(image)
        return rgb, covered, packed

    def _compact_bounce(self, obj, images, size, samples, indirect, expected, packed, seed):
        coverage = expected.copy()

        def read(count, mode, *, direct=False):
            self.scene.cycles.seed = seed ^ (32 if direct else 16)
            rgb, covered = self._bake(obj, images, size, count, mode, not direct, direct=direct,
                                      expected=expected, charts=packed)
            if self.last_readback['repaired']:
                raise ReadbackError('The compact bounce target required readback repair.')
            coverage[:] &= covered
            return rgb

        bounce_raw = read(samples, 'raw')
        if np.max(bounce_raw, where=coverage[..., None], initial=0) <= DISPLAY_FLOOR:
            return [], coverage, packed
        albedo = read(1, 'color')

        def calibrated(count, direct=False):
            rgb = read(count, 'combined', direct=direct)
            np.divide(rgb, albedo, out=rgb, where=albedo > 0)
            if not np.isfinite(rgb).all():
                raise ReadbackError('Compact target albedo division produced non-finite light values.')
            return rgb

        parts = [(calibrated(samples), bounce_raw)]
        if not indirect:
            parts.append((calibrated(BASE_SAMPLES, direct=True), read(BASE_SAMPLES, 'raw', direct=True)))
        return parts, coverage, packed

    def points(self, *, indirect=False, cap=math.inf, power=2, surface_max=0.):
        split = self.planar_edges is not None and len(self.planar_edges[0]) > 0
        pixels = self._point_pass(128 if split else 256, indirect)
        if split:
            first_readback = self.last_readback
            cycles = self.scene.cycles
            seed = cycles.seed
            try:
                cycles.seed = seed ^ 2
                second = self._point_pass(128, indirect)
            finally:
                cycles.seed = seed
            self.last_readback = {key: first_readback[key] + amount for key, amount in self.last_readback.items()}
            size = int(self.planar_edges[0].max()) + 1
            half_difference = .5 * (pixels[:size] - second[:size])
            pixels += second
            pixels *= .5
            del second
            started = perf_counter()
            noisy_count = 0
            passes = []
            scale = min(cap, max(surface_max, float(pixels.max(initial=0))))
            noise = None
            if scale > 0 and half_difference.any():
                luma = pixels[:size] @ LUMA
                noise = point_noise(luma, self.planar_edges, half_difference)
                ids = noisy_points(luma, self.planar_edges, noise, scale, power)
                for samples, chosen in point_batches(luma[ids], noise[ids, 3]):
                    self._resample_points(pixels, noise, ids[chosen], samples, indirect)
                    noisy_count += len(chosen)
                    passes.append(dict(samples=samples, points=len(chosen)))
            self.last_readback.update(resampledPoints=noisy_count, passes=passes,
                                      resampleSeconds=round(perf_counter() - started, 3))
        if self.buried is not None:
            started = perf_counter()
            if split:
                filter_point_light(pixels, self.planar_edges, half_difference, noise=noise)
            repair_points(pixels, self.data.point, self.buried, edges=self.edges)
            self.last_readback['filterSeconds'] = round(perf_counter() - started, 3)
        return pixels

    def _resample_points(self, pixels, noise, ids, samples, indirect):
        base = self.last_readback
        packed = np.arange(len(ids))
        size = min(1024, 64 * math.ceil(math.sqrt(len(ids)) / 64))
        pages = math.ceil(len(ids) / size**2)
        images = self._images('Point resamples', size, pages)
        triangles = self.point_triangles[np.searchsorted(self.point_ids, ids)]
        expected = (np.arange(pages * size**2) < len(ids)).reshape(pages, size, size)
        probe = self._probe_mesh('Point resamples', triangles, packed, size, images)
        cycles = self.scene.cycles
        seed, mesh = cycles.seed, probe.data
        try:
            cycles.seed = seed ^ 4
            extra, covered = self._bake(probe, images, size, samples, 'raw', indirect, expected=expected)
            if not covered[expected].all():
                raise BakeError('The extra model point bake is missing texels.')
        finally:
            cycles.seed = seed
            bpy.data.objects.remove(probe, do_unlink=True)
            bpy.data.meshes.remove(mesh)
            for image in images:
                bpy.data.materials.remove(self.materials.pop((-1, image)))
                bpy.data.images.remove(image)
        total = 256 + samples
        pixels[ids] += (samples / total) * (extra.reshape(-1, 3)[:len(ids)] - pixels[ids])
        noise[ids] *= math.sqrt(256 / total)
        self.last_readback = {key: base[key] + amount for key, amount in self.last_readback.items()}

    def _point_pass(self, samples, indirect, mode='raw'):
        rgb, covered = self._bake(self.probe, self.probe_images, self.data.page, samples, mode, indirect,
                                  expected=self.point_coverage)
        if self.point_coverage is not None:
            missing = np.count_nonzero(~covered.ravel()[self.point_ids])
            if missing:
                raise BakeError(f'Model point bake coverage is missing {missing} texels.')
        return rgb.reshape(-1, 3)

    def _fill_cutouts(self):
        data = self.data
        faces = data.groups.get('fillBlockers')
        if faces is None:
            return None
        indices = np.arange(faces.start, faces.stop)
        indices = indices[data.areas[indices] > 1e-12]
        if not len(indices):
            return None
        ids = np.unique(data.mat[indices])
        obj = self._mesh('Fill cutouts', data.pos[indices], None, data.uv[indices], data.mat[indices], -1, [])
        images = {}
        for slot, index in enumerate(ids):
            row = data.info['materials'][index]
            mask = row['fillMask']
            if mask not in images:
                image = data.info['fillMasks'][mask]
                width, height = image['width'], image['height']
                alpha = np.frombuffer(zlib.decompress(b64decode(image['alpha'])), np.uint8)
                pixels = np.ones((height * width, 4), np.float32)
                pixels[:, :3] = alpha[:, None] / 255
                texture = bpy.data.images.new('Fill cutout mask', width, height, alpha=False, is_data=True)
                texture.pixels.foreach_set(pixels.ravel())
                images[mask] = texture
            material = obj.data.materials[slot]
            nodes, links = material.node_tree.nodes, material.node_tree.links
            texture = nodes.new('ShaderNodeTexImage')
            texture.image = images[mask]
            texture.extension = 'EXTEND'
            if row['wrap'] != ['extend', 'extend']:
                uv = nodes.new('ShaderNodeTexCoord')
                axis = nodes.new('ShaderNodeSeparateXYZ')
                links.new(uv.outputs['UV'], axis.inputs[0])
                combine = nodes.new('ShaderNodeCombineXYZ')
                for channel, wrap in zip('XY', row['wrap']):
                    value = axis.outputs[channel]
                    if wrap != 'extend':
                        remap = nodes.new('ShaderNodeMath')
                        remap.operation = 'PINGPONG' if wrap == 'mirror' else 'FRACT'
                        remap.inputs[1].default_value = 1
                        links.new(value, remap.inputs[0])
                        value = remap.outputs[0]
                    links.new(value, combine.inputs[channel])
                links.new(combine.outputs[0], texture.inputs['Vector'])
            threshold = nodes.new('ShaderNodeMath')
            threshold.operation = 'LESS_THAN'
            threshold.inputs[1].default_value = row['cutoff']
            links.new(texture.outputs['Color'], threshold.inputs[0])
            output = next(node for node in nodes if node.type == 'OUTPUT_MATERIAL')
            mix = nodes.new('ShaderNodeMixShader')
            links.new(output.inputs[0].links[0].from_socket, mix.inputs[1])
            links.new(nodes.new('ShaderNodeBsdfTransparent').outputs[0], mix.inputs[2])
            links.new(threshold.outputs[0], mix.inputs[0])
            links.new(mix.outputs[0], output.inputs[0])
        return obj

    def fill(self, copy_map=None):
        # Red receives a unit vertical sun, green emits exact normal height,
        # and blue emits the receiver's environment share.
        receivers = [obj for obj in (self.receivers, self.receiver_only, self.probe) if obj]
        materials = {material for obj in receivers for material in obj.data.materials}
        shares = [row.get('envShare', 1) for row in self.data.info['materials']]
        material_shares = {material: shares[index] if index >= 0 else 1
                           for (index, _), material in self.materials.items()}
        outputs = []
        for material in materials:
            tree = material.node_tree
            surface = next(node for node in tree.nodes if node.type == 'OUTPUT_MATERIAL').inputs['Surface']
            outputs.append((tree, surface, surface.links[0].from_socket, set(tree.nodes), material_shares[material]))
        # The facing pass takes one sample. Receivers that emit their normal height
        # must not count as lamps, or that sample picks one of them instead of the
        # sun and leaves open ground looking covered at random.
        sampling = {material: material.cycles.emission_sampling for material in materials}

        def surfaces(samples, mode):
            started = perf_counter()
            surface, coverage = self.surface(samples, mode)
            progress('bake fill surfaces', started, passName=mode, **self.last_readback)
            return surface, coverage

        cutouts = None
        try:
            for material in materials:
                material.cycles.emission_sampling = 'NONE'
            for tree, surface, _, _, share in outputs:
                nodes, links = tree.nodes, tree.links
                geometry = nodes.new('ShaderNodeNewGeometry')
                axis = nodes.new('ShaderNodeSeparateXYZ')
                links.new(geometry.outputs['Normal'], axis.inputs[0])
                height = nodes.new('ShaderNodeMath')
                height.operation = 'MULTIPLY_ADD'
                height.inputs[1].default_value = height.inputs[2].default_value = .5
                links.new(axis.outputs['Z'], height.inputs[0])
                color = nodes.new('ShaderNodeCombineXYZ')
                links.new(height.outputs[0], color.inputs['Y'])
                color.inputs['Z'].default_value = share
                emission = nodes.new('ShaderNodeEmission')
                links.new(color.outputs[0], emission.inputs['Color'])
                direct = nodes.new('ShaderNodeBsdfDiffuse')
                direct.inputs['Color'].default_value = (1, 0, 0, 1)
                vertical = nodes.new('ShaderNodeCombineXYZ')
                vertical.inputs['Z'].default_value = 1
                links.new(vertical.outputs[0], direct.inputs['Normal'])
                add = nodes.new('ShaderNodeAddShader')
                links.new(direct.outputs[0], add.inputs[0])
                links.new(emission.outputs[0], add.inputs[1])
                links.new(add.outputs[0], surface)
            self.light('sun', [0, 1, 0])
            self.lights[-1].data.energy = math.pi
            cutouts = self._fill_cutouts()
            if cutouts is not None:
                self.lights[-1].light_linking.blocker_collection = None
            facing, coverage = surfaces(1, 'fill-facing')
            point_facing = self._point_pass(1, False, 'fill-facing')
            self.light('none')
            for tree, surface, original, _, _ in outputs:
                tree.links.new(original, surface)
            world = self.scene.world.light_settings
            distance = world.distance
            try:
                world.distance = 1  # High's OCCLUSION_RADIUS in metres.
                # Cycles only denoises the combined bake. More AO samples
                # reduce noise without blurring across chart boundaries.
                contact, _ = surfaces(128, 'fill-contact')
                if self.point_coverage is not None:
                    started = perf_counter()
                    point_contact = self._fill_point_contact()
                    progress('bake fill points', started)
            finally:
                world.distance = distance
        finally:
            if cutouts is not None:
                mesh = cutouts.data
                bpy.data.objects.remove(cutouts, do_unlink=True)
                bpy.data.meshes.remove(mesh)
            for material, before in sampling.items():
                material.cycles.emission_sampling = before
            for tree, surface, original, keep, _ in outputs:
                tree.links.new(original, surface)
                for node in set(tree.nodes) - keep:
                    tree.nodes.remove(node)
            self.light('sky')

        started = perf_counter()
        surface_shares = facing[..., 2].copy()
        environment = np.empty_like(facing)
        for rgb, env, ao, mask in zip(facing, environment, contact, coverage):
            fill_weights(rgb, env, ao, mask)
        copy_receivers(facing, copy_map)
        copy_receivers(environment, copy_map)
        if copy_map is not None:
            surface_shares.ravel()[copy_map[0]] = copy_map[3]
        environment *= surface_shares[..., None]
        point_facing = point_facing.reshape(self.data.point_pages, self.data.page, self.data.page, 3)
        point_environment = np.zeros_like(point_facing)
        if self.point_coverage is not None:
            for rgb, env, ao, mask in zip(point_facing, point_environment, point_contact, self.point_coverage):
                fill_weights(rgb, env, ao, mask)
        progress('build fill weights', started)
        return (facing, point_facing), (environment, point_environment)

    def _fill_point_contact(self):
        split = self.planar_edges is not None and len(self.planar_edges[0]) > 0
        contact = self._point_pass(32 if split else 64, False, 'point-contact')
        if split:
            cycles = self.scene.cycles
            seed = cycles.seed
            try:
                cycles.seed = seed ^ 2
                second = self._point_pass(32, False, 'point-contact')
            finally:
                cycles.seed = seed
            length = int(self.planar_edges[0].max()) + 1
            difference = .5 * (contact[:length] - second[:length])
            contact += second
            contact *= .5
            filter_point_light(contact, self.planar_edges, difference)
        repair_points(contact, self.data.point, self.buried, edges=self.edges)
        return contact.reshape(self.point_coverage.shape + (3,))


def fill_weights(rgb, env, ambient_occlusion, covered):
    upness = np.clip(2 * rgb[..., 1] - 1, -1, 1)
    sky = np.clip(rgb[..., 0], 0, 1)
    # High's screen-space occlusion fades with distance and misses hidden
    # occluders. A full 1 m hemisphere pass needs less contrast. Fitted on
    # 638 flat house patches, bias moved from -.085 to -.005 and RMS from .185 to .140.
    visibility = np.clip(ambient_occlusion[..., 0], 0, 1)
    contact = 1 - .4 * (1 - visibility**2)
    up = np.maximum(upness, 0) ** 2
    down = np.minimum(upness, 0)**2
    # Match High's cover ramp. It moves hemisphere fill toward ground
    # and attenuates the whole environment.
    ramp = np.clip(2 * upness - .4, 0, 1)
    moved = (1 - sky) * ramp
    side = 1 - upness**2
    rgb[..., 0] = contact * up * (1 - moved)
    rgb[..., 1] = contact * side * (1 - moved)
    rgb[..., 2] = contact * (down + moved * (up + side))
    rgb[~covered] = 0
    env_strength = contact * (1 - .7 * moved)
    env[..., 0] = env_strength * up
    env[..., 1] = env_strength * side
    env[..., 2] = env_strength * down
    env[~covered] = 0


def bake_folder(source, output):
    started = perf_counter()
    if Path(output).is_dir() and any(Path(output).iterdir()):
        raise BakeError('The bake output folder must be empty. It may contain a failed bake.')
    try:
        data = SceneExport(source)
    except Exception as error:
        Path(output).mkdir(parents=True, exist_ok=True)
        write_details(output, {'error': str(error)})
        raise BakeError('The scene export could not be read.') from error
    details = {key: data.info.get(key, []) for key in ('owners', 'materials', 'skipped', 'problems')}
    details['figures'] = data.info.get('figures', {})
    details['lamps'] = {f'lamp-{index:03}': lamp['id'] for index, lamp in enumerate(data.info['lamps'])}
    progress('read export', started, problems=len(details['problems']))
    try:
        folder = BakeFolder(source, output, data.info)
        bake_layers(data, folder)
        write_details(output, details)
        started = perf_counter()
        progress('writing manifest', started, key=folder.manifest['key'])
        folder.finish()
    except Exception as error:
        details['error'] = str(error)
        if isinstance(error, BakeError) and error.diagnostic is not None:
            details['diagnostic'] = error.diagnostic
        if Path(output).is_dir():
            write_details(output, details)
        raise


def write_details(output, details):
    (Path(output) / 'bake-details.json').write_text(json.dumps(details, ensure_ascii=False) + '\n', encoding='utf-8')


def bake_layers(data, folder):
    lamps = []
    lamp_errors = {}
    for index, lamp in enumerate(data.info['lamps']):
        layer = f'lamp-{index:03}'
        try:
            sources = lamp_sources(lamp)
        except BakeError as error:
            # Report the error when its layer is reached so prior lamps can be packed.
            lamp_errors[layer] = error
            sources = ()
        lamps.append((layer, lamp, sources))
    has_glow = any(sources for _, _, sources in lamps)
    bake = CyclesBake(data, keep_solid_tree=has_glow)
    glow = {}
    if has_glow:
        started = perf_counter()
        geometry = GlowGeometry(data, burial_tree=bake.solid_bvh, burial_mask=bake.solid)
        bake.solid_bvh = None
        omitted = dict(patches=0, bulbs=0)
        for layer, lamp, sources in lamps:
            if sources:
                glow[layer] = lamp_glow(data, lamp, geometry, sources=sources, omitted=omitted)
        del geometry
        progress('bake lamp glow', started, patches=sum(len(row['patches']) for row in glow.values()),
                 bulbs=sum(len(row['bulbs']) for row in glow.values()),
                 omittedPatches=omitted['patches'], omittedBulbs=omitted['bulbs'])
    charts = data.info['charts']
    started = perf_counter()
    albedo, layout_coverage = bake.surface(1, 'color')
    progress('bake albedo', started, **bake.last_readback)
    started = perf_counter()
    fine_albedo, fine_coverage = bake.surface(1, 'color', high=True)
    progress('bake albedo', started, layer='detail', **bake.last_readback)
    started = perf_counter()
    copies = data.info.get('receiverCopies', [])
    layout_coverage, copy_map = receiver_copy_map(copies, charts, layout_coverage, 1, keep_env_shares=True)
    fine_coverage, fine_copy_map = receiver_copy_map(copies, charts, fine_coverage, 2)
    required = data.required_charts()
    check_chart_coverage(charts, layout_coverage, required, 1)
    check_chart_coverage(charts, fine_coverage, required, 2)
    gutters = gutter_map(layout_coverage, charts)
    progress('map gutters', started, areaFreeCharts=sum(chart['id'] not in required for chart in charts))

    def copied_surface(layer, high=False, indirect=False):
        color = fine_albedo if high else albedo
        rgb, _ = bake.surface_layer(layer, color, high=high, indirect=indirect)
        copy_receivers(rgb, fine_copy_map if high else copy_map)
        return rgb, fine_coverage if high else layout_coverage

    def save(layer, kind, rgb, coverage, *, cap, strength=0., point_rgb=None, **fields):
        started = perf_counter()
        high = kind == 'detail'
        clipped = 0

        if rgb is not None:
            clipped += clip_layer(rgb, cap)
            fill_gutter(rgb, coverage, charts, factor=2 if high else 1, mapping=None if high else gutters)
        if not high and data.point_pages:
            progress('fill gutters', started, layer=layer)
            started = perf_counter()
            points = point_rgb
            if points is None and rgb is not None:
                points = bake.points(indirect=kind == 'sun', cap=cap, power=fields.get('power', 2),
                                     surface_max=float(rgb.max(initial=0)))
                progress('bake points', started, layer=layer, **bake.last_readback)
            started = perf_counter()
            if points is not None:
                points = points.reshape(data.point_pages, data.page, data.page, 3)
                clipped += clip_layer(points, cap)
                rgb = np.concatenate((rgb, points))
        if rgb is None:
            folder.add_empty(layer, kind, **fields)
        else:
            folder.add(layer, kind, rgb, **fields)
        warning = {}
        if strength > 0 and folder.manifest['layers'][-1]['scale'] == 0 and (rgb is None or rgb.max(initial=0) == 0):
            warning['warning'] = 'A lamp with positive strength lit no texels.'
        progress('pack layer', started, layer=layer, cap=cap, clipped=clipped, **warning)

    for layer, lamp, sources in lamps:
        if layer in lamp_errors:
            error = lamp_errors[layer]
            raise BakeError(f'{layer}: {error}') from error
        strength = max((source['cd'] for source in sources), default=0.)
        if sources:
            bake.light('lamp', sources=sources)
            rgb, coverage = copied_surface(layer)
        else:
            rgb, coverage = None, None
        # Give dim coloured contributions more byte codes even when part of the layer clips.
        fields = {'glow': glow[layer]} if layer in glow else {}
        save(layer, 'lamp', rgb, coverage, cap=min(16, max(4, strength / (math.pi * .25))),
             lamp=lamp['id'], strength=strength, power=5, **fields)
    bake.light('sky')
    sky, coverage = copied_surface('sky')
    level = with_copies(bake.resampled, copies)
    # A white sky of radiance 1 cannot light a surface above 1.
    save('sky', 'sky', sky, coverage, cap=1)
    started = perf_counter()
    (fill, points), (env, env_points) = bake.fill(copy_map)
    save('fill', 'fill', fill, layout_coverage, cap=1, point_rgb=points)
    progress('bake fill', started, bytes=folder.manifest['layers'][-1]['bytes'])
    del fill, points
    started = perf_counter()
    save('fill-env', 'fill-env', env, layout_coverage, cap=1, point_rgb=env_points)
    progress('bake fill environment', started, bytes=folder.manifest['layers'][-1]['bytes'])
    del env, env_points
    fine, coverage = copied_surface('detail', high=True)
    del fine_albedo
    clip_layer(fine, 1)
    detail = detail_ratio(fine, sky, coverage, charts, clamp=False, level=level)
    save('detail', 'detail', detail, coverage, cap=2)
    del sky, fine, detail
    for index, direction in enumerate(data.info['suns']):
        layer = f'sun-{index:02}'
        if direction[1] < 0:
            save(layer, 'sun', None, None, cap=.5, direction=direction)
            continue
        bake.light('sun', direction)
        save(layer, 'sun', *copied_surface(layer, indirect=True), cap=.5, direction=direction)


def main():
    global PROGRESS
    # Blender writes bake notices and native Cycles logs to its process stdout.
    # Keep that stream available as stderr and reserve stdout for the runner.
    sys.stdout.flush()
    PROGRESS = os.fdopen(os.dup(sys.stdout.fileno()), 'w', encoding='utf-8')
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    class ProgressParser(argparse.ArgumentParser):
        def error(self, message):
            raise BakeError('Use --scene and --out to name the input and output folders.')

    parser = ProgressParser(description='Bake an exported Twin scene into Baked layers.')
    parser.add_argument('--scene', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    started = perf_counter()
    try:
        args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
        bake_folder(args.scene, args.out)
    except Exception as error:
        message = str(error) if isinstance(error, BakeError) else 'The bake failed. See bake-details.json for details.'
        progress('failed', started, error=message)
        raise SystemExit(1) from None


if __name__ == '__main__':
    main()
