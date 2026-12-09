"""Shared contract for model anchors; mirrors static/twin/model_anchors.js.

Spec: docs/superpowers/specs/2026-12-01-model-collections-and-anchors-design.md.
An anchor lives in the model's own frame: metres, +y up, origin at the bottom
centre of the original's bounds, BEFORE the size/turn fix, so a later fix
moves every anchor with the model. Validators raise ValueError with a
person-readable message.
"""
from __future__ import annotations

import math
import re

KINDS = ('light', 'mount', 'effect')
# Effect points: `effect` names the effect; optional `to` (model frame) makes a row.
EFFECTS = ('fire',)
MAX_ANCHORS = 32
MAX_COORD_M = 1e4
MAX_SHARE = 1e3
_ID = re.compile(r'[a-z0-9_-]{1,40}')
DEFAULT_MOUNT = {'id': 'mount', 'kind': 'mount', 'name': 'Mount', 'at': [0.0, 0.0, 0.0], 'dir': [0.0, -1.0, 0.0]}
DEFAULT_WALL_MOUNT = {'id': 'mount', 'kind': 'mount', 'name': 'Mount', 'at': [0.0, 0.0, 0.0], 'dir': [0.0, 0.0, -1.0]}


def default_wall_mount(frame=None):
    """Back centre of the original bounds in the anchor frame (before size/turn fix)."""
    size = (frame or {}).get('size')
    if not isinstance(size, (list, tuple)) or len(size) < 3:
        return DEFAULT_WALL_MOUNT
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in size[:3]):
        return DEFAULT_WALL_MOUNT
    return {'id': 'mount', 'kind': 'mount', 'name': 'Mount',
            'at': [0.0, float(size[1]) / 2.0, -float(size[2]) / 2.0], 'dir': [0.0, 0.0, -1.0]}


def _finite(value, label, low, high):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f'Choose a finite {label} from {low:g} to {high:g}.')
    return float(value)


def _vec3(value, label):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(f'{label} needs 3 coordinates.')
    return [_finite(v, label, -MAX_COORD_M, MAX_COORD_M) for v in value]


def _unit(value, label):
    v = _vec3(value, label)
    length = math.sqrt(sum(c * c for c in v))
    if length <= 1e-9:
        raise ValueError(f'{label} must point somewhere.')
    return [c / length for c in v]


def validate_anchors(value):
    """Return the canonical anchor list, or raise ValueError."""
    if not isinstance(value, list) or len(value) > MAX_ANCHORS:
        raise ValueError(f'A model takes a list of at most {MAX_ANCHORS} anchors.')
    out, ids, mounts = [], set(), 0
    for raw in value:
        if not isinstance(raw, dict):
            raise ValueError('Each anchor needs an id, kind, position and direction.')
        aid, kind = raw.get('id'), raw.get('kind')
        if not isinstance(aid, str) or not _ID.fullmatch(aid) or aid in ids:
            raise ValueError('Each anchor needs its own short id (a-z, 0-9, _ or -).')
        if not isinstance(kind, str) or not _ID.fullmatch(kind):
            raise ValueError('Choose an anchor kind.')
        name = raw.get('name', '')
        if not isinstance(name, str) or len(name) > 60:
            raise ValueError('An anchor name is at most 60 characters.')
        ids.add(aid)
        anchor = {'id': aid, 'kind': kind, 'name': name.strip(),
                  'at': _vec3(raw.get('at'), 'Anchor position'), 'dir': _unit(raw.get('dir'), 'Anchor direction')}
        if kind == 'light':
            if raw.get('cone_deg') is not None:
                anchor['cone_deg'] = _finite(raw['cone_deg'], 'cone angle', 10, 160)
            anchor['share'] = _finite(raw.get('share', 1), 'share', 1e-6, MAX_SHARE)
        elif kind == 'mount':
            mounts += 1
            if mounts > 1:
                raise ValueError('A model has at most one mount point.')
        elif kind == 'effect':
            if raw.get('effect') not in EFFECTS:
                raise ValueError('Choose an effect for the effect point: fire.')
            anchor['effect'] = raw['effect']
            if raw.get('to') is not None:
                anchor['to'] = _vec3(raw['to'], 'Effect row end')
        # Later kinds (pivot, socket) keep the common fields only.
        out.append(anchor)
    return out


def validate_glow(value, parts):
    """Part keys that glow with the light: unique, sorted, each a part of the model."""
    if not isinstance(value, list) or not all(isinstance(k, str) for k in value):
        raise ValueError('Glowing parts are a list of part keys.')
    keys = {p['key'] for p in parts}
    missing = [k for k in value if k not in keys]
    if missing:
        raise ValueError(f'No part named {missing[0]} in this model.')
    return sorted(set(value))


def model_frame(record):
    """The read-only slice of a model record a modelled fixture needs to place
    its model and lights; attached to fixtures where layouts are served."""
    if not record:
        return None
    return {'anchors': list(record.get('anchors') or []), 'glow': list(record.get('glow') or []),
            'fix': dict(record.get('fix') or {}), 'size': list(record.get('size') or [])}
