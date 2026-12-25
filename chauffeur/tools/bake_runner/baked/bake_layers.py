"""Blender --background --factory-startup --python-exit-code 1 --python bake_layers.py -- --scene DIR --out DIR"""
import argparse
import json
import math
import os
from pathlib import Path
import sys
from time import perf_counter

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pack_layers import BakeFolder, buried_edges, correct_surface, detail_ratio, fill_gutter, gutter_map, repair_points

PROGRESS = sys.stdout


def progress(step, started, **fields):
    print(json.dumps(dict(step=step, seconds=round(perf_counter() - started, 3), **fields)), file=PROGRESS, flush=True)


def z_up(values):
    values = np.asarray(values)
    return np.stack((values[..., 0], -values[..., 2], values[..., 1]), axis=-1)


def unit(values):
    lengths = np.linalg.norm(values, axis=-1, keepdims=True)
    return np.divide(values, lengths, out=np.zeros_like(values), where=lengths > 0)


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
        self.chart = load('chart.i32', '<i4', 2)[:, 1]
        self.point = load('point.i32', '<i4', 3)
        geometric = np.cross(self.pos[:, 1] - self.pos[:, 0], self.pos[:, 2] - self.pos[:, 0])
        self.areas = np.linalg.norm(geometric, axis=1)
        flip = (geometric * self.nor.sum(axis=1)).sum(axis=1) < 0
        for values in (self.pos, self.nor, self.uv, self.point):
            values[flip] = values[flip, ::-1]
        self.groups = {group['name']: slice(group['first'], group['first'] + group['count'])
                       for group in self.info['groups']}

    def point_geometry(self):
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
        missing = ~normal.any(axis=1)
        normal[missing] = unit(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]))[missing]
        toward = (tri.mean(axis=1) - pos) * .1
        distance = np.linalg.norm(toward, axis=1)
        toward *= np.minimum(1, .005 / np.maximum(distance, 1e-12))[:, None]
        pos = pos + toward + normal * .001
        tangent_axis = np.eye(3, dtype=np.float32)[np.argmin(np.abs(normal), axis=1)]
        tangent = unit(np.cross(tangent_axis, normal)) * .0001
        bitangent = np.cross(normal, tangent)
        triangles = np.stack((pos - tangent - bitangent, pos + tangent - bitangent, pos + bitangent), axis=1)
        return length, present, pos, normal, triangles


def lamp_sources(lamp):
    sources = {}
    for sample in lamp['samples']:
        keys = ('origin', 'axis', 'outer', 'inner', 'normal', 'piece', 'fixture')
        source = {key: sample.get(key) for key in keys}
        origin = source['origin']
        if not isinstance(origin, list) or len(origin) != 3 or not all(math.isfinite(x) for x in origin):
            raise ValueError(f"Lamp {lamp['id']} has an invalid source position.")
        key = json.dumps(source, sort_keys=True)
        row = sources.setdefault(key, dict(source, cd=0.))
        row['cd'] += sample['cd'] * sample['weight']
    return [source for source in sources.values() if source['cd'] > 0]


def point_burial(positions, normal, triangles):
    # Search the forward hemisphere for first hits on the inside of a solid.
    # Make the acceleration structure once, before the probe triangles exist.
    vertices, indices = np.unique(triangles.reshape(-1, 3), axis=0, return_inverse=True)
    bvh = BVHTree.FromPolygons(vertices.tolist(), indices.reshape(-1, 3).tolist(), all_triangles=True)
    buried = np.zeros(len(positions), bool)
    for i, (position, outward) in enumerate(zip(positions, normal)):
        origin, n = Vector(position), Vector(outward)
        if not n.length_squared:
            continue
        tangent = n.orthogonal().normalized()
        side = n.cross(tangent)
        inside = 0
        for ray in (n, n + tangent, n - tangent, n + side, n - side):
            _, hit_normal, _, _ = bvh.ray_cast(origin, ray)
            inside += hit_normal is not None and hit_normal.dot(ray) > 0
        buried[i] = inside >= 3
    return buried


