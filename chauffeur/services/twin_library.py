"""Vetted twin assets and style kits, with an atomic generate/fetch-once cache."""
import json
import hashlib
import os
from pathlib import Path
import re
import shutil
import threading
import uuid
from urllib.request import Request, urlopen

from services import twin_objects

_ROOT = Path(__file__).resolve().parent.parent
_LOCK = threading.Lock()
_ASSET_LOCKS: dict[str, threading.Lock] = {}
_AUTHORED_GENERATION = threading.Semaphore(1)
_urlopen = urlopen
# The size range a placed item may take, as a factor of the asset's own size.
ITEM_SCALE = tuple(twin_objects.SCHEMA['common']['scale'][key] for key in ('min', 'max'))


def manifest() -> dict:
    with (_ROOT / 'twin_library' / 'manifest.json').open(encoding='utf-8') as file:
        return json.load(file)


def kit(kit_id: str) -> dict:
    if not re.fullmatch(r'[A-Za-z0-9_-]+', kit_id):
        raise KeyError(kit_id)
    try:
        with (_ROOT / 'twin_kits' / f'{kit_id}.json').open(encoding='utf-8') as file:
            return json.load(file)
    except FileNotFoundError as exc:
        raise KeyError(kit_id) from exc


def material_choices(kit_id='modern_farmhouse'):
    """The shared catalogue, with the kit's procedural materials retained."""
    from services import twin_materials
    rows = twin_materials.catalogue()['materials']
    if kit_id != 'modern_farmhouse':
        rows = twin_materials.builtin_rows(kit_id) + [r for r in rows if not r['builtin']]
    return rows


def material_slot_error(value, *, validate_id=True):
    """A vetted material or inherited material, with optional surface tint and UVs."""
    if value is None:
        return None
    if not isinstance(value, dict) or ('id' in value and (
            not isinstance(value['id'], str) or not value['id'])):
        return 'Choose a material with an id.'
    if set(value) - {'id', 'color', 'uv'}:
        return 'A material slot accepts only id, color and uv.'
    if 'color' in value and (not isinstance(value['color'], str) or not value['color'].strip()):
        return 'Choose a material with a non-empty color.'
    if 'uv' in value:
        import math
        uv = value['uv']
        if (not isinstance(uv, dict) or set(uv) != {'u', 'v', 'rot'}
                or any(type(uv[k]) not in (int, float) or not math.isfinite(uv[k])
                       or not 0 <= uv[k] <= 1 for k in ('u', 'v'))
                or type(uv['rot']) not in (int, float) or uv['rot'] not in (0, 90, 180, 270)):
            return 'Choose UV offsets from 0 to 1 and rotation 0, 90, 180 or 270.'
    if 'id' not in value or not validate_id:
        return None
    from services.twin_surface_kinds import BUILTIN_LOOKS
    if value['id'] not in kit('modern_farmhouse')['materials'] and value['id'] not in BUILTIN_LOOKS:
        from services import twin_materials
        try:
            twin_materials.get(value['id'])  # Archived assets remain valid for house undo/load.
        except ValueError:
            return f"Unknown material id: {value['id']}. Choose a material from the Library."
    return None


def normalize_material_slot(value, *, validate_id=True):
    """Return a detached canonical reference; reject unknown ids rather than guessing."""
    if error := material_slot_error(value, validate_id=validate_id):
        raise ValueError(error)
    if not value:
        return None
    result = {key: value[key] for key in ('id', 'color') if key in value}
    if 'uv' in value:
        result['uv'] = {key: value['uv'][key] % 1 for key in ('u', 'v')}
        result['uv']['rot'] = int(value['uv']['rot'])
    return result


def ensure(asset_id: str) -> str:
    """Return the complete asset directory; failed generation/download publishes nothing."""
    from services import twin_store
    assets = manifest()
    asset = assets[asset_id]
    library = Path(twin_store.DATA_DIR) / 'library'
    # Authored images are immutable per recipe revision. Keep earlier cache
    # directories intact while a new revision is generated/published atomically.
    revision = asset.get('recipe_revision', 0) if asset.get('source') == 'authored' else 0
    if asset.get('source') == 'bundled':
        bundled = (_ROOT / 'twin_library' / 'bundled').resolve()
        content = hashlib.sha256(str(asset.get('revision', '')).encode())
        for name, filename in sorted(asset['files'].items()):
            source = (bundled / filename).resolve()
            if not source.is_relative_to(bundled):
                raise ValueError('Bundled model files must stay in their asset folders.')
            content.update(name.encode()); content.update(source.read_bytes())
        revision = content.hexdigest()[:20]
    target = library / (f'{asset_id}-r{revision}' if revision else asset_id)
    # Published directories are complete (atomic rename below). Cached reads
    # never wait for an unrelated asset's download or even the lock registry.
    if target.is_dir():
        return str(target)
    with _LOCK:
        asset_lock = _ASSET_LOCKS.setdefault(asset_id, threading.Lock())
    # Sync routes run in worker threads: serialize publication of the same asset.
    with asset_lock:
        if target.is_dir():
            return str(target)
        try:
            library.mkdir(parents=True, exist_ok=True)
            staged = library / f'.{asset_id}-{uuid.uuid4().hex}.tmp'
            staged.mkdir()
            try:
                if asset.get('source') == 'authored':
                    from services.twin_texture_recipes import generate
                    # Recipe arrays are large; bound memory across distinct ids.
                    with _AUTHORED_GENERATION:
                        generate(asset_id, staged)
                elif asset.get('source') == 'bundled':
                    bundled = (_ROOT / 'twin_library' / 'bundled').resolve()
                    for name, filename in asset['files'].items():
                        source = (bundled / filename).resolve()
                        destination = (staged / name).resolve()
                        if not source.is_relative_to(bundled) or not destination.is_relative_to(staged.resolve()):
                            raise ValueError('Bundled model files must stay in their asset folders.')
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(source, destination)
                else:
                    for name, url in asset['files'].items():
                        destination = Path(staged) / name
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        request = Request(url, headers={'User-Agent': 'Chauffeur-Twin/1.0'})
                        with _urlopen(request, timeout=15) as response:
                            destination.write_bytes(response.read())
                # Same-filesystem rename exposes all files together, including
                # the textures/ directory referenced by a model's glTF.
                os.rename(staged, target)
            finally:
                if staged.exists():
                    shutil.rmtree(staged)
        except Exception as exc:
            raise OSError(f'Unable to cache twin asset {asset_id}') from exc
    return str(target)