class CyclesBake:
    def __init__(self, data):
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
            raise RuntimeError('Cycles requires a GPU available through OptiX.')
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
        self.images = self._images('Surface', data.page, data.pages)
        self.high_images = None
        self.materials = {}
        self.targets = []
        receivers = np.arange(data.groups['receivers'].start, data.groups['covers'].stop)
        receivers = receivers[(data.areas[receivers] > 1e-12) & (data.chart[receivers] >= 0)]
        self.receivers = self._mesh('Surfaces', data.pos[receivers], data.nor[receivers], data.uv[receivers],
                                    data.mat[receivers], data.chart[receivers], self.images)
        self.casters.append((self.receivers, None, True, None))
        self._build_solids()
        progress('build scene', started, triangles=len(data.pos), gpu=devices[0].name)
        started = perf_counter()
        self.probe_images = self._images('Points', data.page, data.point_pages)
        self.probe = None
        self.buried = None
        self.edges = None
        geometry = data.point_geometry()
        if geometry is not None:
            length, ids, positions, normals, triangles = geometry
            self.buried = np.zeros(length, bool)
            self.buried[ids] = point_burial(positions, normals, data.pos[data.areas > 1e-12])
            self.edges = buried_edges(data.point, self.buried)
            page_area = data.page ** 2
            pages, within = np.divmod(ids, page_area)
            y, x = np.divmod(within, data.page)
            texel = np.stack([x, y], axis=1)
            uv = (texel[:, None] + [[0, 0], [1, 0], [.5, 1]]) / data.page
            mats = np.full(len(ids), -1, np.int32)
            self.probe = self._mesh('Probes', triangles, None, uv, mats, pages, self.probe_images)
            for ray in ('camera', 'diffuse', 'glossy', 'transmission', 'volume_scatter', 'shadow'):
                setattr(self.probe, f'visible_{ray}', False)
        progress('build points', started, points=0 if geometry is None else len(ids),
                 buried=0 if self.buried is None else int(self.buried.sum()))

    @staticmethod
    def _images(name, size, pages):
        return [bpy.data.images.new(f'{name} {i}', size, size, alpha=True, float_buffer=True, is_data=True)
                for i in range(pages)]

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
        diffuse.inputs['Color'].default_value = (*rgb, 1)
        if row['side'] != 2:
            geometry = nodes.new('ShaderNodeNewGeometry')
            color = nodes.new('ShaderNodeMixRGB')
            color.inputs[1 if row['side'] == 0 else 2].default_value = (*rgb, 1)
            color.inputs[2 if row['side'] == 0 else 1].default_value = (0, 0, 0, 1)
            links.new(geometry.outputs['Backfacing'], color.inputs[0])
            links.new(color.outputs[0], diffuse.inputs['Color'])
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
            obj = self._mesh(owner or 'Unowned blockers', data.pos[faces], data.nor[faces], None, data.mat[faces], -1, [])
            obj.visible_shadow = casts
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

    def light(self, kind, value=None):
        for obj in self.lights:
            data = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.lights.remove(data)
        self.lights.clear()
        self.sky.inputs[1].default_value = 1 if kind == 'sky' else 0
        if kind == 'sun':
            lamp, data = self._bulb('SUN')
            lamp.rotation_euler = Vector(-z_up(value)).to_track_quat('-Z', 'Y').to_euler()
            data.angle = 0
            data.energy = 1
            lamp.light_linking.blocker_collection = self._shadow_links()
        elif kind == 'lamp':
            for source in lamp_sources(value):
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
                lamp.light_linking.blocker_collection = self._shadow_links(origin, f'fixture:{fixture}' if fixture is not None else None)

    def _bake(self, obj, images, size, samples, mode, indirect=False):
        rgb = np.zeros((len(images), size, size, 3), np.float32)
        covered = np.zeros(rgb.shape[:-1], bool)
        if obj is None or not len(obj.data.polygons):
            return rgb, covered
        cycles = self.scene.cycles
        cycles.samples = samples
        cycles.use_denoising = mode == 'combined'
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        passes = {'INDIRECT'} if indirect else {'DIRECT', 'INDIRECT'}
        bake_type = 'DIFFUSE'
        if mode == 'color':
            passes = {'COLOR'}
        elif mode == 'combined':
            bake_type = 'COMBINED'
            passes.add('DIFFUSE')
        try:
            bpy.ops.object.bake(type=bake_type, pass_filter=passes)
        finally:
            obj.select_set(False)
        buffer = np.empty((size, size, 4), np.float32)
        for index, image in enumerate(images):
            image.pixels.foreach_get(buffer.ravel())
            rgb[index] = buffer[..., :3]
            covered[index] = buffer[..., 3] > 0
        return rgb, covered

    def surface(self, samples, mode='raw', *, high=False, indirect=False):
        if high and self.high_images is None:
            self.high_images = self._images('Detail', self.data.page * 2, self.data.pages)
        images = self.high_images if high else self.images
        for node, page in self.targets:
            node.image = images[page]
        return self._bake(self.receivers, images, self.data.page * (2 if high else 1), samples, mode, indirect)

    def points(self, *, indirect=False):
        rgb, _ = self._bake(self.probe, self.probe_images, self.data.page, 256, 'raw', indirect)
        pixels = rgb.reshape(-1, 3)
        if self.buried is not None:
            repair_points(pixels, self.data.point, self.buried, edges=self.edges)
        return pixels


def bake_folder(source, output):
    started = perf_counter()
    data = SceneExport(source)
    folder = BakeFolder(source, output, data.info)
    progress('read export', started, problems=data.info.get('problems', []))
    bake = CyclesBake(data)
    started = perf_counter()
    albedo, layout_coverage = bake.surface(1, 'color')
    progress('bake albedo', started)
    started = perf_counter()
    gutters = gutter_map(layout_coverage, data.info['charts'])
    progress('map gutters', started)

    def surface_layer(layer, high=False, indirect=False):
        started = perf_counter()
        color = bake.surface(1, 'color', high=True)[0] if high else albedo
        rgb, covered = bake.surface(64, 'combined', high=high, indirect=indirect)
        np.divide(rgb, color, out=rgb, where=color > 0)
        progress('bake denoised', started, layer=layer)
        started = perf_counter()
        raw, _ = bake.surface(16, high=high, indirect=indirect)
        progress('bake raw', started, layer=layer)
        started = perf_counter()
        energy = correct_surface(rgb, raw, covered, factor=2 if high else 1)
        progress('correct energy', started, layer=layer, **energy)
        return rgb, covered

    def save(layer, kind, rgb, coverage, **fields):
        started = perf_counter()
        high = kind == 'detail'
        fill_gutter(rgb, coverage, data.info['charts'], factor=2 if high else 1, mapping=None if high else gutters)
        if not high and data.point_pages:
            progress('fill gutters', started, layer=layer)
            started = perf_counter()
            points = bake.points(indirect=kind == 'sun').reshape(data.point_pages, data.page, data.page, 3)
            progress('bake points', started, layer=layer)
            started = perf_counter()
            rgb = np.concatenate((rgb, points))
        folder.add(layer, kind, rgb, **fields)
        progress('pack layer', started, layer=layer)

    for index, lamp in enumerate(data.info['lamps']):
        layer = f'lamp-{index:03}'
        bake.light('lamp', lamp)
        save(layer, 'lamp', *surface_layer(layer), lamp=lamp['id'])
    bake.light('sky')
    sky, coverage = surface_layer('sky')
    save('sky', 'sky', sky, coverage)
    fine, coverage = surface_layer('detail', high=True)
    detail = detail_ratio(fine, sky, coverage, data.info['charts'])
    save('detail', 'detail', detail, coverage)
    del sky, fine, detail
    for index, direction in enumerate(data.info['suns']):
        layer = f'sun-{index:02}'
        bake.light('sun', direction)
        save(layer, 'sun', *surface_layer(layer, indirect=True), direction=direction)
    started = perf_counter()
    manifest = folder.finish()
    progress('baked', started, key=manifest['key'])


def main():
    global PROGRESS
    # Blender writes bake notices and native Cycles logs to its process stdout.
    # Keep that stream available as stderr and reserve stdout for the runner.
    sys.stdout.flush()
    PROGRESS = os.fdopen(os.dup(sys.stdout.fileno()), 'w', encoding='utf-8')
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    class ProgressParser(argparse.ArgumentParser):
        def error(self, message):
            raise ValueError(message)

    parser = ProgressParser(description='Bake an exported Twin scene into Baked layers.')
    parser.add_argument('--scene', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    started = perf_counter()
    try:
        args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
        bake_folder(args.scene, args.out)
    except Exception as error:
        progress('failed', started, error=str(error))
        raise SystemExit(1) from None


if __name__ == '__main__':
    main()
