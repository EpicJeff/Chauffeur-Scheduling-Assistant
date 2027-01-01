r"""Capture invented Chauffeur release-card stills. Run from the repository root.

Hub command (180000 ms outer timeout):
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --timeout 170 --out "<dir>"

Opt-in shots (pass --shot <name>; twin-lit-models needs --timeout 240):
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot twin-stairs-band-up --timeout 240 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot twin-stairs-auto --timeout 240 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot twin-speaker --timeout 240 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot twin-eave-streams --timeout 170 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot twin-lit-models --timeout 240 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot twin-awning-garden --timeout 240 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot twin-downspout-hand --timeout 240 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot twin-room-focus --timeout 240 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot library-models --timeout 240 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot twin-plant-species --timeout 300 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot twin-post-card --timeout 240 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot board --timeout 240 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot study-unit --timeout 170 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot study-unit-covers --timeout 170 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot study-test --timeout 170 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot study-standards --timeout 170 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot library-model-pieces --timeout 240 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot twin-lamp-models --timeout 240 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot twin-garage-link --timeout 240 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot twin-flat-ceiling --timeout 240 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot twin-line-corner --timeout 240 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot twin-shade-match --timeout 240 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot twin-light-on-model --timeout 360 --out "<dir>"

    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot twin-tv-glow --timeout 360 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot twin-editor-light-preview --timeout 360 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot twin-sky-orbit --timeout 300 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot twin-kitchen-table --timeout 240 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot twin-island --timeout 240 --out "<dir>"
    venv\Scripts\python.exe chauffeur/tools/demo_capture.py --shot twin-island-card --timeout 240 --out "<dir>"

All service imports live in the isolated worker. The supervisor owns its data
directory and process tree, including a browser that fails during launch.
Only requested shot filenames are replaced. Capture failures clear requested
stills and preserve unrequested stills. Exit-2 argument errors leave the output
folder untouched.
"""
import argparse
import base64
import copy
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ('my-day', 'plan', 'wall-board', 'twin-overview', 'twin-editor', 'twin-gutters', 'twin-awning-editor', 'twin-awning-box-editor', 'twin-posts')
# Adding twin-eave-streams pushes the full default run over 145 s, and
# twin-lit-models (lighting bake + model warmup) needs --timeout 240 on its own,
# so both new shots are opt-in by name (--shot <name>) rather than in SHOTS.
# twin-bath-mirror / twin-bath-vanities are High-only shots and need --timeout 240
# for a fresh bake and a new room probe after it.
OPT_IN_SHOTS = (
    'twin-panel-test',
    'twin-render-quality',
    'twin-eave-streams', 'twin-lit-models', 'twin-awning-garden', 'twin-downspout-hand', 'twin-room-focus',
    'library-models', 'twin-post-card', 'board', 'board_search_only', 'board_photo_viewer',
    'board_mixed_shapes', 'board_tray_partial', 'board_tray_complete', 'board_tray_complete_child',
    'board_search_over_month', 'twin-pad-edge-focus', 'twin-sloped-pad', 'twin-grade-marks', 'twin-yard-look', 'twin-lawn-blades', 'twin-grass-distance',
    'study-unit', 'study-unit-covers', 'study-test', 'library-model-pieces', 'twin-lamp-models',
    'twin-water-drive', 'twin-garage-link', 'twin-flat-ceiling', 'path_widths', 'twin-porch-corners', 'twin-porch-stairs', 'twin-stairwell-ceiling', 'twin-porch-ends',
    'twin-porch-screened', 'twin-porch-door', 'twin-porch-fireplace', 'study-test-eve', 'study-standards', 'usage-privacy', 'twin-ortho-views', 'twin-scene-search', 'twin-view-modes', 'twin-gizmo', 'twin-slow-frame-guard', 'argyle-home', 'argyle-home-day', 'argyle-home-chores', 'argyle_home_built', 'argyle_home_offer',
)
OPT_IN_SHOTS += ('argyle-phone-action', 'argyle-home-drives', 'argyle-home-dinner', 'argyle-home-fun', 'argyle-fun-screen', 'argyle-home-project-board')
OPT_IN_SHOTS += ('argyle-home-offer', 'argyle-home-memory', 'argyle-home-celebration', 'argyle-home-followup', 'argyle-fun-settings')
OPT_IN_SHOTS += ('argyle-home-mission-ask', 'argyle-home-board-ready')
OPT_IN_SHOTS += ('house-learned', 'house-automatic', 'house-habits', 'house-drives', 'argyle-home-house-ask')
OPT_IN_SHOTS += ('argyle-home-week', 'argyle-home-family-day', 'argyle-home-family-week')
OPT_IN_SHOTS += ('argyle-ideas-settings',)
OPT_IN_SHOTS += ('twin-line-corner',)
# House-piece shots sit after the original positional labels (first 44).
# Their explicit SURFACE_LABELS entries below keep later shots in this list safe.
OPT_IN_SHOTS += ('twin-house-pieces', 'twin-house-pieces-before')
OPT_IN_SHOTS += ('library-anchor-rotation', 'library-default-mount')
OPT_IN_SHOTS += ('twin-shade-match',)
OPT_IN_SHOTS += ('twin-light-on-model', 'twin-tv-glow')
OPT_IN_SHOTS += ('twin-editor-light-preview',)
OPT_IN_SHOTS += ('twin-robot-mower',)
OPT_IN_SHOTS += ('twin-mowing-zone-editor',)
OPT_IN_SHOTS += ('twin-mowing-mode',)
OPT_IN_SHOTS += ('twin-cleaning-mode', 'twin-cleaning-map', 'twin-cleaning-live', 'twin-robot-card', 'twin-cleaning-upstairs')
OPT_IN_SHOTS += ('twin-mowing-coverage',)
OPT_IN_SHOTS += ('twin-mower-equipment-editor',)
OPT_IN_SHOTS += ('twin-camera-live', 'twin-security-cameras')
OPT_IN_SHOTS += ('twin-speaker',)
OPT_IN_SHOTS += ('twin-sky-orbit', 'twin-first-person')
RICH_PART_SHOTS = ('argyle-rich-map', 'argyle-rich-map-204', 'argyle-rich-event', 'argyle-rich-dish',
                   'argyle-rich-dish-empty', 'argyle-rich-board', 'argyle-rich-person')
OPT_IN_SHOTS += RICH_PART_SHOTS
OPT_IN_SHOTS += ('library-models-online', 'library-models-compare', 'library-merged-model', 'twin-copy-on-low')
FIRE_SHOTS = ('twin-fire-default', 'twin-fire-pit-close', 'twin-fire-gas-close',
              'twin-fire-fireplace-close', 'twin-fire-effect-close', 'twin-fire-smoke-close')
OPT_IN_SHOTS += FIRE_SHOTS
OPT_IN_SHOTS += ('library-plants', 'twin-plant-species')
OPT_IN_SHOTS += ('twin-bed-mix', 'library-mixes', 'twin-bed-card', 'twin-plant-costs')
OPT_IN_SHOTS += ('twin-sound',)
OPT_IN_SHOTS += ('twin-neighbourhood-yards', 'twin-neighbourhood', 'twin-neighbourhood-mix', 'twin-neighbourhood-woods')
OPT_IN_SHOTS += ('twin-neighbourhood-plans', 'twin-neighbourhood-birds', 'twin-neighbourhood-house-card')
FIREPLACE_MODEL_SHOTS = ('twin-fireplace-model-turn0', 'twin-fireplace-model-turn90', 'twin-fireplace-model-mount')
OPT_IN_SHOTS += FIREPLACE_MODEL_SHOTS
ALPHA_STONE_STILLS = ('twin-alpha-stone', 'twin-alpha-stone-focus', 'twin-alpha-stone-close')
OPT_IN_SHOTS += ('twin-alpha-stone',)
REFERENCE_SLOPE_SHOTS = ('twin-reference-slope', 'twin-reference-slope-overview')
OPT_IN_SHOTS += ('twin-grade-marks-close',) + REFERENCE_SLOPE_SHOTS
OPT_IN_SHOTS += ('twin-publish-draft', 'twin-low-model-status')
OPT_IN_SHOTS += ('twin-editor-pc-bake',)
OPT_IN_SHOTS += ('config-bake-runner', 'config-argyle-look', 'argyle-dressing-phone')
OPT_IN_SHOTS += ('twin-bake-runner',)
OPT_IN_SHOTS += ('twin-window-types', 'twin-shutters')
OPT_IN_SHOTS += ('twin-stairs-stacked', 'twin-stairs-stacked-before')
OPT_IN_SHOTS += ('twin-stairs-railings', 'twin-stairs-railings-close', 'twin-stairs-railings-before')
OPT_IN_SHOTS += ('twin-stairs-landings', 'twin-stairs-landings-close', 'twin-stairs-landings-before')
WALL_FIT_SHOTS = ('twin-stairs-wallfit', 'twin-stairs-wallfit-up', 'twin-stairs-band-up', 'twin-stairs-auto')
OPT_IN_SHOTS += WALL_FIT_SHOTS
OPT_IN_SHOTS += ('twin-bath-vanities', 'twin-bath-mirror', 'twin-bath-vanity-lights', 'twin-bath-model-mirror', 'twin-bath-wet', 'twin-bath-shower', 'twin-bath-shower-semi', 'twin-bath-tub', 'twin-dormer-interior', 'twin-yard-fireplace', 'twin-room-fireplace', 'twin-room-fireplace-lamp', 'twin-room-fireplace-lamp-close', 'twin-kitchen', 'twin-kitchen-hood', 'twin-kitchen-appliances', 'twin-kitchen-panels', 'twin-kitchen-stacked-tall', 'twin-kitchen-models', 'twin-kitchen-oven-models', 'twin-kitchen-oven-models-close', 'twin-kitchen-appliance-models', 'twin-kitchen-appliance-models-close', 'twin-kitchen-end-pantry', 'twin-kitchen-fixtures', 'twin-island', 'twin-kitchen-table', 'twin-island-card', 'twin-built-ins', 'twin-mudroom', 'twin-laundry-single')
PIECE_HOST_SHOTS = ('twin-piece-hosts', 'twin-piece-hosts-porch')
YARD_PIECE_HOST_SHOTS = ('twin-yard-piece-hosts',)
OPT_IN_SHOTS += PIECE_HOST_SHOTS + YARD_PIECE_HOST_SHOTS
OPT_IN_SHOTS += ('twin-street-editor',)
OPT_IN_SHOTS += ('twin-cooked-viewer',)
OPT_IN_SHOTS += ('double-booked', 'button-effects')
ALL_SHOTS = SHOTS + OPT_IN_SHOTS
PATH_WIDTH_STILLS = ('path_widths', 'path_widths_overview', 'path_widths_driveway', 'path_widths_pavers')
ORTHO_VIEW_STILLS = ('twin-ortho-views', 'twin-ortho-views-3d', 'twin-ortho-views-top', 'twin-ortho-views-left')
VIEW_MODE_STILLS = (
    'twin-view-modes',
    *(f'twin-view-modes-{frame}-{mode}'
      for frame in ('overview', 'floor', 'closeup')
      for mode in ('lit', 'unlit', 'wireframe', 'litwire', 'clay', 'game')),
)
LINE_CORNER_STILLS = ('twin-line-corner', 'twin-line-corner-close')
TV_GLOW_STILLS = tuple(f'twin-tv-glow-{phase}-{state}-{frame}' for phase in ('live','baked')
                      for state in ('off','on','dim','blue','day') for frame in ('room','close'))
BATH_VANITY_LIGHT_STILLS = tuple('twin-bath-vanity-lights'+suffix for suffix in ('','-close','-room','-bar','-bar-close','-pendants','-pendants-close'))
BATH_VANITY_LIGHT_ROOM_CAMERA = dict(position=[.61,1.524,-.30], target=[1.83,1.25,-2.74])
BATH_VANITY_LIGHT_IDS = tuple(f'fixture:00000000-0000-4000-8000-00000000003{i}' for i in (7, 8))
LIGHT_ON_MODEL_STILLS = ('twin-light-on-model', 'twin-light-on-model-close', 'twin-light-on-model-moved')
EDITOR_LIGHT_PREVIEW_STILLS = tuple(f'twin-editor-light-preview-{tier}-{state}'
                                  for tier in ('low', 'high') for state in ('off', 'all', 'spot-edit', 'undo'))
SKY_ORBIT_STILLS = ('twin-sky-orbit', 'twin-sky-orbit-ground', 'twin-sky-orbit-lookup')
# Room, then the lot point (feet) the camera faces from that room's eye point.
FIRST_PERSON_POSES = (
    ('twin-first-person', 'rm1', (24, 11)),
    ('twin-first-person-door', 'rm1', (14, 0)),
    ('twin-first-person-stair', 'rm1', (2, 19)),
    ('twin-first-person-storage', 'fp-storage', (24, 11)),
    ('twin-first-person-loft', 'fp-loft', (8, 19)),
)
FIRST_PERSON_STILLS = ('twin-first-person-overview', *(pose[0] for pose in FIRST_PERSON_POSES))
SHADE_MATCH_HOURS = (10, 13, 17)
SHADE_MATCH_STILLS = tuple(f'twin-shade-match-{frame}-{hour}' for hour in SHADE_MATCH_HOURS for frame in ('overview', 'porch'))
GIZMO_STILLS = (
    'twin-gizmo-overview',
    'twin-gizmo-building-move',
    'twin-gizmo-lamp-rotate',
    'twin-gizmo-area-rotate',
    'twin-gizmo-item-scale',
    'twin-gizmo-top-move',
    'twin-gizmo-game',
    'twin-gizmo-yard-tilt-rotate',
    'twin-gizmo-yard-tilted',
    'twin-gizmo-yard-tilted-scale',
    'twin-gizmo-plant-tilted',
    'twin-gizmo-hosted-rotate',
    'twin-gizmo-tilt-overview',
)
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
READY_TIMEOUT = 12000
TWIN_READY_TIMEOUT = 25000
# The editor's baked-lighting check can run for minutes on a cold demo house.
LIGHTING_TIMEOUT = 180000
BAKE_TIMEOUT = 90000
MODEL_READY_TIMEOUT = 60000
SURFACE_LABELS = dict(zip(ALL_SHOTS, ('brief', 'plan', 'board', 'twin', 'editor', 'gutters',
                                      'awning editor', 'awning ends and ceiling', 'patio posts',
                                      'eave streams', 'lit models', 'awning garden', 'hand downspout', 'room focus',
                                      'model library', 'patio post card', 'presentation board',
                                      'board from search', 'board photo viewer',
                                      'mixed-shapes board separates option',
                                      'partial kept tray with Find more',
                                      'complete kept tray for parent',
                                      'complete kept tray for child',
                                      'board Find more over monthly research limit', 'pad wall edge focus', 'sloped patio corner heights', 'elevation line point heights',
                                      'yard look cards', 'lawn species and blade counter', 'Grass distance paired slider',
                                      'study unit', 'study unit covers', 'study practice test',
                                      'library model pieces', 'lamp models', 'water drive properties', 'garage entity card', 'flat ceiling switch', 'path widths',
                                      'porch corner handles', 'porch stair card and handles', 'stairwell ceiling choice', 'porch beams and gable ends')))
SURFACE_LABELS['twin-street-editor'] = 'street house editor'
SURFACE_LABELS.update({name: 'path widths' for name in PATH_WIDTH_STILLS})
SURFACE_LABELS.update({'study-test-eve': 'test check briefing', 'study-test-eve-school': 'parent School test check'})
SURFACE_LABELS.update({'study-standards': 'class standards card', 'study-standards-unit': 'unit standards and source tag'})
SURFACE_LABELS['usage-privacy'] = 'local usage privacy toggle'
SURFACE_LABELS.update({'twin-stairs-stacked': 'stacked closed stairs', 'twin-stairs-stacked-before': 'stacked stairs before'})
SURFACE_LABELS.update({'twin-stairs-railings': 'stair railings and guard', 'twin-stairs-railings-close': 'stair railing where the wall stops', 'twin-stairs-railings-before': 'stair railings before'})
SURFACE_LABELS.update({'twin-stairs-landings': 'L and U stairs with landings', 'twin-stairs-landings-close': 'U stair half landing and well', 'twin-stairs-landings-before': 'one straight flight before landings'})
SURFACE_LABELS['twin-dormer-interior'] = 'dormer open into the vaulted room'
SURFACE_LABELS['twin-porch-screened'] = 'screened porch sides card'
SURFACE_LABELS['twin-porch-door'] = 'porch door card'
SURFACE_LABELS['twin-porch-fireplace'] = 'porch fireplace card'
SURFACE_LABELS['twin-piece-hosts'] = 'Library TV mounted on a built-in media panel'
SURFACE_LABELS['twin-yard-piece-hosts'] = 'Lantern and lamps mounted on yard structures'
SURFACE_LABELS['twin-piece-hosts-porch'] = 'Library sconces mounted on a porch fireplace and post'
SURFACE_LABELS['twin-room-fireplace'] = 'living room fireplace with stone band and full mantel'
SURFACE_LABELS['twin-room-fireplace-card'] = 'room fireplace card'
SURFACE_LABELS['twin-room-fireplace-lamp'] = 'wall lamp mounted on the room fireplace front'
SURFACE_LABELS['twin-room-fireplace-lamp-close'] = 'close-up of the wall lamp facing out of the chimney breast'
SURFACE_LABELS['twin-yard-fireplace'] = 'Freestanding patio fireplace with stone band, full mantel, fire and chimney'
SURFACE_LABELS['twin-bath-card'] = 'Bathroom card with vanity controls and mirror lights'
SURFACE_LABELS['twin-bath-card-lights'] = 'Mirror lights card with One switch selected'
SURFACE_LABELS['twin-bath-card-lights-each'] = 'Mirror lights card with Each light selected and two light entities'
SURFACE_LABELS['twin-bath-model-mirror'] = 'Library mirror glass reflecting the room, with an authored dark frame'
SURFACE_LABELS.update(dict(zip(BATH_VANITY_LIGHT_STILLS, (
    'Vanity and mirror with bundled lamp fixtures at night, High tier',
    'Close vanity and glowing sconces at night',
    'Whole demo bathroom at night from near the door, eye height 5 ft',
    'Double vanity and bar fixture at night',
    'Close vanity and glowing bar at night',
    'Double vanity with one pendant per sink at night',
    'Close double vanity and glowing pendants at night',
))))
SURFACE_LABELS['twin-bath-mirror'] = 'Bathroom mirror reflecting the room from an oblique angle'
SURFACE_LABELS['twin-bath-wet'] = 'Toilet and alcove tub with shower, tile and fixed glass'
SURFACE_LABELS['twin-bath-tub'] = 'Freestanding slipper tub and floor filler in the second bathroom'
SURFACE_LABELS['twin-bath-shower'] = 'Framed walk-in door, back bench, ceiling rain, tiled left handheld, back head and valve; semi-frameless shower, metal tile edges and hex mosaic floor'
SURFACE_LABELS['twin-bath-shower-low'] = SURFACE_LABELS['twin-bath-shower'] + ' at Low'
SURFACE_LABELS['twin-bath-shower-semi'] = 'Semi-frameless shower header, wall and bottom channels with exposed metal tile edge'
SURFACE_LABELS['twin-bath-shower-semi-low'] = SURFACE_LABELS['twin-bath-shower-semi'] + ' at Low'
SURFACE_LABELS['twin-bath-tub-low'] = 'Freestanding tub with back filler at Low'
SURFACE_LABELS['twin-bath-vanities'] = 'Double bath vanity, counter tower and floating vessel vanity'
SURFACE_LABELS['twin-kitchen'] = 'L kitchen, window and blind corner'
SURFACE_LABELS['twin-kitchen-card'] = 'Kitchen element and style card'
SURFACE_LABELS['twin-kitchen-hood'] = 'Kitchen chimney hood, stacked uppers and full-height backsplash'
SURFACE_LABELS['twin-kitchen-stacked-tall'] = 'Stacked tall cabinets and per-tier glass doors'
SURFACE_LABELS['twin-kitchen-panels'] = 'Appliance side panels and the shared Side panels control'
SURFACE_LABELS['twin-kitchen-appliances'] = 'Kitchen rangetop, fluted pull-forward, glass appliances, bins and alcove'
SURFACE_LABELS['twin-kitchen-end-pantry'] = 'Turned pantry, upper filler and stacked hutch'
SURFACE_LABELS['twin-kitchen-models'] = 'Kitchen Library fridge and microwave fronts'
SURFACE_LABELS['twin-kitchen-oven-models'] = 'Kitchen Library oven tower openings'
SURFACE_LABELS['twin-kitchen-oven-models-close'] = 'Kitchen short oven tower stiles and upper doors'
SURFACE_LABELS['twin-kitchen-appliance-models'] = 'Kitchen Library fridge, dishwasher and beverage openings'
SURFACE_LABELS['twin-kitchen-appliance-models-close'] = 'Kitchen dishwasher stiles and recessed toe panel'
SURFACE_LABELS['twin-kitchen-fixtures'] = 'Kitchen apron sink and over-the-range microwave'
SURFACE_LABELS['twin-kitchen-fixtures-card'] = 'Kitchen sink style, backsplash and fixture model controls'
SURFACE_LABELS['twin-island'] = 'Two kitchen islands with seating and a rear row between storage ends'
SURFACE_LABELS['twin-kitchen-table'] = 'Kitchen table butting the counter as a peninsula'
SURFACE_LABELS['twin-island-card'] = 'Island card: shallow back, seating, cabinet and shelf ends'
SURFACE_LABELS['twin-built-ins'] = 'Living room fireplace with stone band, full mantel and alcove built-ins'
SURFACE_LABELS['twin-built-ins-card'] = 'Built-in alcove layout, elements and style card'
SURFACE_LABELS['twin-built-ins-picker'] = 'Built-in preset picker on the fireplace wall'
SURFACE_LABELS['twin-laundry-single'] = 'Single all-in-one laundry unit with outside panels and upper cabinet'
SURFACE_LABELS['twin-mudroom'] = 'Mudroom bench built-in with cubbies and lockers'
SURFACE_LABELS['twin-ortho-views'] = 'orthographic Camera menu'
SURFACE_LABELS.update({name: 'Camera ' + name.rsplit('-', 1)[-1] for name in ORTHO_VIEW_STILLS[1:]})
SURFACE_LABELS['twin-scene-search'] = 'Scene search matches and context'
SURFACE_LABELS['twin-slow-frame-guard'] = 'Paused editor with measured lawn cost'
SURFACE_LABELS['twin-cooked-viewer'] = 'Cooked room, saved views and picture lamps'
SURFACE_LABELS['twin-panel-test'] = 'Panel measuring its own house view'
SURFACE_LABELS['twin-view-modes'] = 'View menu Mode row'
SURFACE_LABELS.update({name: 'Mode ' + name.removeprefix('twin-view-modes-').replace('-', ' ') for name in VIEW_MODE_STILLS[1:]})
SURFACE_LABELS['twin-gizmo'] = '3D transform gizmo'
SURFACE_LABELS.update({'twin-house-pieces': 'gambrel, chimney, shutters and lower cladding', 'twin-house-pieces-before': 'house pieces before'})
SURFACE_LABELS['twin-shutters'] = 'Five shutter styles, width, dogs and material slots'
SURFACE_LABELS['twin-window-types'] = 'Window types, three full-height units and grilles'
SURFACE_LABELS['twin-robot-mower'] = 'Robot mower mowing the lawn beside its dock'
SURFACE_LABELS['twin-mowing-zone-editor'] = 'Mowing zone outline with mower and map area pickers'
SURFACE_LABELS['twin-cleaning-live'] = 'A fixed vacuum mid-room with the path for today and a room done by coverage'
SURFACE_LABELS['twin-cleaning-map'] = 'Robot map serves Kitchen and Family room, with Hall shown as unmapped'
SURFACE_LABELS['twin-cleaning-mode'] = 'Cleaning room washes with vacuum card and two picked rooms'
SURFACE_LABELS['twin-cleaning-upstairs'] = "One robot upstairs, with a dock and map per floor and the It's on correction pick"
SURFACE_LABELS['twin-robot-card'] = 'Robot card: Linked HA robot and Home dock first'
SURFACE_LABELS['twin-mowing-mode'] = 'Mowing mode with a selected lawn zone and mower controls'
SURFACE_LABELS['twin-mowing-coverage'] = 'Mowing job with half the front lawn cut and a progress label'
SURFACE_LABELS['twin-mower-equipment-editor'] = 'Mower and dock Equipment tools beside the unpinned mower GPS hint'
SURFACE_LABELS.update({name: 'gizmo ' + name.removeprefix('twin-gizmo-').replace('-', ' ') for name in GIZMO_STILLS})
SURFACE_LABELS['argyle-home'] = 'Argyle home'
SURFACE_LABELS['argyle-home-day'] = 'Your day in Argyle home'
SURFACE_LABELS['argyle-home-family-day'] = 'Family day in Argyle home'
SURFACE_LABELS['argyle-home-week'] = 'Your week in Argyle home'
SURFACE_LABELS['argyle-home-family-week'] = 'Family week in Argyle home'
SURFACE_LABELS['argyle-home-chores'] = 'Chores in Argyle home'
SURFACE_LABELS['argyle-home-drives'] = 'Drives in Argyle home'
SURFACE_LABELS['argyle-home-dinner'] = 'Dinner in Argyle home'
SURFACE_LABELS['argyle-home-fun'] = 'Something fun in Argyle home'
SURFACE_LABELS['argyle-home-offer'] = "Argyle's idea leading home"
SURFACE_LABELS['argyle-home-memory'] = 'Photo memory in Argyle home'
SURFACE_LABELS['argyle-home-celebration'] = 'Celebration in Argyle home'
SURFACE_LABELS['argyle-home-followup'] = 'Follow-up after a plan in Argyle home'
SURFACE_LABELS['argyle-fun-settings'] = "Argyle's ideas settings on the Something fun screen"
SURFACE_LABELS['argyle-ideas-settings'] = "Argyle's ideas in Mind settings"
SURFACE_LABELS['argyle-fun-screen'] = 'Something fun full screen'
SURFACE_LABELS['argyle-home-project-board'] = 'Selected project board in Argyle home'
SURFACE_LABELS['argyle_home_built'] = 'Built card in Argyle home'
SURFACE_LABELS['argyle_home_offer'] = 'Reply card with offer in Argyle home'
SURFACE_LABELS['argyle-phone-action'] = 'Directions from Argyle'
SURFACE_LABELS['house-habits'] = 'Learned habits to hand over'
SURFACE_LABELS['house-drives'] = 'A check before an early drive'
SURFACE_LABELS['house-learned'] = 'Learned house checks with garage details open'
SURFACE_LABELS['house-automatic'] = 'A spotlight that comes on by itself, with its evidence and correction'
SURFACE_LABELS['argyle-home-house-ask'] = 'Garage question in the Argyle greeting'
SURFACE_LABELS['argyle-home-mission-ask'] = 'Plan approval waiting in Argyle home'
SURFACE_LABELS['argyle-home-board-ready'] = 'Finished board greeting in Argyle home'
SURFACE_LABELS.update({name: name.removeprefix('argyle-rich-') + ' rich card' for name in RICH_PART_SHOTS})
SURFACE_LABELS['library-anchor-rotation'] = 'Library anchor rotation'
SURFACE_LABELS['library-default-mount'] = 'Firebox default mount in the Library'
SURFACE_LABELS['twin-first-person'] = 'First person room with passage arrow'
SURFACE_LABELS.update({'twin-first-person-overview': 'house overview before going inside', 'twin-first-person-door': 'Living facing the front door to the yard', 'twin-first-person-stair': 'Living facing the stair up', 'twin-first-person-storage': 'Storage facing the passage back', 'twin-first-person-loft': 'Loft facing the stair down'})
SURFACE_LABELS['twin-line-corner'] = 'L-shaped patio strip light at night'
SURFACE_LABELS['twin-line-corner-close'] = 'patio strip light corner close-up'
SURFACE_LABELS.update({f'twin-shade-match-{frame}-{hour}': f'{label} at {hour}:00'
                       for hour in SHADE_MATCH_HOURS
                       for frame, label in (('overview', 'tree shade, covered patio and shaded wall'),
                                            ('porch', 'covered patio slab and shaded wall'))})
SURFACE_LABELS.update(dict(zip(LIGHT_ON_MODEL_STILLS, (
    'model-mounted lights and house front at night',
    'yard bench surface light close-up',
    'yard bench light after moving and turning its host'))))
# Demo-only three-quarter hero pose, in scene metres. The viewer's default
# floor-outline fit excludes the porch/overhangs and the panel's bottom shelf.
# The served-model projection test reserves 15% around the complete buildings
# within the 1600x824 area above the 76px shelf.
SURFACE_LABELS.update({name:'TV own-image screen glow' for name in ('twin-tv-glow', *TV_GLOW_STILLS)})
SURFACE_LABELS.update({name:'Editor fixture light preview' for name in ('twin-editor-light-preview', *EDITOR_LIGHT_PREVIEW_STILLS)})
SURFACE_LABELS['twin-camera-live'] = 'Porch camera live ring card'
SURFACE_LABELS['twin-security-cameras'] = 'Security mode with a pinned live camera'
SURFACE_LABELS.update({name: 'Placed speaker playing and idle' for name in
                     ('twin-speaker', 'twin-speaker-playing', 'twin-speaker-idle')})
SURFACE_LABELS.update(dict(zip(SKY_ORBIT_STILLS, ('house orbit at its default height', 'house orbit at eye height', 'look-up tilt at a high sun'))))
SURFACE_LABELS['library-models-online'] = 'online model library'
SURFACE_LABELS['library-models-compare'] = 'model detail comparison'
SURFACE_LABELS['library-merged-model'] = 'Original and Merged model comparison with Low settings'
SURFACE_LABELS['twin-copy-on-low'] = 'open On Low settings on a placed model'
SURFACE_LABELS.update(dict(zip(FIRE_SHOTS, ('all fires at night, default overview',
    'wood fire pit at night', 'round and linear gas tables at night',
    'porch fireplace at night', 'fire effect trough at night', 'wood smoke above the flame tips at night'))))
SURFACE_LABELS['library-plants'] = 'Library Plants with Demo Weeping Maple selected'
SURFACE_LABELS['twin-plant-species'] = 'Demo Weeping Maple planted beside an unedited Oak Medium'
PLANT_SPECIES_STILLS = tuple(f'twin-plant-species-{tier}-{frame}' for tier in ('high', 'low') for frame in ('overview', 'close'))
PLANT_SPECIES_CLOSE_CAMERA = dict(position=[6.7, 2.6, 27], target=[6.7, 3.6, 11])
SURFACE_LABELS['twin-bed-mix'] = 'Invented 150 sq ft bed filled by a reusable four-row planting mix'
SURFACE_LABELS['library-mixes'] = 'Library Mixes with the invented Demo Border Mix and settled preview'
SURFACE_LABELS['twin-bed-card'] = 'Demo bed selected in the editor with Plants controls and High cost'
SURFACE_LABELS['twin-plant-costs'] = 'Live Plants cost card with a thousand invented plants on Low'
BED_MIX_STILLS = tuple(f'twin-bed-mix-{tier}-{frame}' for tier in ('high', 'low') for frame in ('overview', 'close'))
BED_MIX_CLOSE_CAMERA = dict(position=[5.3, 6, 17], target=[5.3, .4, 9.4])
SURFACE_LABELS.update({name: 'Sound control on, yard water and fire pit playing'
                       for name in ('twin-sound', 'twin-sound-wall')})
SURFACE_LABELS['twin-neighbourhood-yards'] = 'Invented street foundation shrubs and front trees on shared cards'
SURFACE_LABELS['twin-neighbourhood'] = 'Invented neighbourhood with sloped ground, street, house shells and woods'
SURFACE_LABELS['twin-neighbourhood-plans'] = 'House plans in parent neighbourhood settings'
SURFACE_LABELS['twin-neighbourhood-house-card'] = 'Street house colour and material card on an invented neighbourhood'
SURFACE_LABELS['twin-neighbourhood-birds'] = 'Real-size birds circling and perched over an invented neighbourhood'
SURFACE_LABELS['twin-neighbourhood-woods'] = 'Neighbourhood woods editor, invented shares'
SURFACE_LABELS['twin-neighbourhood-mix'] = 'Neighbourhood hand mix editor and style-read suggestion, invented data'
SURFACE_LABELS.update(dict(zip(FIREPLACE_MODEL_SHOTS, (
    'Side-authored firebox at library turn 0', 'Side-authored firebox turned to face the porch',
    'Side-authored firebox with an explicit back mount'))))

OVERVIEW_CAMERA = dict(position=[-9, 12.5, 20], target=[8.3, 0.2, -2.1])
SURFACE_LABELS.update(dict(zip(ALPHA_STONE_STILLS, (
    'Two invented grill islands, cutout stone on an RGBA (left) and an RGB (right) texture',
    'Grill islands: RGBA stone keeps the cutout path, RGB stone loads opaque',
    'Grill island end faces: hidden doors behind the cutout stone'))))
SURFACE_LABELS['twin-publish-draft'] = 'draft publish, preview and back to published controls'
SURFACE_LABELS['twin-low-model-status'] = 'Low model preparation notice and model details'
SURFACE_LABELS['twin-editor-pc-bake'] = 'editor PC bake progress with Publish and Cancel'
SURFACE_LABELS['argyle-dressing-phone'] = 'Phone dressing screen with an invented outfit'
SURFACE_LABELS['config-argyle-look'] = 'Household Argyle appearance and reset control'
SURFACE_LABELS['config-bake-runner'] = 'bake runner token controls with an invented set-token status'
SURFACE_LABELS['twin-bake-runner'] = 'dedicated PC bake runner idle status with an invented credential'
SURFACE_LABELS['twin-grade-marks-close'] = 'lawn elevation relief at low sun'
SURFACE_LABELS['twin-reference-slope'] = 'stepped lawn wall and raised pool patio from the lower lawn'
SURFACE_LABELS['twin-reference-slope-overview'] = 'reference slope and pool patio overview'
SURFACE_LABELS.update({'twin-stairs-wallfit': 'stair wall rail through the floor band', 'twin-stairs-wallfit-up': 'trimmed stair opening from below'})
SURFACE_LABELS.update({'twin-stairs-band-up': 'closed ceiling-to-slab band from below', 'twin-stairs-auto': 'Auto stair fitted between hall walls'})
SURFACE_LABELS['button-effects'] = 'Buttons and their effects on a narrow phone'
SURFACE_LABELS.update({'double-booked':'Double-booked question', 'double-booked-phone':'Double-booked on phone', 'double-booked-dashboard':'Double-booked on dashboard'})
# Islands stand at plan (12, -16) and (20, -16) ft; the close pose sits between their end faces.
ALPHA_STONE_FOCUS_CAMERA = dict(position=[4.88, 1.8, 8.8], target=[4.88, .45, 4.88])
ALPHA_STONE_CLOSE_CAMERA = dict(position=[4.88, .9, 6.6], target=[4.88, .45, 4.88])
ROBOT_MOWER_CAMERA = dict(position=[8.2, 3.2, 10.2], target=[4.7, .1, 5.8])
# Close elevated SE framing putting dark wet porch deck & lawn behind both the
# porch eave (c=1.0 heavy streams, left) and the hip wing eave (c<=0.35 thin
# streams, right) in one frame. Target extends 32 m along the look ray so the
# precipitation volume spreads naturally instead of crowding the camera lens.
EAVE_STREAMS_CAMERA = dict(position=[12.8, 4.3, 10.6], target=[3.05, -3.68, -18.88])
# Shader time (seconds) in a 3-second window where porch and main-eave sheet
# surges align with active full-drop streams beneath them (no mid-air cutoffs).
EAVE_STREAMS_TIME_S = 1057.0
# Angled cutaway into Demo cottage Living (L1) showing sofa, coffee table,
# armchair, glowing floor lamp, lit pool and baked shadows at night.
LIT_MODELS_CAMERA = dict(position=[6.9, 4.7, 0.5], target=[3.85, 0.50, -4.35])
# Closer cutaway into Demo cottage Living (L1) framing the modelled wall sconce
# on the north wall and the anchored two-shade lamp object together at night.
LAMP_MODELS_CAMERA = dict(position=[6.2, 3.6, -0.4], target=[3.3, 1.05, -5.6])
# Low garden-side three-quarter framing of Demo cottage's existing Garden awning
# so its arched braces, closed ends and flat underside ceiling are all readable.
AWNING_GARDEN_CAMERA = dict(position=[0.2, 1.32, -12.8], target=[4.9, 2.05, -7.2])
# Fraction along Demo cottage main roof Edge 1 (front eave, east of the window)
# for the hand-placed mid-gutter downspout shot, plus its editor camera framing.
DOWNSPOUT_HAND_AT = 0.875
DOWNSPOUT_HAND_CAMERA = dict(position=[12.6, 3.3, 5.2], target=[8.4, 1.7, 0.2])
# Elevated three-quarter framing of Demo cottage Living room in Focus room so
# the highlighted room and the ghosted roof, porch and hip wing read clearly.
ROOM_FOCUS_CAMERA = dict(position=[-6.5, 11.2, 13.0], target=[7.2, 1.0, -2.5])
# Garden-side close-up of Post 1 at (6.5, -7.5, 0.5) plan feet.
# Scene axes are (x, elevation, -y), in metres; look up the post from outside.
POST_CARD_CAMERA = dict(position=[-0.6, 2.4, 5.2], target=[2.15, 1.15, 2.286])
# Garden-side framing of the front porch and its stair at (14, -8) plan feet.
PORCH_STAIRS_CAMERA = dict(position=[1.2, 3.8, 7.5], target=[4.2672, 0.15, 2.4384])
# Night views of the L-shaped patio strip (tools/demo_seed.py DEMO_LINE_PATH):
# the whole L from just outside the patio's open west side, then its corner at
# (20, -6.5) ft looking up from under the patio.
LINE_CORNER_CAMERA = dict(position=[1.07, 1.07, 0.30], target=[4.57, 1.83, 1.22])
LINE_CORNER_CLOSE_CAMERA = dict(position=[5.18, 1.52, 1.07], target=[6.10, 2.44, 1.98])
# Scene metres: front yard and house, then the bench's back-slat light and
# ground pool. The moved view keeps the same framing around its new centre.
LIGHT_ON_MODEL_CAMERA = dict(position=[10.2, 5.2, 11.6], target=[4.6, 1.0, 1.4])
LIGHT_ON_MODEL_CLOSE_CAMERA = dict(position=[6.8, 2.8, 7.5], target=[4.2672, .6, 4.2672])
LIGHT_ON_MODEL_MOVED_CAMERA = dict(position=[8.0, 2.8, 7.5], target=[5.4864, .6, 4.2672])

# Read the rendered plan with the same lot-coordinate resolver as live lights.
LIGHT_ON_MODEL_POSITION = r"""async ({entity, id}) => {
  const url = new URL((window.chfBase ?? '../') + 'static/twin/live/emitters.js', location.href);
  const {resolveFixture} = await import(url.href);
  const plan = window.__twin.plan;
  const fixture = plan.light_fixtures?.[entity]?.find(f => f.id === id);
  if (!fixture?.anchor) throw new Error('Model-mounted spot or its anchor is missing');
  return resolveFixture(fixture, plan).at;
}"""
LIGHT_ON_MODEL_EDIT = r"""async ({op, token}) => {
  const response = await fetch((window.chfBase ?? '../') + 'api/house/editor/op', {
    method: 'POST', headers: {'Content-Type': 'application/json', 'x-member-token': token},
    body: JSON.stringify({op, reason: 'demo move and turn the light host'})
  });
  if (!response.ok) throw new Error('Model host edit failed: HTTP ' + response.status);
  return (await response.json()).round;
}"""


def light_on_model_move_op():
    from tools.demo_seed import DEMO_MODEL_YARD_ID, DEMO_MODEL_MOVE_BY, DEMO_MODEL_TURN_DEG
    return dict(op='batch', ops=[
        dict(op='move_site_item', list='furniture', id=DEMO_MODEL_YARD_ID, by=list(DEMO_MODEL_MOVE_BY)),
        dict(op='set_object', list='furniture', id=DEMO_MODEL_YARD_ID,
             properties=dict(rotation=DEMO_MODEL_TURN_DEG)),
    ])


def light_on_model_expected(before):
    """Independent rigid move of the seeded spot in the demo's flat front yard."""
    import math
    from tools.demo_seed import DEMO_MODEL_YARD_AT, DEMO_MODEL_MOVE_BY, DEMO_MODEL_TURN_DEG
    x, y = [before[i] - DEMO_MODEL_YARD_AT[i] for i in (0, 1)]
    angle = math.radians(DEMO_MODEL_TURN_DEG)
    return [DEMO_MODEL_YARD_AT[0] + DEMO_MODEL_MOVE_BY[0] + x * math.cos(angle) - y * math.sin(angle),
            DEMO_MODEL_YARD_AT[1] + DEMO_MODEL_MOVE_BY[1] + x * math.sin(angle) + y * math.cos(angle), before[2]]


# Shade-match views (tools/demo_seed.py seed_shade_match): the oak's court, the
# covered patio and the front wall under it from the south-east, then the patio
# slab and wall from the garden. The default demo site sits at latitude 40 and
# longitude 0, so these June UTC clocks are 10:00, 13:00 and 17:00 sun time.
SHADE_MATCH_CAMERA = dict(position=[14.0, 4.6, 15.5], target=[7.0, 0.6, 2.4])
SHADE_MATCH_PORCH_CAMERA = dict(position=[2.6, 2.1, 7.3], target=[4.6, 0.7, 0.9])
SHADE_MATCH_CLOCK = {hour: f'2026-06-21T{hour}:00:00Z' for hour in SHADE_MATCH_HOURS}
# Patch samples in plan feet [x, y, height]: the court (open shade and sun),
# the covered patio slab, and the house front wall's outer face under the patio.
SHADE_MATCH_PATCHES = {
    'court': [[x, y, 0.1] for x in range(23, 42, 2) for y in range(-23, -5, 2)],
    'slab': [[x, y, 0.53] for x in range(8, 21, 2) for y in (-6, -5, -4, -3, -2, -1)],
    'wall': [[x, -0.27, z] for x in (7, 8, 9, 10, 11, 17, 18, 19, 20, 21) for z in (1, 2, 3, 4, 5, 6)],
}
# Square to w2, centred on the pair (x 17.75 ft) or short tower (x 16.5 ft).
# The wide view stands 12.5 ft from the fronts: the 38 degree lens includes
# floor, crown and both neighbouring bases. The close view includes the
# short model, its stiles and the doors above.
KITCHEN_OVEN_MODEL_CAMERAS = {
    'twin-kitchen-oven-models': dict(position=[5.4102, 1.2192, -2.2098], target=[5.4102, 1.2192, -6.0198]),
    'twin-kitchen-oven-models-close': dict(position=[5.0292, 1.524, -3.2766], target=[5.0292, 1.524, -6.0198]),
}
# Square-on frames include the floor and bridge, or the full dishwasher opening.
KITCHEN_APPLIANCE_MODEL_CAMERAS = {
    'twin-kitchen-appliance-models': dict(position=[6.3627, 1.2192, -1.143], target=[6.3627, 1.2192, -6.0198]),
    'twin-kitchen-appliance-models-close': dict(position=[6.49605, .4572, -4.191], target=[6.49605, .4572, -6.0198]),
}
# Close-up camera poses for the 3D gizmo opt-in stills (scene metres, L1 cutaway and front yard).
GIZMO_LAMP_CAMERA = dict(position=[5.4, 2.35, -4.1], target=[3.9624, 1.7069, -6.6294])
GIZMO_AREA_CAMERA = dict(position=[7.4, 4.2, -1.3], target=[5.4864, 2.9870, -3.6576])
GIZMO_ITEM_CAMERA = dict(position=[6.0, 2.1, -3.1], target=[3.9624, 0.45, -5.5474])
GIZMO_YARD_BENCH_CAMERA = dict(position=[5.1, 1.85, 7.25], target=[6.7056, 0.45, 4.2672])
GIZMO_PLANT_CAMERA = dict(position=[15.0, 2.4, 5.2], target=[9.4488, 1.35, 3.6576])
# Where the twin-speaker stills stand, in plan feet [x, y, eye height]: the front yard, facing
# the demo speaker on the front wall under the porch (plan x 16, 5 ft up) with the house around it.
SPEAKER_STANDPOINT = [22.0, -22.0, 8.0]
# Scene metres: the overview fits the lawn hill, berm and patio together.
GRADE_MARKS_CAMERA = dict(position=[-15, 12, 15], target=[-2.4, .5, 1.5])
# Inside the northwest lot at (-21, 36), 4.5 ft up, facing the hill at
# (-20, 12). Hill rays stay north/west of the patio; the WNW sun is behind us.
GRADE_MARKS_CLOSE_CAMERA = dict(position=[-6.4008, 1.3716, -10.9728], target=[-6.096, .45, -3.6576])
GRADE_MARKS_CLOSE_CLOCK = '2026-06-21T18:00:00Z'
# Plan feet -> scene metres [x, height, -y]. Stand NW of the wall,
# looking SE toward the pool patio with the cottage beyond it. The WNW
# late-afternoon sun is behind/beside the camera. Eye is 5 ft above lawn.
REFERENCE_SLOPE_CAMERA = dict(position=[-4.572, .93836, -21.336], target=[7.9248, .4572, -10.0584])
REFERENCE_SLOPE_OVERVIEW_CAMERA = dict(position=[-7.62, 13.716, -24.384], target=[9.144, .4572, -10.3632])
REFERENCE_SLOPE_CLOCK = '2026-06-21T18:00:00Z'

# Evaluated both in Chromium and in the no-browser DOM regression. A ready
# scene alone says nothing about an authentication overlay covering its canvas.
SURFACE_STATE = r"""({shot, final = false}) => {
  const visible = el => !!el && el.getClientRects().length > 0
    && getComputedStyle(el).visibility !== 'hidden' && getComputedStyle(el).display !== 'none';
  const seen = selector => visible(document.querySelector(selector));
  const blocked = [...document.querySelectorAll(
    '#panel-enrol, #screen-login, #pin-modal, [x-data="adminGate()"] .fixed.inset-0')].some(visible);
  const path = location.pathname.replace(/\/$/, '');
  const view = window.__twin;
  const twin = !!(view?.ready && view.plan?.buildings?.some(b => b.id === 'synth-house')
    && view.stats().triangles > 0 && seen('canvas'));
  let ready = false;
  if (shot === 'twin-street-editor') ready = path.endsWith('/house/street/cape_cod_a/house/editor')
    && view?.ready && window.__editor?.ready && view.plan?.buildings?.length === 1
    && seen('#street-save') && seen('#street-back') && seen('canvas');
  if (shot === 'twin-cooked-viewer') ready = path.endsWith('/house/twin') && !!window.__cooked?.readyState && seen('#twin-cooked-controls');
  if (shot === 'twin-bake-runner') {
    ready = path.endsWith('/house/twin/bake-runner') && seen('#runner-status')
      && document.querySelector('#runner-status').textContent.startsWith('idle');
  }
  if (shot === 'argyle-dressing-phone') ready = seen('#argyle-look-editor') && seen('#ale-title') && seen('.ale-save-btn');
  if (shot === 'config-argyle-look') {
    ready = path.endsWith('/people') && [...document.querySelectorAll('#argyle-look button')].some(visible)
      && document.querySelector('#argyle-look p') != null;
  }
  if (shot === 'config-bake-runner') {
    const row = document.querySelector('#bake-runner');
    ready = path.endsWith('/config') && visible(row?.querySelector('summary'));
    if (final) ready = ready && row.open
      && [...row.querySelectorAll('span')].some(el => visible(el) && el.textContent === 'token set')
      && visible(row.querySelector('button'));
  }
  if (shot === 'twin-camera-live' || shot === 'twin-security-cameras') {
    ready = path.endsWith('/house/twin') && twin;
    if (final) {
      const selector = shot === 'twin-camera-live'
        ? '[data-ring] [data-state="mjpeg"]' : '.twin-security-card[data-state="mjpeg"]';
      ready = ready && seen(selector) && document.querySelector(selector + ' img')?.naturalWidth > 0;
    }
  }
  if (['twin-speaker', 'twin-speaker-playing', 'twin-speaker-idle'].includes(shot)) {
    ready = path.endsWith('/house/twin') && twin;
    if (final) {
      const marker = view?.live?.markers().find(row => row.entity_id === 'media_player.demo_lounge');
      const playing = shot !== 'twin-speaker-idle';
      ready = ready && marker?.kind === 'media' && !marker.stale
        && (playing ? marker.label === 'Demo Morning \u00b7 The Invented Band' && marker.look === 'on'
          : marker.label === 'idle' && marker.look === 'off')
        && [...document.querySelectorAll('.twin-live-labels span')].some(label => visible(label)
          && label.textContent.startsWith('Lounge speaker') && label.textContent.includes(marker.label));
    }
  }
  if (shot === 'my-day') ready = path.endsWith('/app') && seen('.pwa-brief-greet')
    && seen('.pwa-brief-day [data-kind]');
  if (shot === 'argyle-home') ready = path.endsWith('/app') && seen('#pwa-home')
    && seen('#pwa-home .ah-greeting-line') && !seen('#pwa-tab-bar');
  if (shot === 'argyle-home-day') ready = seen('#pwa-home .ah-card-host .ah-summary-day .pwa-agenda-row');
  if (shot === 'argyle-home-family-day') ready = seen('#pwa-home .ah-card-host .ah-summary-day .pwa-agenda-row');
  if (shot === 'argyle-home-week') ready = seen('#pwa-home .ah-card-host .ah-summary-days .ah-days-block');
  if (shot === 'argyle-home-drives') ready = seen('#pwa-home .ah-card-host .ah-drive-row');
  if (shot === 'argyle-home-dinner') ready = seen('#pwa-home .ah-card-host .ah-meal-title');
  if (shot === 'argyle-home-fun') ready = seen('#pwa-home .ah-card-host .ah-summary-fun .ah-fun-title');
  if (shot === 'argyle-home-offer') ready = seen('#pwa-home .ah-greeting-card-host .ah-summary-fun .ah-fun-title')
    && !seen('#pwa-home .ah-greeting-card-host [data-fun-plan]');
  if (shot === 'argyle-home-memory') ready = seen('#pwa-home .ah-greeting-card-host .ah-fun-note-card[data-fun-note="memory"] .ah-fun-memory-photo')
    && document.querySelector('#pwa-home .ah-greeting-card-host .ah-fun-memory-photo')?.complete;
  if (shot === 'argyle-home-celebration') ready = seen('#pwa-home .ah-greeting-card-host .ah-fun-note-card[data-fun-note="celebration"] .ah-fun-note-title');
  if (shot === 'argyle-home-followup') ready = seen('#pwa-home .ah-greeting-card-host .ah-fun-note-card[data-fun-note="followup"] [data-fun-choice]');
  if (shot === 'argyle-fun-screen') ready = seen('#pwa-fun-overlay .ah-fun-full [data-fun-ask]');
  if (shot === 'argyle-fun-settings') ready = seen('#pwa-fun-overlay .ah-fun-full [data-fun-section="settings"] [data-fun-setting-key="fun_offers_per_week"]');
  if (shot === 'argyle-home-project-board') ready = seen('#pwa-home .ah-card-host [data-board-sheet][data-open="true"] [data-board-body]');
  if (shot === 'house-drives') ready = seen(final ? '[data-check-id="demo-drive-quill"] [data-check-details]' : '[data-check-id="demo-drive-quill"]')
  if (shot === 'house-habits') ready = seen('[data-check-id="demo-habit-quill"]')
  if (shot === 'house-learned') ready = seen('[data-check-id="demo-watch-garage"]')
    && (!final || seen('[data-check-id="demo-watch-garage"] [data-check-details]'));
  if (shot === 'house-automatic') ready = seen('[data-learned-automatic]');
  if (shot === 'argyle-home-house-ask') ready = seen('#pwa-home .ah-greeting-card-host .ah-house-question')
    && document.querySelector('#pwa-home .ah-greeting-card-host .ah-house-question-text')?.textContent.includes('Demo garage');
  if (shot === 'argyle-home-mission-ask') ready = seen('#pwa-home .ah-greeting-card-host [data-mission-primary]')
    && document.querySelector('#pwa-home .ah-greeting-line')?.textContent === 'Approve the plan for Demo dinner out';
  if (shot === 'argyle-home-board-ready') ready = seen('#pwa-home .ah-greeting-card-host [data-board-sheet][data-open="true"] [data-board-body]')
    && document.querySelector('#pwa-home .ah-greeting-line')?.textContent === 'Your Demo dinner out options are ready';
  if (shot === 'argyle-home-family-week') ready = seen('#pwa-home .ah-card-host .ah-summary-days[data-scope="family"] .ah-days-block');
  if (shot === 'argyle-home-chores') ready = seen('#pwa-home .ah-card-host .ah-summary-chores');
  if (shot === 'button-effects') ready = seen('[data-id="demo-button-effects"]');
  if (shot === 'double-booked-phone') ready = seen('#em-double-booking [data-db-key]');
  if (shot === 'double-booked-dashboard') ready = seen('#view-double-booking [data-db-key]');
  if (shot === 'argyle-phone-action') ready = seen('#pwa-home .pwa-phone-action');
  if (shot.startsWith('argyle-rich-')) ready = seen('#pwa-home .ah-card-host .ah-built-card');
  if (shot === 'argyle_home_built') ready = seen('#pwa-home .ah-card-host .ah-built-card');
  if (shot === 'argyle_home_offer') ready = seen('#pwa-home .ah-beat-offer .ah-offer-btn')
    && seen('#pwa-home .ah-see-card-link') && seen('#pwa-home .ah-about-clear');
  if (shot === 'plan') ready = path.endsWith('/app') && seen('#plan-head .pwa-plan-title')
    && seen('.pwa-tl .pwa-ev');
  if (shot === 'wall-board') {
    const el = document.querySelector('[x-data="homeBoard()"]');
    ready = path.endsWith('/home') && visible(el) && (window.Alpine?.$data(el)?.board?.tiles || []).length > 0;
  }
  if (shot === 'twin-first-person-overview') ready = path.endsWith('/house/twin') && twin
    && (!final || view.levels?.snapshot().level === 'house');
  else if (shot.startsWith('twin-first-person')) ready = path.endsWith('/house/twin') && twin
    && (!final || !!view.levels?.snapshot().room && view.camera.fov === 60
      && [...document.querySelectorAll('[data-level-link]')].some(visible));
  if (shot === 'twin-robot-mower') {
    ready = path.endsWith('/house/twin') && twin;
    if (final) ready = ready && seen('[data-mower-label="demo-mower"]')
      && view.plan?.site?.furniture?.some(p => p.asset === 'builtin-mower-dock')
      && view.plan?.site?.furniture?.some(p => p.asset === 'builtin-mower');
  }
  if (shot === 'twin-sound' || shot === 'twin-sound-wall') {
    ready = path.endsWith('/house/twin') && twin && seen('[data-mode="sound"]');
    const s = view?.sound?.stats();
    if (final) ready = ready && s?.enabled && s.voices >= 5 && s.types?.mower >= 1 && s.types?.fan >= 1
      && document.querySelector('[data-mode="sound"]')?.getAttribute('aria-pressed') === 'true'
      && seen('#twin-modes') && seen('#twin-mode-key') && seen('[data-mode-key="sound"]')
      && seen('#twin-sound-volume');
  }
  if (shot === 'twin-neighbourhood-birds') ready = path.endsWith('/house/twin') && twin
    && (!final || !!view.neighbourhood?.group.getObjectByName('neighbourhood-birds')?.visible);
  if (shot === 'twin-neighbourhood' || shot === 'twin-neighbourhood-yards') ready = path.endsWith('/house/twin') && twin
    && (!final || !!view.neighbourhood?.group?.parent && view.neighbourhood.counts().draws > 0);
  if (shot === 'twin-neighbourhood-house-card') ready = path.endsWith('/house/twin') && twin
    && (!final || seen('#twin-house-card') && view.live?.houseCard()?.current() === 'demo-neighbour-5');
  if (shot === 'twin-neighbourhood-woods') ready = path.endsWith('/house/twin') && twin
    && (!final || seen('#twin-neighbourhood-woods-editor'));
  if (shot === 'twin-neighbourhood-mix') ready = path.endsWith('/house/twin') && twin
    && (!final || seen('#twin-neighbourhood-mix-editor')
      && document.querySelectorAll('#twin-neighbourhood-mix-rows input').length === 3
      && seen('#twin-neighbourhood-mix-use'));
  if (shot === 'twin-robot-card') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) {
      const fields = [...document.querySelectorAll('#piece-card input,#piece-card select,#piece-card output,#piece-card [data-library-slot]')]
        .filter(visible).map(n => n.getAttribute('aria-label') || n.dataset.librarySlot)
        .filter(label => !['Name', 'Object kind'].includes(label));
      ready = ready && seen('#piece-card [aria-label="Linked HA robot"]')
        && seen('#piece-card [aria-label="Home dock"]')
        && document.querySelector('#piece-card [aria-label="Linked HA robot"]')?.value === 'vacuum.demo_cleaner_vacuum'
        && document.querySelector('#piece-card [aria-label="Home dock"]')?.value === 'demo-cleaner-dock-vacuum'
        && fields[0] === 'Linked HA robot' && fields[1] === 'Home dock';
    }
  }
  if (shot === 'twin-mower-equipment-editor') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) ready = ready && seen('#rail-add-mower') && seen('#rail-add-mower-dock')
      && seen('#piece-card [aria-label="GPS anchor"]')
      && document.querySelector('#piece-card [aria-label="GPS anchor"]')?.textContent === 'Not pinned'
      // The hint is the paragraph right after the GPS anchor field, whatever its copy.
      && (field => {const kids = [...field.parentElement.children], hint = kids[kids.indexOf(field) + 1];
        return String(hint?.tagName).toUpperCase() === 'P' && visible(hint);})(
        document.querySelector('#piece-card [aria-label="GPS anchor"]').closest?.('label') || document.querySelector('#piece-card [aria-label="GPS anchor"]'));
  }
  if (shot === 'twin-mowing-zone-editor') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) ready = ready && seen('#piece-card [aria-label="Mower"]')
      && seen('#piece-card [aria-label="Area"]')
      && document.querySelector('#piece-card [aria-label="Area"]')?.value === 'switch.demo_clover_front';
  }
  if (shot === 'twin-cleaning-upstairs') {
    ready = path.endsWith('/house/twin') && twin && !!view?.live && !!view?.cleaners;
    if (final) ready = ready && seen('[data-cleaner-card="demo-cleaner-vacuum"]')
      && document.querySelector('[data-cleaner-floor="demo-cleaner-dock-upstairs"]')?.getAttribute('aria-pressed') === 'true'
      && document.querySelectorAll('[data-cleaner-floor]').length === 2
      && view.cleaners.pose('demo-cleaner-vacuum')?.tracking;
  }
  if (shot === 'twin-cleaning-live') {
    ready = path.endsWith('/house/twin') && twin && !!view?.live && !!view?.cleaners;
    if (final) {
      const pose=view.cleaners.pose('demo-cleaner-vacuum');
      ready = ready && pose?.tracking && pose.pathLoaded && pose.points >= 14
        && seen('[data-cleaner-card="demo-cleaner-vacuum"]')
        && [...document.querySelectorAll('.twin-climate-labels span')].some(n=>n.textContent.includes('Kitchen \u00b7 cleaned '));
      let drawn=false;view.scene.traverse(o=>{if(o.userData.cleanerPath==='demo-cleaner-vacuum' && o.visible && o.geometry.drawRange.count>=14)drawn=true;});
      ready = ready && drawn;
    }
  }
  if (['twin-cleaning-mode','twin-cleaning-map'].includes(shot)) {
    ready = path.endsWith('/house/twin') && twin && !!view?.live && !!view?.cleaners;
    if (final) ready = ready && seen('[data-cleaner-card="demo-cleaner-vacuum"]')
      && document.querySelector('[data-mode="cleaning"]')?.getAttribute('aria-pressed') === 'true'
      && document.querySelectorAll('[data-cleaner-card] [data-cleaner-room][aria-pressed="true"]').length === 2
      && [...document.querySelectorAll('.twin-climate-labels span')].filter(n => n.textContent.includes('cleaned ')).length === 1
      && [...document.querySelectorAll('.twin-climate-labels span')].some(n => n.textContent.includes('cleaning now'));
  }
  if (shot === 'twin-mowing-mode') {
    ready = path.endsWith('/house/twin') && twin;
    if (final) ready = ready && seen('[data-mowing-bar]')
      && document.querySelector('[data-mode="mowing"]')?.getAttribute('aria-pressed') === 'true'
      && document.querySelector('[data-mowing-bar] section p')?.textContent === 'Front lawn';
  }
  if (shot === 'twin-mowing-coverage') {
    ready = path.endsWith('/house/twin') && twin;
    if (final) {
      let coverage = false;
      view.scene.traverse(o => {if (o.visible && o.userData.mowCoverage) coverage = true;});
      ready = ready && coverage && seen('[data-mower-label="demo-mower"]')
        && /\d+%/.test(document.querySelector('[data-mower-label="demo-mower"]')?.textContent || '')
        && document.querySelector('[data-mode="mowing"]')?.getAttribute('aria-pressed') === 'true';
    }
  }
  if (shot.startsWith('twin-sky-orbit')) ready = path.endsWith('/house/twin') && twin;
  if (shot.startsWith('twin-fire-')) {
    ready = path.endsWith('/house/twin') && twin;
    if (final && ready) {
      const drawn = o => {for (let p=o; p; p=p.parent) if (!p.visible) return false; return true;};
      let pits=0, effects=0;
      view.scene.traverse(o => {
        if (!drawn(o)) return;
        if (o.userData?.fireFlame) pits++;
        if (o.userData?.effectFixture && o.geometry?.getAttribute('fireData')) effects++;
      });
      ready = view.state?.time === 'night' && pits >= 3 && effects >= 2
        && ['pit','table','line','trough'].every(id => view.live?.peek?.()['switch.demo_fire_'+id]?.state === 'on')
        && view.plan.site?.fire_pit?.length === 3
        && view.plan.effect_fixtures?.some(f => f.entity === 'switch.demo_fire_trough');
    }
  }
  if (shot.startsWith('twin-alpha-stone')) {
    ready = path.endsWith('/house/twin') && twin;
    if (final && ready) {
      let pending = false;
      view.scene.traverse(o => { if (o.userData?.pendingImport) pending = true; });
      ready = !pending && ['demo-grill-island-rgba', 'demo-grill-island-rgb']
        .every(id => (view.plan?.site?.furniture || []).some(p => p.id === id));
    }
  }
  if (shot.startsWith('twin-fireplace-model-')) {
    ready = path.endsWith('/house/twin') && twin;
    if (final && ready) {
      const porch = view.plan.buildings.find(b => b.id === 'synth-house')?.porches?.find(p => p.id === 'front-porch');
      const fireplace = porch?.fireplaces?.[0];
      let pending = false, fire = false;
      view.scene.traverse(o => {
        if (o.userData?.pendingImport) pending = true;
        let drawn = true; for (let p=o; p; p=p.parent) if (!p.visible) drawn = false;
        if (drawn && o.userData?.effectFixture && o.geometry?.getAttribute('fireData')) fire = true;
      });
      ready = !!fireplace?.model && fireplace.fire?.on === true && !pending && fire && view.state?.time === 'night';
    }
  }
  if (shot === 'twin-overview' || shot === 'twin-gutters') {
    ready = path.endsWith('/house/twin') && twin;
    if (shot === 'twin-gutters' && final) ready = ready && !!window.__demoGutterFrame?.spout;
  }
  if (shot === 'twin-grade-marks-close') {
    ready = path.endsWith('/house/twin') && twin;
    if (final) ready = ready && view.state?.time !== 'night'
      && ['demo-grade-point', 'demo-grade-line'].every(id => view.plan?.site?.grade_marks?.some(m => m.id === id))
      && !seen('#terrain-card') && !seen('.editor-lot-handle')
      && document.getElementById('layer-grade')?.getAttribute('aria-pressed') !== 'true';
  }
  if (shot === 'twin-reference-slope' || shot === 'twin-reference-slope-overview') {
    ready = path.endsWith('/house/twin') && twin;
    if (final) ready = ready && view.state?.time !== 'night'
      && ['demo-ref-upper-lawn', 'demo-ref-patio-pad'].every(id => view.plan?.site?.terraces?.some(p => p.id === id))
      && view.plan?.site?.grade_marks?.some(m => m.id === 'demo-ref-lower-fall')
      && view.plan?.site?.pool?.id === 'demo-ref-pool'
      && !seen('#terrain-card') && !seen('.editor-lot-handle')
      && document.getElementById('layer-grade')?.getAttribute('aria-pressed') !== 'true';
  }
  if (shot === 'twin-awning-garden') {
    ready = path.endsWith('/house/twin') && twin;
    if (final) ready = ready
      && !!view.plan?.buildings?.find(b => b.id === 'synth-house')?.roofs?.some(r => r.id === 'demo-awning')
      && view.state?.time !== 'night';
  }
  if (shot === 'twin-eave-streams') {
    ready = path.endsWith('/house/twin') && twin;
    if (final) ready = ready && view.eaves?.group?.visible === true
      && (view.eaves?.data?.instances?.length || 0) > 0
      && (view.eaves?.data?.pours?.length || 0) === 0
      && view.weather?.precip === 'rain' && view.weather?.rate >= 0.99 && view.weather?.wetness >= 0.99;
  }
  if (shot === 'twin-lit-models') {
    ready = path.endsWith('/house/twin') && twin;
    if (final) ready = ready && (view.bake?.fresh?.() || []).includes('light.demo_floor_lamp')
      && (view.bake?.models?.stats?.()?.bricks || 0) >= 3
      && view.state?.time === 'night' && view.levels?.snapshot?.()?.level === 'floor';
  }
  if (shot.startsWith('twin-shade-match-')) {
    ready = path.endsWith('/house/twin') && twin;
    if (final) ready = ready && (view.plan?.site?.planting || []).some(p => p.id === 'demo-oak')
      && (view.plan?.site?.hardscape || []).some(h => h.id === 'demo-shade-court') && view.state?.time === 'now';
  }
  if (shot === 'twin-line-corner' || shot === 'twin-line-corner-close') {
    ready = path.endsWith('/house/twin') && twin;
    if (final) ready = ready && (view.bake?.fresh?.() || []).includes('light.demo_floor_lamp')
      && view.state?.time === 'night';
  }
  if (shot.startsWith('twin-editor-light-preview')) {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready && !!view.lightPreview;
    if (final) ready = ready && view.state?.time === 'night';
  }
  if (shot.startsWith('twin-tv-glow')) {
    ready = path.endsWith('/house/twin') && twin;
    if (final) ready = ready && Object.values(view.plan?.light_fixtures || {}).flat().some(f=>f.id==='fixture:00000000-0000-4000-8000-000000000056');
  }
  if (shot === 'twin-light-on-model' || shot === 'twin-light-on-model-close' || shot === 'twin-light-on-model-moved') {
    ready = path.endsWith('/house/twin') && twin;
    if (final) ready = ready && (view.bake?.fresh?.() || []).includes('light.demo_floor_lamp')
      && (view.bake?.models?.stats?.()?.bricks || 0) >= 2
      && view.state?.time === 'night'
      && (view.plan?.site?.furniture || []).some(p => p.id === 'demo-light-yard-bench')
      && (view.plan?.buildings || []).some(b => b.id === 'synth-house'
        && (b.items || []).some(p => p.id === 'demo-light-house-table'))
      && (view.plan?.light_fixtures?.['light.demo_floor_lamp'] || []).filter(f => f.anchor
        && ['demo-light-yard-bench', 'demo-light-house-table'].includes(f.anchor.host?.id)).length === 2;
    if (final && shot === 'twin-light-on-model-moved') ready = ready
      && (view.plan?.site?.furniture || []).some(p => p.id === 'demo-light-yard-bench'
        && p.at?.[0] === 18 && p.at?.[1] === -14 && p.rotation === 90);
  }
  if (shot === 'twin-lamp-models') {
    ready = path.endsWith('/house/twin') && twin;
    if (final) {
      const fresh = view.bake?.fresh?.() || [];
      ready = ready && fresh.includes('light.demo_floor_lamp')
        && fresh.includes('object:synth-house:demo-twin-lamp')
        && view.state?.time === 'night' && view.levels?.snapshot?.()?.level === 'floor';
    }
  }
  if (shot === 'twin-editor-pc-bake') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) ready = ready && seen('#twin-bake-controls')
      && document.querySelector('#twin-bake-controls').textContent.includes('Baking on the PC: 2 of 6')
      && document.querySelector('.editor-publish')?.textContent.includes('Publishing on the PC: baking 2 of 6');
  }
  if (shot === 'twin-publish-draft') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) ready = ready && seen('.editor-publish')
      && document.querySelector('.editor-publish').textContent.includes('Draft not live');
  }
  if (shot === 'twin-copy-on-low') {
    ready = path.endsWith('/house/editor') && twin;
    if (final) ready = ready && seen('#piece-card [data-copy-on-low][open] [data-look-field="texture_density"]')
      && window.__editor.selected()?.pieceId === 'demo-low-bench';
  }
  if (shot === 'twin-low-model-status') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) ready = ready && seen('.editor-low-models details[open]')
      && document.querySelector('.editor-low-models summary').textContent.includes('normal look on Low');
  }
  if (shot === 'twin-editor' || shot === 'twin-awning-editor' || shot === 'twin-awning-box-editor' || shot === 'twin-posts') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) ready = ready && seen('#piece-card')
      && window.__editor.selected()?.pieceId === (shot.startsWith('twin-awning-') ? 'demo-awning' : shot === 'twin-posts' ? 'front-porch' : 'r1');
    if (shot === 'twin-posts' && final) ready = ready && [...document.querySelectorAll('#piece-card button')]
      .some(button => visible(button) && button.textContent === 'Move posts to the roof');
  }
  if (shot === 'twin-slow-frame-guard') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) ready = ready && window.__twin.renderingPaused && seen('.editor-slow-frame')
      && [...document.querySelectorAll('.editor-slow-frame button')].some(button =>
        visible(button) && button.textContent.startsWith('Lower lawn density to '));
  }
  if (shot === 'twin-scene-search') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) ready = ready && seen('#scene-search-input')
      && document.getElementById('scene-search-input')?.value === 'post'
      && document.querySelectorAll('#scene-tree [data-scene-id]:not([data-scene-context])').length >= 2
      && seen('#scene-search-all')
      && [...document.querySelectorAll('#scene-tree [data-scene-id]:not([data-scene-context])')].some(row => {
        const rect = row.getBoundingClientRect(), tree = document.getElementById('scene-tree').getBoundingClientRect();
        const pane = document.getElementById('dock-pane-scene')?.getBoundingClientRect() || tree;
        const bar = document.getElementById('scene-search')?.getBoundingClientRect();
        return visible(row) && rect.top >= Math.max(tree.top, pane.top, bar?.bottom || 0)
          && rect.bottom <= Math.min(tree.bottom, pane.bottom) && rect.left < tree.right && rect.right > tree.left;
      });
  }
  if (shot === 'twin-ortho-views' || shot.startsWith('twin-ortho-views-')) {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final && shot === 'twin-ortho-views') ready = ready && view.orthoName() === 'front' && seen('#editor-cameras [data-editor-view="front"]')
      && document.querySelector('#editor-cameras [data-editor-view="front"]')?.getAttribute('aria-pressed') === 'true';
    if (final && shot !== 'twin-ortho-views') {
      const name = shot.slice('twin-ortho-views-'.length);
      ready = ready && !document.getElementById('editor-view-menu')?.open
        && (name === '3d' ? view.camera.isPerspectiveCamera && !view.orthoName() : view.orthoName() === name);
    }
  }
  if (shot === 'twin-view-modes' || shot.startsWith('twin-view-modes-')) {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final && shot === 'twin-view-modes') ready = ready
      && seen('#editor-mode [data-editor-mode="lit"]')
      && seen('#editor-mode [data-editor-mode="clay"]')
      && !document.querySelector('#editor-lighting [data-editor-lighting="unlit"]');
    if (final && shot !== 'twin-view-modes') {
      const mode = shot.split('-').pop();
      ready = ready && !document.getElementById('editor-view-menu')?.open
        && (mode === 'game' ? view.gameView() && view.viewMode() === 'lit' : !view.gameView() && view.viewMode() === mode);
    }
  }
  if (shot === 'twin-gizmo' || shot.startsWith('twin-gizmo-')) {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final && shot !== 'twin-gizmo') {
      const gizmoRoot = view.scene?.getObjectByName?.('editor-gizmo3d');
      const primary = window.__twinEditor?.selectionStore?.primary?.();
      const pressed = id => document.getElementById(id)?.getAttribute('aria-pressed') === 'true';
      if (shot === 'twin-gizmo-overview') {
        ready = ready && !window.__editor.selected() && !primary && !gizmoRoot && !view.gameView() && !view.orthoName();
      } else if (shot === 'twin-gizmo-building-move') {
        ready = ready && primary?.pieceId === 'synth-house' && pressed('rail-move')
          && !!gizmoRoot && !view.gameView() && !view.orthoName();
      } else if (shot === 'twin-gizmo-lamp-rotate') {
        ready = ready && primary?.pieceId === 'fixture:7a1e8f24-6c3b-4d19-9a04-28b5e1c3f902'
          && pressed('rail-rotate') && pressed('rail-space') && !!gizmoRoot && !view.gameView();
      } else if (shot === 'twin-gizmo-area-rotate') {
        ready = ready && primary?.pieceId === 'fixture:9b4d2e18-5f7a-4c31-8e62-14a9d7b2c305'
          && pressed('rail-rotate') && !!gizmoRoot && !view.gameView();
      } else if (shot === 'twin-gizmo-item-scale') {
        ready = ready && primary?.pieceId === 'demo-sofa' && pressed('rail-scale')
          && !!gizmoRoot && !view.gameView();
      } else if (shot === 'twin-gizmo-top-move') {
        ready = ready && primary?.pieceId === 'synth-house' && pressed('rail-move')
          && view.orthoName() === 'top' && !!gizmoRoot && !view.gameView();
      } else if (shot === 'twin-gizmo-game') {
        ready = ready && primary?.pieceId === 'synth-house' && pressed('rail-move')
          && view.gameView() === true && ((view.camera.layers.mask & (1 << 29)) === 0)
          && !!document.querySelector('.editor-shell')?.classList.contains('editor-game-view');
      } else if (shot === 'twin-gizmo-yard-tilt-rotate') {
        ready = ready && primary?.pieceId === 'demo-yard-bench' && pressed('rail-rotate') && pressed('rail-space')
          && !!gizmoRoot && !view.gameView() && !view.orthoName();
      } else if (shot === 'twin-gizmo-yard-tilted') {
        const bench = (view.plan?.site?.furniture || []).find(f => f.id === 'demo-yard-bench');
        ready = ready && primary?.pieceId === 'demo-yard-bench' && pressed('rail-rotate') && pressed('rail-space')
          && !!gizmoRoot && !view.gameView() && !view.orthoName()
          && Math.abs((bench?.pitch || 0) - 20) < 0.1 && Math.abs((bench?.roll || 0) + 12) < 0.1;
      } else if (shot === 'twin-gizmo-yard-tilted-scale') {
        const bench = (view.plan?.site?.furniture || []).find(f => f.id === 'demo-yard-bench');
        ready = ready && primary?.pieceId === 'demo-yard-bench' && pressed('rail-scale')
          && !!gizmoRoot && !view.gameView() && !view.orthoName()
          && Math.abs((bench?.pitch || 0) - 20) < 0.1 && Math.abs((bench?.roll || 0) + 12) < 0.1;
      } else if (shot === 'twin-gizmo-plant-tilted') {
        const plant = (view.plan?.site?.planting || []).find(p => p.id === 'demo-yard-oak');
        ready = ready && primary?.pieceId === 'demo-yard-oak' && pressed('rail-rotate') && !pressed('rail-space')
          && !!gizmoRoot && !view.gameView() && !view.orthoName()
          && Math.abs((plant?.pitch || 0) - 15) < 0.1;
      } else if (shot === 'twin-gizmo-hosted-rotate') {
        ready = ready && primary?.pieceId === 'demo-sofa' && pressed('rail-rotate')
          && !!gizmoRoot && !view.gameView() && !view.orthoName();
      } else if (shot === 'twin-gizmo-tilt-overview') {
        ready = ready && !window.__editor.selected() && !primary && !gizmoRoot && !view.gameView() && !view.orthoName();
      }
    }
  }
  if (shot === 'twin-porch-corners') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) ready = ready && seen('#piece-card')
      && window.__editor.selected()?.pieceId === 'front-porch'
      && seen('.editor-handle-porch_insert') && seen('.editor-handle-joint')
      && document.querySelector('#piece-card')?.textContent.includes('Tap + to add a corner. Alt-click a corner to remove it.');
  }
  if (shot === 'twin-porch-screened') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) ready = ready && seen('#piece-card [aria-label="Mid rail (in)"]')
      && window.__editor.selected()?.pieceId === 'front-porch'
      && document.querySelector('#piece-card [aria-label="Screened"]')?.getAttribute('aria-pressed') === 'true'
      && document.querySelector('#piece-card [aria-label="Lower"]')?.value === 'pickets';
  }
  if (shot === 'twin-porch-door') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) ready = ready && seen('#piece-card [aria-label="Width (ft)"]')
      && window.__editor.selected()?.kind === 'porch_door'
      && window.__editor.selected()?.pieceId === 'pdoor:front-porch:0'
      && seen('.editor-handle-porch_door_middle') && seen('.editor-handle-porch_door_end');
  }
  if (shot === 'twin-house-pieces' || shot === 'twin-house-pieces-before') {
    ready = path.endsWith('/house/editor') && !!view?.ready && window.__editor?.ready === true
      && view.stats().triangles > 0 && seen('canvas');
  }
  if (shot === 'twin-shutters') {
    ready = path.endsWith('/house/editor') && !!view?.ready && window.__editor?.ready === true && seen('canvas');
    if (final) ready = ready && window.__editor.selected()?.pieceId === 'shutters-window-0'
      && seen('#piece-card [aria-label="Shutter width (ft)"]') && seen('#piece-card [aria-label="Shutter dogs"]');
  }
  if (shot === 'twin-window-types') {
    ready = path.endsWith('/house/editor') && !!view?.ready && window.__editor?.ready === true && seen('canvas');
    if (final) ready = ready && window.__editor.selected()?.pieceId === 'pieces-window-0'
      && seen('#piece-card [aria-label="Window type"]') && seen('#piece-card [aria-label="Grilles"]');
  }
  if (shot === 'twin-bath-card') ready = seen('#piece-card [aria-label="Counter height (in)"]') && seen('#piece-card [aria-label="Element 1 Mirror lights"]');
  if (shot === 'twin-bath-card-lights') ready = seen('#piece-card [aria-label="Element 1 Switch"]') && document.querySelector('#piece-card [aria-label="Element 1 Switch"]')?.value === 'one';
  if (shot === 'twin-bath-card-lights-each') ready = seen('#piece-card [aria-label="Element 1 Switch"]') && document.querySelector('#piece-card [aria-label="Element 1 Switch"]')?.value === 'each'
    && seen('#piece-card [aria-label="Element 1 Light 1"]') && seen('#piece-card [aria-label="Element 1 Light 2"]');
  if (['twin-bath-vanities', 'twin-bath-mirror', 'twin-bath-model-mirror', 'twin-bath-wet', 'twin-bath-shower', 'twin-bath-shower-semi', 'twin-bath-tub'].includes(shot)) ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true
    && view.plan?.buildings?.some(b => b.runs?.some(r => r.kind === 'bath' && !['ghost', 'proposal'].includes(r.state)));
  if (['twin-bath-shower-low', 'twin-bath-shower-semi-low', 'twin-bath-tub-low'].includes(shot)) ready = path.endsWith('/house/editor') && twin && view.tier === 'low' && window.__editor?.ready === true;
  if (shot === 'twin-bath-tub' && ready) ready = view.plan.buildings.some(b => b.runs?.some(r => r.kind === 'bath_floor' && !['ghost', 'proposal'].includes(r.state)));
  if (shot === 'twin-bath-shower' && ready) ready = view.plan.buildings.some(b => b.runs?.some(r => r.kind === 'bath' && !['ghost', 'proposal'].includes(r.state) && r.elements?.some(e => e.type === 'shower' && e.variant === 'walk_in')));
  if (['twin-bath-shower-semi', 'twin-bath-shower-semi-low'].includes(shot) && ready) ready = view.plan?.buildings?.some(b => b.runs?.some(r => r.kind === 'bath' && !['ghost', 'proposal'].includes(r.state) && r.elements?.some(e => e.type === 'shower' && e.frame === 'semi')));
  if (shot === 'twin-bath-wet' && ready) ready = view.plan.buildings.some(b => b.runs?.some(r => r.kind === 'bath' && !['ghost', 'proposal'].includes(r.state) && r.elements?.some(e => ['toilet','tub','shower'].includes(e.type))));
  const vanityLights = /^twin-bath-vanity-lights(?:-(?:close|room|bar(?:-close)?|pendants(?:-close)?))?$/.test(shot);
  if (vanityLights) {
    ready = path.endsWith('/house/twin') && twin && view.tier === 'high'
      && view.plan?.buildings?.some(b => b.runs?.some(r => r.kind === 'bath' && !['ghost', 'proposal'].includes(r.state)));
    if (ready && final) {
      const ids = ['fixture:00000000-0000-4000-8000-000000000037', ...(!shot.includes('-bar') ? ['fixture:00000000-0000-4000-8000-000000000038'] : [])];
      ready = view.state?.time === 'night' && ids.every(id => view.live?.lights?.().some(l => (l.fixture_id === id || l.fixture_id?.startsWith(id + '#')) && l.intensity > 0 && l.baked));
    }
  }
  if ((vanityLights || ['twin-bath-vanities', 'twin-bath-mirror', 'twin-bath-model-mirror', 'twin-bath-wet', 'twin-bath-shower', 'twin-bath-shower-semi', 'twin-bath-tub'].includes(shot)) && ready && final) {
    const reflections = view.reflectionInfo?.(), bake = view.bake?.state?.();
    ready = !!bake?.key && !bake.baking && (view.bake?.fresh?.() || []).includes('light.demo_bathroom_vanity')
      && !!reflections && reflections.probes.some(p =>
        p.id === 'mirror:synth-house:rm1' && p.fresh && p.captures > (window.__demoBathProbeAfter ?? Infinity))
      && !reflections.pending;
  }
  if (shot === 'twin-kitchen' || shot === 'twin-kitchen-card' || shot === 'twin-kitchen-hood' || shot === 'twin-kitchen-appliances' || shot === 'twin-kitchen-panels' || shot === 'twin-kitchen-stacked-tall' || shot === 'twin-kitchen-models' || shot === 'twin-kitchen-oven-models' || shot === 'twin-kitchen-oven-models-close' || shot === 'twin-kitchen-appliance-models' || shot === 'twin-kitchen-appliance-models-close' || shot === 'twin-kitchen-end-pantry' || shot === 'twin-kitchen-fixtures' || shot === 'twin-kitchen-fixtures-card') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final && shot.endsWith('-card')) ready = ready && seen('#piece-card [aria-label="Element 1 type"]') && window.__editor.selected()?.kind === 'run';
  }
  if (shot === 'twin-island' || shot === 'twin-kitchen-table' || shot === 'twin-island-card') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (shot === 'twin-kitchen-table') ready = ready && view.plan?.buildings?.some(b => b.runs?.some(r => r.form === 'table' && !['ghost', 'proposal'].includes(r.state)));
    const lighting = document.querySelector('#twin-bake-controls output');
    if (final) ready = ready && !!lighting && !lighting.textContent.includes('Checking baked lighting');
    if (final && shot.endsWith('-card')) ready = ready && seen('#piece-card [aria-label="Left end"]')
      && seen('#piece-card [aria-label="Right end"]') && seen('#piece-card [data-run-fit]') && window.__editor.selected()?.pieceId === 'run:3';
  }
  if (shot === 'twin-built-ins' || shot === 'twin-built-ins-card' || shot === 'twin-built-ins-picker' || shot === 'twin-mudroom' || shot === 'twin-laundry-single') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (shot === 'twin-laundry-single') ready = ready && view.plan?.buildings?.some(b => b.runs?.some(r => r.elements?.some(e => e.type === 'laundry' && e.variant === 'single')));
    if (final && shot === 'twin-built-ins-card') ready = ready && seen('#piece-card [aria-label="Fill space"]') && window.__editor.selected()?.kind === 'run';
    if (final && shot === 'twin-built-ins-picker') ready = ready && seen('#built-in-preset-picker [data-built-in-preset="fireplace_alcoves"]');
  }
  if (shot === 'twin-yard-fireplace') ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true && !!view.plan.site?.fireplaces?.length;
  if (shot === 'twin-yard-piece-hosts') ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true && view.plan.site?.furniture?.filter(i => i.host?.piece?.site === true).length === 3;
  if (shot === 'twin-piece-hosts' || shot === 'twin-piece-hosts-porch') ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true && view.plan.buildings?.some(b => b.items?.filter(i => i.host?.piece).length === 3);
  if (['twin-room-fireplace', 'twin-room-fireplace-card', 'twin-room-fireplace-lamp', 'twin-room-fireplace-lamp-close'].includes(shot)) {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final && shot.endsWith('-card')) ready = ready && seen('#piece-card [aria-label="Placement"]') && window.__editor.selected()?.kind === 'room_fireplace';
  }
  if (shot === 'twin-porch-fireplace') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) ready = ready && seen('#piece-card [aria-label="Width (ft)"]')
      && window.__editor.selected()?.kind === 'porch_fireplace'
      && window.__editor.selected()?.pieceId === 'pfire:front-porch:0'
      && seen('.editor-handle-porch_fireplace_middle') && seen('.editor-handle-porch_fireplace_end');
  }
  if (shot === 'twin-porch-stairs') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) ready = ready && seen('#piece-card [aria-label="Width (ft)"]')
      && window.__editor.selected()?.kind === 'porch_stair'
      && window.__editor.selected()?.pieceId === 'pstair:front-porch:0'
      && seen('.editor-handle-porch_stair_middle') && seen('.editor-handle-porch_stair_end');
  }
  if (shot === 'twin-downspout-hand') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) ready = ready && seen('#piece-card')
      && window.__editor.selected()?.pieceId === 'r1'
      && [...document.querySelectorAll('#piece-card .editor-downspout-note')]
        .some(note => visible(note) && note.textContent === 'Placed by hand')
      && [...document.querySelectorAll('.editor-handle-downspout')].some(visible);
  }
  if (shot === 'twin-room-focus') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) ready = ready && seen('#piece-card')
      && window.__twinEditor?.selection?.()?.room === 'rm1'
      && [...document.querySelectorAll('#piece-card button')]
        .some(button => visible(button) && button.textContent === 'Leave room');
  }
  if (shot === 'twin-flat-ceiling') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) ready = ready && seen('#piece-card')
      && [...document.querySelectorAll('#piece-card label')].some(label =>
        label.textContent === 'Flat ceiling' && visible(label) && label.querySelector('input')?.checked === false);
  }
  if (shot === 'twin-porch-ends') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) ready = ready && seen('#piece-card [aria-label="Front end fill"]')
      && document.querySelector('#piece-card [aria-label="Front end fill"]')?.value === 'pent';
  }
  if (shot === 'twin-dormer-interior' || shot.startsWith('twin-stairs-stacked') || shot.startsWith('twin-stairs-railings') || shot.startsWith('twin-stairs-landings') || shot.startsWith('twin-stairs-wallfit') || ['twin-stairs-band-up', 'twin-stairs-auto'].includes(shot)) {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) ready = ready && seen('#piece-card');
  }
  if (shot === 'twin-stairwell-ceiling') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) ready = ready && seen('#piece-card [aria-label="Ceiling"]')
      && document.querySelector('#piece-card [aria-label="Ceiling"]')?.value === 'sloped';
  }
  if (shot === 'path_widths' || shot.startsWith('path_widths_')) {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final && shot !== 'path_widths') ready = ready && !window.__editor.selected();
    if (final && shot === 'path_widths') ready = ready && seen('.editor-handle-path_width')
      && seen('#piece-card [aria-label="Point 3 (ft)"]')
      && document.querySelector('#piece-card [aria-label="Point 3 (ft)"]')?.value === '18';
  }
  if (shot === 'twin-water-drive') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) ready = ready && seen('#piece-card [aria-label="Switch"]')
      && document.querySelector('#piece-card [aria-label="Switch"]')?.value === 'switch.demo_pool_pump'
      && document.querySelector('#piece-card [aria-label="Sensor"]')?.value === 'sensor.demo_pool_rpm';
  }
  if (shot === 'twin-garage-link') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) ready = ready && seen('#piece-card [aria-label="Open/closed from"]')
      && document.querySelector('#piece-card [aria-label="Open/closed from"]')?.value === 'binary_sensor.demo_garage'
      && document.querySelector('#piece-card [aria-live="polite"]')?.textContent === 'Follows Demo garage sensor (picked here) · Closed';
  }
  if (shot === 'twin-post-card') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) {
      const selection = window.__twinEditor?.selection?.();
      ready = ready && seen('#piece-card')
        && (document.querySelector('#piece-card h3')?.textContent || '').includes('Post 1')
        && selection?.kind === 'porch_post' && selection.id === 'post:front-porch:0'
        && seen('[data-scene-id="post:front-porch:1"]');
    }
  }
  if (shot === 'twin-yard-look' || shot === 'twin-lawn-blades' || shot === 'twin-grass-distance') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true;
    if (final) {
      const properties = document.querySelector('#editor-sidebar')?.getBoundingClientRect();
      const lawn = document.querySelector('#properties-content #house-materials [data-yard-look="lawn"]')?.getBoundingClientRect();
      ready = ready && ['lawn', 'water'].every(part => seen(`#properties-content #house-materials [data-yard-look="${part}"]`))
        && !!properties && !!lawn && lawn.top >= properties.top && lawn.top < properties.bottom;
    }
  }
  if (shot === 'twin-lawn-blades' && final) {
    ready = ready && seen('#house-materials [data-grass-stats]')
      && (document.querySelector('#house-materials [data-grass-stats]')?.textContent || '').startsWith('Blades ');
  }
  if (shot === 'twin-grass-distance' && final) {
    ready = ready && ['blades_near_ft', 'blades_far_ft'].every(key =>
      seen(`#house-materials [data-grass-distance] [name="lawn_${key}"]`)
      && seen(`#house-materials [data-grass-distance] [name="lawn_${key}_number"]`));
  }
  if (shot === 'twin-pad-edge-focus' || shot === 'twin-sloped-pad' || shot === 'twin-grade-marks') {
    ready = path.endsWith('/house/editor') && twin && window.__editor?.ready === true && !!window.__twinEditor?.terrain;
    if (final) {
      const scene = document.querySelector('#editor-scene')?.getBoundingClientRect();
      const handles = [...document.querySelectorAll('.editor-lot-handle.is-focused')];
      const mark = shot === 'twin-grade-marks', corner = shot === 'twin-sloped-pad' || mark;
      ready = ready && seen(mark ? '#terrain-card details[data-mark-point="1"][open][aria-current="true"]' : corner ? '#terrain-card details[data-corner="2"][open][aria-current="true"]'
        : '#terrain-card details[data-edge="1"][open][aria-current="true"]')
        && !!scene && handles.length === (corner ? 1 : 2) && handles.every(handle => {
          const rect = handle.getBoundingClientRect();
          return visible(handle) && rect.left >= scene.left && rect.right <= scene.right
            && rect.top >= scene.top && rect.bottom <= scene.bottom;
        });
    }
  }
  if (shot === 'library-default-mount') {
    ready = path.endsWith('/house/library') && seen('[data-library-tab="models"][aria-selected="true"]')
      && seen('canvas[aria-label="Orbit model preview with 6 ft scale figure"]');
    if (final) ready = ready && seen('[data-default-mount]')
      && seen('[data-anchor-row="fire-1"]') && !document.querySelector('[data-anchor-kind="mount"]')
      && seen('[data-action="use-default-mount"]')
      && !document.querySelector('[data-action="use-default-mount"]')?.disabled;
  }
  if (shot === 'library-anchor-rotation') {
    ready = path.endsWith('/house/library') && seen('canvas[aria-label="Orbit model preview with 6 ft scale figure"]');
    if (final) ready = ready && seen('[data-anchor-row="light-1"][aria-selected="true"]') && seen('[data-anchor-rotation="2"]');
  }
  if (shot === 'twin-bed-mix') {
    const bed = view?.plan?.site?.beds?.find(b => b.id === 'demo-bed-mix');
    ready = path.endsWith('/house/twin') && twin && !!view?.plantMixes?.[bed?.plants?.mix];
    if (final && ready) {
      let count = 0;
      view.scene.traverse(o => {
        if (!o.isMesh) return;
        for (let parent = o; parent; parent = parent.parent) if (parent.userData.bedPlantsFor === bed.id) { count++; break; }
      });
      ready = ready && count > 0;
    }
  }
  if (shot === 'twin-plant-species') {
    ready = path.endsWith('/house/twin') && twin;
    if (final) {
      const planting = view?.plan?.site?.planting || [];
      ready = ready && planting.some(p => p.id === 'demo-species-base-oak')
        && planting.some(p => p.id === 'demo-species-maple' && p.species && view.plantSpecies?.[p.species]);
    }
  }
  if (shot === 'library-mixes') {
    ready = path.endsWith('/house/library') && seen('[data-library-tab="mixes"][aria-selected="true"]');
    if (final) ready = ready && seen('[data-mix][aria-pressed="true"]')
      && document.querySelector('[data-mix-name]')?.value === 'Demo Border Mix'
      && Number(document.querySelector('[data-mix-cost]')?.dataset.triangles) > 0;
  }
  if (shot === 'twin-plant-costs') {
    ready = path.endsWith('/house/editor') && twin;
    if (final) ready = ready && seen('#house-materials [data-plant-stats]')
      && view.plantStats().placed >= 1000
      && /Plants .*placed/.test(document.querySelector('[data-plant-stats]')?.textContent || '');
  }
  if (shot === 'twin-bed-card') {
    ready = path.endsWith('/house/editor') && twin;
    if (final) ready = ready && seen('#piece-card [data-bed-plants]')
      && window.__editor?.selected?.()?.pieceId === 'demo-bed-mix'
      && /triangles on High/.test(document.querySelector('[data-bed-plant-cost]')?.textContent || '');
  }
  if (shot === 'library-plants') {
    ready = path.endsWith('/house/library') && seen('[data-library-tab="plants"][aria-selected="true"]')
      && seen('canvas[aria-label="Orbit plant preview with 6 ft scale figure"]');
    if (final) ready = ready && seen('[data-plant][aria-pressed="true"]')
      && document.querySelector('[data-plant-name]')?.value === 'Demo Weeping Maple'
      && Number(document.querySelector('[data-plant-cost]')?.dataset.triangles) > 0;
  }
  if (shot === 'library-merged-model') {
    ready = path.endsWith('/house/library') && seen('[data-model-level="merged"]');
    if (final) ready = ready && seen('.library-compare-labels') && seen('[data-merged-model]')
      && document.querySelector('.library-compare-labels span:last-child')?.textContent.startsWith('Merged')
      && document.querySelector('[data-look-cost]')?.textContent.includes('instead of');
  }
  if (shot === 'library-models-compare') {
    ready = path.endsWith('/house/library') && seen('[data-action="compare"]');
    if (final) ready = ready && seen('.library-compare-labels')
      && document.querySelector('[data-model-level="1"]')?.getAttribute('aria-pressed') === 'true'
      && document.querySelector('[data-lod-method="1"]')?.value === 'merge';
  }
  if (shot === 'library-models-online') {
    const online = document.querySelector('[data-models-online]');
    ready = path.endsWith('/house/library') && seen('[data-library-tab="models"][aria-selected="true"]') && !!online;
    if (final) ready = ready && !!online.open && seen('[data-online-models]') && online.querySelectorAll('[data-online-result]').length === 8
      && online.textContent.includes('Heavy') && online.textContent.includes('Token saved');
  }
  if (shot === 'library-models') {
    ready = path.endsWith('/house/library')
      && seen('[data-library-tab="models"][aria-selected="true"]')
      && seen('canvas[aria-label="Orbit model preview with 6 ft scale figure"]');
    if (final) {
      const seat = document.querySelector('[data-model-part="Seat"]');
      const progress = document.querySelector('[data-model-progress]');
      const inFrame = el => {
        if (!visible(el)) return false;
        const rect = el.getBoundingClientRect();
        const nav = document.getElementById('top-nav-bar')?.getBoundingClientRect();
        if (rect.top < Math.max(0, nav?.bottom || 0) || rect.bottom > window.innerHeight
            || rect.left < 0 || rect.right > window.innerWidth) return false;
        for (let parent = el.parentElement; parent && parent !== document.scrollingElement; parent = parent.parentElement) {
          const style = getComputedStyle(parent);
          if (!/(auto|scroll|hidden|clip)/.test(style.overflowY)) continue;
          const box = parent.getBoundingClientRect();
          if (rect.top < box.top || rect.bottom > box.bottom || rect.left < box.left || rect.right > box.right) return false;
        }
        return true;
      };
      // Enabled derived levels exclude the initial empty progress output,
      // before select() has finished loading the original preview and begun building.
      ready = ready && inFrame(seat) && seat.textContent.includes('Demo teak')
        && inFrame(document.querySelector('[data-model-parts] h3'))
        && ['Frame', 'Cushion', 'Glass'].every(key => inFrame(document.querySelector(`[data-model-part="${key}"]`)))
        && !!progress && progress.textContent.trim() === ''
        && [1, 2].every(level => {
          const button = document.querySelector(`[data-model-level="${level}"]`);
          return visible(button) && !button.disabled;
        });
    }
  }
  if (shot === 'library-model-pieces') {
    ready = path.endsWith('/house/library')
      && seen('[data-library-tab="models"][aria-selected="true"]')
      && seen('canvas[aria-label="Orbit model preview with 6 ft scale figure"]');
    if (final) {
      const grid = document.querySelector('[data-piece-grid]');
      const rows = [...document.querySelectorAll('[data-piece-grid] [data-piece-row]')].filter(visible);
      const thumbs = [...document.querySelectorAll('[data-piece-grid] .piece-grid-thumb')].filter(visible);
      const count = document.querySelector('[data-piece-grid] [data-piece-grid-count]');
      ready = ready && visible(grid) && rows.length >= 4
        && thumbs.length >= 4 && thumbs.every(img => img.complete && img.naturalWidth > 0)
        && visible(count) && (count.textContent || '').includes('4 of 4 selected');
    }
  }
  if (shot === 'board') {
    const sheet = document.querySelector('[data-board-sheet]');
    const screen = document.querySelector('[data-board-screen="0"]');
    const imgs = [...document.querySelectorAll('[data-board-screen="0"] .chf-board-hero img')];
    const placeholders = [...document.querySelectorAll('[data-board-screen="0"] [data-board-img-placeholder]')];
    ready = path.endsWith('/app')
      && visible(sheet) && !sheet.hidden
      && visible(screen) && !screen.hidden
      && sheet.getAttribute?.('data-active-index') === '0'
      && imgs.length > 0 && placeholders.length === 0
      && imgs.every(img => img.complete && img.naturalWidth > 0);
  }
  if (shot === 'board_search_only') {
    const sheet = document.querySelector('[data-board-sheet]');
    const screen = document.querySelector('[data-board-screen="1"]');
    const checkNotes = [...document.querySelectorAll('[data-board-screen="1"] [data-board-check-note]')];
    const missingNotes = [...document.querySelectorAll('[data-board-screen="1"] [data-board-missing]')];
    ready = path.endsWith('/app')
      && visible(sheet) && !sheet.hidden
      && visible(screen) && !screen.hidden
      && sheet.getAttribute?.('data-active-index') === '1'
      && checkNotes.some(el => visible(el) && (el.textContent || '').includes("Couldn't open the page"))
      && missingNotes.some(el => visible(el) && (el.textContent || '').includes("Couldn't find"));
  }
  if (shot === 'board_photo_viewer') {
    const sheet = document.querySelector('[data-board-sheet]');
    const viewer = document.querySelector('[data-board-viewer]');
    const img = document.querySelector('[data-board-viewer] img');
    ready = path.endsWith('/app')
      && visible(sheet) && !sheet.hidden
      && visible(viewer) && !viewer.hidden
      && visible(img) && img.complete && img.naturalWidth > 0;
  }
  if (shot === 'board_mixed_shapes') {
    const sheet = document.querySelector('[data-board-sheet]');
    const screen = document.querySelector('[data-board-screen="2"]');
    const imgs = [...document.querySelectorAll('[data-board-screen="2"] .chf-board-hero img')];
    const placeholders = [...document.querySelectorAll('[data-board-screen="2"] [data-board-img-placeholder]')];
    const roles = [...document.querySelectorAll('[data-board-screen="2"] .chf-board-slot-role')]
      .filter(visible).map(el => (el.textContent || '').trim());
    ready = path.endsWith('/app')
      && visible(sheet) && !sheet.hidden
      && visible(screen) && !screen.hidden
      && sheet.getAttribute?.('data-active-index') === '2'
      && imgs.length > 0 && placeholders.length === 0
      && imgs.every(img => img.complete && img.naturalWidth > 0)
      && roles.length === 4
      && ['Top', 'Skirt', 'Tights', 'Shoes'].every(r => roles.includes(r))
      && !roles.includes('Dress');
  }
  if (shot === 'board_tray_partial') {
    const sheet = document.querySelector('[data-board-sheet]');
    const line = document.querySelector('[data-board-tray-line]');
    const findMore = document.querySelector('[data-board-find-more]');
    ready = path.endsWith('/app')
      && visible(sheet) && !sheet.hidden
      && visible(line) && (line.textContent || '').includes('Kept 2 of 3 pieces. Find more fills the rest.')
      && visible(findMore) && (findMore.textContent || '').trim() === 'Find more';
  }
  if (shot === 'board_tray_complete') {
    const sheet = document.querySelector('[data-board-sheet]');
    const line = document.querySelector('[data-board-tray-line]');
    const buy = document.querySelector('[data-board-tray-buy]');
    ready = path.endsWith('/app')
      && visible(sheet) && !sheet.hidden
      && visible(line) && (line.textContent || '').includes('Your look: 3 pieces,')
      && visible(buy) && (buy.textContent || '').trim() === 'Buy this look';
  }
  if (shot === 'board_tray_complete_child') {
    const sheet = document.querySelector('[data-board-sheet]');
    const line = document.querySelector('[data-board-tray-line]');
    const ask = document.querySelector('[data-board-ask-buy]');
    ready = path.endsWith('/app')
      && visible(sheet) && !sheet.hidden
      && visible(line) && (line.textContent || '').includes('Your look: 3 pieces,')
      && visible(ask) && (ask.textContent || '').trim() === 'Ask a parent to buy';
  }
  if (shot === 'board_search_over_month') {
    const sheet = document.querySelector('[data-board-sheet]');
    const findMore = document.querySelector('[data-board-find-more]');
    ready = path.endsWith('/app')
      && visible(sheet) && !sheet.hidden
      && visible(findMore)
      && (findMore.textContent || '').trim() === "Find more (over this month's research limit)";
  }
  if (shot === 'usage-privacy') {
    const toggle = document.querySelector('#privacy input[type="checkbox"]');
    ready = path.endsWith('/settings') && visible(toggle) && !toggle.disabled;
  }
  if (shot === 'argyle-ideas-settings') {
    const weekly = document.querySelector('#fun-offers input[type="number"]');
    ready = path.endsWith('/work') && visible(weekly) && weekly.value === '3';
  }
  if (shot === 'study-standards') {
    const card = document.querySelector('[data-child="pip"] [data-standards-card]');
    ready = path.endsWith('/school') && visible(card)
      && card.textContent.includes('curriculum.example') && card.textContent.includes('2 standards');
  }
  if (shot === 'study-standards-unit') {
    const line = document.querySelector('#pwa-study-body [data-study-standards]');
    const tag = document.querySelector('#pwa-study-body [data-study-standard-tag]');
    ready = path.endsWith('/app') && visible(line) && visible(tag)
      && line.textContent.includes('7.DEMO.1') && line.textContent.includes('7.DEMO.2');
  }
  if (shot === 'study-test-eve' || shot === 'study-test-eve-school') {
    const host = shot === 'study-test-eve-school' ? '#pwa-school-body' : '#thread-messages';
    const rows = [...document.querySelectorAll(host + ' [data-study-eve-row]')];
    ready = path.endsWith('/app') && rows.length === 2 && rows.every(visible)
      && rows.some(row => row.textContent.includes('Send short review'))
      && rows.some(row => row.textContent.includes('Pick unit'))
      && rows.some(row => row.textContent.includes('Clouds quiz'))
      && rows.some(row => row.textContent.includes('Rain quiz'))
      && rows.every(row => shot === 'study-test-eve-school'
        ? !row.textContent.includes('Pip · ') && row.textContent.includes('Sky science')
        : row.textContent.includes('Pip · ') && !row.textContent.includes('practice'));
  }
  if (shot === 'study-unit' || shot === 'study-unit-covers') {
    const body = document.querySelector('#pwa-study-body');
    const sheet = document.querySelector('#pwa-study-overlay .pwa-sheet');
    const topLine = document.querySelector('#pwa-study-body [data-study-top-line]');
    const progress = document.querySelector('#pwa-study-body [data-study-progress]');
    const coverage = document.querySelector('#pwa-study-body [data-study-coverage]');
    const sheetCovers = document.querySelector('#pwa-study-body [data-study-covers="sheet"]');
    const sheetCoversBtn = sheetCovers?.querySelector?.('[data-study-covers-toggle]');
    const sheetCoversList = sheetCovers?.querySelector?.('[data-study-covers-list]');
    const cardsCovers = document.querySelector('#pwa-study-body [data-study-covers="cards"]');
    const practice = document.querySelector('#pwa-study-body [data-study-practice-cards]');
    const testRow = document.querySelector('#pwa-study-body [data-study-test-row]');
    const coming = document.querySelector('#pwa-study-body [data-study-coming-up]');
    const mats = document.querySelector('#pwa-study-body [data-study-materials]');
    const comingSummary = coming?.querySelector?.('summary');
    const matsSummary = mats?.querySelector?.('summary');
    const taughtBlocks = [...document.querySelectorAll('#pwa-study-body ul')]
      .filter(ul => visible(ul) && !ul.closest?.('details')
        && visible(ul.parentElement) && !ul.parentElement.closest?.('details'))
      .map(ul => {
        const card = ul.parentElement;
        const headingEl = card.firstElementChild;
        const heading = headingEl && headingEl !== ul && visible(headingEl)
          ? (headingEl.textContent || '').trim() : '';
        const bullets = [...(ul.querySelectorAll?.('li') || [])]
          .filter(li => visible(li) && (li.textContent || '').trim().length > 0);
        return { heading, bullets };
      });
    const hasTaughtSections = ['Cloud kinds', 'How rain forms'].every(title =>
      taughtBlocks.some(block => block.heading === title && block.bullets.length === 3));
    const coversListText = sheetCoversList?.textContent || '';
    ready = path.endsWith('/app')
      && visible(body)
      && (body.textContent || '').includes('Clouds and rain')
      && hasTaughtSections
      && visible(topLine) && (topLine.textContent || '').includes('Clouds quiz')
      && visible(progress) && (progress.textContent || '').includes('Known 5 · Learning 4 · Not started 3')
      && visible(practice) && (practice.textContent || '').includes('Practice 12 cards')
      && visible(testRow)
      && (testRow.textContent || '').includes('Clouds quiz')
      && (testRow.textContent || '').includes('Last practice: 4 of 6')
      && visible(coming) && !coming.open && !coming.hasAttribute?.('open')
      && visible(comingSummary) && (comingSummary.textContent || '').includes('Coming up')
      && visible(mats) && !mats.open && !mats.hasAttribute?.('open')
      && visible(matsSummary) && (matsSummary.textContent || '').includes('Materials');
    if (shot === 'study-unit') {
      ready = ready
        && sheetCoversBtn?.getAttribute?.('aria-expanded') !== 'true'
        && !visible(sheetCoversList);
    } else {
      ready = ready
        && visible(coverage) && (coverage.textContent || '').includes('9 points')
        && (coverage.textContent || '').includes('1 not covered')
        && visible(sheetCoversBtn) && sheetCoversBtn.getAttribute?.('aria-expanded') === 'true'
        && (sheetCoversBtn.textContent || '').includes('Covers:')
        && (sheetCoversBtn.textContent || '').includes('1 gap')
        && visible(sheetCoversList) && coversListText.includes('Puddles')
        && coversListText.includes('coming up')
        && coversListText.includes('Runoff moves rain into puddles and streams.')
        && visible(cardsCovers) && (cardsCovers.textContent || '').includes('Covers:');
    }
    if (final && ready) {
      const sheetBox = visible(sheet) ? sheet.getBoundingClientRect() : null;
      const inStudyFrame = el => {
        if (!visible(el) || !sheetBox) return false;
        const rect = el.getBoundingClientRect();
        return rect.top >= 0 && rect.bottom <= window.innerHeight
          && rect.left >= 0 && rect.right <= window.innerWidth
          && rect.top >= sheetBox.top && rect.bottom <= sheetBox.bottom
          && rect.left >= sheetBox.left && rect.right <= sheetBox.right;
      };
      ready = ready && !!sheetBox && (sheet.scrollTop || 0) === 0
        && (shot === 'study-unit'
          ? inStudyFrame(comingSummary) && inStudyFrame(matsSummary)
          : inStudyFrame(coverage) && inStudyFrame(sheetCoversList));
    }
  }
  if (shot === 'study-test') {
    const body = document.querySelector('#pwa-study-body');
    const testCovers = document.querySelector('#pwa-study-body [data-study-covers="test"]');
    const counter = document.querySelector('#pwa-study-body [data-study-counter]');
    const reveal = document.querySelector('#pwa-study-body [data-study-reveal]');
    const nextBtn = document.querySelector('#pwa-study-body [data-study-next]');
    ready = path.endsWith('/app')
      && visible(body)
      && (body.textContent || '').includes('Clouds quiz')
      && visible(testCovers) && (testCovers.textContent || '').includes('Covers:')
      && (testCovers.textContent || '').includes('Cloud kinds')
      && visible(counter) && (counter.textContent || '').includes('1 of 6')
      && visible(reveal) && (reveal.textContent || '').includes('Right')
      && visible(nextBtn);
  }
  return {blocked, ready: !!ready};
}"""


@contextmanager
def _shot_stage(name, stage, timeout=READY_TIMEOUT):
    from playwright.sync_api import TimeoutError as BrowserTimeout
    try:
        yield
    except BrowserTimeout:
        raise RuntimeError(f'{name}: {stage} never became ready ({timeout} ms)') from None
    except Exception as error:
        reason = ' '.join(str(error).split())
        if reason.startswith(name + ':'):
            raise
        raise RuntimeError(f'{name}: {reason}') from None


def _assert_surface(page, name, final=False):
    state = page.evaluate(SURFACE_STATE, dict(shot=name, final=final))
    if state['blocked']:
        raise RuntimeError(f'{name}: sign-in or pairing screen is visible')
    if not state['ready']:
        raise RuntimeError(f'{name}: expected {SURFACE_LABELS[name]} is not visible')


def _wait_surface(page, name):
    timeout = MODEL_READY_TIMEOUT if name in ('library-models', 'library-model-pieces', 'library-anchor-rotation', 'library-default-mount', 'library-models-compare') else TWIN_READY_TIMEOUT if name.startswith('twin-') else READY_TIMEOUT
    with _shot_stage(name, SURFACE_LABELS[name], timeout=timeout):
        page.wait_for_function(
            '(spec) => { const s = (' + SURFACE_STATE + ')(spec); return s.blocked || s.ready; }',
            arg=dict(shot=name), timeout=timeout)
        # Preserve the brief's existing optional PIN-setup dismissal. It may
        # arrive after DOMContentLoaded, while the authenticated data loads.
        if page.locator('#pin-modal-skip').is_visible():
            page.locator('#pin-modal-skip').click()
            page.wait_for_function(
                '(spec) => { const s = (' + SURFACE_STATE + ')(spec); return s.blocked || s.ready; }',
                arg=dict(shot=name), timeout=timeout)
        _assert_surface(page, name)


@contextmanager
def isolated_data():
    """Override inherited paths BEFORE any service import; never inspect them."""
    data = tempfile.mkdtemp(prefix='chauffeur_demo_')
    keys = ('CHAUFFEUR_DATA_DIR', 'HA_BASE_URL', 'CHAUFFEUR_MEDIA_ROOT')
    previous = {key: os.environ.get(key) for key in keys}
    os.environ['CHAUFFEUR_DATA_DIR'] = data
    os.environ.pop('HA_BASE_URL', None)
    os.environ.pop('CHAUFFEUR_MEDIA_ROOT', None)
    try:
        yield data
    finally:
        # The worker has exited and all descendants have been stopped first.
        try:
            storage = sys.modules.get('services.storage')
            if storage is not None and Path(storage.DB_PATH).parent == Path(data):
                try:
                    storage.db.close()
                except OSError:
                    pass
            _remove_temp(data)
        finally:
            for key, value in previous.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


def _remove_temp(directory):
    # Job termination releases handles asynchronously. Retry every OSError;
    # delayed cleanup must not change the result of a completed capture.
    for attempt in range(16):
        try:
            shutil.rmtree(directory)
            return
        except FileNotFoundError:
            return
        except OSError:
            if attempt < 15:
                time.sleep(.1)


@contextmanager
def process_tree():
    """Windows job lifetime contains even orphaned Chromium subprocesses."""
    if os.name != 'nt':
        yield None
        return
    import ctypes
    from ctypes import wintypes as W

    class Limits(ctypes.Structure):
        _fields_ = [('process_time', ctypes.c_int64), ('job_time', ctypes.c_int64),
                    ('flags', W.DWORD), ('min_working', ctypes.c_size_t),
                    ('max_working', ctypes.c_size_t), ('active', W.DWORD),
                    ('affinity', ctypes.c_size_t), ('priority', W.DWORD), ('scheduling', W.DWORD)]

    class IO(ctypes.Structure):
        _fields_ = [(name, ctypes.c_uint64) for name in
                    ('read_ops', 'write_ops', 'other_ops', 'read_bytes', 'write_bytes', 'other_bytes')]

    class Extended(ctypes.Structure):
        _fields_ = [('basic', Limits), ('io', IO), ('process_memory', ctypes.c_size_t),
                    ('job_memory', ctypes.c_size_t), ('peak_process', ctypes.c_size_t),
                    ('peak_job', ctypes.c_size_t)]

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateJobObjectW.argtypes, kernel.CreateJobObjectW.restype = [W.LPVOID, W.LPCWSTR], W.HANDLE
    kernel.SetInformationJobObject.argtypes = [W.HANDLE, ctypes.c_int, W.LPVOID, W.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [W.HANDLE, W.HANDLE]
    kernel.CloseHandle.argtypes = [W.HANDLE]
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        limits = Extended()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            raise ctypes.WinError(ctypes.get_last_error())
        def assign(process):
            if not kernel.AssignProcessToJobObject(job, W.HANDLE(int(process._handle))):
                raise ctypes.WinError(ctypes.get_last_error())
        yield assign
    finally:
        kernel.CloseHandle(job)


def capture(out, shots, timeout=82, clip=False):
    from tools.demo_isolation import worker_environment
    if clip:
        base_environment = worker_environment
        def worker_environment(data):
            return dict(base_environment(data), CHAUFFEUR_DEMO_CLIP='1')
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    _clear_shots(out, shots)
    try:
        # Each staged capture owns a fresh model and process tree. Authored
        # opt-in yard changes must not alter another shot's baseline.
        isolated = ('twin-pad-edge-focus', 'twin-sloped-pad', 'twin-house-pieces', 'twin-house-pieces-before', 'twin-grade-marks', 'twin-grade-marks-close', 'twin-yard-look', 'twin-lawn-blades', 'twin-grass-distance', 'twin-lamp-models', 'twin-water-drive', 'twin-garage-link', 'twin-flat-ceiling', 'twin-stairwell-ceiling', 'twin-dormer-interior', 'twin-stairs-stacked', 'twin-stairs-stacked-before', 'twin-stairs-railings', 'twin-stairs-railings-close', 'twin-stairs-railings-before', 'twin-stairs-landings', 'twin-stairs-landings-close', 'twin-stairs-landings-before', 'twin-porch-ends', 'twin-porch-screened', 'twin-porch-door', 'twin-porch-fireplace', 'path_widths', 'twin-porch-corners', 'study-test-eve', 'study-standards', 'twin-ortho-views', 'twin-view-modes', 'twin-gizmo', 'twin-line-corner', 'twin-shade-match', 'twin-light-on-model', 'twin-tv-glow', 'twin-editor-light-preview', 'twin-camera-live', 'twin-security-cameras', 'twin-speaker')
        isolated += REFERENCE_SLOPE_SHOTS + ('twin-publish-draft', 'twin-editor-pc-bake', 'twin-low-model-status')
        isolated += ('config-bake-runner', 'config-argyle-look', 'argyle-dressing-phone')
        isolated += ('twin-render-quality', 'twin-panel-test', 'twin-cooked-viewer')
        isolated += PIECE_HOST_SHOTS + YARD_PIECE_HOST_SHOTS
        isolated += ('twin-bake-runner', 'twin-street-editor')
        isolated += ('twin-bath-vanities', 'twin-bath-mirror', 'twin-bath-vanity-lights', 'twin-bath-model-mirror', 'twin-bath-wet', 'twin-bath-shower', 'twin-bath-shower-semi', 'twin-bath-tub', 'twin-window-types', 'twin-shutters', 'twin-yard-fireplace', 'twin-room-fireplace', 'twin-room-fireplace-lamp', 'twin-room-fireplace-lamp-close', 'twin-kitchen', 'twin-kitchen-hood', 'twin-kitchen-appliances', 'twin-kitchen-panels', 'twin-kitchen-stacked-tall', 'twin-kitchen-models', 'twin-kitchen-oven-models', 'twin-kitchen-oven-models-close', 'twin-kitchen-appliance-models', 'twin-kitchen-appliance-models-close', 'twin-kitchen-end-pantry', 'twin-kitchen-fixtures', 'twin-island', 'twin-kitchen-table', 'twin-island-card', 'twin-built-ins', 'twin-mudroom', 'twin-laundry-single')
        isolated += ('twin-bed-mix', 'library-mixes', 'twin-bed-card')
        isolated += ('twin-plant-costs',)
        isolated += ('twin-robot-mower',)
        isolated += ('twin-sound',)
        isolated += ('twin-mowing-zone-editor',)
        isolated += ('twin-mowing-mode',)
        isolated += ('twin-cleaning-mode', 'twin-cleaning-map', 'twin-cleaning-live', 'twin-robot-card', 'twin-cleaning-upstairs')
        isolated += ('twin-mowing-coverage',)
        isolated += WALL_FIT_SHOTS
        isolated += ('twin-mower-equipment-editor',)
        isolated += FIRE_SHOTS
        isolated += FIREPLACE_MODEL_SHOTS
        isolated += ('twin-alpha-stone',)
        ordinary = [name for name in shots if name not in isolated]
        if ordinary:
            _capture_staged(out, ordinary, timeout, worker_environment)
        for name in isolated:
            if name in shots:
                _capture_staged(out, [name], timeout, worker_environment)
    except BaseException:
        _clear_shots(out, shots)
        raise


# Close orbit poses in lot feet: [x, plan-y, height], converted to scene metres.
# The fireplace opens into the porch, so its camera stands inside the porch.
FIRE_POSES = {
    'twin-fire-smoke-close': ([3, -34, 4.5], [3, -17, 4]),
    'twin-fire-pit-close': ([3, -25, 6], [3, -17, 2]),
    'twin-fire-gas-close': ([16.5, -25, 6], [16.5, -17, 2.5]),
    'twin-fire-fireplace-close': ([7, -2, 6], [7, -8, 3]),
    'twin-fire-effect-close': ([28, -25, 6], [28, -17, 2.5]),
}
# Same porch-facing view for all three comparisons. At 38 degree FOV the
# 3 ft opening fills about a third of the 1600 x 900 frame's width.
# Opening centre: .5 ft porch floor + .125 ft hearth + half its 2.5 ft height.
FIREPLACE_MODEL_POSE = ([7, -.5, 1.875], [7, -8, 1.875])

FIRE_POSE = """async (pose) => {
  const v=window.__twin;
  v.levels.go({level:'house'}, {immediate:true});
  v.setTime('night'); await v.live.refresh(true);
  if (pose) {
    const world=([x,y,z]) => [x*.3048,z*.3048,-y*.3048];
    v.controls.minDistance=.2;v.controls.minPolarAngle=0;v.controls.maxPolarAngle=Math.PI;
    v.setCameraState({position:world(pose[0]),target:world(pose[1])});
  }
  v.render();
}"""

FIRE_COST = """async () => {
  const v=window.__twin, r=v.renderer3, gl=r.getContext();
  const frame=()=>new Promise(done=>requestAnimationFrame(done));
  let busy=true;
  const off=v.onFrameTiming((now,state)=>{busy=state.busy;});
  try {
    for(let last='',stable=0,i=0;stable<20;i++) {
      if(i>1800)throw new Error('fire pose never settled');
      v.render();await frame();
      const key=[r.info.programs.length,r.info.render.calls,r.info.render.triangles].join(':');
      stable=key===last&&!busy&&r.info.render.calls>0?stable+1:0;last=key;
    }
  } finally {off();}
  const times=[],pixel=new Uint8Array(4);
  for(let i=0;i<13;i++) {
    await frame();
    const start=performance.now();v.render();
    // Synchronize the draw so this measures CPU+GPU render time, not vsync.
    gl.readPixels(0,0,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel);
    times.push(performance.now()-start);
  }
  times.sort((a,b)=>a-b);
  const debug=gl.getExtension('WEBGL_debug_shaders');
  const translated=shader=>{
    if(!debug||!shader)return null;
    try {const source=debug.getTranslatedShaderSource(shader);return source?source.split(/\\r?\\n/).length:null;}
    catch {return null;}
  };
  // Rebuild through Three only if the linked shader no longer exposes GLSL.
  // Capturing shaderSource preserves Three's exact version/prefix/includes;
  // no copied prefix can drift from the renderer. This happens after timing.
  const rebuild=({material,object})=>{
    const sources=new Map(), shaders=new Set(), original=gl.shaderSource, clone=material.clone();
    clone.onBeforeCompile=material.onBeforeCompile;
    clone.customProgramCacheKey=()=>material.customProgramCacheKey()+':fire-cost-probe:'+material.uuid;
    const probeObject=object.clone(false);probeObject.material=clone;
    try {
      gl.shaderSource=function(shader,source){
        shaders.add(shader);
        sources.set(gl.getShaderParameter(shader,gl.SHADER_TYPE),source);
        return original.call(this,shader,source);
      };
      r.compile(probeObject,v.camera,v.scene);
    } finally {
      gl.shaderSource=original;
      // compile() may not run Three's first-use cleanup. Own these temporary
      // shaders explicitly as well as the disposable material/program.
      try {for(const shader of shaders)gl.deleteShader(shader);} finally {clone.dispose();}
    }
    return sources;
  };
  const programLines=(p,owner)=>{
    let attached=[];
    try {attached=gl.getAttachedShaders(p.program)||[];} catch {}
    let rebuilt;
    const lines=(type,stored)=>{
      if(!debug)return null;
      let shader=stored;
      try {shader=attached.find(s=>gl.getShaderParameter(s,gl.SHADER_TYPE)===type)||stored;} catch {}
      const live=translated(shader);if(live!==null)return live;
      let source;
      try {source=shader&&gl.getShaderSource(shader);} catch {}
      if(!source){rebuilt??=rebuild(owner);source=rebuilt.get(type);}
      if(!source)return null;
      const probe=gl.createShader(type);
      if(!probe)return null;
      try {
        gl.shaderSource(probe,source);gl.compileShader(probe);
        return gl.getShaderParameter(probe,gl.COMPILE_STATUS)?translated(probe):null;
      } finally {gl.deleteShader(probe);}
    };
    return [lines(gl.VERTEX_SHADER,p.vertexShader),lines(gl.FRAGMENT_SHADER,p.fragmentShader)];
  };
  const samplerTypes=new Set(['SAMPLER_2D','SAMPLER_CUBE','SAMPLER_3D','SAMPLER_2D_SHADOW',
    'SAMPLER_2D_ARRAY','SAMPLER_2D_ARRAY_SHADOW','SAMPLER_CUBE_SHADOW',
    'INT_SAMPLER_2D','INT_SAMPLER_3D','INT_SAMPLER_CUBE','INT_SAMPLER_2D_ARRAY',
    'UNSIGNED_INT_SAMPLER_2D','UNSIGNED_INT_SAMPLER_3D','UNSIGNED_INT_SAMPLER_CUBE',
    'UNSIGNED_INT_SAMPLER_2D_ARRAY'].map(k=>gl[k]).filter(k=>k!==undefined));
  const programs=new Map();
  v.scene.traverse(o=>{
    // effectMesh tags every effect; fireData singles out fire (including fireplaces).
    if(!o.userData?.fireFlame && !(o.userData?.effectFixture&&o.geometry?.getAttribute('fireData')))return;
    for(const material of Array.isArray(o.material)?o.material:[o.material]) {
      if(!material)continue;
      const props=r.properties.get(material);
      for(const p of props.programs?.values()||[])programs.set(p,{material,object:o});
      if(props.currentProgram)programs.set(props.currentProgram,{material,object:o});
    }
  });
  const flamePrograms=[...programs].map(([p,owner])=>{
    let samplers=0;
    for(let i=0;i<gl.getProgramParameter(p.program,gl.ACTIVE_UNIFORMS);i++) {
      const u=gl.getActiveUniform(p.program,i);if(u&&samplerTypes.has(u.type))samplers+=u.size;
    }
    const [vertexLines,fragmentLines]=programLines(p,owner);
    return {name:p.name,vertexLines,fragmentLines,
      samplers,linkMs:null}; // WebGL exposes no elapsed link time for an already linked program.
  });
  if(!flamePrograms.length)throw new Error('no compiled fire flame programs');
  r.info.reset();v.render();
  return {calls:r.info.render.calls,triangles:r.info.render.triangles,programs:r.info.programs.length,
    medianMs:times[6],flamePrograms};
}"""

FIRE_CLIP = """async () => {
  const v=window.__twin,canvas=v.renderer3.domElement;
  const mimeType=['video/webm;codecs=vp9','video/webm;codecs=vp8','video/webm']
    .find(type=>MediaRecorder.isTypeSupported(type));
  if(!mimeType)throw new Error('WebM recording unavailable');
  const stream=canvas.captureStream(30),chunks=[];
  let recorder,handle;
  try {
    recorder=new MediaRecorder(stream,{mimeType,videoBitsPerSecond:6000000});
    const stopped=new Promise((resolve,reject)=>{
      recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data);};
      recorder.onstop=resolve;recorder.onerror=e=>reject(new Error(e.error?.message||'WebM recording failed'));
    });
    const draw=()=>{v.render();handle=requestAnimationFrame(draw);};
    recorder.start();draw();
    await new Promise(resolve=>setTimeout(resolve,4000));
    recorder.stop();await stopped;
    const bytes=new Uint8Array(await new Blob(chunks,{type:mimeType}).arrayBuffer());
    if(!bytes.length)throw new Error('empty fire clip');
    let binary='';for(let i=0;i<bytes.length;i+=32768)binary+=String.fromCharCode(...bytes.subarray(i,i+32768));
    return btoa(binary);
  } finally {
    cancelAnimationFrame(handle);
    if(recorder?.state==='recording')recorder.stop();
    stream.getTracks().forEach(track=>track.stop());
  }
}"""


def _capture_fire(page, name, save, goto_surface, out, clip=False):
    goto_surface(page, name, 'house/twin?tier=high&test=1&panel=true&kiosk=true')
    # The live layer mounts after the twin is ready.
    page.wait_for_function('() => !!window.__twin?.live?.refresh', timeout=READY_TIMEOUT)
    with _shot_stage(name, 'night fire pose', timeout=MODEL_READY_TIMEOUT):
        page.evaluate(FIRE_POSE, FIRE_POSES.get(name))
    # save() warms the scene through the shared _settle path. Measure after that
    # warmup so the program inventory is the one used by the still and clip.
    save(page, name, True)
    with _shot_stage(name, 'fire cost probe', timeout=MODEL_READY_TIMEOUT):
        stats = page.evaluate(FIRE_COST)
        _assert_surface(page, name, final=True)
    (Path(out) / (name + '.json')).write_text(json.dumps(stats, indent=2), encoding='utf-8')
    if clip:
        with _shot_stage(name, 'four second fire clip'):
            (Path(out) / (name + '.webm')).write_bytes(base64.b64decode(page.evaluate(FIRE_CLIP), validate=True))


def _capture_alpha_stone(page, save, goto_surface):
    goto_surface(page, 'twin-alpha-stone', 'house/twin?tier=high&test=1&panel=true&kiosk=true')
    for still, pose in zip(ALPHA_STONE_STILLS, (None, ALPHA_STONE_FOCUS_CAMERA, ALPHA_STONE_CLOSE_CAMERA)):
        with _shot_stage(still, 'grill islands loaded', timeout=MODEL_READY_TIMEOUT):
            if pose:
                page.evaluate('(pose) => {const v = window.__twin; v.controls.minDistance = .2; v.setCameraState(pose); v.render();}', pose)
            page.wait_for_function('(shot) => (' + SURFACE_STATE + ')({shot, final:true}).ready',
                                   arg=still, timeout=MODEL_READY_TIMEOUT)
        save(page, still, True)


def _capture_fireplace_model(page, name, save, goto_surface):
    goto_surface(page, name, 'house/twin?tier=high&test=1&panel=true&kiosk=true')
    page.wait_for_function('() => !!window.__twin?.live?.refresh', timeout=READY_TIMEOUT)
    with _shot_stage(name, 'installed firebox and night fire', timeout=MODEL_READY_TIMEOUT):
        page.evaluate(FIRE_POSE, FIREPLACE_MODEL_POSE)
        page.wait_for_function('(shot) => (' + SURFACE_STATE + ')({shot, final:true}).ready',
                               arg=name, timeout=MODEL_READY_TIMEOUT)
    # Shared save waits for stable program/draw counts and compiles the settled fire.
    save(page, name, True)


# High summer sun over the demo house (lat 40, lon 0: about 73 degrees up at local noon).
SKY_ORBIT_CLOCK = '2026-06-21T12:00:00+00:00'
# Each pose keeps the House target and fitted distance and turns the orbit so the camera
# stands on the far side of the sun. polar 'ground' rides the eye-height limit.
SKY_ORBIT_POSE = """async ({polar, tilt}) => {
  const v = window.__twin, T = v.camera.position.constructor;
  v.levels.go({level: 'house'}, {immediate: true});
  const frame = () => new Promise(done => requestAnimationFrame(() => done()));
  await frame(); await frame();
  // The sun is the shadow caster; the low tier casts none, so take its brightest directional light.
  const sun = []; v.scene.traverse(o => { if (o.isDirectionalLight) sun.push(o); });
  sun.sort((a, b) => (b.castShadow - a.castShadow) || (b.intensity - a.intensity));
  const target = v.controls.target.clone(), offset = v.camera.position.clone().sub(target), distance = offset.length();
  const toSun = sun[0] ? sun[0].position.clone().sub(sun[0].target.getWorldPosition(new T())) : new T(0, 1, 1);
  const yaw = Math.atan2(-toSun.x, -toSun.z);
  const phi = polar === 'ground' ? v.controls.maxPolarAngle : polar;
  v.camera.position.set(target.x + distance * Math.sin(phi) * Math.sin(yaw), target.y + distance * Math.cos(phi),
    target.z + distance * Math.sin(phi) * Math.cos(yaw));
  v.controls.update();
  v.levels.setTilt(tilt); v.render();
  // render() holds while programs compile, so wait until the viewer reports idle
  // frames with a steady [programs, calls, triangles] signature before timing (as
  // _settle does). No compileAsync here: the probe counts the programs a pose needs.
  const r = v.renderer3;
  let busy = true;
  const off = v.onFrameTiming((now, state) => { busy = state.busy; });
  try {
    for (let last = '', stable = 0, i = 0; stable < 20; i++) {
      if (i > 1800) throw new Error('sky orbit pose never settled');
      v.render(); await frame();
      const signature = [r.info.programs.length, r.info.render.calls, r.info.render.triangles].join(':');
      stable = signature === last && !busy && r.info.render.calls > 0 ? stable + 1 : 0;
      last = signature;
    }
  } finally { off(); }
  const gl = r.getContext(), pixel = new Uint8Array(4), times = [];
  for (let i = 0; i < 12; i++) { const t0 = performance.now(); v.render(); gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel); times.push(performance.now() - t0); }
  times.sort((a, b) => a - b);
  r.info.reset(); v.render();
  if (!r.info.render.calls) throw new Error('sky orbit pose rendered no draws');
  const FT = .3048;
  return {phi: Math.acos(Math.max(-1, Math.min(1, (v.camera.position.y - target.y) / v.camera.position.distanceTo(target)))),
    maxPolar: v.controls.maxPolarAngle, tilt: v.levels.tilt(), eyeFeet: v.camera.position.y / FT,
    sun: toSun.clone().normalize().toArray(), forward: v.camera.getWorldDirection(new T()).toArray(), calls: r.info.render.calls, triangles: r.info.render.triangles,
    programs: r.info.programs?.length || 0, programNames: (r.info.programs || []).map(p => p.name), medianMs: times[6]};
}"""

def _sky_orbit_log(out, tier, still, stats):
    # Cost per pose for the navigation look check, published beside the stills.
    path = Path(out) / 'twin-sky-orbit.json'
    rows = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else []
    path.write_text(json.dumps([*rows, dict(tier=tier, still=still, **stats)], indent=1), encoding='utf-8')


def _capture_sky_orbit(page, save, goto_surface, out):
    import math
    poses = (('twin-sky-orbit', math.pi * .36, 0), ('twin-sky-orbit-ground', 'ground', 0),
             ('twin-sky-orbit-lookup', 'ground', math.radians(70)))
    goto_surface(page, 'twin-sky-orbit', 'house/twin?tier=high&test=1&panel=true&kiosk=true')
    with _shot_stage('twin-sky-orbit', 'high summer sun'):
        page.evaluate('(iso) => window.__twin.setClock(iso, {shadows: true})', SKY_ORBIT_CLOCK)
    # Program cost of the new reach alone: the old lowest orbit (.46 pi) first, then the ground.
    for label, polar in (('settled-default', math.pi * .36), ('old-limit', math.pi * .46), ('ground-first', 'ground')):
        with _shot_stage('twin-sky-orbit', 'sky orbit program probe'):
            _sky_orbit_log(out, 'high', label, page.evaluate(SKY_ORBIT_POSE, dict(polar=polar, tilt=0)))
    for still, polar, tilt in poses:
        with _shot_stage(still, 'sky orbit pose'):
            stats = page.evaluate(SKY_ORBIT_POSE, dict(polar=polar, tilt=tilt))
        _sky_orbit_log(out, 'high', still, stats)
        save(page, still, True)
    goto_surface(page, 'twin-sky-orbit', 'house/twin?tier=low&test=1&panel=true&kiosk=true')
    with _shot_stage('twin-sky-orbit', 'high summer sun, low tier'):
        page.evaluate('(iso) => window.__twin.setClock(iso, {shadows: true})', SKY_ORBIT_CLOCK)
    for still, polar, tilt in poses:
        with _shot_stage(still, 'sky orbit pose, low tier'):
            stats = page.evaluate(SKY_ORBIT_POSE, dict(polar=polar, tilt=tilt))
        _sky_orbit_log(out, 'low', still, stats)


MOWING_CAMERA_SETTLE = """new Promise((resolve, reject) => {
  let last = '', still = 0, frames = 0;
  (function frame() {
    const now = window.__twin.camera.position.toArray().map(n => n.toFixed(4)).join();
    still = now === last ? still + 1 : 0; last = now;
    if (still >= 20) return resolve();
    if (++frames > 1800) return reject(new Error('mowing camera never settled'));
    requestAnimationFrame(frame);
  })();
})"""


# Stand in a room facing a lot point, wait until the frame settles, then count its cost.
FIRST_PERSON_POSE = """async ({room, at}) => {
  const v = window.__twin, FT = .3048, frame = () => new Promise(done => requestAnimationFrame(() => done()));
  if (room) {
    v.levels.go({building: 'synth-house', room}, {immediate: true});
    await frame();
    const eye = v.camera.position;
    v.levels.go({building: 'synth-house', room}, {immediate: true, face: [at[0] - eye.x / FT, at[1] + eye.z / FT]});
  } else v.levels.go({level: 'house'}, {immediate: true});
  await frame(); await frame();
  // render() holds while programs compile, so wait until the viewer reports idle
  // frames with a steady [programs, calls, triangles] signature before timing (as
  // _settle does). No compileAsync here: the probe counts the programs a pose needs.
  const r = v.renderer3;
  let busy = true;
  const off = v.onFrameTiming((now, state) => { busy = state.busy; });
  try {
    for (let last = '', stable = 0, i = 0; stable < 20; i++) {
      if (i > 1800) throw new Error('first person pose never settled');
      v.render(); await frame();
      const signature = [r.info.programs.length, r.info.render.calls, r.info.render.triangles].join(':');
      stable = signature === last && !busy && r.info.render.calls > 0 ? stable + 1 : 0;
      last = signature;
    }
  } finally { off(); }
  const gl = r.getContext(), pixel = new Uint8Array(4), times = [];
  for (let i = 0; i < 12; i++) { const t0 = performance.now(); v.render(); gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel); times.push(performance.now() - t0); }
  times.sort((a, b) => a - b);
  r.info.reset(); v.render();
  if (!r.info.render.calls) throw new Error('first person pose rendered no draws');
  const visible = [...document.querySelectorAll('[data-level-link]')].filter(b => !b.hidden).map(b => b.getAttribute('aria-label'));
  return {room, eyeFeet: v.camera.position.y / FT, fov: v.camera.fov, arrows: visible, calls: r.info.render.calls,
    triangles: r.info.render.triangles, programs: r.info.programs?.length || 0, medianMs: times[6]};
}"""


def _capture_first_person(page, save, goto_surface, out):
    rows = []
    for tier in ('high', 'low'):
        goto_surface(page, 'twin-first-person', f'house/twin?tier={tier}&test=1&panel=true&kiosk=true')
        with _shot_stage('twin-first-person', f'noon, {tier} tier'):
            page.evaluate('(iso) => window.__twin.setClock(iso, {shadows: true})', SKY_ORBIT_CLOCK)
        for still, room, at in (('twin-first-person-overview', None, None), *FIRST_PERSON_POSES):
            with _shot_stage(still, f'first person pose, {tier} tier'):
                stats = page.evaluate(FIRST_PERSON_POSE, dict(room=room, at=at))
            rows.append(dict(tier=tier, still=still, **stats))
            if tier == 'high':
                save(page, still, True)
    (Path(out) / 'twin-first-person.json').write_text(json.dumps(rows, indent=1), encoding='utf-8')


ROBOT_MOWER_COST = r"""async (hide) => {
  // One settled page: draws with the mower and dock hidden vs shown, and the
  // programs only their meshes use (a second page load never settled the same scene).
  const v = window.__twin, r = v.renderer3, ids = new Set(), kinds = ['mower', 'mower_dock'];
  for (const list of ['furniture', 'planting']) for (const o of v.plan?.site?.[list] || []) if (kinds.includes(o.object_kind)) ids.add(o.id);
  for (const b of v.plan?.buildings || []) for (const o of b.items || []) if (kinds.includes(o.object_kind)) ids.add(o.id);
  const roots = [], mine = o => { for (let p = o; p; p = p.parent) if (ids.has(p.userData.pieceId)) return true; return false; };
  v.scene.traverse(o => { if (ids.has(o.userData.pieceId) && !mine(o.parent)) roots.push(o); });
  const shown = roots.map(o => o.visible);
  if (hide) for (const o of roots) o.visible = false;
  const frame = () => new Promise(resolve => requestAnimationFrame(resolve));
  let busy = true;
  const off = v.onFrameTiming((_time, state) => { busy = state.busy; });
  try {
    // The twin streams LODs and lawn tiles for a while: hold ~3 s of identical frames.
    for (let last = '', stable = 0, i = 0; stable < 180; i++) {
      if (i > 5400) throw new Error('robot mower cost probe never settled');
      v.render(); await frame();
      const signature = [r.info.programs.length, r.info.render.calls, r.info.render.triangles].join(':');
      stable = signature === last && !busy && r.info.render.calls > 0 ? stable + 1 : 0;
      last = signature;
    }
    const users = new Map();
    v.scene.traverse(o => {
      if (!o.isMesh || !o.material) return;
      const own = mine(o);
      for (const m of [].concat(o.material)) {
        const program = r.properties.get(m).currentProgram;
        if (!program) continue;
        const use = users.get(program) || {mower: false, other: false};
        use[own ? 'mower' : 'other'] = true; users.set(program, use);
      }
    });
    return {calls: r.info.render.calls, triangles: r.info.render.triangles, programs: r.info.programs.length,
      mower_nodes: roots.length, mower_only_programs: [...users.values()].filter(u => u.mower && !u.other).length};
  } finally { roots.forEach((o, i) => { o.visible = shown[i]; }); off(); }
}"""


def _capture_robot_mower(page, save, goto_surface, out, iso):
    goto_surface(page, 'twin-robot-mower', 'house/twin?tier=high&test=1&panel=true&kiosk=true')
    cost = {}
    with _shot_stage('twin-robot-mower', 'mower and dock daylight cost and framing'):
        page.evaluate('(iso) => window.__twin.setClock(iso, {shadows: true})', iso)
        cost['default'] = page.evaluate(ROBOT_MOWER_COST, False)
        if cost['default'].get('mower_nodes', 0) < 2:
            raise RuntimeError('robot mower cost probe found no mower and dock nodes')
        cost['default_hidden'] = page.evaluate(ROBOT_MOWER_COST, True)
        page.evaluate('(pose) => {window.__twin.controls.minDistance=.2; window.__twin.setCameraState(pose);}', ROBOT_MOWER_CAMERA)
        cost['mower_shot'] = page.evaluate(ROBOT_MOWER_COST, False)
        cost['mower_shot_hidden'] = page.evaluate(ROBOT_MOWER_COST, True)
    (Path(out) / 'twin-robot-mower.json').write_text(json.dumps(cost, indent=2), encoding='utf-8')
    save(page, 'twin-robot-mower', True)


SOUND_RENDER = """() => {
  const v = window.__twin, r = v.renderer3;
  r.info.reset(); v.render();
  return {calls: r.info.render.calls, triangles: r.info.render.triangles, programs: r.info.programs.length};
}"""

SOUND_STATS = """(async () => {
  const v = window.__twin;
  let total = 0;
  for (let i = 0; i < 120; i++) {
    await new Promise(done => requestAnimationFrame(done));
    v.render(); total += v.sound.stats().mainMs;
  }
  const ctx = v.sound.context(), s = v.sound.stats();
  return v.soundCaptureStats = {stats: {...s, types: {...s.types}}, mainMs: total / 120, frames: 120,
    ctx: {state: ctx.state, baseLatency: ctx.baseLatency ?? null, outputLatency: ctx.outputLatency ?? null}};
})()"""


SOUND_CONTEXT_STATE = '() => window.__twin?.sound?.context()?.state'
SOUND_CONTEXT_RUNNING = "() => window.__twin?.sound?.context()?.state === 'running'"
SOUND_READY = '() => {const s = window.__twin?.sound?.stats(); return s?.enabled && s.voices >= 5 && s.types?.mower >= 1 && s.types?.fan >= 1;}'


class SoundGestureBlocked(RuntimeError):
    """Only a gesture that fails to run audio permits the autoplay fallback."""


def _capture_sound(page, save, goto_surface, out, autoplay='gesture'):
    # Both navigations start off; only the actual Playwright click enables sound.
    page.add_init_script("localStorage.setItem('chf.twin.sound', 'off');")
    measurements = {}
    for name, suffix in (('twin-sound', ''), ('twin-sound-wall', '&panel=true&kiosk=true')):
        goto_surface(page, name, 'house/twin?tier=high&test=1' + suffix)
        with _shot_stage(name, 'sound gesture and cost'):
            page.wait_for_function('() => !!window.__twin?.sound', timeout=READY_TIMEOUT)
            _settle(page, True)
            off = page.evaluate(SOUND_RENDER)
            page.locator('[data-mode="sound"]').click()
            try:
                page.wait_for_function(SOUND_CONTEXT_RUNNING, timeout=READY_TIMEOUT)
            except Exception:
                if page.evaluate(SOUND_CONTEXT_STATE) != 'running' and autoplay == 'gesture':
                    raise SoundGestureBlocked(f'{name}: sound context did not run after a real click') from None
                raise
            page.wait_for_function(SOUND_READY, timeout=READY_TIMEOUT)
            _ready_evaluate(page, SOUND_STATS)
            stats = page.evaluate('() => window.__twin.soundCaptureStats')
            on = page.evaluate(SOUND_RENDER)
            if off != on:
                raise RuntimeError(f'{name}: sound changed render counts: {off} -> {on}')
            stats['render'] = dict(off=off, on=on)
            stats['autoplay'] = autoplay
            measurements[name] = stats
        save(page, name, True)
    # Keep the main shot's diagnostics at the top level, with the wall check beside it.
    result = dict(measurements['twin-sound'], wall=measurements['twin-sound-wall'])
    (Path(out) / 'twin-sound.json').write_text(json.dumps(result, indent=2), encoding='utf-8')


ROOM_FIREPLACE_LAMP_SHOTS = ('twin-room-fireplace-lamp', 'twin-room-fireplace-lamp-close')

# The saved fixture must be new, on the projected front plane, and facing out.
# Source meshes and merged ranges both prove that its actual model has loaded.
ROOM_FIREPLACE_LAMP_READY = r"""() => {
  if (window.__demoFireplaceLampError) throw new Error(window.__demoFireplaceLampError);
  const v=window.__twin, d=window.__demoFireplaceLamp;
  if (!d) return false;
  const near=(a,b,epsilon=.001)=>a?.length===b.length && a.every((n,i)=>Math.abs(n-b[i])<epsilon);
  const f=v?.plan?.light_fixtures?.['light.demo_fireplace_lamp']?.find(f =>
    !d.before.includes(f.id) && f.shape==='model' && f.model==='house_sconce'
    && f.building==='synth-house' && f.ref==='floor' && f.level===d.level
    // Browser pointer coordinates can round to a pixel at the wide camera.
    && near(f.at,d.at,.05) && near(f.mount_normal,d.normal));
  if (!f || !window.__editor.editRefreshIdle()) return false;
  let loaded=false;
  v.scene.traverse(o => {
    if (!o.isMesh || !o.geometry?.attributes?.position?.count) return;
    if (o.userData.snapRanges?.some(r=>r.fixtureId===f.id)) loaded=true;
    for (let p=o;p;p=p.parent) if (p.userData.fixtureId===f.id && p.userData.kind==='light_fixture') loaded=true;
  });
  return loaded;
}"""


def _place_room_fireplace_lamp(editor, shot):
    """Exercise the real picker, pointer ray, surface() and add_light_fixture save."""
    import math
    with _shot_stage(shot, 'fireplace lamp: choose bundled wall model', timeout=READY_TIMEOUT):
        editor.evaluate("""() => {
          window.__demoFireplaceLampError=null;
          window.__twinEditor.fixtures.addLampModel('light.demo_fireplace_lamp')
            .catch(e=>{window.__demoFireplaceLampError=String(e);});
        }""")
        editor.locator('#cc-choice-options [data-prompt-choice="house_sconce"]').click(timeout=READY_TIMEOUT)
        editor.wait_for_function("() => window.__twinEditor.fixtures.active()", timeout=READY_TIMEOUT)
    with _shot_stage(shot, 'fireplace lamp: project breast front and click', timeout=READY_TIMEOUT):
        point = editor.evaluate("""async () => {
          const {roomFireplaceFrame}=await import('/static/twin/room_fireplaces.js');
          const {buildingBase}=await import('/static/twin/twin_ground.js');
          const v=window.__twin, b=v.plan.buildings.find(b=>b.id==='synth-house');
          const fp=b.fireplaces[0], frame=roomFireplaceFrame(b,fp);
          if (!frame) throw new Error('Demo fireplace has no wall frame');
          const front=frame.face.map((n,i)=>n+frame.inward[i]*frame.depth_ft);
          const z=frame.floor-frame.level.elevation+5, a=(b.rotation||0)*Math.PI/180;
          const turn=([x,y])=>[x*Math.cos(a)-y*Math.sin(a),x*Math.sin(a)+y*Math.cos(a)];
          const xy=turn(front).map((n,i)=>n+(b.position?.[i]||0)), normal=turn(frame.inward);
          window.__demoFireplaceLamp={
            before:(v.plan.light_fixtures?.['light.demo_fireplace_lamp']||[]).map(f=>f.id),
            at:[...xy,z], normal:[...normal,0], level:frame.level.id,
            target:[xy[0]*.3048,(buildingBase(v.plan,b)+frame.floor+5)*.3048,-xy[1]*.3048],
            out:[normal[0],0,-normal[1]]};
          // screenOfFloor projects the 3D point through the live __twin camera.
          return v.screenOfFloor(...front, b.id+':'+frame.level.id,z);
        }""")
        if not point or not all(isinstance(n, (int, float)) and math.isfinite(n) for n in point):
            raise RuntimeError('Fireplace lamp front did not project to a screen point')
        # Playwright sends real pointer down/up through the editor's canvas handlers.
        editor.mouse.click(*point)
    with _shot_stage(shot, 'fireplace lamp: wait for saved outward fixture and loaded model', timeout=READY_TIMEOUT):
        editor.wait_for_function(ROOM_FIREPLACE_LAMP_READY, timeout=READY_TIMEOUT)
        editor.evaluate('() => window.__twin.render()')


def _close_room_fireplace_lamp(editor):
    editor.evaluate("""() => {
      const v=window.__twin, d=window.__demoFireplaceLamp;
      v.controls.minDistance=.2;
      v.setCameraState({position:d.target.map((n,i)=>n+d.out[i]*4*.3048),target:d.target});v.render();
    }""")


def _still_names(shots):
    return [name for shot in shots for name in (('double-booked-phone', 'double-booked-dashboard') if shot == 'double-booked' else ('twin-bath-vanities', 'twin-bath-card', 'twin-bath-card-lights', 'twin-bath-card-lights-each') if shot == 'twin-bath-vanities' else ('twin-kitchen-fixtures', 'twin-kitchen-fixtures-card') if shot == 'twin-kitchen-fixtures' else ('twin-kitchen', 'twin-kitchen-card') if shot == 'twin-kitchen' else ('twin-island', 'twin-island-card') if shot == 'twin-island' else ('twin-built-ins', 'twin-built-ins-card', 'twin-built-ins-picker') if shot == 'twin-built-ins' else ('twin-room-fireplace', 'twin-room-fireplace-card') if shot == 'twin-room-fireplace' else
            ROOM_FIREPLACE_LAMP_SHOTS if shot == 'twin-room-fireplace-lamp' else
            PATH_WIDTH_STILLS if shot == 'path_widths' else
            ORTHO_VIEW_STILLS if shot == 'twin-ortho-views' else
            VIEW_MODE_STILLS if shot == 'twin-view-modes' else
            GIZMO_STILLS if shot == 'twin-gizmo' else
            LINE_CORNER_STILLS if shot == 'twin-line-corner' else
            TV_GLOW_STILLS if shot == 'twin-tv-glow' else
            ('twin-speaker-playing', 'twin-speaker-idle') if shot == 'twin-speaker' else
            BATH_VANITY_LIGHT_STILLS if shot == 'twin-bath-vanity-lights' else
            LIGHT_ON_MODEL_STILLS if shot == 'twin-light-on-model' else
            ALPHA_STONE_STILLS if shot == 'twin-alpha-stone' else
            (shot, shot + '-low') if shot in ('twin-bath-shower', 'twin-bath-shower-semi', 'twin-bath-tub') else
            EDITOR_LIGHT_PREVIEW_STILLS if shot == 'twin-editor-light-preview' else
            SHADE_MATCH_STILLS if shot == 'twin-shade-match' else
            SKY_ORBIT_STILLS if shot == 'twin-sky-orbit' else
            PLANT_SPECIES_STILLS if shot == 'twin-plant-species' else
            BED_MIX_STILLS if shot == 'twin-bed-mix' else
            FIRST_PERSON_STILLS if shot == 'twin-first-person' else
            ('twin-sound', 'twin-sound-wall') if shot == 'twin-sound' else
            ('study-test-eve', 'study-test-eve-school') if shot == 'study-test-eve' else
            ('study-standards', 'study-standards-unit') if shot == 'study-standards' else (shot,))]


def _clear_shots(out, shots):
    for name in _still_names(shots):
        (out / (name + '.png')).unlink(missing_ok=True)
        if name in FIRE_SHOTS:
            (out / (name + '.webm')).unlink(missing_ok=True)
    # Measurements belong to one run; a failed retry must not leave the last one.
    for shot in dict.fromkeys([*shots, *_still_names(shots)]):
        (out / (shot + '.json')).unlink(missing_ok=True)


def _publish_stills(stage, out, shots):
    """Cross-drive copy, then same-directory rename; never expose half a PNG."""
    pending = []
    try:
        for name in _still_names(shots):
            descriptor, filename = tempfile.mkstemp(prefix='.chauffeur-demo-', suffix='.tmp', dir=out)
            pending.append((Path(filename), out / (name + '.png')))
            os.close(descriptor)
            shutil.copyfile(stage / (name + '.png'), filename)
        for temporary, destination in pending:
            os.replace(temporary, destination)
        # A shot may leave measurements beside its stills (twin-shade-match).
        for shot in dict.fromkeys([*shots, *_still_names(shots)]):
            if (stage / (shot + '.json')).is_file():
                descriptor, filename = tempfile.mkstemp(prefix='.chauffeur-demo-', suffix='.tmp', dir=out)
                pending.append((Path(filename), out / (shot + '.json')))
                os.close(descriptor)
                shutil.copyfile(stage / (shot + '.json'), filename)
                os.replace(filename, out / (shot + '.json'))
            if shot in FIRE_SHOTS and (stage / (shot + '.webm')).is_file():
                descriptor, filename = tempfile.mkstemp(prefix='.chauffeur-demo-', suffix='.tmp', dir=out)
                pending.append((Path(filename), out / (shot + '.webm')))
                os.close(descriptor)
                shutil.copyfile(stage / (shot + '.webm'), filename)
                os.replace(filename, out / (shot + '.webm'))
    finally:
        for temporary, _destination in pending:
            temporary.unlink(missing_ok=True)


def _resume_worker(process):
    if os.name == 'nt':
        # Popen closes the primary thread handle. NtResumeProcess resumes that
        # suspended process only after AssignProcessToJobObject has succeeded.
        import ctypes
        from ctypes import wintypes as W
        resume = ctypes.WinDLL('ntdll').NtResumeProcess
        resume.argtypes, resume.restype = [W.HANDLE], W.LONG
        if resume(W.HANDLE(int(process._handle))) < 0:
            raise RuntimeError('could not resume isolated demo worker')


def _capture_staged(out, shots, timeout, worker_environment):
    with isolated_data() as data:
        stage = Path(tempfile.mkdtemp(prefix='chauffeur_demo_stills_'))
        command = (f'import sys; sys.path.insert(0, {str(ROOT)!r}); '
                   'from tools.demo_capture import _worker; '
                   'sys.stdin.read(1); _worker(sys.argv[1], sys.argv[2:])')
        process = None
        try:
            with process_tree() as assign:
                try:
                    process = subprocess.Popen([sys.executable, '-I', '-B', '-c', command, str(stage), *shots],
                        cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL, start_new_session=os.name != 'nt',
                        env=worker_environment(data), creationflags=0x4 if os.name == 'nt' else 0)
                    if assign:
                        assign(process)
                    _resume_worker(process)
                    # The interpreter itself cannot run until job assignment.
                    process.communicate(b'1', timeout=timeout)
                    if process.returncode:
                        error = Path(data) / 'capture-error.txt'
                        reason = error.read_text(encoding='utf-8') if error.exists() else 'capture worker failed'
                        raise RuntimeError(reason)
                finally:
                    if process is not None:
                        if os.name != 'nt':
                            try:
                                os.killpg(process.pid, signal.SIGKILL)
                            except ProcessLookupError:
                                pass
                        elif process.poll() is None:
                            process.kill()
            if any(not (stage / (name + '.png')).is_file() for name in _still_names(shots)):
                raise RuntimeError('capture worker did not produce every requested still')
            _publish_stills(stage, out, shots)
        except subprocess.TimeoutExpired:
            raise RuntimeError(f'capture exceeded {timeout} seconds') from None
        finally:
            try:
                if process is not None:
                    process.wait(timeout=5)
            finally:
                _remove_temp(stage)


def _ready_evaluate(page, expression, timeout=READY_TIMEOUT):
    """Bound promise-based readiness too; Page.evaluate has no timeout option."""
    # Coerce the resolved value to null so Playwright never serializes huge
    # objects like THREE.Scene (which renderer.compileAsync resolves to) over CDP.
    page.evaluate('''(timeout) => {
      let timer;
      return Promise.race([Promise.resolve(''' + expression + ''').then(() => null), new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error('readiness exceeded ' + timeout + ' ms')), timeout);
      })]).finally(() => clearTimeout(timer));
    }''', timeout)


def _settle(page, twin=False, dynamic_weather=False):
    _ready_evaluate(page, 'document.fonts.ready')
    if twin:
        # ready is false during scene builds and async surface compiles. Then
        # require stable program/draw counts across frames, not an arbitrary nap.
        # Live rain splashes cause small per-frame draw/triangle jitter, so
        # dynamic_weather allows a 2% relative tolerance on those counts while
        # keeping exact matching for programs and for all other shots.
        page.wait_for_function('window.__twin?.ready === true && window.__twin.stats().triangles > 0')
        if dynamic_weather:
            _ready_evaluate(page, """new Promise(resolve => {
              let last = null, stable = 0, started = performance.now();
              const close = (a, b) => Math.abs(a - b) <= Math.max(Math.abs(a), Math.abs(b)) * 0.02;
              function frame() {
                const v = window.__twin;
                const progs = v.renderer3.info.programs.length;
                const calls = v.renderer3.info.render.calls;
                const tris = v.renderer3.info.render.triangles;
                const same = !!last && v.ready && progs === last.progs
                  && close(calls, last.calls) && close(tris, last.tris);
                if (same) stable += 1;
                else { stable = v.ready ? 1 : 0; last = v.ready ? {progs, calls, tris} : null; }
                if (stable >= 20 && performance.now() - started >= 1800) resolve();
                else requestAnimationFrame(frame);
              }
              requestAnimationFrame(frame);
            })""")
        else:
            _ready_evaluate(page, """new Promise(resolve => {
              let last = '', stable = 0, started = performance.now();
              function frame() {
                const v = window.__twin;
                const signature = [v.ready, v.renderer3.info.programs.length,
                  v.renderer3.info.render.calls, v.renderer3.info.render.triangles].join(':');
                stable = signature === last && v.ready ? stable + 1 : 0;
                last = signature;
                if (stable >= 20 && performance.now() - started >= 1800) resolve();
                else requestAnimationFrame(frame);
              }
              requestAnimationFrame(frame);
            })""")
        _ready_evaluate(page, 'window.__twin.renderer3.compileAsync(window.__twin.scene, window.__twin.camera)')
    page.wait_for_function("""() => ![...document.querySelectorAll(
      '[aria-busy="true"], [role="progressbar"], .animate-spin')].some(e => e.getClientRects().length)""")
    page.evaluate('() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))')


DEMO_CONTENT = r"""({shot, markers}) => {
  const selector = shot === 'my-day' ? '.pwa-brief-day'
    : shot === 'plan' ? '.pwa-tl .pwa-ev' : '[x-data="homeBoard()"]';
  return [...document.querySelectorAll(selector)].some(el => el.getClientRects().length > 0
    && getComputedStyle(el).visibility !== 'hidden' && getComputedStyle(el).display !== 'none'
    && markers.some(marker => (el.innerText || '').includes(marker)));
}"""


def _assert_household(name, data):
    from tools.demo_isolation import assert_household
    from services import storage
    guard = data.get('_isolation')
    root = guard.data if guard is not None else os.environ['CHAUFFEUR_DATA_DIR']
    try:
        assert_household(storage, root)
    except RuntimeError as error:
        raise RuntimeError(f'{name}: {error}') from None


def _save_island_card(page, save):
    """The island card from Faces to Fit needs a taller frame than 900 px."""
    page.set_viewport_size(dict(width=1600, height=1200))
    try:
        page.evaluate("""() => {
          for (const id of ['piece-card', 'properties-content', 'dock-properties', 'editor-sidebar']) {
            const node = document.getElementById(id);
            if (node) node.scrollTop = 0;
          }
        }""")
        save(page, 'twin-island-card', True)
    finally:
        page.set_viewport_size(dict(width=1600, height=900))


def _save_still(page, name, out, data, twin=False, before_shot=None):
    with _shot_stage(name, 'scene' if twin else SURFACE_LABELS[name]):
        _settle(page, twin, dynamic_weather=(name == 'twin-eave-streams'))
        if before_shot is not None:
            before_shot()
        _assert_surface(page, name, final=True)
        _assert_household(name, data)
        if name in ('my-day', 'plan', 'wall-board'):
            markers = {event['title'] for event in data['schedule']['events']}
            if name == 'wall-board':
                markers.update(chore['title'] for chore in data['chores'])
                markers.add(data['shopping']['name'])
            if not page.evaluate(DEMO_CONTENT, dict(shot=name, markers=sorted(markers))):
                raise RuntimeError(f'{name}: no invented demo event or tile is visible')
        page.screenshot(path=str(out / (name + '.png')), full_page=False, animations='disabled')


def _restrict_browser(context, served, guard):
    from urllib.parse import urlparse
    def local(url, schemes):
        parsed = urlparse(url)
        return parsed.scheme in schemes and parsed.netloc == f'127.0.0.1:{served.port}'
    def request(route):
        guard.counts['browser.request'] += 1
        if local(route.request.url, ('http', 'https')):
            route.continue_()
        else:
            guard.blocked['browser.request'] += 1
            route.abort()
    def websocket(route):
        guard.counts['browser.websocket'] += 1
        if local(route.url, ('ws', 'wss')):
            route.connect_to_server()
        else:
            guard.blocked['browser.websocket'] += 1
            route.close()
    # Context routing also protects popups and child pages. Service workers
    # remain disabled by the existing context options.
    context.route('**/*', request)
    context.route_web_socket('**/*', websocket)


def _select_demo_post(page):
    _select_demo_porch_child(page, 'post:front-porch:0', 'post:front-porch:1')


def _select_demo_porch_stair(page):
    _select_demo_porch_child(page, 'pstair:front-porch:0')


def _select_demo_porch_child(page, piece_id, following_id=None):
    """Use Scene disclosures and selection, including its virtual-row mounting path."""
    def frames():
        _ready_evaluate(page, 'new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))')

    page.locator('#dock-tab-scene').click()
    host = page.locator('#scene-tree')

    def mount(row):
        if not row.count():
            host.get_by_role('treeitem').first.press('Home')
            for _ in range(160):
                frames()
                if row.count():
                    break
                box = host.bounding_box()
                if not box:
                    raise RuntimeError('Scene tree has no viewport')
                page.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
                page.mouse.wheel(0, max(36, box['height'] * .65))
        if row.count() != 1:
            raise RuntimeError('Scene row is missing or ambiguous')
        row.scroll_into_view_if_needed()
        return row

    for parent in (
        host.locator('[data-scene-id="synth-house"]'),
        host.locator('[data-floor="synth-house:L1"]').locator('..'),
        host.locator('[data-scene-id="front-porch"]'),
    ):
        disclosure = mount(parent).locator('[data-row-disclosure][aria-expanded="false"]')
        if disclosure.count():
            disclosure.click()
            frames()
    first = mount(host.locator(f'[data-scene-id="{piece_id}"]'))
    first.locator('[data-scene-select]').click()
    frames()
    if following_id:
        mount(host.locator(f'[data-scene-id="{following_id}"]'))
    page.wait_for_selector('#piece-card', state='visible')
    page.evaluate("""() => {
      document.getElementById('editor-sidebar').scrollTop = 0;
    }""")


def _show_demo_post_rows(page):
    # Selection can leave the rows under the pane's top edge; show
    # the patio and both posts the way a person would scroll to them.
    page.evaluate("""() => document.querySelector('[data-scene-id="post:front-porch:1"]')
      ?.scrollIntoView({ block: 'center', behavior: 'instant' })""")
    page.wait_for_function("""() => {
      const pane = document.getElementById('dock-pane-scene').getBoundingClientRect();
      return [0, 1].every(i => {
        const row = document.querySelector(`[data-scene-id="post:front-porch:${i}"]`);
        const rect = row?.getBoundingClientRect();
        return rect && rect.top >= pane.top && rect.bottom <= pane.bottom;
      });
    }""", timeout=READY_TIMEOUT)


LIBRARY_PARTS_FRAME = r"""() => {
  const parts = document.querySelector('[data-model-parts]');
  const heading = parts.querySelector('h3');
  // library-properties has no overflow rule: today this is the document.
  // Find the actual scrolling ancestor so the same hand-scroll works if a
  // containing panel supplies scrolling in a different shell.
  let scroller = parts.parentElement;
  while (scroller && scroller !== document.scrollingElement) {
    if (/(auto|scroll)/.test(getComputedStyle(scroller).overflowY)
        && scroller.scrollHeight > scroller.clientHeight) break;
    scroller = scroller.parentElement;
  }
  scroller ||= document.scrollingElement;
  const navBottom = document.getElementById('top-nav-bar')?.getBoundingClientRect().bottom || 0;
  const top = scroller === document.scrollingElement ? 0 : scroller.getBoundingClientRect().top;
  scroller.scrollTop += heading.getBoundingClientRect().top - Math.max(top, navBottom) - 16;
}"""


@contextmanager
def _demo_paid_key_scope():
    """Allow only the synthetic DEMO_PAID_KEY stored in isolated demo settings
    to satisfy boards.search_state's Paid-key check during board demo shots."""
    from services import model_pools
    from tools.demo_seed import DEMO_PAID_KEY
    original = model_pools.api_key_for_pool
    def demo_key_for_pool(pool_name, settings=None):
        if pool_name == 'pro' and (settings or {}).get('llm_gemini_paid_api_key') == DEMO_PAID_KEY:
            return DEMO_PAID_KEY
        return original(pool_name, settings)
    model_pools.api_key_for_pool = demo_key_for_pool
    try:
        yield
    finally:
        model_pools.api_key_for_pool = original


@contextmanager
def _open_browser(served, **kwargs):
    """Launch via served.browser, falling back to installed Chrome channel if bundled Chromium is missing."""
    inner = served.browser(**kwargs)
    try:
        page = inner.__enter__()
    except Exception as exc:
        if 'Executable' not in str(exc) and 'browser' not in str(exc).lower():
            raise
        from playwright.sync_api import sync_playwright
        page_kw = dict(kwargs)
        launch_args = page_kw.pop('launch_args', None)
        pw = sync_playwright().start()
        browser = None
        try:
            browser = pw.chromium.launch(channel='chrome', args=launch_args)
            yield browser.new_page(viewport={'width': 1400, 'height': 1000}, **page_kw)
        finally:
            if browser is not None:
                browser.close()
            pw.stop()
        return
    try:
        yield page
    finally:
        inner.__exit__(None, None, None)


def pull_argyle_reply(page, sample, *, force_reply=False):
    """Exercise ask/pull; eval replays bypass only the instant phrase matcher."""
    if force_reply:
        page.evaluate('''async (s) => {
            const match = window.pwaCardMatch;
            window.pwaCardMatch = () => null;
            try { await PwaHome.ask(s.prompt); }
            finally { window.pwaCardMatch = match; }
        }''', sample)
    else:
        page.evaluate('(s) => PwaHome.ask(s.prompt)', sample)
    page.evaluate('PwaHome.pull()')


@contextmanager
def argyle_reply(page, sample, *, no_map=False, start=True):
    """Page-owned demo DM and map routes, always removed after the shot."""
    from tools.demo_rich_art import rich_part_art
    routes = [
        ('**/api/argyle/route_map?*',
         (lambda r: r.fulfill(status=204, body='')) if no_map else
         (lambda r: r.fulfill(body=rich_part_art('map.svg'), content_type='image/svg+xml'))),
        ('**/api/channels/dm', lambda r: r.fulfill(json={'id': 'demo-phone-dm'})),
        ('**/api/channels/demo-phone-dm/messages?*', lambda r: r.fulfill(json=[sample['user'], sample['reply']])),
        ('**/api/channels/demo-phone-dm/messages', lambda r: r.fulfill(json=sample['user'])),
    ]
    try:
        for pattern, handler in routes:
            page.route(pattern, handler)
        if start:
            pull_argyle_reply(page, sample)
        yield
    finally:
        for pattern, handler in routes:
            page.unroute(pattern, handler)


def prepare(page, served, data, token, view='myday', member_id='avery', member_token=None, *, restrict=True, theme='light'):
    """Shared demo page clock, identity and browser isolation setup."""
    from datetime import datetime
    # Seed, browser and server share this aware morning in the demo household's
    # zone, even when the UTC date has already rolled over in the US evening.
    now = datetime.fromisoformat(data['capture_time'])
    values = dict(chauffeur_member_id='avery', chauffeur_member_token=token,
                  chauffeur_member_token_for='avery', chauffeur_admin_token=token,
                  chauffeur_admin_token_for='avery', chauffeur_driver_id='d0',
                  chauffeur_theme='light', chauffeur_myday_day_open='1')
    values['chauffeur.twin.modes.v2'] = json.dumps(['lights', 'climate', 'energy'])
    page.set_default_timeout(READY_TIMEOUT)
    page.set_default_navigation_timeout(READY_TIMEOUT)
    page.clock.set_fixed_time(now)
    settings = dict(values, chauffeur_view=view, chauffeur_theme=theme)
    if member_id != 'avery':
        tok = member_token or token
        settings['chauffeur_member_id'] = member_id
        settings['chauffeur_member_token'] = tok
        settings['chauffeur_member_token_for'] = member_id
        settings.pop('chauffeur_admin_token', None)
        settings.pop('chauffeur_admin_token_for', None)
        settings.pop('chauffeur_driver_id', None)
    page.add_init_script("""if (location.protocol.startsWith('http')) {
      const settings = """ + json.dumps(settings) + """;
      const panel = new URLSearchParams(location.search).get('panel') === 'true';
      if (panel) {
        for (const key of Object.keys(settings))
          if (/^chauffeur_(admin|member)_/.test(key)) localStorage.removeItem(key);
        localStorage.setItem('chauffeur_device_id', 'demo-panel');
        localStorage.setItem('chauffeur_device_token', """ + json.dumps(data['panel_token']) + """);
      } else {
        localStorage.removeItem('chauffeur_device_token');
        localStorage.removeItem('chauffeur_device_id');
        if (!('chauffeur_admin_token' in settings)) {
          localStorage.removeItem('chauffeur_admin_token');
          localStorage.removeItem('chauffeur_admin_token_for');
        }
      }
      for (const [key,value] of Object.entries(settings))
        if (!panel || !/^chauffeur_(admin|member)_/.test(key)) localStorage.setItem(key,value);
    }""")
    if restrict:
        _restrict_browser(page.context, served, data['_isolation'])



def navigate(page, served, name, path):
    from live_app import goto_retry
    timeout = TWIN_READY_TIMEOUT if name.startswith('twin-') else READY_TIMEOUT
    with _shot_stage(name, SURFACE_LABELS[name], timeout=timeout):
        goto_retry(page, served.url(path), timeout=timeout)
        if page.locator('#pin-modal-skip').is_visible():
            page.locator('#pin-modal-skip').click()
        _wait_surface(page, name)



def _capture_editor_light_preview(served, data, token, out, browser):
    """Night, two tiers, real card edits and undo, with per-still GPU/frame metrics.

    Fixtures currently have no authored colour field: the shared resolver uses
    the on entity's default colour. Exercise the spot cone through its real card
    instead of faking a blue state the preview contract explicitly excludes.
    """
    from tools.demo_seed import DEMO_LAMP_ENTITY, DEMO_TIMEZONE
    for tier in ('low', 'high'):
        with browser.new_context(viewport=dict(width=1600, height=900), device_scale_factor=1,
                                 reduced_motion='reduce', timezone_id=DEMO_TIMEZONE,
                                 service_workers='block') as context:
            page = context.new_page()
            prepare(page, served, data, token, theme='dark')
            navigate(page, served, 'twin-editor-light-preview', f'house/editor?tier={tier}&test=1')
            if page.locator('#editor-dialog #place-view').is_visible():
                page.locator('#place-close').click()
            page.evaluate("""() => {
              // setView cuts the roof away; showLevels alone leaves it over the room.
              const v=window.__twin;v.setView('synth-house:L1');v.showLevels(['synth-house:L1']);
              v.controls.minPolarAngle=0;v.controls.maxPolarAngle=Math.PI;
              v.controls.minDistance=.2;v.controls.maxDistance=1e6;
              v.setCameraState({position:[9.5,9,1],target:[3.8,.3,-4.4]});
              document.querySelector('#editor-view-menu').open=true;
            }""")
            page.locator('[data-editor-lighting="night"]').click()
            for state in ('off', 'all', 'spot-edit', 'undo'):
                if state == 'all':
                    page.evaluate("document.querySelector('[data-editor-preview-all]').click()")  # Night closes the view menu.
                elif state == 'spot-edit':
                    page.evaluate("document.querySelector('[data-editor-preview-all]').click()")
                    page.evaluate("""(entity) => {
                      const f=window.__twin.plan.light_fixtures[entity].find(f=>f.shape==='spot');
                      window.__twinEditor.fixtures.selectPick({kind:'light_fixture',entity_id:entity,fixtureId:f.id});
                    }""", DEMO_LAMP_ENTITY)
                    page.get_by_role('button', name='Preview light', exact=True).click()
                    field = page.get_by_role('spinbutton', name='Cone (degrees)', exact=True)
                    field.fill('30'); field.press('Tab')
                    page.wait_for_function("""(entity)=>window.__twin.plan.light_fixtures[entity].find(f=>f.shape==='spot').cone_deg===30""", arg=DEMO_LAMP_ENTITY)
                elif state == 'undo':
                    page.locator('#rail-undo').click()
                    page.wait_for_function("""(entity)=>window.__twin.plan.light_fixtures[entity].find(f=>f.shape==='spot').cone_deg===50""", arg=DEMO_LAMP_ENTITY)
                _ready_evaluate(page, 'window.__twin.lightPreview.whenReady()', timeout=MODEL_READY_TIMEOUT)
                metrics = page.evaluate("""async () => {
                  const v=window.__twin,r=v.renderer3,gl=r.getContext();
                  let last=-1,stable=0;
                  for(let i=0;i<240 && stable<12;i++) {
                    await new Promise(requestAnimationFrame);
                    const n=r.info.programs.length;stable=n===last?stable+1:0;last=n;
                  }
                  if(stable<12)throw Error('preview programs did not settle');
                  const frames=[];let previous=await new Promise(requestAnimationFrame);
                  for(let i=0;i<60;i++){const now=await new Promise(requestAnimationFrame);frames.push(now-previous);previous=now;}
                  frames.sort((a,b)=>a-b);
                  return {draws:r.info.render.calls,triangles:r.info.render.triangles,
                    programs:r.info.programs.length,max_texture_units:gl.getParameter(gl.MAX_TEXTURE_IMAGE_UNITS),
                    texture_units_note:'Fragment texture-unit limit; per-program use not exposed by renderer.',
                    frame_ms:(frames[29]+frames[30])/2,overflow:v.lightPreview.overflow()};
                }""")
                metrics['edit_note'] = 'Cone 50 to 30 degrees and undo; fixture colour is entity-owned, with no card colour field.'
                name = f'twin-editor-light-preview-{tier}-{state}'
                _save_still(page, name, out, data, True)
                (out / (name + '.json')).write_text(json.dumps(metrics, indent=2), encoding='utf-8')


def _capture_tv_glow(served, data, token, out, browser):
    """Same invented textured TV, five states, two views, before/after a bake."""
    import house_editor_model_harness as H
    from tools.demo_seed import DEMO_LAMP_ENTITY, DEMO_TIMEZONE
    fake = data['_fake']
    previous = {eid: copy.deepcopy(fake.states[eid]) for eid in ('light.demo_moonbeam', DEMO_LAMP_ENTITY)}
    options = dict(viewport=dict(width=1600, height=900), device_scale_factor=1,
                   reduced_motion='reduce', timezone_id=DEMO_TIMEZONE, service_workers='block')
    measures = {}
    try:
        fake.states['light.demo_moonbeam']['state'] = 'off'
        for phase in ('live', 'baked'):
            if phase == 'baked':
                with browser.new_context(**options) as context:
                    editor = context.new_page(); prepare(editor, served, data, token)
                    H.open_editor(editor, served, timeout=30000)
                    editor.wait_for_function("() => !!window.__twin?.bake", timeout=30000)
                    with _shot_stage('twin-tv-glow', 'TV area lighting bake', timeout=BAKE_TIMEOUT):
                        editor.get_by_role('button', name='Bake lighting', exact=True).click(timeout=READY_TIMEOUT)
                        editor.wait_for_function("(id)=>{const b=window.__twin?.bake;return b && !b.state().baking && b.fresh().includes(id);}", arg=DEMO_LAMP_ENTITY, timeout=BAKE_TIMEOUT)
            with browser.new_context(**options) as context:
                viewer = context.new_page(); prepare(viewer, served, data, token, 'family')
                navigate(viewer, served, 'twin-tv-glow', 'house/twin?tier=high&test=1&panel=true&kiosk=true')
                # The live layer mounts after the twin is ready.
                viewer.wait_for_function('() => !!window.__twin?.live?.setMode', timeout=READY_TIMEOUT)
                viewer.evaluate("""() => {
                  const v=window.__twin;v.levels.go({building:'synth-house',floor:'L1'},{immediate:true});
                  v.controls.minPolarAngle=0;v.controls.maxPolarAngle=Math.PI;v.controls.minDistance=.2;v.controls.maxDistance=1e6;
                  v.setNightBrightness(0,{persist:false});v.live.setMode('lights');
                }""")
                # First full compile of this room runs past the 12 s settle bound.
                _ready_evaluate(viewer, 'window.__twin.renderer3.compileAsync(window.__twin.scene, window.__twin.camera)',
                                timeout=MODEL_READY_TIMEOUT)
                for state, brightness, rgb in (('off', 0, [255,255,255]), ('on', 255, [255,255,255]),
                                               ('dim', 76, [255,255,255]), ('blue', 255, [40,80,255]), ('day', 255, [255,255,255])):
                    reading = fake.states[DEMO_LAMP_ENTITY]
                    reading['state'] = 'off' if state == 'off' else 'on'
                    reading['attributes'].update(brightness=brightness, rgb_color=rgb, color_mode='rgb')
                    viewer.evaluate("""async (state) => {
                      const v=window.__twin;v.setTime(state==='day'?'day':'night');await v.live.refresh(true);v.render();
                    }""", state)
                    if phase == 'baked':
                        viewer.wait_for_function('(id)=>(window.__twin.bake?.fresh() || []).includes(id)', arg=DEMO_LAMP_ENTITY, timeout=BAKE_TIMEOUT)
                        # No model bricks (the TV is not a light model): nothing to warm.
                        _ready_evaluate(viewer, 'window.__twin.bake.models?.warm()', timeout=MODEL_READY_TIMEOUT)
                    for frame, pose in (('room',dict(position=[5.5,2.5,-.5],target=[3.6576,1.4,-5.1])),
                                        ('close',dict(position=[3.9,1.65,-3.1],target=[3.6576,1.3644,-5.15]))):
                        name=f'twin-tv-glow-{phase}-{state}-{frame}'
                        viewer.evaluate('(pose)=>{window.__twin.setCameraState(pose);window.__twin.render();}', pose)
                        _save_still(viewer, name, out, data, True)
                        measures[name] = viewer.evaluate("""() => {
                          const v=window.__twin,materials=new Set();v.scene.traverse(o=>{for(const m of [].concat(o.material || []))if(m.userData.ownGlow)materials.add(m);});
                          return {stats:v.stats(),programs:v.renderer3.info.programs.length,ownGlow:[...materials].map(m=>({key:m.customProgramCacheKey(),intensity:m.emissiveIntensity,rgb:m.emissive.toArray(),emissiveMap:!!m.emissiveMap})),quads:v.scene.children.filter(o=>o.userData.fixtureGlow).length};
                        }""")
        (out / 'twin-tv-glow.json').write_text(json.dumps(measures, indent=2), encoding='utf-8')
    finally:
        fake.states.update(previous)

def _capture_light_on_model(served, data, token, out, browser):
    """Two real editor bakes, fresh viewers, and a measured host-follow check."""
    import math
    import house_editor_model_harness as H
    from tools.demo_seed import DEMO_LAMP_ENTITY, DEMO_MODEL_SPOT_ID, DEMO_TIMEZONE
    fake = data.get('_fake')
    states = {eid: fake.states[eid]['state'] for eid in ('light.demo_moonbeam', DEMO_LAMP_ENTITY)
              if fake and eid in fake.states}
    for eid, state in (('light.demo_moonbeam', 'off'), (DEMO_LAMP_ENTITY, 'on')):
        if eid in states:
            fake.states[eid]['state'] = state
    measures = dict(units='lot feet', fixture_id=DEMO_MODEL_SPOT_ID, move=light_on_model_move_op())
    options = dict(viewport=dict(width=1600, height=900), device_scale_factor=1,
                   reduced_motion='reduce', timezone_id=DEMO_TIMEZONE, service_workers='block')
    try:
        for moved in (False, True):
            name = 'twin-light-on-model-moved' if moved else 'twin-light-on-model'
            with browser.new_context(**options) as context:
                editor = context.new_page()
                prepare(editor, served, data, token)
                editor_timeout = max(READY_TIMEOUT, 30000)
                with _shot_stage(name, 'editor for model lighting bake', timeout=editor_timeout):
                    H.open_editor(editor, served, timeout=editor_timeout)
                    if moved:
                        editor.evaluate(LIGHT_ON_MODEL_EDIT, dict(op=light_on_model_move_op(), token=token))
                        # Reload from the API result's persisted round, rather than
                        # mutating window.__twin or baking the old editor plan.
                        H.open_editor(editor, served, timeout=editor_timeout)
                    editor.wait_for_function(
                        "() => !!(window.__twin?.bake && /^Lighting /.test(document.querySelector('#twin-bake-controls output')?.textContent || ''))",
                        timeout=editor_timeout)
                with _shot_stage(name, 'model lighting bake', timeout=BAKE_TIMEOUT):
                    editor.get_by_role('button', name='Bake lighting', exact=True).click(timeout=READY_TIMEOUT)
                    editor.wait_for_function("""(lamp) => {
                      const b = window.__twin?.bake, st = b?.state();
                      return !!st?.key && !st.baking && (b.fresh() || []).includes(lamp);
                    }""", arg=DEMO_LAMP_ENTITY, timeout=BAKE_TIMEOUT)
            with browser.new_context(**options) as context:
                viewer = context.new_page()
                prepare(viewer, served, data, token, 'family')
                navigate(viewer, served, name, 'house/twin?tier=high&test=1&panel=true&kiosk=true')
                poses = ((name, LIGHT_ON_MODEL_MOVED_CAMERA),) if moved else (
                    (name, LIGHT_ON_MODEL_CAMERA), ('twin-light-on-model-close', LIGHT_ON_MODEL_CLOSE_CAMERA))
                for still, pose in poses:
                    with _shot_stage(still, 'night model-mounted lights', timeout=BAKE_TIMEOUT):
                        viewer.evaluate("""(pose) => {
                          const v = window.__twin;
                          v.setTime('night');
                          v.setNightBrightness(0, {persist: false});
                          v.controls.minPolarAngle = 0;
                          v.controls.maxPolarAngle = Math.PI;
                          v.controls.minDistance = .2;
                          v.controls.maxDistance = 1e6;
                          v.setCameraState(pose);
                          v.render();
                        }""", pose)
                        viewer.wait_for_function(
                            """(lamp) => (window.__twin?.bake?.fresh?.() || []).includes(lamp)
                              && (window.__twin?.bake?.models?.stats?.()?.bricks || 0) >= 2""",
                            arg=DEMO_LAMP_ENTITY, timeout=BAKE_TIMEOUT)
                    with _shot_stage(still, 'model light warmup', timeout=MODEL_READY_TIMEOUT):
                        _ready_evaluate(viewer, 'window.__twin.bake.models.warm()', timeout=MODEL_READY_TIMEOUT)
                        viewer.evaluate('() => window.__twin.render()')
                    _save_still(viewer, still, out, data, True)
                position = viewer.evaluate(LIGHT_ON_MODEL_POSITION, dict(entity=DEMO_LAMP_ENTITY, id=DEMO_MODEL_SPOT_ID))
                measures['after' if moved else 'before'] = position
                if moved:
                    measures['expected'] = light_on_model_expected(measures['before'])
                    measures['error_ft'] = math.dist(position, measures['expected'])
                    if measures['error_ft'] > 1e-5:
                        raise RuntimeError('Model-mounted spot did not follow the host move and turn')
        (out / 'twin-light-on-model-moved.json').write_text(json.dumps(measures, indent=2), encoding='utf-8')
    finally:
        for eid, state in states.items():
            fake.states[eid]['state'] = state


def _capture_bath_vanity_lights(browser, setup_page, goto_surface, save):
    from tools.demo_seed import seed_bath_vanities
    for style,stills in [('sconces',BATH_VANITY_LIGHT_STILLS[:3]),('bar',BATH_VANITY_LIGHT_STILLS[3:5]),('pendants',BATH_VANITY_LIGHT_STILLS[5:])]:
        seed_bath_vanities(lights_style=style,publish=True)
        _capture_bath_lamp_style(browser,setup_page,goto_surface,save,style,stills)


def _capture_bath_lamp_style(browser, setup_page, goto_surface, save, style, stills):
    """Bake in an adult editor, then photograph the family viewer at night."""
    from tools.demo_seed import DEMO_TIMEZONE
    shot = 'twin-bath-vanity-lights'
    options = dict(viewport=dict(width=1600, height=900), device_scale_factor=1,
                   reduced_motion='reduce', timezone_id=DEMO_TIMEZONE, service_workers='block')
    with browser.new_context(**options) as context:
        editor = context.new_page()
        setup_page(editor)
        goto_surface(editor, 'twin-bath-mirror', 'house/editor?tier=high&test=1')
        def check_bake():
            state = editor.evaluate('() => window.__twin.bake.state()')
            if state.get('blocked') and not state.get('checking'):
                raise RuntimeError(f"{shot}: bake blocked: {state['blocked']}")
            if state.get('error'):
                raise RuntimeError(f"{shot}: bake error: {state['error']}")
        with _shot_stage(shot, 'bathroom lighting bake', timeout=BAKE_TIMEOUT):
            editor.wait_for_function("""() => {const b=window.__twin?.bake, s=b?.state?.();
              return (s?.blocked && !s.checking) || s?.error || (!!b && !s?.checking
                && /^Lighting /.test(document.querySelector('#twin-bake-controls output')?.textContent || ''));}""",
                timeout=TWIN_READY_TIMEOUT)
            check_bake()
            editor.get_by_role('button', name='Bake lighting', exact=True).click(timeout=READY_TIMEOUT)
            editor.wait_for_function("""() => {const b=window.__twin.bake, s=b.state();
              return (s?.blocked && !s.checking) || s?.error || (!!s?.key && !s.checking
                && !s.baking && b.fresh().includes('light.demo_bathroom_vanity'));}""", timeout=BAKE_TIMEOUT)
            check_bake()
    with browser.new_context(**options) as context:
        viewer = context.new_page()
        setup_page(viewer, 'family')
        goto_surface(viewer, shot, 'house/twin?tier=high&test=1&panel=true&kiosk=true')
        poses = (dict(position=[0.305,1.524,-0.844], target=[1.524,1.402,-2.957]),
                 dict(position=[0.60,1.6,-1.35], target=[1.524,1.4,-2.957]), BATH_VANITY_LIGHT_ROOM_CAMERA)
        for still, pose in zip(stills, poses):
            with _shot_stage(still, 'night vanity lights', timeout=BAKE_TIMEOUT):
                viewer.evaluate("""async ({pose}) => {
                  const v = window.__twin;
                  v.levels.go({building:'synth-house', floor:'L1'}, {immediate:true});
                  v.setTime('night');
                  v.setNightBrightness(0, {persist:false});
                  v.controls.minPolarAngle = 0;
                  v.controls.maxPolarAngle = Math.PI;
                  v.controls.minDistance = .2;
                  v.controls.maxDistance = 1e6;
                  v.setCameraState(pose);
                  await v.live.refresh(true);
                  v.render();
                }""", dict(pose=pose))
                viewer.wait_for_function("""(ids) => {
                  const v=window.__twin, b=v?.bake, s=b?.state?.();
                  return !!s?.key && !s.baking && b.fresh().includes('light.demo_bathroom_vanity')
                    && ids.every(id => v.live.lights().some(l => (l.fixture_id === id || l.fixture_id?.startsWith(id + '#')) && l.intensity > 0 && l.baked));
                }""", arg=BATH_VANITY_LIGHT_IDS[:1] if style=='bar' else BATH_VANITY_LIGHT_IDS, timeout=BAKE_TIMEOUT)
            with _shot_stage(still, 'fresh bathroom reflection after bake', timeout=BAKE_TIMEOUT):
                viewer.evaluate("""() => {const v=window.__twin;
                  window.__demoBathProbeAfter=v.reflectionInfo().probes.find(p=>p.id==='mirror:synth-house:rm1')?.captures ?? 0;
                  v.reflectionsChanged('bake');v.render();}""")
                viewer.wait_for_function('(spec) => (' + SURFACE_STATE + ')(spec).ready',
                                         arg=dict(shot=still, final=True), timeout=BAKE_TIMEOUT)
            save(viewer, still, True)


def _capture_grade_marks_close(page, save, goto_surface):
    """Closed-editor viewer: relief comes from grass and late-afternoon shading."""
    shot = 'twin-grade-marks-close'
    goto_surface(page, shot, 'house/twin?tier=high&test=1&panel=true&kiosk=true')
    with _shot_stage(shot, 'lawn relief framing'):
        page.evaluate("""({pose, clock}) => {
          const v = window.__twin;
          window.__twinEditor?.terrain?.cancel?.();
          const grade = document.getElementById('layer-grade');
          if (grade?.getAttribute('aria-pressed') === 'true') grade.click();
          v.setView('ext');
          v.controls.minDistance = .2;
          v.controls.maxPolarAngle = Math.PI;
          v.setTime('now'); v.setClock(clock);
          v.setCameraState(pose); v.render();
        }""", dict(pose=GRADE_MARKS_CLOSE_CAMERA, clock=GRADE_MARKS_CLOSE_CLOCK))
    save(page, shot, True)



def _capture_reference_slope(page, save, goto_surface, shot):
    """Two closed-editor views of the same invented backyard reference."""
    goto_surface(page, shot, 'house/twin?tier=high&test=1&panel=true&kiosk=true')
    pose = REFERENCE_SLOPE_CAMERA if shot == 'twin-reference-slope' else REFERENCE_SLOPE_OVERVIEW_CAMERA
    with _shot_stage(shot, 'reference slope framing'):
        page.evaluate("""({pose, clock}) => {
          const v = window.__twin;
          window.__twinEditor?.terrain?.cancel?.();
          const grade = document.getElementById('layer-grade');
          if (grade?.getAttribute('aria-pressed') === 'true') grade.click();
          v.setView('ext'); v.controls.minDistance = .2;
          v.controls.maxPolarAngle = Math.PI;
          v.setTime('now'); v.setClock(clock);
          v.setCameraState(pose); v.render();
        }""", dict(pose=pose, clock=REFERENCE_SLOPE_CLOCK))
    save(page, shot, True)


def _capture_twin_daylight(desktop, shots, save, goto_surface, out, now):
    # The shared twin page. Sky orbit runs last and loads its own page, since
    # it moves the clock, tier and camera, and eave streams leave rain behind.
    from datetime import timezone
    from tools.demo_seed import GUTTER_OUTLET_CAMERA
    if set(shots) & {'twin-overview', 'twin-gutters', 'twin-awning-garden', 'twin-eave-streams'}:
        name = next(n for n in ('twin-overview', 'twin-gutters', 'twin-awning-garden', 'twin-eave-streams') if n in shots)
        goto_surface(desktop, name, 'house/twin?tier=high&test=1&panel=true&kiosk=true')
        with _shot_stage(name, 'twin daylight'):
            desktop.evaluate('(iso) => window.__twin.setClock(iso, {shadows: true})', now.replace(hour=12, tzinfo=timezone.utc).isoformat())
        if 'twin-overview' in shots:
            with _shot_stage('twin-overview', 'overview framing'):
                desktop.evaluate('(pose) => window.__twin.setCameraState(pose)', OVERVIEW_CAMERA)
            save(desktop, 'twin-overview', True)
        if 'twin-gutters' in shots:
            with _shot_stage('twin-gutters', 'gutter framing'):
                _assert_surface(desktop, 'twin-gutters')
                desktop.evaluate(GUTTER_OUTLET_CAMERA, True)
            save(desktop, 'twin-gutters', True)
        if 'twin-awning-garden' in shots:
            with _shot_stage('twin-awning-garden', 'awning garden framing'):
                _assert_surface(desktop, 'twin-awning-garden')
                desktop.evaluate("""(pose) => {
                  const v = window.__twin;
                  v.levels.go({ level: 'house' }, { immediate: true });
                  v.controls.minDistance = 0.2;
                  v.controls.maxPolarAngle = Math.PI * 0.85;
                  v.setCameraState(pose);
                  v.render();
                }""", AWNING_GARDEN_CAMERA)
            save(desktop, 'twin-awning-garden', True)
        if 'twin-eave-streams' in shots:
            with _shot_stage('twin-eave-streams', 'heavy rain and eave streams'):
                desktop.evaluate("""async (pose) => {
                  const v = window.__twin;
                  const plan = structuredClone(v.plan);
                  for (const b of plan.buildings || []) {
                    for (const s of b.roof?.sections || []) delete s.gutters;
                    for (const r of b.roofs || []) for (const e of r.edges || []) delete e.gutter;
                    for (const p of b.porches || []) delete p.gutter;
                  }
                  await v.rebuild(plan);
                  v.levels.go({ level: 'house' }, { immediate: true });
                  v.setWeatherPreview('rain-stopping');
                  v.setCameraState(pose);
                  v.render();
                }""", EAVE_STREAMS_CAMERA)
                desktop.wait_for_function("""() => {
                  const v = window.__twin, w = v?.weather;
                  return w?.precip === 'rain' && w.rate >= 0.99 && w.wetness >= 0.99
                    && v.eaves?.group?.visible === true
                    && (v.eaves?.data?.instances?.length || 0) > 0
                    && (v.eaves?.data?.pours?.length || 0) === 0
                    && (v.eaves?.uniforms?.eaveFlow?.value || 0) >= 0.95;
                }""", timeout=READY_TIMEOUT)
            def align_eave_phase():
                desktop.evaluate("""async (targetS) => {
                  if (!window.__demoOrigPerfNow) window.__demoOrigPerfNow = performance.now.bind(performance);
                  const offset = targetS * 1000 - window.__demoOrigPerfNow();
                  performance.now = () => window.__demoOrigPerfNow() + offset;
                  window.__twin.render();
                  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
                }""", EAVE_STREAMS_TIME_S)
            try:
                save(desktop, 'twin-eave-streams', True, before_shot=align_eave_phase)
            finally:
                desktop.evaluate("""() => {
                  if (window.__demoOrigPerfNow) {
                    performance.now = window.__demoOrigPerfNow;
                    delete window.__demoOrigPerfNow;
                  }
                }""")
    if 'twin-grade-marks-close' in shots:
        _capture_grade_marks_close(desktop, save, goto_surface)
    for shot in REFERENCE_SLOPE_SHOTS:
        if shot in shots:
            _capture_reference_slope(desktop, save, goto_surface, shot)
    if 'twin-first-person' in shots:
        _capture_first_person(desktop, save, goto_surface, out)
    if 'twin-sky-orbit' in shots:
        _capture_sky_orbit(desktop, save, goto_surface, out)


def _capture_bake_runner(browser, served, setup_page, goto_surface, save):
    from tools.demo_seed import DEMO_BAKE_RUNNER_TOKEN, DEMO_TIMEZONE
    from urllib.parse import urlencode
    with browser.new_context(viewport=dict(width=1600, height=900), device_scale_factor=1,
            reduced_motion='reduce', timezone_id=DEMO_TIMEZONE, service_workers='block') as context:
        page = context.new_page()
        setup_page(page, 'family')
        response = context.request.post(served.url('api/house/bake-queue/launch-code'),
                                        headers={'X-Runner-Token': DEMO_BAKE_RUNNER_TOKEN})
        if not response.ok:
            raise RuntimeError(f'twin-bake-runner: launch code refused (HTTP {response.status})')
        query = urlencode({'runner': 'demo-pc', 'runner_code': response.json()['code']})
        goto_surface(page, 'twin-bake-runner', 'house/twin/bake-runner?' + query)
        save(page, 'twin-bake-runner')


def _capture_pages(served, data, token, out, shots):
    from datetime import datetime, timezone
    import house_editor_model_harness as H
    from live_app import goto_retry
    from tools.demo_seed import GUTTER_OUTLET_CAMERA, DEMO_TIMEZONE
    now = datetime.fromisoformat(data['capture_time'])

    def setup_page(page, view='myday', member_id='avery', member_token=None, *, restrict=True):
        prepare(page, served, data, token, view, member_id, member_token, restrict=restrict)

    def save(page, name, twin=False, before_shot=None):
        _save_still(page, name, out, data, twin, before_shot=before_shot)

    def goto_surface(page, name, path):
        navigate(page, served, name, path)

    launch_args = [*H.GPU_ARGS]
    with _open_browser(served, launch_args=launch_args, device_scale_factor=1,
                       reduced_motion='reduce', timezone_id=DEMO_TIMEZONE, service_workers='block') as desktop:
        desktop.set_viewport_size(dict(width=1600, height=900))
        if 'house-habits' in shots:
            setup_page(desktop, restrict=False)
            goto_surface(desktop, 'house-habits', 'work?tab=learned')
            desktop.locator('[data-check-id="demo-habit-quill"] [data-habit-always]').wait_for(state='visible')
            save(desktop, 'house-habits')
        if 'house-drives' in shots:
            setup_page(desktop, restrict=False)
            goto_surface(desktop, 'house-drives', 'work?tab=learned')
            desktop.locator('[data-check-id="demo-drive-quill"] [data-check-toggle]').click()
            desktop.locator('[data-check-id="demo-drive-quill"] [data-check-details]').wait_for(state='visible')
            save(desktop, 'house-drives')
        if 'house-learned' in shots:
            setup_page(desktop, restrict=False)
            goto_surface(desktop, 'house-learned', 'work?tab=learned')
            desktop.locator('[data-check-id="demo-watch-garage"] [data-check-toggle]').click()
            desktop.locator('[data-check-id="demo-watch-garage"] [data-check-details]').wait_for(state='visible')
            desktop.locator('[data-automatic-id="light.demo_driveway_spotlight"]').wait_for(state='attached')
            save(desktop, 'house-learned')
        if 'house-automatic' in shots:
            setup_page(desktop, restrict=False)
            goto_surface(desktop, 'house-automatic', 'work?tab=learned')
            desktop.locator('[data-automatic-id="light.demo_driveway_spotlight"]').scroll_into_view_if_needed()
            save(desktop, 'house-automatic')
        for name in FIRE_SHOTS:
            if name in shots:
                setup_page(desktop)
                _capture_fire(desktop, name, save, goto_surface, out, clip=data.get('clip', False))
        if 'twin-alpha-stone' in shots:
            setup_page(desktop)
            _capture_alpha_stone(desktop, save, goto_surface)
        for name in FIREPLACE_MODEL_SHOTS:
            if name in shots:
                setup_page(desktop)
                _capture_fireplace_model(desktop, name, save, goto_surface)
        if 'button-effects' in shots:
            from tools.demo_seed import button_effects_sample
            with desktop.context.browser.new_context(viewport=dict(width=360, height=844),
                    device_scale_factor=2, is_mobile=True, has_touch=True,
                    reduced_motion='reduce', timezone_id=DEMO_TIMEZONE, service_workers='block') as phone:
                page = phone.new_page()
                setup_page(page, view='family')
                goto_retry(page, served.url('app'))
                page.wait_for_function("() => !!window.Situations && !!document.querySelector('#pwa-home')")
                page.evaluate("""sample => {
                    const host = document.querySelector('#pwa-home');
                    host.replaceChildren(); host.style.display = 'block';
                    window.Situations.render(host, [sample], {canWrite:true, openChat:()=>{}});
                }""", button_effects_sample())
                save(page, 'button-effects')
        if 'double-booked' in shots:
            from tools.demo_seed import double_booked_schedule
            question_schedule = double_booked_schedule(data['schedule'])
            def question_route(route):
                route.fulfill(json=question_schedule)
            setup_page(desktop)
            desktop.route('**/api/schedule?*', question_route)
            goto_retry(desktop, served.url('dashboard_v2'))
            desktop.wait_for_function("() => typeof currentData !== 'undefined' && currentData?.double_bookings?.length")
            desktop.evaluate("() => openEventModal(currentData.double_bookings[0].options[0].event_id)")
            desktop.locator('#view-double-booking [data-db-key]').wait_for(state='visible')
            save(desktop, 'double-booked-dashboard')
            desktop.unroute('**/api/schedule?*', question_route)
            with desktop.context.browser.new_context(viewport=dict(width=390, height=844),
                    device_scale_factor=2, is_mobile=True, has_touch=True,
                    reduced_motion='reduce', timezone_id=DEMO_TIMEZONE, service_workers='block') as phone:
                page = phone.new_page()
                setup_page(page, view='family')
                page.route('**/api/schedule?*', question_route)
                goto_retry(page, served.url('app'))
                page.wait_for_function("() => typeof scheduleData !== 'undefined' && scheduleData?.double_bookings?.length")
                page.evaluate("() => { const o = scheduleData.double_bookings[0].options[0]; openEventModal(encodeURIComponent(JSON.stringify({id:o.event_id,title:o.title,timeStr:formatTime(o.start),location:o.location}))); }")
                page.locator('#em-double-booking [data-db-key]').wait_for(state='visible')
                save(page, 'double-booked-phone')
        if 'my-day' in shots:
            with desktop.context.browser.new_context(viewport=dict(width=390, height=844),
                    device_scale_factor=2, is_mobile=True, has_touch=True,
                    reduced_motion='reduce', timezone_id=DEMO_TIMEZONE, service_workers='block') as phone:
                page = phone.new_page()
                setup_page(page)
                goto_surface(page, 'my-day', 'app')
                save(page, 'my-day')
        if 'twin-speaker' in shots:
            from tools.demo_seed import set_demo_speaker
            setup_page(desktop)
            goto_surface(desktop, 'twin-speaker', 'house/twin?tier=high&test=1&panel=true&kiosk=true')
            with _shot_stage('twin-speaker', 'speaker playing and idle'):
                desktop.wait_for_function("() => !!window.__twin?.live?.markers().some(r => r.entity_id === 'media_player.demo_lounge')", timeout=READY_TIMEOUT)
                # Devices show only once their room is focused, and the porch step enters first
                # person facing the yard with the speaker's wall behind the camera. Step in facing
                # the speaker, then stand back in the front yard on that line (first person keeps
                # the position and re-aims each frame from the step's facing).
                stepped = desktop.evaluate("""(stand) => {
                  const v = window.__twin, ft = 0.3048;
                  v.live.setMode('all');
                  const marker = v.live.markers().find(r => r.entity_id === 'media_player.demo_lounge');
                  const face = [marker.at[0] - stand[0], marker.at[1] - stand[1]];
                  if (!v.levels?.go({building: marker.building, room: marker.room}, {immediate: true, face})) return false;
                  v.camera.position.set(stand[0] * ft, stand[2] * ft, -stand[1] * ft);
                  v.render();
                  return true;
                }""", SPEAKER_STANDPOINT)
                if not stepped:
                    raise RuntimeError("twin-speaker: the speaker's room could not be focused")
                for state in ('playing', 'idle'):
                    name = 'twin-speaker-' + state
                    set_demo_speaker(data['_fake'], state)
                    _ready_evaluate(desktop, 'window.__twin.live.refresh(true)')
                    desktop.wait_for_function(
                        '(shot) => (' + SURFACE_STATE + ')({shot, final:true}).ready',
                        arg=name, timeout=READY_TIMEOUT)
                    save(desktop, name, True)
        for camera_shot in ('twin-camera-live', 'twin-security-cameras'):
            if camera_shot not in shots:
                continue
            setup_page(desktop)
            goto_surface(desktop, camera_shot, 'house/twin?tier=high&test=1&panel=true&kiosk=true')
            with _shot_stage(camera_shot, 'live camera'):
                desktop.wait_for_function("() => !!window.__twin?.live?.markers().some(r => r.entity_id === 'camera.demo_porch')", timeout=READY_TIMEOUT)
                desktop.evaluate("""async (ring) => {
                  const live = window.__twin.live;
                  live.setMode(ring ? 'all' : 'security');
                  await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
                }""", camera_shot == 'twin-camera-live')
                if camera_shot == 'twin-camera-live':
                    for attempt in range(2):
                        desktop.evaluate("""() => {
                          const live = window.__twin.live;
                          const marker = live.markers().find(r => r.entity_id === 'camera.demo_porch');
                          // Use the room panel's device row, including its offered controls.
                          const row = live.devices(marker.area_id, marker).find(r => r.entity_id === marker.entity_id);
                          // The ring closes when its marker has no screen position: step into the porch first.
                          window.__twin.levels?.go({building: marker.building, room: marker.room});
                          live.openRing(row || marker);
                        }""")
                        try:
                            desktop.wait_for_selector('[data-ring]:not([hidden]) .twin-device-actions',
                                                      state='visible', timeout=READY_TIMEOUT)
                            break
                        except Exception:
                            if attempt:
                                raise
                desktop.wait_for_function(
                    '(shot) => (' + SURFACE_STATE + ')({shot, final:true}).ready',
                    arg=camera_shot, timeout=READY_TIMEOUT)
                save(desktop, camera_shot, True)
        SUGGESTION_SHOTS = ('argyle-home-offer', 'argyle-home-memory', 'argyle-home-celebration', 'argyle-home-followup')
        home_shots = [name for name in ('argyle-home', 'argyle-home-day', 'argyle-home-family-day', 'argyle-home-week', 'argyle-home-family-week', 'argyle-home-chores', 'argyle-home-drives', 'argyle-home-dinner', 'argyle-home-fun', 'argyle-home-project-board', 'argyle_home_built', 'argyle_home_offer', 'argyle-phone-action', 'argyle-home-mission-ask', 'argyle-home-board-ready', 'argyle-home-house-ask', *SUGGESTION_SHOTS, *RICH_PART_SHOTS) if name in shots]
        if home_shots:
            with desktop.context.browser.new_context(viewport=dict(width=390, height=844),
                    device_scale_factor=2, is_mobile=True, has_touch=True,
                    reduced_motion='reduce', timezone_id=DEMO_TIMEZONE, service_workers='block') as phone:
                page = phone.new_page()
                setup_page(page)
                goto_surface(page, 'my-day', 'app')
                page.locator('#pwa-identity').click()
                page.wait_for_selector('#pwa-profile [data-feature="argyle-home"]', state='visible', timeout=READY_TIMEOUT)
                page.locator('#pwa-profile [data-feature="argyle-home"]').click()
                _wait_surface(page, 'argyle-home')
                page.route('**/api/argyle/meal?*', lambda route: route.fulfill(json=data['argyle_home_meal']))
                if data.get('fun'):
                    page.route('**/api/fun*', lambda route: route.fulfill(json=data['fun']))
                for home_shot in home_shots:
                    if home_shot == 'argyle-home-house-ask':
                        house_page = phone.new_page()
                        try:
                            setup_page(house_page, restrict=False)
                            goto_surface(house_page, 'argyle-home-house-ask', 'app')
                            _wait_surface(house_page, home_shot)
                            save(house_page, home_shot)
                        finally:
                            house_page.close()
                        continue
                    if home_shot in SUGGESTION_SHOTS:
                        sample = data['argyle_suggestions'][home_shot]
                        quiet_morning = copy.deepcopy(data['schedule'])
                        quiet_morning['events'] = [e for e in quiet_morning['events'] if e.get('id') != 'demo-0-0']
                        quiet_morning.get('assignments', {}).pop('demo-0-0', None)
                        quiet_morning.get('initial_edges', {}).get('d0', {}).pop('demo-0-0', None)
                        quiet_morning.get('route_edges', {}).get('d0', {}).pop('demo-0-0', None)
                        sugg_page = phone.new_page()
                        try:
                            setup_page(sugg_page, restrict=False)
                            sugg_page.route('**/api/schedule*', lambda r: r.fulfill(json=quiet_morning))
                            sugg_page.route('**/api/me/argyle_home/open', lambda r: r.fulfill(json={
                                'cards': [], 'ready_boards': [], 'suggestion': sample['suggestion']}))
                            if sample.get('fun'):
                                sugg_page.route('**/api/fun*', lambda r: r.fulfill(json=sample['fun']))
                            if sample.get('image_svg'):
                                sugg_page.route('**/api/moments/demo-memory-1/media',
                                                lambda r: r.fulfill(body=sample['image_svg'], content_type='image/svg+xml'))
                            goto_surface(sugg_page, 'argyle-home', 'app')
                            _wait_surface(sugg_page, home_shot)
                            save(sugg_page, home_shot)
                        finally:
                            sugg_page.close()
                        continue
                    if home_shot in ('argyle-home-mission-ask', 'argyle-home-board-ready'):
                        sample = data['argyle_waiting'][home_shot]
                        waiting_page = phone.new_page()
                        try:
                            setup_page(waiting_page, restrict=False)
                            waiting_page.route('**/api/situations?*', lambda r: r.fulfill(json={'situations': sample['situations']}))
                            waiting_page.route('**/api/me/argyle_home/open', lambda r: r.fulfill(json={
                                'cards': [], 'ready_boards': sample['ready_boards']}))
                            goto_surface(waiting_page, 'argyle-home', 'app')
                            _wait_surface(waiting_page, home_shot)
                            save(waiting_page, home_shot)
                        finally:
                            waiting_page.close()
                        continue
                    if home_shot in RICH_PART_SHOTS:
                        sample = data['argyle_rich_parts'][home_shot]
                        from tools.demo_rich_art import rich_part_art
                        def rich_asset(route):
                            name = route.request.url.rsplit('/', 1)[-1]
                            if name not in ('dish.svg', 'board.svg', 'avatar.svg'):
                                return route.abort()
                            route.fulfill(body=rich_part_art(name), content_type='image/svg+xml')
                        # Each document owns its routes and image memory cache.
                        rich_page = phone.new_page()
                        try:
                            setup_page(rich_page, restrict=False)
                            rich_page.route('**/api/argyle/meal?*', lambda route: route.fulfill(json=data['argyle_home_meal']))
                            rich_page.route('https://demo.invalid/rich/*', rich_asset)
                            if sample.get('map_status') == 204:
                                rich_page.route('**/api/argyle/route_map?*', lambda r: r.fulfill(status=204, body=''))
                            else:
                                rich_page.route('**/api/argyle/route_map?*', lambda r: r.fulfill(
                                    body=rich_part_art('map.svg'), content_type='image/svg+xml'))
                            goto_surface(rich_page, 'argyle-home', 'app')
                            rich_page.evaluate('(s) => PwaHome.showBuiltCard(s.card, {prompt:s.prompt, beatText:s.beat})', sample)
                            _wait_surface(rich_page, home_shot)
                            rich_page.wait_for_function("Array.from(document.querySelectorAll('#pwa-home .ah-bc-media img')).every(img => img.complete)")
                            save(rich_page, home_shot)
                        finally:
                            rich_page.close()
                        continue
                    elif home_shot == 'argyle-phone-action':
                        sample = data['argyle-phone-action']
                        with argyle_reply(page, sample):
                            _wait_surface(page, home_shot)
                            save(page, home_shot)
                        continue
                    elif home_shot == 'argyle_home_built':
                        page.evaluate(
                            '(s) => { PwaHome.showBuiltCard(s.card, {prompt: s.prompt, beatText: s.beat});'
                            ' const bar = document.querySelector("#pwa-home .ah-chips");'
                            ' if (bar) bar.scrollLeft = bar.scrollWidth; }',
                            data['argyle_home_built'],
                        )
                        _wait_surface(page, home_shot)
                    elif home_shot == 'argyle_home_offer':
                        page.evaluate(
                            '(s) => PwaHome.showCard(s.card, s.params,'
                            ' {title: s.title, prompt: s.prompt, beatText: s.beat, offer: s.offer, messageId: s.message_id})',
                            data['argyle_home_offer'],
                        )
                        _wait_surface(page, home_shot)
                    elif home_shot == 'argyle-home-project-board':
                        page.evaluate('(card) => PwaHome.showCard(card.card, card.params)',
                                      data['argyle_project_card'])
                        _wait_surface(page, home_shot)
                    elif home_shot != 'argyle-home':
                        page.evaluate('(card) => PwaHome.showCard(card.card, card.params)',
                                      data['argyle_home_cards'][home_shot])
                        _wait_surface(page, home_shot)
                    save(page, home_shot)
                page.locator('#pwa-home .ah-avatar-btn').click()
                page.wait_for_selector('#pwa-profile [data-feature="argyle-home"]', state='visible', timeout=READY_TIMEOUT)
                page.locator('#pwa-profile [data-feature="argyle-home"]').click()
                page.wait_for_selector('#pwa-home', state='hidden', timeout=READY_TIMEOUT)
        if 'argyle-fun-screen' in shots or 'argyle-fun-settings' in shots:
            with desktop.context.browser.new_context(viewport=dict(width=390, height=844),
                    device_scale_factor=2, is_mobile=True, has_touch=True,
                    reduced_motion='reduce', timezone_id=DEMO_TIMEZONE, service_workers='block') as phone:
                page = phone.new_page()
                setup_page(page)
                if data.get('fun'):
                    page.route('**/api/fun*', lambda route: route.fulfill(json=data['fun']))
                goto_surface(page, 'my-day', 'app')
                page.locator('#tab-more').click()
                page.wait_for_selector('#pwa-feature-list [data-feature="fun"]', state='visible', timeout=READY_TIMEOUT)
                page.locator('#pwa-feature-list [data-feature="fun"]').click()
                if 'argyle-fun-screen' in shots:
                    _wait_surface(page, 'argyle-fun-screen')
                    save(page, 'argyle-fun-screen')
                if 'argyle-fun-settings' in shots:
                    _wait_surface(page, 'argyle-fun-settings')
                    page.locator('#pwa-fun-overlay [data-fun-section="settings"]').scroll_into_view_if_needed()
                    save(page, 'argyle-fun-settings')
        setup_page(desktop, 'family')
        if 'argyle-ideas-settings' in shots:
            goto_surface(desktop, 'argyle-ideas-settings', 'work?tab=mind#fun-offers')
            desktop.locator('#fun-offers').scroll_into_view_if_needed()
            save(desktop, 'argyle-ideas-settings')
        if 'twin-bake-runner' in shots:
            _capture_bake_runner(desktop.context.browser, served, setup_page, goto_surface, save)
        if 'config-argyle-look' in shots:
            goto_surface(desktop, 'config-argyle-look', 'people#argyle-look')
            desktop.locator('#argyle-look').scroll_into_view_if_needed()
            desktop.wait_for_function("document.querySelector('#argyle-look img')?.naturalWidth > 0", timeout=READY_TIMEOUT)
            save(desktop, 'config-argyle-look')
        if 'argyle-dressing-phone' in shots:
            with desktop.context.browser.new_context(viewport=dict(width=390, height=844),
                    device_scale_factor=2, is_mobile=True, has_touch=True,
                    reduced_motion='reduce', timezone_id=DEMO_TIMEZONE, service_workers='block') as phone:
                page = phone.new_page()
                setup_page(page)
                goto_surface(page, 'my-day', 'app')
                page.evaluate('() => window.pwaOpenArgyleEditor()')
                _wait_surface(page, 'argyle-dressing-phone')
                save(page, 'argyle-dressing-phone')
        if 'config-bake-runner' in shots:
            goto_surface(desktop, 'config-bake-runner', 'config#bake-runner')
            desktop.locator('#bake-runner summary').click()
            desktop.wait_for_function("() => [...document.querySelectorAll('#bake-runner span')].some(el => el.textContent === 'token set')", timeout=READY_TIMEOUT)
            desktop.locator('#bake-runner').scroll_into_view_if_needed()
            save(desktop, 'config-bake-runner')
        if 'usage-privacy' in shots:
            goto_surface(desktop, 'usage-privacy', 'settings#privacy')
            desktop.evaluate("localStorage.setItem('chauffeur_theme', 'dark'); document.documentElement.classList.add('dark')")
            toggle = desktop.locator('#privacy input[type="checkbox"]')
            toggle.uncheck()
            desktop.wait_for_function("document.querySelector('#privacy [role=status]').textContent === 'Saved'")
            if desktop.evaluate("fetch('api/settings/index?q=usage_log_enabled').then(r => r.json()).then(d => d.groups.flatMap(g => g.settings).find(s => s.key === 'usage_log_enabled').value)"):
                raise RuntimeError('usage privacy switch did not persist off')
            toggle.check()
            desktop.wait_for_function("document.querySelector('#privacy [role=status]').textContent === 'Saved' && !document.querySelector('#privacy input').disabled")
            save(desktop, 'usage-privacy')
        if 'plan' in shots:
            goto_surface(desktop, 'plan', 'app')
            save(desktop, 'plan')
        if 'wall-board' in shots:
            goto_surface(desktop, 'wall-board', 'home?panel=true&kiosk=true')
            save(desktop, 'wall-board')
        _capture_twin_daylight(desktop, shots, save, goto_surface, out, now)
        if 'twin-bath-vanity-lights' in shots:
            _capture_bath_vanity_lights(desktop.context.browser, setup_page, goto_surface, save)
        editor_shots = [name for name in ('twin-bath-vanities', 'twin-bath-mirror', 'twin-bath-model-mirror', 'twin-bath-wet', 'twin-bath-shower', 'twin-bath-shower-semi', 'twin-bath-tub', 'twin-publish-draft', 'twin-editor', 'twin-awning-editor', 'twin-awning-box-editor', 'twin-posts', 'twin-room-focus', 'twin-post-card', 'twin-pad-edge-focus', 'twin-sloped-pad', 'twin-house-pieces', 'twin-house-pieces-before', 'twin-grade-marks', 'twin-yard-look', 'twin-lawn-blades', 'twin-grass-distance', 'twin-water-drive', 'twin-garage-link', 'twin-flat-ceiling', 'twin-stairwell-ceiling', 'twin-dormer-interior', 'twin-stairs-stacked', 'twin-stairs-stacked-before', 'twin-stairs-railings', 'twin-stairs-railings-close', 'twin-stairs-railings-before', 'twin-stairs-landings', 'twin-stairs-landings-close', 'twin-stairs-landings-before', 'twin-porch-ends', 'path_widths', 'twin-porch-corners', 'twin-porch-stairs', 'twin-porch-screened', 'twin-porch-door', 'twin-porch-fireplace', 'twin-yard-fireplace', 'twin-room-fireplace', 'twin-room-fireplace-lamp', 'twin-room-fireplace-lamp-close', 'twin-kitchen', 'twin-kitchen-hood', 'twin-kitchen-appliances', 'twin-kitchen-panels', 'twin-kitchen-stacked-tall', 'twin-kitchen-models', 'twin-kitchen-oven-models', 'twin-kitchen-oven-models-close', 'twin-kitchen-appliance-models', 'twin-kitchen-appliance-models-close', 'twin-kitchen-end-pantry', 'twin-kitchen-fixtures', 'twin-island', 'twin-kitchen-table', 'twin-island-card', 'twin-built-ins', 'twin-mudroom', 'twin-laundry-single', 'twin-ortho-views', 'twin-scene-search', 'twin-view-modes', 'twin-gizmo', 'twin-slow-frame-guard') if name in shots]
        editor_shots.extend(name for name in PIECE_HOST_SHOTS + YARD_PIECE_HOST_SHOTS if name in shots)
        editor_shots.extend(name for name in WALL_FIT_SHOTS if name in shots)
        if 'twin-editor-pc-bake' in shots:
            editor_shots.append('twin-editor-pc-bake')
        if 'twin-low-model-status' in shots:
            editor_shots.append('twin-low-model-status')
        if 'twin-copy-on-low' in shots:
            editor_shots.append('twin-copy-on-low')
        if 'twin-shutters' in shots:
            editor_shots.append('twin-shutters')
        if 'twin-window-types' in shots:
            editor_shots.append('twin-window-types')
        if editor_shots or 'twin-downspout-hand' in shots:
            # The panel shell latches its flags in session storage. Keep the
            # editor's adult session separate while reusing the same browser
            # and one editor page across the read-only piece shots,
            # resetting selection, camera, level, time and scroll before each.
            browser = desktop.context.browser
            first_editor_shot = editor_shots[0] if editor_shots else 'twin-downspout-hand'
            editor_viewport = dict(width=1280, height=800) if editor_shots == ['twin-gizmo'] else dict(width=1600, height=900)
            if editor_shots == ['twin-low-model-status']:
                editor_viewport = dict(width=390, height=844)
            with browser.new_context(viewport=editor_viewport,
                    device_scale_factor=1, reduced_motion='reduce', timezone_id=DEMO_TIMEZONE,
                    service_workers='block') as editor_context:
                editor = editor_context.new_page()
                setup_page(editor)
                if 'twin-editor-pc-bake' in editor_shots:
                    editor.route('**/api/house/bake-queue', lambda route: route.fulfill(json=data['editor_pc_bake']))
                if 'twin-low-model-status' in editor_shots:
                    editor.route('**/api/house/looks/*.glb', lambda route: route.fulfill(status=503)
                                 if route.request.method == 'PUT' else route.continue_())
                noon = now.replace(hour=12, tzinfo=timezone.utc).isoformat()
                with _shot_stage(first_editor_shot, 'editor', timeout=TWIN_READY_TIMEOUT):
                    H.open_editor(editor, served, timeout=TWIN_READY_TIMEOUT)  # cold start on an empty profile
                    _wait_surface(editor, first_editor_shot)
                    baseline = editor.evaluate("""() => {
                      const v = window.__twin;
                      return {
                        camera: v.cameraState(),
                        level: v.levels?.snapshot ? v.levels.snapshot() : null,
                        time: v.state?.time ?? null,
                      };
                    }""")
                if any(name in editor_shots for name in ('twin-bath-mirror', 'twin-bath-model-mirror', 'twin-bath-vanities', 'twin-bath-wet', 'twin-bath-shower', 'twin-bath-shower-semi', 'twin-bath-tub')):
                    def check_bake_state():
                        bake_state = editor.evaluate('() => window.__twin.bake.state()')
                        if bake_state.get('blocked') and not bake_state.get('checking'):
                            raise RuntimeError(f"{first_editor_shot}: bake blocked: {bake_state['blocked']}")
                        if bake_state.get('error'):
                            raise RuntimeError(f"{first_editor_shot}: bake error: {bake_state['error']}")

                    # Both stills share this bake; allow --timeout 240 for bake + fresh probe.
                    with _shot_stage(first_editor_shot, 'bathroom lighting bake', timeout=BAKE_TIMEOUT):
                        with _shot_stage(first_editor_shot, 'bathroom lighting strip', timeout=TWIN_READY_TIMEOUT):
                            editor.wait_for_function(
                                """() => {const b=window.__twin?.bake, s=b?.state?.();
                                  return (s?.blocked && !s.checking) || s?.error || (!!b && !s?.checking && /^Lighting /.test(document.querySelector('#twin-bake-controls output')?.textContent || ''));}""",
                                timeout=TWIN_READY_TIMEOUT)
                        check_bake_state()
                        editor.get_by_role('button', name='Bake lighting', exact=True).click(timeout=READY_TIMEOUT)
                        editor.wait_for_function(
                            """() => {const b=window.__twin.bake, s=b.state();
                              return (s?.blocked && !s.checking) || s?.error || (!!s?.key && !s.checking && !s.baking && b.fresh().includes('light.demo_bathroom_vanity'));}""",
                            timeout=BAKE_TIMEOUT)
                        check_bake_state()
                for shot in editor_shots:
                    with _shot_stage(shot, 'editor', timeout=READY_TIMEOUT):
                        if shot in ('twin-yard-look', 'twin-lawn-blades', 'twin-grass-distance'):
                            editor.set_viewport_size(dict(width=1600, height=2600))
                        editor.evaluate("""({baseline, noon}) => {
                          window.__demoSlowFrameGuard?.dispose(); delete window.__demoSlowFrameGuard;
                          window.__twinEditor?.selectionStore?.clear?.();
                          window.__twinEditor?.terrain?.cancel?.();
                          const v = window.__twin;
                          if (baseline.level && v.levels?.go) {
                            const target = { level: baseline.level.level };
                            if (baseline.level.building) target.building = baseline.level.building;
                            if (baseline.level.floor) target.floor = baseline.level.floor;
                            if (baseline.level.room) target.room = baseline.level.room;
                            v.levels.go(target, { immediate: true });
                          }
                          if (baseline.time !== null && v.setTime) v.setTime(baseline.time);
                          v.setClock(noon);
                          v.setPerspective(); v.setCameraState(baseline.camera);
                          const search = document.getElementById('scene-search-input');
                          if (search?.value) { search.value = ''; search.dispatchEvent(new Event('input', {bubbles:true})); }
                          for (const id of ['piece-card', 'properties-content', 'dock-properties', 'editor-sidebar', 'scene-tree', 'dock-pane-scene']) {
                            const node = document.getElementById(id);
                            if (node) node.scrollTop = 0;
                          }
                        }""", dict(baseline=baseline, noon=noon))
                        editor.wait_for_function(
                            "() => !window.__editor?.selected?.() && !window.__twinEditor?.selection?.()?.room",
                            timeout=READY_TIMEOUT)
                        if shot in ('twin-yard-look', 'twin-lawn-blades', 'twin-grass-distance'):
                            editor.locator('#properties-house-materials').click(timeout=READY_TIMEOUT)
                            # Each card can be taller than Properties: reveal them
                            # separately, then leave Lawn look's top in the shot.
                            for part in ('lawn', 'water'):
                                card = editor.locator(f'#properties-content #house-materials [data-yard-look="{part}"]')
                                card.wait_for(state='visible', timeout=READY_TIMEOUT)
                                card.scroll_into_view_if_needed(timeout=READY_TIMEOUT)
                            editor.evaluate("""() => {
                              const lawn = document.querySelector('#house-materials [data-yard-look="lawn"]');
                              const properties = document.querySelector('#editor-sidebar');
                              properties.scrollTop += lawn.getBoundingClientRect().top - properties.getBoundingClientRect().top - properties.clientTop - 8;
                            }""")
                        elif shot == 'twin-publish-draft':
                            editor.wait_for_function("() => document.querySelector('.editor-publish')?.textContent.includes('Draft not live')", timeout=READY_TIMEOUT)
                        elif shot == 'twin-copy-on-low':
                            editor.evaluate("() => window.__twinEditor.selectionStore.set([{pieceId:'demo-low-bench',kind:'furniture'}])")
                            low = editor.locator('#piece-card [data-copy-on-low]')
                            low.locator('summary').click(timeout=TWIN_READY_TIMEOUT)
                            low.locator('[data-look-field="texture_density"]').scroll_into_view_if_needed()
                        elif shot == 'twin-low-model-status':
                            editor.locator('.editor-low-models summary').click(timeout=TWIN_READY_TIMEOUT)
                        elif shot == 'twin-slow-frame-guard':
                            editor.evaluate("""async sample => {
                              const {mountSlowFrameGuard} = await import('/static/twin/editor/slow_frame_guard.js');
                              const v = window.__twin, measured = Object.create(v);
                              let frame;
                              measured.onFrameTiming = fn => { frame = fn; return () => { frame = null; }; };
                              measured.grassStats = () => sample.grass;
                              measured.stats = () => sample.stats;
                              window.__demoSlowFrameGuard = mountSlowFrameGuard({view: measured, getPlan: () => v.plan,
                                op: operation => window.__twinEditor.op(operation), canEdit: () => true,
                                openLawnCard: () => {
                                  document.getElementById('properties-house-materials').click();
                                  document.querySelector('#house-materials [data-yard-look="lawn"]')?.scrollIntoView({block:'nearest'});
                                }});
                              for (let now = 0; now <= 3000; now += sample.frame_ms) frame(now, {busy:false,visible:true});
                            }""", data['slow_frame_guard'])
                        elif shot == 'twin-grade-marks':
                            editor.evaluate("""pose => {
                              const v = window.__twin;
                              window.__twinEditor.terrain.choose('grade_marks', 'demo-grade-line', { point: 1 });
                              const grade = document.getElementById('layer-grade');
                              if (grade.getAttribute('aria-pressed') !== 'true') grade.click();
                              v.setCameraState(pose);
                              v.render();
                            }""", GRADE_MARKS_CAMERA)
                            editor.wait_for_selector('#terrain-card details[data-mark-point="1"][open]', state='visible', timeout=READY_TIMEOUT)
                        elif shot == 'twin-shutters':
                            editor.evaluate("""async () => {
                              const v = window.__twin;
                              v.setView('ext');
                              window.__twinEditor.selectionStore.set([{kind:'opening',buildingId:'pieces-house',pieceId:'shutters-window-0'}]);
                              v.setCameraState({position:[6,3,12],target:[6,1.3,0]});
                              for(let n=0;n<20;n++){v.render();await new Promise(requestAnimationFrame);}
                            }""")
                        elif shot == 'twin-window-types':
                            editor.evaluate("""async () => {
                              const v = window.__twin;
                              v.setView('ext');
                              window.__twinEditor.selectionStore.set([{kind:'opening',buildingId:'pieces-house',pieceId:'pieces-window-0'}]);
                              v.setCameraState({position:[6,3,9],target:[6,1.3,0]});
                              for(let n=0;n<20;n++){v.render();await new Promise(requestAnimationFrame);}
                            }""")
                        elif shot in ('twin-house-pieces', 'twin-house-pieces-before'):
                            stats = editor.evaluate("""async () => {
                              const v = window.__twin;
                              v.setView('ext');
                              v.setCameraState({position:[22,15,23], target:[6,3,-4]});
                              for(let n=0;n<20;n++){v.render();await new Promise(requestAnimationFrame);}
                              return {programs:v.renderer3.info.programs.length,
                                calls:v.renderer3.info.render.calls,triangles:v.renderer3.info.render.triangles};
                            }""")
                            (out / f'{shot}.json').write_text(json.dumps(stats, indent=2), encoding='utf-8')
                        elif shot == 'twin-sloped-pad':
                            editor.evaluate("""() => {
                              const v = window.__twin;
                              window.__twinEditor.terrain.choose('terraces', 'demo-sloped-pad', { corner: 2 });
                              v.setCameraState({position:[2, 4, 8], target:[-2.4, .8, 3]});
                              v.render();
                            }""")
                            editor.wait_for_selector('#terrain-card details[data-corner="2"][open]', state='visible', timeout=READY_TIMEOUT)
                        elif shot == 'twin-pad-edge-focus':
                            editor.evaluate("""() => {
                              const v = window.__twin;
                              window.__twinEditor.terrain.choose('terraces', 'demo-edge-pad', { edge: 1 });
                              v.setCameraState({position:[2, 4, 8], target:[-2.4, .8, 3]});
                              v.render();
                            }""")
                            editor.wait_for_selector('#terrain-card details[data-edge="1"][open]', state='visible', timeout=READY_TIMEOUT)
                        elif shot.startswith('twin-stairs-railings'):
                            editor.evaluate("""(close) => {
                              const v = window.__twin, FT = .3048;
                              window.__editor.clickPiece('demo-stack-1', 'synth-house');
                              // Look in through the open front wall, in plan feet: from above the upper floor,
                              // or close on the foot of the flight where the wall stops and the balustrade starts.
                              const a = v.worldBox('demo-stack-1', 'synth-house');
                              const c = [0, 1, 2].map(i => (a.min[i] + a.max[i]) / 2);
                              const world = p => [p[0] * FT, p[2] * FT, -p[1] * FT];
                              v.setCameraState(close
                                ? {position: world([c[0] - 3, c[1] - 17, c[2] + 1]), target: world([c[0] - 3, c[1], c[2] - 1])}
                                : {position: world([c[0] + 6, c[1] - 22, c[2] + 12]), target: world([c[0], c[1], c[2] + 2])});
                              v.render();
                            }""", shot.endswith('-close'))
                            editor.locator('#piece-card').wait_for(state='visible', timeout=READY_TIMEOUT)
                        elif shot in WALL_FIT_SHOTS:
                            editor.evaluate("""(shot) => {
                              const up = shot.endsWith('-up');
                              const v = window.__twin, FT = .3048;
                              window.__editor.clickPiece('demo-wall-fit', 'synth-house');
                              // Anchor to the stair's plan-feet worldBox and lift OrbitControls' default
                              // 0.49*PI polar cap so ground-floor cameras can actually look up at the ceiling.
                              const a = v.worldBox('demo-wall-fit', 'synth-house');
                              const cx = (a.min[0] + a.max[0]) / 2, frontY = a.min[1], backY = a.max[1], z0 = a.min[2];
                              const world = p => [p[0] * FT, p[2] * FT, -p[1] * FT];
                              v.controls.maxPolarAngle = Math.PI;
                              if (shot === 'twin-stairs-auto') {
                                v.showLevels(null);
                                v.setCameraState({
                                  position: world([a.min[0] - 4, (frontY + backY) / 2, z0 + 4.2]),
                                  target: world([cx + 4, (frontY + backY) / 2, z0 + 7]),
                                });
                              } else if (up) {
                                // Ground floor eye height looking up-right into the trimmed ceiling and
                                // upper-floor opening, clearing the front balustrade to show both the
                                // back-wall trim and the front cut edge crossing the Hall line.
                                v.showLevels(null);
                                v.setCameraState({
                                  position: world([a.min[0] - 0.5, frontY - 1.2, z0 + 5.2]),
                                  target: world([cx + 2.5, backY - 1.9, z0 + 9.8]),
                                });
                              } else {
                                // Stand at the top landing looking down-left along the back wall with L2 faint,
                                // so the back-wall handrail crossing the 9-to-10 ft floor band is unobstructed.
                                const keys = Object.keys(v.groups.levels);
                                v.showLevels(keys, {faint: keys.filter(k => k.endsWith('L2'))});
                                v.setCameraState({
                                  position: world([a.max[0] + 2.4, frontY + 0.4, z0 + 13.4]),
                                  target: world([cx + 1.2, backY - 0.5, z0 + 9.8]),
                                });
                              }
                              v.render();
                            }""", shot)
                            editor.locator('#piece-card').wait_for(state='visible', timeout=READY_TIMEOUT)
                        elif shot == 'twin-dormer-interior':
                            editor.evaluate("""() => {
                              const v = window.__twin, FT = .3048;
                              window.__editor.clickPiece('demo-dormer-room', 'synth-house');
                              const world = p => [p[0] * FT, p[2] * FT, -p[1] * FT];
                              v.setCameraState({position: world([9, 11, 6]), target: world([9, 2, 14])});
                              v.render();
                            }""")
                            editor.locator('#piece-card').wait_for(state='visible', timeout=READY_TIMEOUT)
                        elif shot.startswith('twin-stairs-landings'):
                            editor.evaluate("""(shot) => {
                              const v = window.__twin, FT = .3048;
                              const before = shot.endsWith('-before'), close = shot.endsWith('-close');
                              window.__editor.clickPiece(before ? 'demo-straight' : 'demo-u', 'synth-house');
                              // Look down through the open front wall, in plan feet: both stairs and their
                              // landings, or close on the U's half landing and well.
                              const world = p => [p[0] * FT, p[2] * FT, -p[1] * FT];
                              // Fade the upper floor so the landings under it read from above.
                              const keys = Object.keys(v.groups.levels);
                              v.showLevels(keys, {faint: keys.filter(k => k.endsWith('L2'))});
                              v.setCameraState(close
                                ? {position: world([29, -6, 15]), target: world([23, 6, 4])}
                                : {position: world([15, -17, 25]), target: world([15, 7, 3])});
                              v.render();
                            }""", shot)
                            editor.locator('#piece-card').wait_for(state='visible', timeout=READY_TIMEOUT)
                        elif shot.startswith('twin-stairs-stacked'):
                            editor.evaluate("""() => {
                              const v = window.__twin, FT = .3048;
                              window.__editor.clickPiece('demo-stack-2', 'synth-house');
                              // Frame both flights through the open front wall, in plan feet.
                              const a = v.worldBox('demo-stack-1', 'synth-house'), b = v.worldBox('demo-stack-2', 'synth-house');
                              const c = [0, 1, 2].map(i => (Math.min(a.min[i], b.min[i]) + Math.max(a.max[i], b.max[i])) / 2);
                              const world = p => [p[0] * FT, p[2] * FT, -p[1] * FT];
                              v.setCameraState({position: world([c[0] + 10, c[1] - 30, c[2] + 6]), target: world(c)});
                              v.render();
                            }""")
                            editor.locator('#piece-card').wait_for(state='visible', timeout=READY_TIMEOUT)
                        elif shot == 'twin-stairwell-ceiling':
                            editor.evaluate("() => window.__editor.clickPiece('demo-stairwell', 'synth-house')")
                            ceiling = editor.get_by_label('Ceiling', exact=True)
                            ceiling.wait_for(state='visible', timeout=READY_TIMEOUT)
                            ceiling.scroll_into_view_if_needed()
                            assert ceiling.input_value() == 'sloped', 'Demo stair has a sloped ceiling'
                        elif shot == 'twin-porch-door':
                            editor.evaluate("""() => {
                              const v=window.__twin;v.setView('ext');
                              window.__editor.clickPiece('pdoor:front-porch:0','synth-house');
                              v.setCameraState({position:[11,6,9],target:[4.3,2.2,1]});v.render();
                            }""")
                            editor.get_by_label('Height (in)', exact=True).wait_for(state='visible', timeout=READY_TIMEOUT)
                        elif shot in ('twin-bath-mirror', 'twin-bath-model-mirror'):
                            editor.evaluate("""() => {
                              const v=window.__twin;v.setView('synth-house:L1');
                              // West of the north-wall mirror, eye 5 ft, 8 ft back,
                              // 30 degrees off normal; tower stays beside it.
                              v.setCameraState({position:[0.305,1.524,-0.844],target:[1.524,1.402,-2.957]});v.render();
                            }""")
                        elif shot == 'twin-bath-wet':
                            editor.evaluate("""() => {
                              const v=window.__twin;v.setView('synth-house:L1');
                              v.setCameraState({position:[2.9,2.1,-1.7],target:[0.55,1.15,-1.5]});v.render();
                            }""")
                        elif shot == 'twin-bath-tub':
                            editor.evaluate("""() => {
                              const v=window.__twin;v.setView('synth-house:L1');
                              v.setCameraState({position:[7.2,1.85,-2.9],target:[5.9,0.35,-0.95]});v.render();
                            }""")
                        elif shot == 'twin-bath-shower':
                            editor.evaluate("""() => {
                              const v=window.__twin;v.setView('synth-house:L1');
                              // From the room's south-west, through the framed door at the back bench,
                              // ceiling rain, left handheld and back head (semi has its own shot).
                              v.setCameraState({position:[5.2,1.85,-0.4],target:[6.55,1.3,-2.85]});v.render();
                            }""")
                        elif shot == 'twin-bath-shower-semi':
                            editor.evaluate("""() => {
                              const v=window.__twin;v.setView('synth-house:L1');
                              // Face the semi opening: header, fixed-panel channel and
                              // the metal-trimmed wall edge; the side bottom channel may crop.
                              v.setCameraState({position:[4.663,1.600,-0.457],target:[4.98,1.40,-2.44]});v.render();
                            }""")
                        elif shot == 'twin-bath-vanities':
                            editor.evaluate("""() => {
                              const v=window.__twin;v.setView('synth-house:L1');
                              v.setCameraState({position:[-0.46,3.66,0.46],target:[2.13,0.91,-2.13]});v.render();
                            }""")
                        elif shot == 'twin-kitchen-hood':
                            editor.evaluate("""() => {
                              const v=window.__twin;v.setView('synth-house:L1');
                              v.setCameraState({position:[6.95,1.88,-5.40],target:[10.90,1.88,-5.22]});v.render();
                            }""")
                        elif shot in ('twin-kitchen-appliances', 'twin-kitchen-panels', 'twin-kitchen-stacked-tall'):
                            editor.evaluate("""() => {
                              const v=window.__twin;v.setView('synth-house:L1');
                              v.setCameraState({position:[5.8,2.1,-2.6],target:[5.8,1.35,-6.45]});v.render();
                            }""")
                            if shot == 'twin-kitchen-stacked-tall':
                                # Plan (17.5, 5) ft looks north to (17.5, 21.75) ft, inside rm1, so the Glass lower base at the right end is in frame.
                                editor.evaluate("() => {const v=window.__twin;v.setCameraState({position:[5.334,1.9,-1.524],target:[5.334,1.9,-6.6294]});v.render();}")
                            if shot == 'twin-kitchen-panels':
                                editor.evaluate("() => window.__editor.clickPiece('run:0','synth-house')")
                                editor.get_by_label('Element 2 side panels', exact=True).wait_for(state='visible', timeout=READY_TIMEOUT)
                        elif shot == 'twin-kitchen-end-pantry':
                            editor.evaluate("() => {const v=window.__twin;v.setView('synth-house:L1');v.setCameraState({position:[3.2,2.5,-2.6],target:[6.2,1.4,-5.4]});v.render();}")
                        elif shot == 'twin-kitchen-models':
                            editor.evaluate("""() => {
                              const v=window.__twin;v.setView('synth-house:L1');
                              v.setCameraState({position:[5.49,1.9,-3.9],target:[5.49,1.4,-6.6]});v.render();
                            }""")
                        elif shot in ('twin-kitchen-oven-models', 'twin-kitchen-oven-models-close'):
                            editor.evaluate('''pose => {
                              const v=window.__twin;v.setView('synth-house:L1');
                              v.setCameraState(pose);v.render();
                            }''', KITCHEN_OVEN_MODEL_CAMERAS[shot])
                        elif shot in ('twin-kitchen-appliance-models', 'twin-kitchen-appliance-models-close'):
                            editor.evaluate('''pose => {
                              const v=window.__twin;v.setView('synth-house:L1');
                              v.setCameraState(pose);v.render();
                            }''', KITCHEN_APPLIANCE_MODEL_CAMERAS[shot])
                        elif shot in ('twin-kitchen', 'twin-kitchen-fixtures'):
                            editor.evaluate("""() => {
                              const v=window.__twin;v.setView('synth-house:L1');
                              v.setCameraState({position:[5.49,1.68,-2.44],target:[9.45,1.22,-5.49]});v.render();
                            }""")
                        elif shot == 'twin-kitchen-table':
                            editor.evaluate("""() => {
                              const v=window.__twin;v.setView('synth-house:L1');
                              v.setCameraState({position:[5.6,3.1,-1.0],target:[9.7,0.5,-5.1]});v.render();
                            }""")
                        elif shot in ('twin-island', 'twin-island-card'):
                            editor.evaluate("""() => {
                              const v=window.__twin;v.setView('synth-house:L1');
                              v.setCameraState({position:[1.6,2.3,-0.45],target:[5.0,0.6,-3.2]});v.render();
                            }""")
                            if shot == 'twin-island-card':
                                editor.evaluate("() => window.__editor.clickPiece('run:3','synth-house')")
                                editor.get_by_label('Faces', exact=True).wait_for(state='visible', timeout=READY_TIMEOUT)
                        elif shot == 'twin-built-ins':
                            editor.evaluate("""() => {
                              const v=window.__twin;v.setView('synth-house:L1');
                              v.setCameraState({position:[4.0,1.55,-0.9],target:[5.49,1.4,-6.55]});v.render();
                            }""")
                        elif shot in ('twin-mudroom', 'twin-laundry-single'):
                            editor.evaluate("""() => {
                              const v=window.__twin;v.setView('synth-house:L1');
                              v.setCameraState({position:[2.35,1.42,-2.9],target:[1.52,1.12,-6.55]});v.render();
                            }""")
                        elif shot == 'twin-yard-fireplace':
                            editor.evaluate("""() => {
                              const v=window.__twin;v.setView('ext');
                              // East of the patio, inside the lot, looking west at the
                              // east-facing firebox: the morning sun stays behind the
                              // camera, the house sits off to the side, and the full
                              // chimney fills about half the 38 degree frame.
                              v.setCameraState({position:[18.593,1.6,7.315],target:[9.144,1.9,6.096]});v.render();
                            }""")
                        elif shot == 'twin-piece-hosts':
                            editor.evaluate("""() => {
                              const v=window.__twin;v.setView('synth-house:L1');
                              v.setCameraState({position:[5.5,1.8,-2.4],target:[5.5,1.65,-6.5]});v.render();
                            }""")
                        elif shot == 'twin-yard-piece-hosts':
                            editor.evaluate("""() => {
                              const v=window.__twin;v.setView('ext');
                              v.setCameraState({position:[14,2.4,3],target:[11,1.4,6.8]});v.render();
                            }""")
                        elif shot == 'twin-piece-hosts-porch':
                            from tools.demo_seed import piece_hosts_porch_camera
                            editor.evaluate("""pose => {
                              const v=window.__twin;v.setView('ext');
                              v.setCameraState(pose);v.render();
                            }""", piece_hosts_porch_camera())
                        elif shot == 'twin-room-fireplace':
                            editor.evaluate("""() => {
                              const v=window.__twin;v.setView('synth-house:L1');
                              // Standing inside the room, 5.77 m from the breast:
                              // the 38 degree view includes hearth, ceiling and surrounding wall.
                              v.setCameraState({position:[4.3,1.62,-0.3],target:[5.6,1.5,-6.0]});v.render();
                            }""")
                        elif shot in ROOM_FIREPLACE_LAMP_SHOTS:
                            editor.evaluate("""() => {
                              const v=window.__twin;v.setView('synth-house:L1');
                              v.setCameraState({position:[4.3,1.62,-0.3],target:[5.6,1.5,-6.0]});v.render();
                            }""")
                            _place_room_fireplace_lamp(editor, shot)
                            if shot.endswith('-close'):
                                _close_room_fireplace_lamp(editor)
                        elif shot == 'twin-porch-fireplace':
                            editor.evaluate("""() => {
                              const v=window.__twin;v.setView('ext');
                              window.__editor.clickPiece('pfire:front-porch:0','synth-house');
                              v.setCameraState({position:[11,6,9],target:[4.3,2.2,1]});v.render();
                            }""")
                            editor.get_by_label('Placement', exact=True).wait_for(state='visible', timeout=READY_TIMEOUT)
                        elif shot == 'twin-porch-screened':
                            editor.evaluate("""() => {
                              const v = window.__twin;
                              v.setView('ext'); window.__editor.clickPiece('front-porch', 'synth-house');
                              v.setCameraState({position:[11, 6, 9], target:[4.3, 2.2, 1]}); v.render();
                            }""")
                            lower = editor.get_by_label('Lower', exact=True)
                            lower.wait_for(state='visible', timeout=READY_TIMEOUT)
                            lower.scroll_into_view_if_needed()
                            assert lower.input_value() == 'pickets', 'Demo screened porch has pickets below'
                        elif shot == 'twin-porch-ends':
                            editor.evaluate("() => { window.__twin.setView('ext'); window.__editor.clickPiece('r2', 'synth-house'); window.__twin.setCameraState({position:[11, 6, 9], target:[4.3, 2.5, 1]}); }")
                            end = editor.get_by_label('Front end fill', exact=True)
                            end.wait_for(state='visible', timeout=READY_TIMEOUT)
                            end.scroll_into_view_if_needed()
                            assert end.input_value() == 'pent', 'Demo porch end has a roof across'
                        elif shot == 'twin-flat-ceiling':
                            editor.evaluate("() => window.__editor.clickPiece('rm1', 'synth-house')")
                            ceiling = editor.get_by_label('Flat ceiling', exact=True)
                            ceiling.wait_for(state='visible', timeout=READY_TIMEOUT)
                            ceiling.scroll_into_view_if_needed()
                            assert not ceiling.is_checked(), 'Demo room has its flat ceiling turned off'
                        elif shot == 'path_widths':
                            # Like twin-pad-edge-focus: the editor has no view.levels.
                            editor.evaluate("""() => {
                              const v = window.__twin;
                              v.setView('ext');
                              window.__editor.clickPiece('demo-driveway-widths', null);
                              v.setCameraState({position:[3, 10, 14], target:[-3.048, 0, 3.6576]});
                              v.render();
                            }""")
                            editor.wait_for_selector('.editor-handle-path_width', state='visible', timeout=READY_TIMEOUT)
                            editor.locator('#piece-card [aria-label="Point 3 (ft)"]').scroll_into_view_if_needed()
                        elif shot == 'twin-water-drive':
                            editor.evaluate("""() => {
                              const v = window.__twin;
                              v.setView('ext');
                              window.__editor.clickPiece(v.plan.site.pool.id, null);
                            }""")
                            editor.locator('#piece-card details').filter(has=editor.get_by_text('Water drive', exact=True)).evaluate('(e) => e.open = true')
                            editor.locator('#piece-card [aria-label="Sensor"]').scroll_into_view_if_needed()
                        elif shot == 'twin-garage-link':
                            editor.evaluate("() => window.__editor.clickPiece('door1', 'synth-house')")
                            editor.wait_for_selector('#piece-card [aria-label="Open/closed from"]', state='visible', timeout=READY_TIMEOUT)
                            editor.wait_for_function("""() => document.querySelector('#piece-card [aria-live="polite"]')?.textContent
                              === 'Follows Demo garage sensor (picked here) · Closed'""", timeout=READY_TIMEOUT)
                            editor.locator('#piece-card [aria-label="Home Assistant"]').scroll_into_view_if_needed()
                        elif shot == 'twin-scene-search':
                            editor.locator('#dock-tab-scene').click(timeout=READY_TIMEOUT)
                            editor.locator('#scene-search-input').fill('post', timeout=READY_TIMEOUT)
                            editor.locator('#scene-tree [aria-label="Post 2"]').scroll_into_view_if_needed(timeout=READY_TIMEOUT)
                            editor.wait_for_function("""() => {
                              const tree = document.getElementById('scene-tree');
                              const rows = [...tree.querySelectorAll('[data-scene-id]:not([data-scene-context])')];
                              const bounds = tree.getBoundingClientRect(), pane = document.getElementById('dock-pane-scene').getBoundingClientRect();
                              const bar = document.getElementById('scene-search').getBoundingClientRect();
                              return ['Post 1', 'Post 2'].every(name => rows.some(row => {
                                const rect = row.getBoundingClientRect();
                                return row.getAttribute('aria-label') === name && rect.top >= Math.max(bounds.top, pane.top, bar.bottom)
                                  && rect.bottom <= Math.min(bounds.bottom, pane.bottom);
                              })) && !document.getElementById('scene-search-all').hidden;
                            }""", timeout=READY_TIMEOUT)
                        elif shot == 'twin-ortho-views':
                            editor.evaluate("() => { window.__twin.setView('ext'); window.__twin.setOrtho('front'); }")
                            editor.locator('#editor-view-menu').evaluate('(node) => node.open = true')
                        elif shot == 'twin-view-modes':
                            editor.evaluate("""(pose) => {
                              const v = window.__twin;
                              v.setView('ext');
                              v.setViewMode('lit');
                              v.setCameraState(pose);
                              v.render();
                            }""", OVERVIEW_CAMERA)
                            editor.locator('#editor-view-menu').evaluate('(node) => node.open = true')
                        elif shot == 'twin-gizmo':
                            from tools.demo_seed import DEMO_AREA_FIXTURE_ID, DEMO_LAMP_ENTITY, DEMO_SCONCE_FIXTURE_ID
                            editor.evaluate("""(baseline) => {
                              const v = window.__twin;
                              v.setView('ext');
                              if (v.gameView()) document.querySelector('[data-editor-game-view]')?.click();
                              v.setPerspective();
                              if (baseline?.camera) v.setCameraState(baseline.camera);
                              document.getElementById('rail-select')?.click();
                              if (document.getElementById('rail-space')?.getAttribute('aria-pressed') === 'true')
                                document.getElementById('rail-space').click();
                              window.__twinEditor.selectionStore.clear();
                              v.render();
                            }""", baseline)
                            save(editor, 'twin-gizmo-overview', True)
                            base_pose = baseline.get('camera') if isinstance(baseline, dict) else None
                            import math
                            bench_yaw_rad = math.radians(25.0)
                            bench_local_x = [math.cos(bench_yaw_rad), math.sin(bench_yaw_rad), 0.0]
                            bench_local_y = [-math.sin(bench_yaw_rad), math.cos(bench_yaw_rad), 0.0]
                            gizmo_stages = (
                                ('twin-gizmo-building-move', dict(
                                    view='ext', ortho=None, game=False, tool='move', space='world',
                                    pose=base_pose,
                                    ref=dict(kind='building', pieceId='synth-house', buildingId='synth-house'),
                                )),
                                ('twin-gizmo-lamp-rotate', dict(
                                    view='synth-house:L1', ortho=None, game=False, tool='rotate', space='local',
                                    pose=GIZMO_LAMP_CAMERA,
                                    ref=dict(kind='light_fixture', pieceId=DEMO_SCONCE_FIXTURE_ID,
                                             entity_id=DEMO_LAMP_ENTITY, buildingId='synth-house', level='L1'),
                                )),
                                ('twin-gizmo-area-rotate', dict(
                                    view='synth-house:L1', ortho=None, game=False, tool='rotate', space='world',
                                    pose=GIZMO_AREA_CAMERA,
                                    ref=dict(kind='light_fixture', pieceId=DEMO_AREA_FIXTURE_ID,
                                             entity_id='light.demo_moonbeam', buildingId='synth-house', level='L1'),
                                )),
                                ('twin-gizmo-item-scale', dict(
                                    view='synth-house:L1', ortho=None, game=False, tool='scale', space='world',
                                    pose=GIZMO_ITEM_CAMERA,
                                    ref=dict(kind='item', pieceId='demo-sofa', buildingId='synth-house', level='L1'),
                                )),
                                ('twin-gizmo-top-move', dict(
                                    view='ext', ortho='top', game=False, tool='move', space='world',
                                    pose=None,
                                    ref=dict(kind='building', pieceId='synth-house', buildingId='synth-house'),
                                )),
                                ('twin-gizmo-game', dict(
                                    view='ext', ortho=None, game=True, tool='move', space='world',
                                    pose=base_pose,
                                    ref=dict(kind='building', pieceId='synth-house', buildingId='synth-house'),
                                )),
                                ('twin-gizmo-yard-tilt-rotate', dict(
                                    view='ext', ortho=None, game=False, tool='rotate', space='local',
                                    pose=GIZMO_YARD_BENCH_CAMERA,
                                    ref=dict(kind='furniture', pieceId='demo-yard-bench', buildingId=None),
                                )),
                                ('twin-gizmo-yard-tilted', dict(
                                    view='ext', ortho=None, game=False, tool='rotate', space='local',
                                    pose=GIZMO_YARD_BENCH_CAMERA,
                                    ref=dict(kind='furniture', pieceId='demo-yard-bench', buildingId=None),
                                    tilts=[
                                        dict(rotate=dict(axis='y', deg=12.0, about=bench_local_y)),
                                        dict(rotate=dict(axis='x', deg=20.0, about=bench_local_x)),
                                    ],
                                )),
                                ('twin-gizmo-yard-tilted-scale', dict(
                                    view='ext', ortho=None, game=False, tool='scale', space='world',
                                    pose=GIZMO_YARD_BENCH_CAMERA,
                                    ref=dict(kind='furniture', pieceId='demo-yard-bench', buildingId=None),
                                )),
                                ('twin-gizmo-plant-tilted', dict(
                                    view='ext', ortho=None, game=False, tool='rotate', space='world',
                                    pose=GIZMO_PLANT_CAMERA,
                                    ref=dict(kind='planting', pieceId='demo-yard-oak', buildingId=None),
                                    tilts=[
                                        dict(rotate=dict(axis='x', deg=15.0, about=[1.0, 0.0, 0.0])),
                                    ],
                                )),
                                ('twin-gizmo-hosted-rotate', dict(
                                    view='synth-house:L1', ortho=None, game=False, tool='rotate', space='world',
                                    pose=GIZMO_ITEM_CAMERA,
                                    ref=dict(kind='item', pieceId='demo-sofa', buildingId='synth-house', level='L1'),
                                )),
                                ('twin-gizmo-tilt-overview', dict(
                                    view='ext', ortho=None, game=False, tool='select', space='world',
                                    pose=base_pose,
                                    ref=None,
                                )),
                            )
                            for name, cfg in gizmo_stages:
                                with _shot_stage(name, SURFACE_LABELS[name], timeout=READY_TIMEOUT):
                                    editor.evaluate("""async (cfg) => {
                                      const v = window.__twin;
                                      if (v.gameView() && !cfg.game) document.querySelector('[data-editor-game-view]')?.click();
                                      const spaceBtn = document.getElementById('rail-space');
                                      const wantLocal = cfg.space === 'local';
                                      if (spaceBtn && (spaceBtn.getAttribute('aria-pressed') === 'true') !== wantLocal) spaceBtn.click();
                                      document.getElementById('rail-' + cfg.tool)?.click();
                                      v.setView(cfg.view);
                                      if (cfg.ref) window.__twinEditor.selectionStore.set([cfg.ref]);
                                      else window.__twinEditor.selectionStore.clear();
                                      if (v.selectionReady) await Promise.resolve(v.selectionReady);
                                      if (cfg.tilts?.length) {
                                        const { transformOperation } = await import(new URL(
                                          (window.chfBase || '') + 'static/twin/editor/transform_caps.js', location.href).href);
                                        for (const delta of cfg.tilts) {
                                          const op = transformOperation(v.plan, cfg.ref, delta);
                                          if (op) await window.__twinEditor.op(op, { drag: true });
                                          while (window.__editor?.editRefreshIdle && !window.__editor.editRefreshIdle()) {
                                            await new Promise(r => requestAnimationFrame(r));
                                          }
                                        }
                                        if (cfg.ref) window.__twinEditor.selectionStore.set([cfg.ref]);
                                        if (v.selectionReady) await Promise.resolve(v.selectionReady);
                                      }
                                      if (cfg.ortho) v.setOrtho(cfg.ortho);
                                      else {
                                        v.setPerspective();
                                        if (cfg.pose) v.setCameraState(cfg.pose);
                                      }
                                      if (v.gameView() !== !!cfg.game) document.querySelector('[data-editor-game-view]')?.click();
                                      const rendered = v.afterNextRender();
                                      v.render();
                                      await rendered;
                                    }""", cfg)
                                save(editor, name, True)
                            continue
                        elif shot == 'twin-porch-corners':
                            editor.evaluate("() => window.__editor.clickPiece('front-porch', 'synth-house')")
                            _ready_evaluate(editor, 'window.__twin.selectionReady')
                            editor.evaluate("""() => {
                              const v = window.__twin;
                              v.setView('ext');
                              v.setCameraState({position:[4.2672, 11, 3.048], target:[4.2672, 0, 1.8288]});
                              v.render();
                            }""")
                            editor.wait_for_selector('.editor-handle-porch_insert', state='visible')
                        elif shot == 'twin-porch-stairs':
                            _select_demo_porch_stair(editor)
                            _ready_evaluate(editor, 'window.__twin.selectionReady')
                            editor.evaluate("""(pose) => {
                              window.__twin.setView('ext');
                              window.__twin.setCameraState(pose);
                              window.__twin.render();
                            }""", PORCH_STAIRS_CAMERA)
                            editor.wait_for_selector('.editor-handle-porch_stair_middle', state='visible')
                            editor.wait_for_selector('.editor-handle-porch_stair_end', state='visible')
                        elif shot == 'twin-post-card':
                            _select_demo_post(editor)
                            _ready_evaluate(editor, 'window.__twin.selectionReady')
                            editor.evaluate("""(pose) => {
                              window.__twin.setCameraState(pose);
                              window.__twin.render();
                            }""", POST_CARD_CAMERA)
                            editor.wait_for_selector('.editor-handle-porch_post', state='visible')
                            _show_demo_post_rows(editor)
                        elif shot == 'twin-room-focus':
                            editor.locator('#dock-tab-scene').click(timeout=READY_TIMEOUT)
                            room_row = editor.locator('#scene-tree [data-scene-id="rm1"] [data-scene-select]')
                            if not room_row.is_visible():
                                for key in ('["synth-house","synth-house"]', '["synth-house","L1"]'):
                                    disclosure = editor.locator(
                                        f"#scene-tree [data-scene-key='{key}'] [data-row-disclosure]")
                                    if disclosure.is_visible() and disclosure.get_attribute('aria-expanded') == 'false':
                                        disclosure.click(timeout=READY_TIMEOUT)
                            room_row.scroll_into_view_if_needed(timeout=READY_TIMEOUT)
                            room_row.click(timeout=READY_TIMEOUT)
                            editor.wait_for_function("() => window.__editor?.selected?.()?.pieceId === 'rm1'", timeout=READY_TIMEOUT)
                            editor.wait_for_selector('#piece-card', state='visible', timeout=READY_TIMEOUT)
                            editor.locator('#piece-card').get_by_role('button', name='Focus room', exact=True).click(timeout=READY_TIMEOUT)
                            _ready_evaluate(editor, 'window.__twin.selectionReady')
                            editor.evaluate("""(pose) => {
                              const v = window.__twin;
                              v.setCameraState(pose);
                              v.render();
                              const leave = [...document.querySelectorAll('#piece-card button')]
                                .find(el => el.getClientRects().length > 0 && el.textContent === 'Leave room');
                              const sidebar = document.getElementById('editor-sidebar');
                              if (leave && sidebar) {
                                const top = leave.getBoundingClientRect().top - sidebar.getBoundingClientRect().top;
                                sidebar.scrollTop = Math.max(0, sidebar.scrollTop + top - 14);
                              } else {
                                leave?.scrollIntoView({ block: 'start', behavior: 'instant' });
                              }
                            }""", ROOM_FOCUS_CAMERA)
                            editor.wait_for_function("""() => {
                              if (window.__twinEditor?.selection?.()?.room !== 'rm1') return false;
                              const bake = document.querySelector('#twin-bake-controls output')?.textContent || '';
                              if (bake.startsWith('Checking')) return false;
                              const leave = [...document.querySelectorAll('#piece-card button')]
                                .find(el => el.getClientRects().length > 0 && el.textContent === 'Leave room');
                              if (!leave) return false;
                              const rect = leave.getBoundingClientRect();
                              const box = document.getElementById('editor-sidebar')?.getBoundingClientRect();
                              return !!box && rect.top >= box.top && rect.bottom <= box.bottom
                                && rect.top >= 0 && rect.bottom <= window.innerHeight;
                            }""", timeout=READY_TIMEOUT)
                        else:
                            piece_id = 'demo-awning' if shot.startswith('twin-awning-') else 'front-porch' if shot == 'twin-posts' else 'r1'
                            editor.evaluate("id => window.__editor.clickPiece(id, 'synth-house')", piece_id)
                            editor.wait_for_function("id => window.__editor?.selected?.()?.pieceId === id", arg=piece_id, timeout=READY_TIMEOUT)
                            editor.wait_for_selector('#piece-card', state='visible', timeout=READY_TIMEOUT)
                            editor.evaluate("""() => {
                              for (const id of ['piece-card', 'properties-content', 'dock-properties', 'editor-sidebar']) {
                                const node = document.getElementById(id);
                                if (node) node.scrollTop = 0;
                              }
                            }""")
                    if shot.startswith('twin-awning-'):
                        label = 'Support kind' if shot == 'twin-awning-editor' else 'Ceiling underneath'
                        editor.wait_for_selector(f'[aria-label="{label}"]', state='visible', timeout=READY_TIMEOUT)
                    if shot in ('twin-island', 'twin-kitchen-table', 'twin-island-card'):
                        editor.wait_for_function('''() => { const o = document.querySelector('#twin-bake-controls output'); return !!o && !o.textContent.includes('Checking baked lighting'); }''', timeout=LIGHTING_TIMEOUT)
                    if shot == 'twin-island-card':
                        _save_island_card(editor, save)
                    else:
                        if shot in ('twin-bath-mirror', 'twin-bath-model-mirror', 'twin-bath-vanities', 'twin-bath-wet', 'twin-bath-shower', 'twin-bath-shower-semi', 'twin-bath-tub'):
                            with _shot_stage(shot, 'fresh bathroom reflection after bake', timeout=BAKE_TIMEOUT):
                                editor.evaluate("""() => {const v=window.__twin;
                                  window.__demoBathProbeAfter=v.reflectionInfo().probes.find(p=>p.id==='mirror:synth-house:rm1')?.captures ?? 0;
                                  v.reflectionsChanged('bake');v.render();}""")
                                editor.wait_for_function(
                                    '(spec) => (' + SURFACE_STATE + ')(spec).ready',
                                    arg=dict(shot=shot, final=True), timeout=BAKE_TIMEOUT)
                        save(editor, shot, True)
                        if shot in ('twin-bath-shower', 'twin-bath-shower-semi', 'twin-bath-tub'):
                            pose=editor.evaluate('() => window.__twin.cameraState()')
                            low=shot+'-low'
                            goto_surface(editor, low, 'house/editor?tier=low&test=1')
                            _wait_surface(editor, low)
                            editor.evaluate("""({pose,noon}) => {const v=window.__twin;v.setView('synth-house:L1');v.setClock(noon);v.setCameraState(pose);v.render();}""",dict(pose=pose,noon=noon))
                            save(editor, low, True)
                            # Restore the editor tier before the next shared shot.
                            goto_surface(editor, shot, 'house/editor?tier=high&test=1')
                            _wait_surface(editor, shot)
                    if shot in ('twin-kitchen', 'twin-kitchen-fixtures'):
                        editor.evaluate("() => window.__editor.clickPiece('run:0','synth-house')")
                        editor.get_by_label('Element 1 type', exact=True).wait_for(state='visible', timeout=READY_TIMEOUT)
                        save(editor, 'twin-kitchen-fixtures-card' if shot == 'twin-kitchen-fixtures' else 'twin-kitchen-card', True)
                    if shot == 'twin-island':
                        editor.evaluate("() => window.__editor.clickPiece('run:3','synth-house')")
                        editor.get_by_label('Faces', exact=True).wait_for(state='visible', timeout=READY_TIMEOUT)
                        _save_island_card(editor, save)
                    if shot == 'twin-built-ins':
                        editor.evaluate("() => window.__editor.clickPiece('run:0','synth-house')")
                        editor.get_by_label('Fill space', exact=True).wait_for(state='visible', timeout=READY_TIMEOUT)
                        editor.evaluate("""() => {
                          for (const id of ['piece-card', 'properties-content', 'dock-properties', 'editor-sidebar']) {
                            const node = document.getElementById(id);
                            if (node) node.scrollTop = 0;
                          }
                        }""")
                        save(editor, 'twin-built-ins-card', True)
                        editor.locator('#editor-structure-menu > summary').click(timeout=READY_TIMEOUT)
                        editor.locator('#rail-add-built-in').click(timeout=READY_TIMEOUT)
                        pt = editor.evaluate("() => window.__twin.screenOfFloor(18, 21.75, 'synth-house:L1', 5)")
                        editor.mouse.click(pt[0], pt[1])
                        editor.locator('#built-in-preset-picker [data-built-in-preset="fireplace_alcoves"]').wait_for(state='visible', timeout=READY_TIMEOUT)
                        save(editor, 'twin-built-ins-picker', True)
                        editor.keyboard.press('Escape')
                        editor.keyboard.press('Escape')
                    if shot == 'twin-bath-vanities':
                        editor.evaluate("() => window.__editor.clickPiece('run:0','synth-house')")
                        editor.get_by_label('Counter height (in)', exact=True).wait_for(state='visible', timeout=READY_TIMEOUT)
                        save(editor, 'twin-bath-card', True)
                        switch = editor.locator('[aria-label="Element 1 Switch"]')
                        switch.scroll_into_view_if_needed()
                        save(editor, 'twin-bath-card-lights', True)
                        switch.select_option('each')
                        editor.get_by_label('Element 1 Light 1', exact=True).wait_for(state='visible', timeout=READY_TIMEOUT)
                        editor.get_by_label('Element 1 Light 2', exact=True).wait_for(state='visible', timeout=READY_TIMEOUT)
                        editor.get_by_label('Element 1 Switch', exact=True).scroll_into_view_if_needed()
                        save(editor, 'twin-bath-card-lights-each', True)
                    if shot == 'twin-room-fireplace-lamp':
                        with _shot_stage('twin-room-fireplace-lamp-close', 'fireplace lamp close-up', timeout=READY_TIMEOUT):
                            _close_room_fireplace_lamp(editor)
                            save(editor, 'twin-room-fireplace-lamp-close', True)
                    if shot == 'twin-room-fireplace':
                        editor.evaluate("() => window.__editor.clickPiece('fire:0','synth-house')")
                        editor.get_by_label('Placement', exact=True).wait_for(state='visible', timeout=READY_TIMEOUT)
                        save(editor, 'twin-room-fireplace-card', True)
                    if shot == 'twin-ortho-views':
                        for name in ORTHO_VIEW_STILLS[1:]:
                            with _shot_stage(name, 'camera framing', timeout=READY_TIMEOUT):
                                editor.evaluate("""(name) => {
                                  document.getElementById('editor-view-menu').open = false;
                                  const v = window.__twin;
                                  if (name === '3d') v.setPerspective(); else v.setOrtho(name);
                                  const rendered = v.afterNextRender();
                                  v.render();
                                  return rendered;
                                }""", name.rsplit('-', 1)[-1])
                            save(editor, name, True)
                    if shot == 'twin-view-modes':
                        frames = (
                            ('overview', 'ext', None, OVERVIEW_CAMERA),
                            ('floor', 'synth-house:L1', 'rm1', dict(position=[-4.5, 11.5, 11.0], target=[7.5, 1.0, -3.5])),
                            ('closeup', 'ext', None, dict(position=[3.2, 3.8, 10.2], target=[6.8, 2.0, 2.2])),
                        )
                        for frame_name, level_view, select_id, pose in frames:
                            editor.evaluate("""([levelView, selectId, pose]) => {
                              document.getElementById('editor-view-menu').open = false;
                              const v = window.__twin;
                              v.setView(levelView);
                              if (selectId) window.__editor.clickPiece(selectId, 'synth-house');
                              else window.__twinEditor.selectionStore.clear();
                              v.setCameraState(pose);
                              v.render();
                            }""", [level_view, select_id, pose])
                            if select_id:
                                _ready_evaluate(editor, 'window.__twin.selectionReady')
                            for mode in ('lit', 'unlit', 'wireframe', 'litwire', 'clay', 'game'):
                                name = f'twin-view-modes-{frame_name}-{mode}'
                                with _shot_stage(name, 'view mode', timeout=READY_TIMEOUT):
                                    editor.evaluate("""async (mode) => {
                                      const v = window.__twin;
                                      const rendered = v.afterNextRender();
                                      // Game view is a toggle over Lit, pressed like the owner does (G).
                                      const game = mode === 'game';
                                      if (v.gameView() !== game) window.dispatchEvent(new KeyboardEvent('keydown', { code: 'KeyG', bubbles: true }));
                                      v.setViewMode(game ? 'lit' : mode);
                                      await rendered;
                                      const settled = v.afterNextRender();
                                      v.render();
                                      await settled;
                                    }""", mode)
                                save(editor, name, True)
                    if shot == 'path_widths':
                        # Extra stills belong only to this isolated, opt-in shot.
                        for name, pose in (
                            ('path_widths_overview', OVERVIEW_CAMERA),
                            ('path_widths_driveway', dict(position=[1, 6, 11], target=[-3.048, 0, 6.4008])),
                            ('path_widths_pavers', dict(position=[8.5, 5, 10], target=[4.2672, 0, 4.8768])),
                        ):
                            with _shot_stage(name, 'path framing', timeout=READY_TIMEOUT):
                                editor.evaluate("""(pose) => {
                                  window.__twinEditor.selectionStore.clear();
                                  const v = window.__twin;
                                  v.setCameraState(pose);
                                  v.render();
                                }""", pose)
                                editor.wait_for_function("() => !window.__editor.selected()", timeout=READY_TIMEOUT)
                            save(editor, name, True)
                if 'twin-downspout-hand' in shots:
                    placed = False
                    try:
                        with _shot_stage('twin-downspout-hand', 'hand downspout placement', timeout=READY_TIMEOUT):
                            editor.evaluate("""({baseline, noon}) => {
                              window.__twinEditor?.selectionStore?.clear?.();
                              const v = window.__twin;
                              if (baseline.level && v.levels?.go) {
                                const target = { level: baseline.level.level };
                                if (baseline.level.building) target.building = baseline.level.building;
                                if (baseline.level.floor) target.floor = baseline.level.floor;
                                if (baseline.level.room) target.room = baseline.level.room;
                                v.levels.go(target, { immediate: true });
                              }
                              if (baseline.time !== null && v.setTime) v.setTime(baseline.time);
                              v.setClock(noon);
                              v.setCameraState(baseline.camera);
                            }""", dict(baseline=baseline, noon=noon))
                            editor.wait_for_function(
                                "() => !window.__editor?.selected?.() && !window.__twinEditor?.selection?.()?.room",
                                timeout=READY_TIMEOUT)
                            editor.evaluate("() => window.__editor.clickPiece('r1', 'synth-house')")
                            editor.wait_for_function("() => window.__editor?.selected?.()?.pieceId === 'r1'", timeout=READY_TIMEOUT)
                            editor.wait_for_selector('#piece-card', state='visible', timeout=READY_TIMEOUT)
                            editor.locator('#piece-card').get_by_role('button', name='Edge 1:', exact=False).click(timeout=READY_TIMEOUT)
                            editor.wait_for_function(
                                "() => document.querySelector('#piece-card h3')?.textContent === 'Roof edge 1'",
                                timeout=READY_TIMEOUT)
                            # Place the downspout by hand mid-gutter through the editor's own operation.
                            editor.evaluate("""async (at) => {
                              await window.__twinEditor.op({
                                op: 'set_roof_edge',
                                building: 'synth-house',
                                roof: 'r1',
                                edge: 0,
                                downspouts: [{ at }, 0],
                              });
                              return null;
                            }""", DOWNSPOUT_HAND_AT)
                            placed = True
                            editor.wait_for_function("""(at) => {
                              const b = window.__twin?.plan?.buildings?.find(x => x.id === 'synth-house');
                              const r = b?.roofs?.find(x => x.id === 'r1');
                              const ds = r?.edges?.[0]?.downspouts || [];
                              return ds.some(e => e && typeof e === 'object' && Math.abs(e.at - at) < 1e-4);
                            }""", arg=DOWNSPOUT_HAND_AT, timeout=READY_TIMEOUT)
                            editor.wait_for_function("""() =>
                              [...document.querySelectorAll('#piece-card .editor-downspout-note')]
                                .some(el => el.getClientRects().length > 0 && el.textContent === 'Placed by hand')
                            """, timeout=READY_TIMEOUT)
                            editor.evaluate("""(pose) => {
                              const v = window.__twin;
                              v.controls.minDistance = 0.2;
                              v.controls.maxPolarAngle = Math.PI * 0.85;
                              v.setCameraState(pose);
                              v.render();
                              const row = document.querySelector('#piece-card .editor-downspout-row[data-downspout-kind="exact"]');
                              row?.scrollIntoView({ block: 'center', behavior: 'instant' });
                            }""", DOWNSPOUT_HAND_CAMERA)
                            editor.wait_for_function("""() => {
                              const note = [...document.querySelectorAll('#piece-card .editor-downspout-note')]
                                .find(el => el.getClientRects().length > 0 && el.textContent === 'Placed by hand');
                              if (!note) return false;
                              const rect = note.getBoundingClientRect();
                              const box = document.getElementById('properties-content')?.getBoundingClientRect();
                              const inView = box ? rect.top >= box.top && rect.bottom <= box.bottom : rect.bottom <= window.innerHeight;
                              return inView && [...document.querySelectorAll('.editor-handle-downspout')]
                                .some(el => el.getClientRects().length > 0);
                            }""", timeout=READY_TIMEOUT)
                        save(editor, 'twin-downspout-hand', True)
                    finally:
                        if placed and 'twin-lit-models' in shots:
                            editor.evaluate("() => document.getElementById('rail-undo')?.click()")
                            editor.wait_for_function("""() => {
                              const b = window.__twin?.plan?.buildings?.find(x => x.id === 'synth-house');
                              const r = b?.roofs?.find(x => x.id === 'r1');
                              return !r?.edges?.[0]?.downspouts;
                            }""", timeout=READY_TIMEOUT)
        if 'library-plants' in shots:
            from tools.demo_seed import seed_library_plants
            with _shot_stage('library-plants', 'plant species seed'):
                species_id = seed_library_plants()
            with desktop.context.browser.new_context(viewport=dict(width=1600, height=900),
                    device_scale_factor=1, reduced_motion='reduce', timezone_id=DEMO_TIMEZONE,
                    service_workers='block') as plants_context:
                page = plants_context.new_page()
                setup_page(page)
                goto_surface(page, 'library-plants', 'house/library?plant=' + species_id)
                with _shot_stage('library-plants', 'plant preview', timeout=MODEL_READY_TIMEOUT):
                    page.wait_for_function(
                        '(spec) => { const s = (' + SURFACE_STATE + ')(spec); return s.blocked || s.ready; }',
                        arg=dict(shot='library-plants', final=True), timeout=MODEL_READY_TIMEOUT)
                    _assert_surface(page, 'library-plants', final=True)
                save(page, 'library-plants', False)
        for bed_shot in ('library-mixes', 'twin-bed-card', 'twin-plant-costs'):
            if bed_shot not in shots:
                continue
            from tools.demo_seed import seed_bed_mix
            if bed_shot == 'twin-plant-costs':
                from tools.demo_seed import seed_plant_costs
                mix_id = seed_plant_costs()
            else:
                mix_id = seed_bed_mix()
            with desktop.context.browser.new_context(viewport=dict(width=1600, height=900),
                    device_scale_factor=1, reduced_motion='reduce', timezone_id=DEMO_TIMEZONE,
                    service_workers='block') as bed_context:
                page = bed_context.new_page()
                setup_page(page)
                if bed_shot == 'library-mixes':
                    goto_surface(page, bed_shot, 'house/library?mix=' + mix_id)
                elif bed_shot == 'twin-plant-costs':
                    goto_surface(page, bed_shot, 'house/editor?tier=low&test=1')
                    if page.locator('#editor-dialog #place-view').is_visible():
                        page.locator('#place-close').click()
                    page.locator('#properties-house-materials').click(timeout=READY_TIMEOUT)
                    page.locator('#house-materials [data-yard-look=plants]').scroll_into_view_if_needed(timeout=READY_TIMEOUT)
                else:
                    goto_surface(page, bed_shot, 'house/editor?tier=high&test=1')
                    if page.locator('#editor-dialog #place-view').is_visible():
                        page.locator('#place-close').click()
                    page.evaluate("""() => {
                      window.__twin.setView('ext');
                      window.__twin.setCameraState(""" + json.dumps(BED_MIX_CLOSE_CAMERA) + """);
                      window.__editor.clickPiece('demo-bed-mix', null);
                    }""")
                page.wait_for_function(
                    '(spec) => { const s = (' + SURFACE_STATE + ')(spec); return s.blocked || s.ready; }',
                    arg=dict(shot=bed_shot, final=True), timeout=MODEL_READY_TIMEOUT)
                if bed_shot == 'twin-bed-card':
                    page.evaluate("() => document.querySelector('#piece-card [data-bed-plants]')?.scrollIntoView({block: 'nearest'})")
                _settle(page, bed_shot != 'library-mixes')
                if bed_shot == 'twin-plant-costs':
                    page.locator('#house-materials [data-plant-stats]').scroll_into_view_if_needed(timeout=READY_TIMEOUT)
                _assert_surface(page, bed_shot, final=True)
                save(page, bed_shot, bed_shot != 'library-mixes')
        if 'twin-bed-mix' in shots:
            from tools.demo_seed import seed_bed_mix
            seed_bed_mix()
            for tier in ('high', 'low'):
                with desktop.context.browser.new_context(viewport=dict(width=1600, height=900),
                        device_scale_factor=1, reduced_motion='reduce', timezone_id=DEMO_TIMEZONE,
                        service_workers='block') as bed_context:
                    page = bed_context.new_page()
                    setup_page(page)
                    goto_surface(page, 'twin-bed-mix', f'house/twin?tier={tier}&test=1&panel=true&kiosk=true')
                    for frame, pose in (('overview', OVERVIEW_CAMERA), ('close', BED_MIX_CLOSE_CAMERA)):
                        page.evaluate('(pose) => { window.__twin.setCameraState(pose); window.__twin.render(); }', pose)
                        _settle(page, True)
                        _assert_surface(page, 'twin-bed-mix', final=True)
                        page.screenshot(path=str(out / f'twin-bed-mix-{tier}-{frame}.png'), full_page=False, animations='disabled')
        if 'twin-plant-species' in shots:
            from datetime import timezone
            from tools.demo_seed import seed_plant_species
            with _shot_stage('twin-plant-species', 'species planting seed'):
                seed_plant_species()
            for tier in ('high', 'low'):
                with desktop.context.browser.new_context(viewport=dict(width=1600, height=900),
                        device_scale_factor=1, reduced_motion='reduce', timezone_id=DEMO_TIMEZONE,
                        service_workers='block') as species_context:
                    page = species_context.new_page()
                    setup_page(page)
                    goto_surface(page, 'twin-plant-species', f'house/twin?tier={tier}&test=1&panel=true&kiosk=true')
                    # Mid-July (12:00 UTC is morning local), so the deciduous species is in leaf.
                    page.evaluate('(iso) => window.__twin.setClock(iso, {shadows: true})', now.replace(month=7, day=15, hour=12, tzinfo=timezone.utc).isoformat())
                    for frame, pose in (('overview', OVERVIEW_CAMERA), ('close', PLANT_SPECIES_CLOSE_CAMERA)):
                        still = f'twin-plant-species-{tier}-{frame}'
                        with _shot_stage('twin-plant-species', still):
                            page.evaluate('(pose) => { const v = window.__twin; v.setCameraState(pose); v.render(); }', pose)
                            _settle(page, True)
                            _assert_surface(page, 'twin-plant-species', final=True)
                            _assert_household('twin-plant-species', data)
                            data.setdefault('plant_species_stats', {})[still] = page.evaluate('() => window.__twin.stats()')
                            page.screenshot(path=str(out / (still + '.png')), full_page=False, animations='disabled')
            print('plant species stats', data['plant_species_stats'])
        for library_shot in ('library-models', 'library-anchor-rotation', 'library-default-mount', 'library-models-online', 'library-models-compare', 'library-merged-model'):
            if library_shot not in shots:
                continue
            from tools.demo_seed import seed_library_model, seed_library_anchor_rotation, seed_library_default_mount, seed_library_compare
            with _shot_stage(library_shot, 'model seed'):
                asset_id = (seed_library_default_mount() if library_shot == 'library-default-mount'
                            else seed_library_anchor_rotation() if library_shot == 'library-anchor-rotation'
                            else seed_library_compare() if library_shot == 'library-models-compare' else seed_library_model())
            with desktop.context.browser.new_context(viewport=dict(width=1600, height=900),
                    device_scale_factor=1, reduced_motion='reduce', timezone_id=DEMO_TIMEZONE,
                    service_workers='block') as library_context:
                page = library_context.new_page()
                setup_page(page)
                if library_shot == 'library-models-online':
                    from tools.demo_seed import online_model_demo, online_model_thumbnail
                    def online_route(route):
                        from urllib.parse import urlsplit
                        path = urlsplit(route.request.url).path
                        if path.endswith('/token'):
                            route.fulfill(json={'set': True})
                        elif path.endswith('/thumb'):
                            index = int(path.split('/')[-2].rsplit('-', 1)[-1])
                            route.fulfill(content_type='image/png', body=online_model_thumbnail(index))
                        elif path.endswith(('/sketchfab', '/polyhaven')):
                            source = path.rsplit('/', 1)[-1]
                            route.fulfill(json={'results': [r for r in online_model_demo() if r['source'] == source], 'cursor': None})
                        else:
                            route.fulfill(status=404, json={'detail': 'Demo catalogue only.'})
                    page.route('**/api/house/models/sources/**', online_route)
                goto_surface(page, library_shot, 'house/library?model=' + asset_id)
                with _shot_stage(library_shot, 'lighter versions', timeout=MODEL_READY_TIMEOUT):
                    part_key = 'Body' if library_shot == 'library-default-mount' else 'Glass'
                    page.wait_for_selector(f'[data-model-part="{part_key}"]', state='visible', timeout=MODEL_READY_TIMEOUT)
                    if library_shot == 'library-models-online':
                        page.locator('[data-models-online] summary').click()
                    elif library_shot == 'library-models-compare':
                        page.locator('[data-model-level="1"]').click(timeout=MODEL_READY_TIMEOUT)
                        page.locator('[data-action="compare"]').click(timeout=MODEL_READY_TIMEOUT)
                        page.locator('[data-model-levels]').scroll_into_view_if_needed()
                    elif library_shot == 'library-merged-model':
                        page.locator('[data-model-level="merged"]').click(timeout=MODEL_READY_TIMEOUT)
                        page.locator('[data-action="compare"]').click(timeout=MODEL_READY_TIMEOUT)
                        page.locator('[data-look-cost]').scroll_into_view_if_needed()
                    elif library_shot == 'library-default-mount':
                        page.locator('[data-default-mount]').scroll_into_view_if_needed()
                    else:
                        page.evaluate(LIBRARY_PARTS_FRAME)
                    if library_shot == 'library-anchor-rotation':
                        page.locator('[data-anchor-row="light-1"]').click()
                        page.locator('[data-anchor-rotation="2"]').scroll_into_view_if_needed()
                    page.wait_for_function(
                        '(spec) => { const s = (' + SURFACE_STATE + ')(spec); return s.blocked || s.ready; }',
                        arg=dict(shot=library_shot, final=True), timeout=MODEL_READY_TIMEOUT)
                    _assert_surface(page, library_shot, final=True)
                # The Library preview has its own RAF loop, not window.__twin.
                # Non-twin settle waits for fonts, spinners and two rendered frames.
                save(page, library_shot, False)
        if 'library-model-pieces' in shots:
            from tools.demo_seed import seed_library_collection
            with _shot_stage('library-model-pieces', 'collection seed'):
                asset_id = seed_library_collection()
            with desktop.context.browser.new_context(viewport=dict(width=1600, height=900),
                    device_scale_factor=1, reduced_motion='reduce', timezone_id=DEMO_TIMEZONE,
                    service_workers='block') as pieces_context:
                page = pieces_context.new_page()
                setup_page(page)
                goto_surface(page, 'library-model-pieces', 'house/library?model=' + asset_id)
                with _shot_stage('library-model-pieces', 'split piece grid', timeout=MODEL_READY_TIMEOUT):
                    split_btn = page.locator('[data-action="split-pieces"]')
                    split_btn.wait_for(state='visible', timeout=MODEL_READY_TIMEOUT)
                    page.wait_for_function(
                        "() => { const b = document.querySelector('[data-action=\"split-pieces\"]'); return !!b && !b.hidden && !b.disabled; }",
                        timeout=MODEL_READY_TIMEOUT)
                    split_btn.click(timeout=READY_TIMEOUT)
                    page.wait_for_function(
                        '(spec) => { const s = (' + SURFACE_STATE + ')(spec); return s.blocked || s.ready; }',
                        arg=dict(shot='library-model-pieces', final=True), timeout=MODEL_READY_TIMEOUT)
                    _assert_surface(page, 'library-model-pieces', final=True)
                save(page, 'library-model-pieces', False)
        board_shots = [name for name in ('board', 'board_search_only', 'board_photo_viewer') if name in shots]
        if board_shots:
            from tools.demo_seed import seed_board
            with _shot_stage(board_shots[0], 'board seed'):
                seeded = seed_board()
            with desktop.context.browser.new_context(viewport=dict(width=390, height=844),
                    device_scale_factor=2, is_mobile=True, has_touch=True,
                    reduced_motion='reduce', timezone_id=DEMO_TIMEZONE, service_workers='block') as phone:
                page = phone.new_page()
                setup_page(page)
                goto_surface(page, 'board', f"app#board-{seeded['project_id']}-{seeded['board_id']}")
                if 'board' in board_shots:
                    _assert_surface(page, 'board', final=True)
                    save(page, 'board')
                if 'board_search_only' in board_shots:
                    page.evaluate("""() => {
                      if (window.boardSheetSetActive) window.boardSheetSetActive(1);
                      const note = document.querySelector('[data-board-screen="1"] [data-board-check-note]');
                      if (note) note.scrollIntoView({ block: 'center', behavior: 'instant' });
                    }""")
                    _wait_surface(page, 'board_search_only')
                    _assert_surface(page, 'board_search_only', final=True)
                    save(page, 'board_search_only')
                if 'board_photo_viewer' in board_shots:
                    page.evaluate("""() => {
                      if (window.boardSheetSetActive) window.boardSheetSetActive(0);
                      const tile = document.querySelector('[data-board-screen="0"] [data-board-photo-open]');
                      if (tile) tile.click();
                    }""")
                    _wait_surface(page, 'board_photo_viewer')
                    _assert_surface(page, 'board_photo_viewer', final=True)
                    save(page, 'board_photo_viewer')
        board_fix_shots = [name for name in (
            'board_mixed_shapes',
            'board_search_over_month',
            'board_tray_partial',
            'board_tray_complete',
            'board_tray_complete_child',
        ) if name in shots]
        if board_fix_shots:
            from tools import demo_seed
            with _shot_stage(board_fix_shots[0], 'mixed board seed'):
                mixed = demo_seed.seed_mixed_board()
            phone_opts = dict(viewport=dict(width=390, height=844),
                              device_scale_factor=2, is_mobile=True, has_touch=True,
                              reduced_motion='reduce', timezone_id=DEMO_TIMEZONE, service_workers='block')
            board_hash = f"board-{mixed['project_id']}-{mixed['board_id']}"
            with _demo_paid_key_scope():
                parent_fix = [n for n in (
                    'board_mixed_shapes', 'board_search_over_month',
                    'board_tray_partial', 'board_tray_complete',
                ) if n in board_fix_shots]
                if parent_fix:
                    with desktop.context.browser.new_context(**phone_opts) as phone:
                        page = phone.new_page()
                        setup_page(page)
                        if 'board_mixed_shapes' in parent_fix:
                            goto_surface(page, 'board', f'app?shot=board_mixed_shapes#{board_hash}')
                            page.evaluate(
                                '(idx) => { if (window.boardSheetSetActive) window.boardSheetSetActive(idx); }',
                                mixed['separates_index'],
                            )
                            _wait_surface(page, 'board_mixed_shapes')
                            _assert_surface(page, 'board_mixed_shapes', final=True)
                            save(page, 'board_mixed_shapes')
                        if 'board_search_over_month' in parent_fix:
                            demo_seed.seed_board_month_cap(True)
                            try:
                                goto_surface(page, 'board_search_over_month',
                                         f'app?shot=board_search_over_month#{board_hash}')
                                _assert_surface(page, 'board_search_over_month', final=True)
                                save(page, 'board_search_over_month')
                            finally:
                                demo_seed.seed_board_month_cap(False)
                        if any(n in board_fix_shots for n in (
                                'board_tray_partial', 'board_tray_complete', 'board_tray_complete_child')):
                            demo_seed.seed_board_keeps(
                                mixed['board_id'],
                                [mixed['dress_item_id'], mixed['tights_item_id']],
                            )
                        if 'board_tray_partial' in parent_fix:
                            goto_surface(page, 'board_tray_partial', f'app?shot=board_tray_partial#{board_hash}')
                            _assert_surface(page, 'board_tray_partial', final=True)
                            save(page, 'board_tray_partial')
                        if any(n in board_fix_shots for n in ('board_tray_complete', 'board_tray_complete_child')):
                            demo_seed.seed_board_keeps(mixed['board_id'], [mixed['shoes_item_id']])
                        if 'board_tray_complete' in parent_fix:
                            goto_surface(page, 'board_tray_complete', f'app?shot=board_tray_complete#{board_hash}')
                            _assert_surface(page, 'board_tray_complete', final=True)
                            save(page, 'board_tray_complete')
                elif 'board_tray_complete_child' in board_fix_shots:
                    demo_seed.seed_board_keeps(
                        mixed['board_id'],
                        [mixed['dress_item_id'], mixed['tights_item_id'], mixed['shoes_item_id']],
                    )
                if 'board_tray_complete_child' in board_fix_shots:
                    with desktop.context.browser.new_context(**phone_opts) as child_phone:
                        child_page = child_phone.new_page()
                        setup_page(child_page, member_id='pip', member_token=data.get('child_token') or token)
                        goto_surface(child_page, 'board_tray_complete_child',
                                 f'app?shot=board_tray_complete_child#{board_hash}')
                        _assert_surface(child_page, 'board_tray_complete_child', final=True)
                        save(child_page, 'board_tray_complete_child')
        if 'study-standards' in shots:
            from tools import demo_seed
            with _shot_stage('study-standards', 'standards seed'):
                standards = demo_seed.seed_study_standards(now.date())
            page = desktop
            setup_page(page)
            goto_retry(page, served.url('school'), timeout=READY_TIMEOUT)
            _wait_surface(page, 'study-standards')
            page.locator('[data-child="pip"] [data-standards-card]').scroll_into_view_if_needed()
            save(page, 'study-standards')
            with desktop.context.browser.new_context(viewport=dict(width=430, height=1120),
                    device_scale_factor=2, is_mobile=True, has_touch=True,
                    reduced_motion='reduce', timezone_id=DEMO_TIMEZONE, service_workers='block') as phone:
                page = phone.new_page()
                setup_page(page)
                goto_retry(page, served.url('app'), timeout=READY_TIMEOUT)
                if page.locator('#pin-modal-skip').is_visible():
                    page.locator('#pin-modal-skip').click()
                page.wait_for_function("() => typeof pwaStudyOpenUnit === 'function' && membersData.length > 0", timeout=READY_TIMEOUT)
                page.evaluate("(id) => pwaStudyOpenUnit('pip', id)", standards['unit_id'])
                _wait_surface(page, 'study-standards-unit')
                save(page, 'study-standards-unit')
        if 'study-test-eve' in shots:
            from tools import demo_seed
            with _shot_stage('study-test-eve', 'test check seed'):
                eve = demo_seed.seed_study_test_eve(now.date())
            with desktop.context.browser.new_context(viewport=dict(width=430, height=932),
                    device_scale_factor=2, is_mobile=True, has_touch=True,
                    reduced_motion='reduce', timezone_id=DEMO_TIMEZONE, service_workers='block') as phone:
                page = phone.new_page()
                setup_page(page)
                with _shot_stage('study-test-eve', 'parent briefing'):
                    goto_retry(page, served.url('app'), timeout=READY_TIMEOUT)
                    if page.locator('#pin-modal-skip').is_visible():
                        page.locator('#pin-modal-skip').click()
                    page.wait_for_function("() => typeof openChannel === 'function' && membersData.length > 0", timeout=READY_TIMEOUT)
                    page.evaluate('(id) => openChannel(id)', eve['channel_id'])
                    _wait_surface(page, 'study-test-eve')
                    save(page, 'study-test-eve')
                with _shot_stage('study-test-eve-school', 'parent School rows'):
                    page.evaluate("() => pwaSchoolOpen('pip')")
                    _wait_surface(page, 'study-test-eve-school')
                    save(page, 'study-test-eve-school')
        study_shots = [name for name in ('study-unit', 'study-unit-covers', 'study-test') if name in shots]
        if study_shots:
            from tools import demo_seed
            with _shot_stage(study_shots[0], 'study seed'):
                seeded_study = demo_seed.seed_study(now.date())
            # A tall phone (430x932): the study sheet is capped at 85dvh, and 844 px leaves
            # the closed Materials fold below the still.
            with desktop.context.browser.new_context(viewport=dict(width=430, height=932),
                    device_scale_factor=2, is_mobile=True, has_touch=True,
                    reduced_motion='reduce', timezone_id=DEMO_TIMEZONE, service_workers='block') as phone:
                page = phone.new_page()
                setup_page(page, member_id='pip', member_token=data.get('child_token') or token)
                with _shot_stage(study_shots[0], 'study app'):
                    goto_retry(page, served.url('app'), timeout=READY_TIMEOUT)
                    if page.locator('#pin-modal-skip').is_visible():
                        page.locator('#pin-modal-skip').click()
                    page.wait_for_function(
                        "() => typeof pwaStudyOpenUnit === 'function' && typeof membersData !== 'undefined' && membersData.length > 0",
                        timeout=READY_TIMEOUT)
                    if page.locator('#pin-modal-skip').is_visible():
                        page.locator('#pin-modal-skip').click()
                    page.evaluate(
                        "(args) => pwaStudyOpenUnit(args.member_id, args.unit_id)",
                        dict(member_id='pip', unit_id=seeded_study['unit_id']),
                    )
                    _wait_surface(page, 'study-unit')
                    page.evaluate("""() => {
                      window.scrollTo(0, 0);
                      const sheet = document.querySelector('#pwa-study-overlay .pwa-sheet');
                      if (sheet) sheet.scrollTop = 0;
                    }""")
                if 'study-unit' in study_shots:
                    # The coverage line and collapsed Covers toggles add ~162 px above the folds,
                    # so study-unit needs a taller phone frame to keep Coming up and Materials
                    # inside the 85dvh sheet without scrolling.
                    page.set_viewport_size(dict(width=430, height=1120))
                    page.evaluate("""() => {
                      window.scrollTo(0, 0);
                      const sheet = document.querySelector('#pwa-study-overlay .pwa-sheet');
                      if (sheet) sheet.scrollTop = 0;
                    }""")
                    _assert_surface(page, 'study-unit', final=True)
                    save(page, 'study-unit')
                    if 'study-unit-covers' in study_shots or 'study-test' in study_shots:
                        page.set_viewport_size(dict(width=430, height=932))
                if 'study-unit-covers' in study_shots:
                    with _shot_stage('study-unit-covers', 'study unit covers'):
                        covers_toggle = page.locator('#pwa-study-body [data-study-covers="sheet"] [data-study-covers-toggle]')
                        covers_toggle.wait_for(state='visible', timeout=READY_TIMEOUT)
                        if covers_toggle.get_attribute('aria-expanded') != 'true':
                            covers_toggle.click(timeout=READY_TIMEOUT)
                        _wait_surface(page, 'study-unit-covers')
                        page.evaluate("""() => {
                          window.scrollTo(0, 0);
                          const sheet = document.querySelector('#pwa-study-overlay .pwa-sheet');
                          if (sheet) sheet.scrollTop = 0;
                        }""")
                    _assert_surface(page, 'study-unit-covers', final=True)
                    save(page, 'study-unit-covers')
                if 'study-test' in study_shots:
                    with _shot_stage('study-test', 'practice test check'):
                        page.locator('#pwa-study-body [data-study-test-row]').first.click(timeout=READY_TIMEOUT)
                        page.locator('#pwa-study-body [data-study-start-test]').wait_for(state='visible', timeout=READY_TIMEOUT)
                        page.locator('#pwa-study-body [data-study-start-test]').click(timeout=READY_TIMEOUT)
                        choice_idx = seeded_study['first_choice_index']
                        choice_btn = page.locator(f'#pwa-study-body [data-study-choice="{choice_idx}"]')
                        choice_btn.wait_for(state='visible', timeout=READY_TIMEOUT)
                        choice_btn.click(timeout=READY_TIMEOUT)
                        _wait_surface(page, 'study-test')
                        page.evaluate("""() => {
                          window.scrollTo(0, 0);
                          const sheet = document.querySelector('#pwa-study-overlay .pwa-sheet');
                          if (sheet) sheet.scrollTop = 0;
                        }""")
                    _assert_surface(page, 'study-test', final=True)
                    save(page, 'study-test')
        if 'twin-lit-models' in shots:
            from tools.demo_seed import DEMO_LAMP_ENTITY, furnish_demo_room
            browser = desktop.context.browser
            fake = data.get('_fake')
            prev_moonbeam = fake.states.get('light.demo_moonbeam', {}).get('state') if fake else None
            if fake and 'light.demo_moonbeam' in fake.states:
                # Keep the unplaced ceiling lantern off so only the baked floor lamp lights the room.
                fake.states['light.demo_moonbeam']['state'] = 'off'
            try:
                with _shot_stage('twin-lit-models', 'furniture seed'):
                    furnish_demo_room()
                with browser.new_context(viewport=dict(width=1600, height=900),
                        device_scale_factor=1, reduced_motion='reduce', timezone_id=DEMO_TIMEZONE,
                        service_workers='block') as bake_context:
                    editor = bake_context.new_page()
                    setup_page(editor)
                    editor_timeout = max(READY_TIMEOUT, 30000)
                    with _shot_stage('twin-lit-models', 'editor for lighting bake', timeout=editor_timeout):
                        H.open_editor(editor, served, timeout=editor_timeout)
                        editor.wait_for_function(
                            "() => !!(window.__twin?.bake && /^Lighting /.test(document.querySelector('#twin-bake-controls output')?.textContent || ''))",
                            timeout=editor_timeout)
                    with _shot_stage('twin-lit-models', 'lighting bake', timeout=BAKE_TIMEOUT):
                        editor.get_by_role('button', name='Bake lighting', exact=True).click(timeout=READY_TIMEOUT)
                        editor.wait_for_function(
                            """(lamp) => {
                              const b = window.__twin?.bake;
                              if (!b) return false;
                              const st = b.state();
                              return !!st?.key && !st.baking && (b.fresh() || []).includes(lamp);
                            }""",
                            arg=DEMO_LAMP_ENTITY, timeout=BAKE_TIMEOUT)
                with browser.new_context(viewport=dict(width=1600, height=900),
                        device_scale_factor=1, reduced_motion='reduce', timezone_id=DEMO_TIMEZONE,
                        service_workers='block') as viewer_context:
                    viewer = viewer_context.new_page()
                    setup_page(viewer, 'family')
                    goto_surface(viewer, 'twin-lit-models', 'house/twin?tier=high&test=1&panel=true&kiosk=true')
                    with _shot_stage('twin-lit-models', 'night floor cutaway and model light', timeout=BAKE_TIMEOUT):
                        viewer.evaluate("""(pose) => {
                          const v = window.__twin;
                          v.levels.go({ building: 'synth-house', floor: 'L1' }, { immediate: true });
                          v.setTime('night');
                          v.setNightBrightness(0, { persist: false });
                          v.controls.minPolarAngle = 0;
                          v.controls.maxPolarAngle = Math.PI * 0.5;
                          v.controls.minDistance = 0.2;
                          v.controls.maxDistance = 1e6;
                          v.setCameraState(pose);
                          v.render();
                        }""", LIT_MODELS_CAMERA)
                        viewer.wait_for_function(
                            """(lamp) => {
                              const b = window.__twin?.bake;
                              return !!b && (b.fresh() || []).includes(lamp)
                                && (b.models?.stats?.()?.bricks || 0) >= 3;
                            }""",
                            arg=DEMO_LAMP_ENTITY, timeout=BAKE_TIMEOUT)
                    with _shot_stage('twin-lit-models', 'model light warmup', timeout=60000):
                        _ready_evaluate(viewer, 'window.__twin.bake.models.warm()', timeout=60000)
                        viewer.evaluate('() => window.__twin.render()')
                    save(viewer, 'twin-lit-models', True)
            finally:
                if fake and prev_moonbeam is not None and 'light.demo_moonbeam' in fake.states:
                    fake.states['light.demo_moonbeam']['state'] = prev_moonbeam
        if 'twin-lamp-models' in shots:
            from tools.demo_seed import DEMO_LAMP_ENTITY, seed_lamp_models
            browser = desktop.context.browser
            fake = data.get('_fake')
            prev_moonbeam = fake.states.get('light.demo_moonbeam', {}).get('state') if fake else None
            if fake and 'light.demo_moonbeam' in fake.states:
                fake.states['light.demo_moonbeam']['state'] = 'off'
            expected_lights = [DEMO_LAMP_ENTITY, 'object:synth-house:demo-twin-lamp']
            try:
                with _shot_stage('twin-lamp-models', 'lamp models seed'):
                    seed_lamp_models()
                with browser.new_context(viewport=dict(width=1600, height=900),
                        device_scale_factor=1, reduced_motion='reduce', timezone_id=DEMO_TIMEZONE,
                        service_workers='block') as bake_context:
                    editor = bake_context.new_page()
                    setup_page(editor)
                    editor_timeout = max(READY_TIMEOUT, 30000)
                    with _shot_stage('twin-lamp-models', 'editor for lighting bake', timeout=editor_timeout):
                        H.open_editor(editor, served, timeout=editor_timeout)
                        editor.wait_for_function(
                            "() => !!(window.__twin?.bake && /^Lighting /.test(document.querySelector('#twin-bake-controls output')?.textContent || ''))",
                            timeout=editor_timeout)
                    with _shot_stage('twin-lamp-models', 'lighting bake', timeout=BAKE_TIMEOUT):
                        editor.get_by_role('button', name='Bake lighting', exact=True).click(timeout=READY_TIMEOUT)
                        editor.wait_for_function(
                            """(ids) => {
                              const b = window.__twin?.bake;
                              if (!b) return false;
                              const st = b.state();
                              const fresh = b.fresh() || [];
                              return !!st?.key && !st.baking && ids.every(id => fresh.includes(id));
                            }""",
                            arg=expected_lights, timeout=BAKE_TIMEOUT)
                with browser.new_context(viewport=dict(width=1600, height=900),
                        device_scale_factor=1, reduced_motion='reduce', timezone_id=DEMO_TIMEZONE,
                        service_workers='block') as viewer_context:
                    viewer = viewer_context.new_page()
                    setup_page(viewer, 'family')
                    goto_surface(viewer, 'twin-lamp-models', 'house/twin?tier=high&test=1&panel=true&kiosk=true')
                    with _shot_stage('twin-lamp-models', 'night floor cutaway and lamp models', timeout=BAKE_TIMEOUT):
                        viewer.evaluate("""(pose) => {
                          const v = window.__twin;
                          v.levels.go({ building: 'synth-house', floor: 'L1' }, { immediate: true });
                          v.setTime('night');
                          v.setNightBrightness(0, { persist: false });
                          v.controls.minPolarAngle = 0;
                          v.controls.maxPolarAngle = Math.PI * 0.5;
                          v.controls.minDistance = 0.2;
                          v.controls.maxDistance = 1e6;
                          v.setCameraState(pose);
                          v.render();
                        }""", LAMP_MODELS_CAMERA)
                        viewer.wait_for_function(
                            """(ids) => {
                              const b = window.__twin?.bake;
                              if (!b) return false;
                              const fresh = b.fresh() || [];
                              return ids.every(id => fresh.includes(id))
                                && (b.models?.stats?.()?.bricks || 0) >= 3;
                            }""",
                            arg=expected_lights, timeout=BAKE_TIMEOUT)
                    with _shot_stage('twin-lamp-models', 'model light warmup', timeout=60000):
                        _ready_evaluate(viewer, 'window.__twin.bake.models.warm()', timeout=60000)
                        viewer.evaluate('() => window.__twin.render()')
                    save(viewer, 'twin-lamp-models', True)
            finally:
                if fake and prev_moonbeam is not None and 'light.demo_moonbeam' in fake.states:
                    fake.states['light.demo_moonbeam']['state'] = prev_moonbeam
        if 'twin-tv-glow' in shots:
            _capture_tv_glow(served, data, token, out, desktop.context.browser)
        if 'twin-street-editor' in shots:
            setup_page(desktop)
            goto_surface(desktop, 'twin-street-editor', 'house/street/cape_cod_a/house/editor?tier=high&test=1')
            save(desktop, 'twin-street-editor', True)
        if 'twin-editor-light-preview' in shots:
            _capture_editor_light_preview(served, data, token, out, desktop.context.browser)
        if 'twin-mowing-coverage' in shots:
            goto_surface(desktop, 'twin-mowing-coverage', 'house/twin?tier=high&test=1&panel=true&kiosk=true')
            desktop.wait_for_function('() => !!window.__twin?.live?.setMode', timeout=READY_TIMEOUT)
            desktop.evaluate("""() => {
              const v = window.__twin;
              v.setView('ext'); v.live.setMode('mowing'); v.controls.minDistance=.2;
            }""")
            _ready_evaluate(desktop, MOWING_CAMERA_SETTLE)
            desktop.evaluate("""() => {
              const v = window.__twin;
              v.setCameraState({position:[14,16,4],target:[10,.1,6]}); v.render();
            }""")
            _ready_evaluate(desktop, MOWING_CAMERA_SETTLE)
            desktop.wait_for_function("""() => {
              let visible = false;
              window.__twin.scene.traverse(o => {if(o.visible && o.userData.mowCoverage)visible=true;});
              return visible && /\\d+%/.test(document.querySelector('[data-mower-label="demo-mower"]')?.textContent || '');
            }""", timeout=READY_TIMEOUT)
            _assert_surface(desktop, 'twin-mowing-coverage', final=True)
            save(desktop, 'twin-mowing-coverage', True)
        if 'twin-cleaning-upstairs' in shots:
            goto_surface(desktop, 'twin-cleaning-upstairs', 'house/twin?tier=high&test=1&panel=true&kiosk=true')
            desktop.wait_for_function('() => !!window.__twin?.cleaners && !!window.__twin?.live', timeout=READY_TIMEOUT)
            desktop.evaluate("""() => {
              const v=window.__twin;v.levels.go({building:'synth-house',floor:'L2'},{immediate:true});
              v.live.setMode('cleaning');v.controls.minDistance=.2;
            }""")
            _ready_evaluate(desktop, MOWING_CAMERA_SETTLE)
            desktop.evaluate("""() => {
              const v=window.__twin;v.setCameraState({position:[6,15,5],target:[4.5,3.1,-3]});
              v.cleaners.open('demo-cleaner-vacuum');v.render();
            }""")
            desktop.wait_for_function("""() => {
              const v=window.__twin,p=v?.cleaners?.pose('demo-cleaner-vacuum');
              return p?.tracking && p.pathLoaded && p.points>=6
                && document.querySelector('[data-cleaner-floor="demo-cleaner-dock-upstairs"]')?.getAttribute('aria-pressed')==='true';
            }""", timeout=READY_TIMEOUT)
            _assert_surface(desktop, 'twin-cleaning-upstairs', final=True)
            save(desktop, 'twin-cleaning-upstairs', True)
        if 'twin-cleaning-live' in shots:
            goto_surface(desktop, 'twin-cleaning-live', 'house/twin?tier=high&test=1&panel=true&kiosk=true')
            desktop.wait_for_function('() => !!window.__twin?.cleaners && !!window.__twin?.live', timeout=READY_TIMEOUT)
            desktop.evaluate("""() => {
              const v=window.__twin;v.setView('ext');v.live.setMode('cleaning');v.controls.minDistance=.2;
            }""")
            _ready_evaluate(desktop, MOWING_CAMERA_SETTLE)
            desktop.evaluate("""() => {
              const v=window.__twin;v.setCameraState({position:[6,12,5],target:[4.5,.1,-3]});
              v.cleaners.open('demo-cleaner-vacuum');v.render();
            }""")
            desktop.wait_for_function("""() => {
              const v=window.__twin,p=v?.cleaners?.pose('demo-cleaner-vacuum');
              return p?.tracking && p.pathLoaded && p.points>=14
                && Math.abs(p.x-22)<.05 && Math.abs(p.y-12)<.05
                && [...document.querySelectorAll('.twin-climate-labels span')].some(n=>n.textContent.includes('Kitchen \u00b7 cleaned '));
            }""", timeout=READY_TIMEOUT)
            _assert_surface(desktop, 'twin-cleaning-live', final=True)
            save(desktop, 'twin-cleaning-live', True)
        for cleaning_shot in ('twin-cleaning-mode', 'twin-cleaning-map'):
            if cleaning_shot not in shots:
                continue
            goto_surface(desktop, cleaning_shot, 'house/twin?tier=high&test=1&panel=true&kiosk=true')
            desktop.wait_for_function('() => !!window.__twin?.cleaners && !!window.__twin?.live', timeout=READY_TIMEOUT)
            desktop.evaluate("""() => {
              const v=window.__twin;v.setView('ext');v.live.setMode('cleaning');
              v.controls.minDistance=.2;
            }""")
            _ready_evaluate(desktop, MOWING_CAMERA_SETTLE)
            desktop.evaluate("""() => {
              const v=window.__twin;v.setCameraState({position:[6,12,5],target:[4.5,.1,-3]});v.render();
              v.cleaners.open('demo-cleaner-vacuum');
            }""")
            desktop.wait_for_selector('[data-cleaner-card="demo-cleaner-vacuum"] [data-cleaner-room]', timeout=READY_TIMEOUT)
            desktop.wait_for_function("""() => {
              const labels=[...document.querySelectorAll('.twin-climate-labels span')];
              return labels.filter(n=>n.textContent.includes('cleaned ')).length === 1
                && labels.some(n=>n.textContent.includes('cleaning now'));
            }""", timeout=READY_TIMEOUT)
            desktop.locator('[data-cleaner-card] [data-cleaner-room]').filter(has_text='Kitchen').click()
            desktop.locator('[data-cleaner-card] [data-cleaner-room]').filter(has_text='Family room').click()
            desktop.wait_for_function("() => [...document.querySelectorAll('[data-cleaner-card] p')].some(n=>n.textContent === 'Not on its map: Hall')", timeout=READY_TIMEOUT)
            _assert_surface(desktop, cleaning_shot, final=True)
            save(desktop, cleaning_shot, True)
        if 'twin-mowing-mode' in shots:
            goto_surface(desktop, 'twin-mowing-mode', 'house/twin?tier=high&test=1&panel=true&kiosk=true')
            # The live layer mounts after the twin is ready.
            desktop.wait_for_function('() => !!window.__twin?.live?.setMode', timeout=READY_TIMEOUT)
            desktop.evaluate("""() => {
              const v = window.__twin;
              v.setView('ext'); v.live.setMode('mowing');
              v.controls.minDistance=.2;
            }""")
            # The Exterior view flies the camera and the controls ease the pose in:
            # project the tap only once the camera has stopped, or it lands off the zone.
            _ready_evaluate(desktop, MOWING_CAMERA_SETTLE)
            desktop.evaluate("""() => {
              const v = window.__twin;
              v.setCameraState({position:[14,16,4],target:[10,.1,6]});
              v.render();
            }""")
            _ready_evaluate(desktop, MOWING_CAMERA_SETTLE)
            point = desktop.evaluate("""() => {
              // Tap the front zone between its centre and a corner, clear of the mower.
              const v = window.__twin, r = v.renderer3.domElement.getBoundingClientRect();
              const pts = v.plan.site.mow_zones.find(z => z.id === 'demo-zone-front').polygon;
              const c = pts.reduce((a, q) => [a[0] + q[0] / pts.length, a[1] + q[1] / pts.length], [0, 0]);
              const x = (c[0] + pts[2][0]) / 2, y = (c[1] + pts[2][1]) / 2;
              const p = v.controls.target.clone().set(x*.3048,.015,-y*.3048).project(v.camera);
              return [r.left+(p.x+1)*r.width/2, r.top+(1-p.y)*r.height/2];
            }""")
            desktop.mouse.click(*point)
            desktop.wait_for_selector('[data-mowing-bar]:not([hidden])')
            _assert_surface(desktop, 'twin-mowing-mode', final=True)
            save(desktop, 'twin-mowing-mode', True)
        if 'twin-robot-card' in shots:
            navigate(desktop, served, 'twin-robot-card', 'house/editor?tier=low&test=1')
            if desktop.locator('#editor-dialog #place-view').is_visible():
                desktop.locator('#place-close').click()
            desktop.evaluate("""() => {
              window.__twin.setView('ext');
              const building = window.__twin.plan.buildings.find(b => b.items?.some(p => p.id === 'demo-cleaner-vacuum'));
              window.__editor.clickPiece('demo-cleaner-vacuum', building.id);
            }""")
            desktop.wait_for_selector('#piece-card [aria-label="Linked HA robot"]')
            _assert_surface(desktop, 'twin-robot-card', final=True)
            save(desktop, 'twin-robot-card', True)
        if 'twin-mower-equipment-editor' in shots:
            navigate(desktop, served, 'twin-mower-equipment-editor', 'house/editor?tier=low&test=1')
            if desktop.locator('#editor-dialog #place-view').is_visible():
                desktop.locator('#place-close').click()
            desktop.evaluate("""() => {
              window.__twin.setView('ext');
              window.__editor.clickPiece('demo-mower', null);
            }""")
            desktop.wait_for_selector('#piece-card [aria-label="GPS anchor"]')
            desktop.locator('#editor-equipment-menu summary').click()
            _assert_surface(desktop, 'twin-mower-equipment-editor', final=True)
            save(desktop, 'twin-mower-equipment-editor', True)
        if 'twin-mowing-zone-editor' in shots:
            navigate(desktop, served, 'twin-mowing-zone-editor', 'house/editor?tier=low&test=1')
            if desktop.locator('#editor-dialog #place-view').is_visible():
                desktop.locator('#place-close').click()
            desktop.evaluate("""() => {
              window.__twin.setView('ext');
              window.__editor.clickPiece('demo-zone-front', null);
              window.__twin.controls.minDistance=.2;
              window.__twin.setCameraState({position:[14,16,4],target:[7,.1,6]});
            }""")
            desktop.wait_for_selector('#piece-card [aria-label="Area"]')
            _assert_surface(desktop, 'twin-mowing-zone-editor', final=True)
            save(desktop, 'twin-mowing-zone-editor', True)
        if 'twin-light-on-model' in shots:
            _capture_light_on_model(served, data, token, out, desktop.context.browser)
        if 'twin-line-corner' in shots:
            from tools.demo_seed import DEMO_LAMP_ENTITY
            browser = desktop.context.browser
            fake = data.get('_fake')
            prev_states = {eid: fake.states[eid]['state'] for eid in ('light.demo_moonbeam', DEMO_LAMP_ENTITY)
                           if fake and eid in fake.states}
            # The strip's entity on, the unplaced lantern off: only the strip lights the patio.
            for eid, state in (('light.demo_moonbeam', 'off'), (DEMO_LAMP_ENTITY, 'on')):
                if eid in prev_states:
                    fake.states[eid]['state'] = state
            try:
                with browser.new_context(viewport=dict(width=1600, height=900),
                        device_scale_factor=1, reduced_motion='reduce', timezone_id=DEMO_TIMEZONE,
                        service_workers='block') as bake_context:
                    editor = bake_context.new_page()
                    setup_page(editor)
                    editor_timeout = max(READY_TIMEOUT, 30000)
                    with _shot_stage('twin-line-corner', 'editor for lighting bake', timeout=editor_timeout):
                        H.open_editor(editor, served, timeout=editor_timeout)
                        editor.wait_for_function(
                            "() => !!(window.__twin?.bake && /^Lighting /.test(document.querySelector('#twin-bake-controls output')?.textContent || ''))",
                            timeout=editor_timeout)
                    with _shot_stage('twin-line-corner', 'lighting bake', timeout=BAKE_TIMEOUT):
                        editor.get_by_role('button', name='Bake lighting', exact=True).click(timeout=READY_TIMEOUT)
                        editor.wait_for_function(
                            """(lamp) => {
                              const b = window.__twin?.bake;
                              if (!b) return false;
                              const st = b.state();
                              return !!st?.key && !st.baking && (b.fresh() || []).includes(lamp);
                            }""",
                            arg=DEMO_LAMP_ENTITY, timeout=BAKE_TIMEOUT)
                with browser.new_context(viewport=dict(width=1600, height=900),
                        device_scale_factor=1, reduced_motion='reduce', timezone_id=DEMO_TIMEZONE,
                        service_workers='block') as viewer_context:
                    viewer = viewer_context.new_page()
                    setup_page(viewer, 'family')
                    goto_surface(viewer, 'twin-line-corner', 'house/twin?tier=high&test=1&panel=true&kiosk=true')
                    for name, pose in (('twin-line-corner', LINE_CORNER_CAMERA),
                                       ('twin-line-corner-close', LINE_CORNER_CLOSE_CAMERA)):
                        with _shot_stage(name, 'night patio strip', timeout=BAKE_TIMEOUT):
                            viewer.evaluate("""(pose) => {
                              const v = window.__twin;
                              v.setTime('night');
                              v.setNightBrightness(0, { persist: false });
                              v.controls.minPolarAngle = 0;
                              v.controls.maxPolarAngle = Math.PI;
                              v.controls.minDistance = 0.2;
                              v.controls.maxDistance = 1e6;
                              v.setCameraState(pose);
                              v.render();
                            }""", pose)
                            viewer.wait_for_function(
                                "(lamp) => (window.__twin?.bake?.fresh?.() || []).includes(lamp)",
                                arg=DEMO_LAMP_ENTITY, timeout=BAKE_TIMEOUT)
                        save(viewer, name, True)
            finally:
                for eid, state in prev_states.items():
                    fake.states[eid]['state'] = state
        if 'twin-robot-mower' in shots:
            _capture_robot_mower(desktop, save, goto_surface, out, now.replace(hour=12, tzinfo=timezone.utc).isoformat())
        if 'twin-panel-test' in shots:
            goto_surface(desktop, 'twin-panel-test', 'house/twin?tier=low&paneltest=1&panel=true&kiosk=true&test=1')
            desktop.locator('.twin-panel-test').wait_for()
            desktop.wait_for_function("document.querySelector('.twin-panel-test').textContent.includes('of 12')")
            save(desktop, 'twin-panel-test', True)
        if 'twin-cooked-viewer' in shots:
            from tools.demo_seed import COOKED_VIEWER_FIXTURE
            # Build the invented cook in a page with the real import map, then
            # serve only those bytes to the normal Cooked start on the next load.
            pattern = '**/api/house/cooked'
            desktop.route(pattern, lambda route: route.fulfill(status=404, body=''))
            desktop.goto(served.url('house/twin?tier=cooked&test=1'))
            desktop.wait_for_function("document.getElementById('twin-status').textContent.includes('There is no cooked house')")
            cooked = desktop.evaluate("""async fixtureCode => {
                const THREE = await import('three');
                const file = p => new URL(window.chfBase + p, location.href).href;
                const baked = n => import(file('static/twin/baked/' + n + '.js'));
                return await (new Function('THREE', 'file', 'baked', 'return (async()=>{' + fixtureCode + `
                    const f=await fixture();return {cook:f.packed.cook,manifest,
                        files:Object.fromEntries([...f.packed.files].map(([id,b])=>[id,[...b]]))};
                })();`))(THREE,file,baked);
            }""", COOKED_VIEWER_FIXTURE)
            desktop.unroute(pattern)
            desktop.route(pattern, lambda route: route.fulfill(json=cooked['cook']))
            files_pattern = '**/api/house/cooked/*/files/*'
            bake_pattern = '**/api/house/baked/' + cooked['manifest']['key']
            desktop.route(files_pattern, lambda route: route.fulfill(body=bytes(cooked['files'][route.request.url.rsplit('/', 1)[-1]]), content_type='application/octet-stream'))
            desktop.route(bake_pattern, lambda route: route.fulfill(json=cooked['manifest']))
            desktop.add_init_script("""(() => {
                const NativeWorker = window.Worker;
                class FakeTileWorker {
                    postMessage(m) {if(m.type!=='tiles')return;
                        const pixels=new Uint8Array(Math.ceil(m.requests.length/32)*64*2048*4).fill(255);
                        queueMicrotask(()=>this.onmessage?.({data:{id:m.id,pixels,failed:[]}}));}
                    terminate(){}
                }
                window.Worker = function(url, options) {
                    if (options?.name === 'baked-tiles' || String(url).includes('tile_worker')) return new FakeTileWorker();
                    return new NativeWorker(url, options);
                };
            })();""")
            goto_surface(desktop, 'twin-cooked-viewer', 'house/twin?tier=cooked&test=1')
            save(desktop, 'twin-cooked-viewer', True)
            desktop.unroute(pattern); desktop.unroute(files_pattern); desktop.unroute(bake_pattern)
        if 'twin-render-quality' in shots:
            goto_surface(desktop, 'twin-render-quality', 'house/twin?tier=baked&test=1')
            desktop.wait_for_function("document.getElementById('twin-status').textContent.includes('There is no baked lighting')")
            desktop.locator('#twin-tier').click()
            desktop.locator('#twin-quality-menu').wait_for()
            save(desktop, 'twin-render-quality', True)
        if 'twin-neighbourhood-birds' in shots:
            from tools.demo_seed import neighbourhood_birds_demo
            pattern = '**/api/house/twin/neighbourhood'
            desktop.route(pattern, lambda route: route.fulfill(json=neighbourhood_birds_demo()))
            try:
                goto_surface(desktop, 'twin-neighbourhood-birds', 'house/twin?tier=high&test=1&panel=true&kiosk=true&neighbourhood=1')
                desktop.wait_for_function("() => window.__twin?.neighbourhood?.group.getObjectByName('neighbourhood-birds')?.visible", timeout=240000)
                save(desktop, 'twin-neighbourhood-birds', True)
            finally:
                desktop.unroute(pattern)
        if 'twin-neighbourhood' in shots:
            from tools.demo_seed import neighbourhood_demo
            pattern = '**/api/house/twin/neighbourhood'
            def neighbourhood_route(route):
                route.fulfill(json=neighbourhood_demo())
            desktop.route(pattern, neighbourhood_route)
            try:
                goto_surface(desktop, 'twin-neighbourhood', 'house/twin?tier=high&test=1&panel=true&kiosk=true&neighbourhood=1')
                desktop.wait_for_function('() => window.__twin?.neighbourhood?.group?.parent && window.__twin.stage.radius >= 450')
                save(desktop, 'twin-neighbourhood', True)
            finally:
                desktop.unroute(pattern, neighbourhood_route)
        if 'twin-neighbourhood-yards' in shots:
            from tools.demo_seed import neighbourhood_yards_demo
            pattern = '**/api/house/twin/neighbourhood'
            def yards_route(route):
                route.fulfill(json=neighbourhood_yards_demo())
            desktop.route(pattern, yards_route)
            try:
                goto_surface(desktop, 'twin-neighbourhood-yards', 'house/twin?tier=high&test=1&panel=true&kiosk=true&neighbourhood=1')
                desktop.wait_for_function("() => window.__twin?.neighbourhood?.metrics?.yardShrubs > 0 && window.__twin.neighbourhood.group.getObjectByName('neighbourhood-woods')", timeout=240000)
                save(desktop, 'twin-neighbourhood-yards', True)
            finally:
                desktop.unroute(pattern, yards_route)
        if 'twin-neighbourhood-house-card' in shots:
            from tools.demo_seed import neighbourhood_house_card_demo
            with desktop.context.browser.new_context(viewport=dict(width=1600, height=900),
                    device_scale_factor=1, reduced_motion='reduce', timezone_id=DEMO_TIMEZONE,
                    service_workers='block') as card_context:
                card_page = card_context.new_page()
                card_page.route('**/api/house/twin/neighbourhood',
                                lambda route: route.fulfill(json=neighbourhood_house_card_demo()))
                setup_page(card_page, 'family')
                goto_surface(card_page, 'twin-neighbourhood-house-card', 'house/twin?tier=high&test=1&neighbourhood=1')
                card_page.wait_for_function('() => window.__twin?.neighbourhood?.settled && window.__twin.live?.houseCard()', timeout=240000)
                card_page.evaluate("""() => {
                    const view = window.__twin;
                    const box = view.neighbourhood.houseBox('demo-neighbour-5');
                    const center = box.getCenter(box.min.clone());
                    view.setCameraState({position:[center.x+18,center.y+18,center.z+28],target:center.toArray()});
                    view.live.houseCard().open('demo-neighbour-5');
                }""")
                save(card_page, 'twin-neighbourhood-house-card', True)
        if 'twin-neighbourhood-mix' in shots:
            from tools.demo_seed import neighbourhood_demo, neighbourhood_mix_demo
            pattern = '**/api/house/twin/neighbourhood'
            style_pattern = '**/api/house/twin/neighbourhood/style'
            def mix_map_route(route):
                route.fulfill(json={**neighbourhood_demo(), 'mix':neighbourhood_mix_demo()['mix'], 'mix_source':'hand'})
            def mix_style_route(route):
                route.fulfill(json=neighbourhood_mix_demo())
            # A separate parent context avoids the kiosk flags latched by other shots.
            with desktop.context.browser.new_context(viewport=dict(width=1600, height=900),
                    device_scale_factor=1, reduced_motion='reduce', timezone_id=DEMO_TIMEZONE,
                    service_workers='block') as mix_context:
                mix_page=mix_context.new_page()
                mix_page.route(pattern,mix_map_route)
                mix_page.route(style_pattern,mix_style_route)
                setup_page(mix_page,'family')
                goto_surface(mix_page,'twin-neighbourhood-mix','house/twin?tier=low&test=1&neighbourhood=1')
                mix_page.evaluate("() => window.chfOpenSettings('twin','twin-neighbourhood-settings')")
                mix_page.wait_for_function("() => document.querySelector('#twin-neighbourhood-mix-summary')?.textContent.includes('(your mix)')")
                mix_page.locator('#twin-neighbourhood-mix-edit').click()
                mix_page.locator('#twin-neighbourhood-mix-rows input').first.wait_for()
                mix_page.locator('#twin-neighbourhood-settings').scroll_into_view_if_needed()
                save(mix_page,'twin-neighbourhood-mix',True)
        if 'twin-neighbourhood-plans' in shots:
            from tools.demo_seed import neighbourhood_demo, neighbourhood_mix_demo, neighbourhood_plans_demo
            with desktop.context.browser.new_context(viewport=dict(width=390, height=844),
                    reduced_motion='reduce', service_workers='block') as plans_context:
                plans_page = plans_context.new_page()
                plans_page.route('**/api/house/twin/neighbourhood', lambda route: route.fulfill(json=neighbourhood_demo()))
                plans_page.route('**/api/house/twin/neighbourhood/style', lambda route: route.fulfill(json=neighbourhood_mix_demo()))
                plans_page.route('**/api/house/street-houses', lambda route: route.fulfill(json=neighbourhood_plans_demo()))
                setup_page(plans_page, 'family')
                goto_surface(plans_page, 'twin-neighbourhood-plans', 'house/twin?tier=low&test=1&neighbourhood=1')
                plans_page.evaluate("() => window.chfOpenSettings('twin','twin-neighbourhood-settings')")
                plans_page.locator('#twin-neighbourhood-plans-open').click()
                plans_page.locator('#twin-neighbourhood-plans-list a').first.wait_for()
                plans_page.locator('#twin-neighbourhood-plans-body').scroll_into_view_if_needed()
                save(plans_page, 'twin-neighbourhood-plans', True)
        if 'twin-neighbourhood-woods' in shots:
            from tools.demo_seed import neighbourhood_demo, neighbourhood_mix_demo, neighbourhood_woods_demo
            pattern = '**/api/house/twin/neighbourhood'
            style_pattern = '**/api/house/twin/neighbourhood/style'
            def mix_map_route(route):
                route.fulfill(json={**neighbourhood_demo(), 'mix':neighbourhood_mix_demo()['mix'], 'mix_source':'hand', 'woods_mix':neighbourhood_woods_demo()})
            def mix_style_route(route):
                route.fulfill(json=neighbourhood_mix_demo())
            # A separate parent context avoids the kiosk flags latched by other shots.
            with desktop.context.browser.new_context(viewport=dict(width=1600, height=900),
                    device_scale_factor=1, reduced_motion='reduce', timezone_id=DEMO_TIMEZONE,
                    service_workers='block') as mix_context:
                mix_page=mix_context.new_page()
                mix_page.route(pattern,mix_map_route)
                mix_page.route(style_pattern,mix_style_route)
                setup_page(mix_page,'family')
                goto_surface(mix_page,'twin-neighbourhood-woods','house/twin?tier=low&test=1&neighbourhood=1')
                mix_page.evaluate("() => window.chfOpenSettings('twin','twin-neighbourhood-settings')")
                mix_page.wait_for_function("() => document.querySelector('#twin-neighbourhood-mix-summary')?.textContent.includes('(your mix)')")
                mix_page.locator('#twin-neighbourhood-woods-edit').click()
                mix_page.locator('#twin-neighbourhood-woods-oak').wait_for()
                mix_page.locator('#twin-neighbourhood-settings').scroll_into_view_if_needed()
                save(mix_page,'twin-neighbourhood-woods',True)
        if 'twin-sound' in shots:
            try:
                _capture_sound(desktop, save, goto_surface, out)
            except SoundGestureBlocked:
                with _open_browser(served, launch_args=[*H.GPU_ARGS, '--autoplay-policy=no-user-gesture-required'],
                                   device_scale_factor=1, reduced_motion='reduce', timezone_id=DEMO_TIMEZONE,
                                   service_workers='block') as fallback:
                    fallback.set_viewport_size(dict(width=1600, height=900))
                    setup_page(fallback, 'family')
                    _capture_sound(fallback, save, goto_surface, out, autoplay='flag')
        if 'twin-shade-match' in shots:
            goto_surface(desktop, 'twin-shade-match-overview-10', 'house/twin?tier=high&test=1&panel=true&kiosk=true')
            measures = {}
            for hour in SHADE_MATCH_HOURS:
                for frame, pose in (('overview', SHADE_MATCH_CAMERA), ('porch', SHADE_MATCH_PORCH_CAMERA)):
                    name = f'twin-shade-match-{frame}-{hour}'
                    with _shot_stage(name, 'clear daylight shade'):
                        desktop.evaluate("""({iso, pose}) => {
                          const v = window.__twin;
                          v.setLiveWeather(false);
                          v.setTime('now');
                          v.setClock(iso);
                          // A clock jump refreshes the sun map at most once a minute; the shot needs it now.
                          v.scene.getObjectByName('real-sun').shadow.needsUpdate = true;
                          v.controls.minDistance = 0.2;
                          v.controls.maxPolarAngle = Math.PI;
                          v.setCameraState(pose);
                          v.render();
                        }""", dict(iso=SHADE_MATCH_CLOCK[hour], pose=pose))
                    save(desktop, name, True)
                    # Measured after the still settled: cost and where each patch sample lands.
                    measures[name] = desktop.evaluate("""(patches) => {
                      const v = window.__twin, FT = 0.3048, cam = v.camera, canvas = v.renderer3.domElement;
                      const rect = canvas.getBoundingClientRect(), p = cam.position.clone();
                      const at = Object.fromEntries(Object.entries(patches).map(([kind, points]) => [kind, points.map(([x, y, z]) => {
                        p.set(x * FT, z * FT, -y * FT).project(cam);
                        return [rect.left + (p.x + 1) / 2 * rect.width, rect.top + (1 - p.y) / 2 * rect.height, p.z];
                      }).filter(([px, py, d]) => d < 1 && px >= rect.left && py >= rect.top && px < rect.right && py < rect.bottom)]));
                      const stats = v.stats(), sun = v.scene.getObjectByName('real-sun');
                      const ray = sun.position.clone().sub(sun.target.position).normalize();
                      return { draws: stats.drawCalls, triangles: stats.triangles,
                        programs: v.renderer3.info.programs?.length ?? null,
                        sun_elevation_deg: Math.asin(ray.y) * 180 / Math.PI, at };
                    }""", SHADE_MATCH_PATCHES)
            (out / 'twin-shade-match.json').write_text(json.dumps(measures, indent=1), encoding='utf-8')


@contextmanager
def serve_demo(data, now):
    """Start only the isolated, seeded demo app, with background work disabled."""
    from contextlib import asynccontextmanager
    import house_editor_model_harness as H
    from services import storage
    H.PARENT = dict(data['members'][0])
    token = storage.create_member_token('avery')
    data['child_token'] = storage.create_member_token('pip')
    data['panel_token'] = storage.enrol_device_token('demo-panel', data['panel_name'], by_member='avery')
    H.STATE['token'] = token
    import main
    @asynccontextmanager
    async def quiet_lifespan(app):
        yield  # no polling, paid agents, feed refreshes or real integrations
    main.app.router.lifespan_context = quiet_lifespan
    main.trigger_background_refresh = lambda *a, **kw: None
    main.refresh_schedule_logic = lambda *a, **kw: copy.deepcopy(data['schedule'])
    from services import home_board
    build_board = home_board.build
    home_board.build = lambda *a, **kw: build_board(*a, **dict(kw, now=now.replace(tzinfo=None)))
    served = H.serve(seed_fn=lambda: None)  # already seeded, never open H.HOUSEHOLD
    if served is None:
        raise RuntimeError('Playwright is not installed')
    try:
        yield served, token
    finally:
        served.stop()


_WORKER_CLIP = False


def _worker(out, shots):
    """Install the tested guard BEFORE importing any Chauffeur service."""
    from tools.demo_isolation import fresh_data_folder, worker_isolation
    global _WORKER_CLIP
    # Isolation replaces the environment, so read the clip flag first.
    _WORKER_CLIP = os.environ.get('CHAUFFEUR_DEMO_CLIP') == '1'
    directory = fresh_data_folder()
    with worker_isolation(directory, out, permanent=True) as guard:
        from tools.demo_seed import demo_morning
        now = demo_morning()
        _run_worker(out, shots, now, guard)


def _run_worker(out, shots, now, guard):
    try:
        from tools.demo_seed import seed
        data, fake = seed(now.date())
        if any(s in FIRE_SHOTS for s in shots):
            from tools.demo_seed import seed_fire_lookdev
            seed_fire_lookdev(fake)
        if 'twin-alpha-stone' in shots:
            from tools.demo_seed import seed_grill_islands
            seed_grill_islands()
        for shot in FIREPLACE_MODEL_SHOTS:
            if shot in shots:
                from tools.demo_seed import seed_fireplace_model
                seed_fireplace_model(shot.removeprefix('twin-fireplace-model-'))
        data['clip'] = _WORKER_CLIP or os.environ.get('CHAUFFEUR_DEMO_CLIP') == '1'
        if 'twin-first-person' in shots:
            from tools.demo_seed import seed_first_person
            seed_first_person()
        if any(s in shots for s in ('twin-camera-live', 'twin-security-cameras')):
            from tools.demo_seed import seed_camera
            seed_camera(fake)
        if 'twin-speaker' in shots:
            from tools.demo_seed import seed_speaker
            seed_speaker(fake)
        if 'twin-ortho-views' in shots:
            from tools.demo_seed import seed_ortho_views
            seed_ortho_views()
        if 'twin-view-modes' in shots:
            from tools.demo_seed import seed_view_modes
            seed_view_modes()
        if 'twin-render-quality' in shots:
            from tools.demo_seed import seed_render_quality
            seed_render_quality()
        if 'twin-panel-test' in shots:
            from tools.demo_seed import seed_panel_test
            seed_panel_test()
        if 'twin-gizmo' in shots:
            from tools.demo_seed import seed_gizmo
            seed_gizmo()
        if 'twin-porch-corners' in shots:
            from tools.demo_seed import seed_porch_corners
            seed_porch_corners()
        if 'twin-porch-door' in shots:
            from tools.demo_seed import seed_porch_door
            seed_porch_door()
        if any(shot in shots for shot in ('twin-kitchen', 'twin-kitchen-hood', 'twin-kitchen-appliances', 'twin-kitchen-panels', 'twin-kitchen-stacked-tall', 'twin-kitchen-models', 'twin-kitchen-oven-models', 'twin-kitchen-oven-models-close', 'twin-kitchen-appliance-models', 'twin-kitchen-appliance-models-close', 'twin-kitchen-end-pantry', 'twin-kitchen-fixtures', 'twin-island', 'twin-kitchen-table', 'twin-island-card')):
            from tools.demo_seed import seed_kitchen
            seed_kitchen(back_ends=any(s in shots for s in ('twin-island','twin-island-card')), table='twin-kitchen-table' in shots)
        if any(name in shots for name in ('twin-bath-vanities', 'twin-bath-mirror', 'twin-bath-vanity-lights', 'twin-bath-model-mirror', 'twin-bath-wet', 'twin-bath-shower', 'twin-bath-shower-semi', 'twin-bath-tub')):
            from tools.demo_seed import seed_bath_vanities
            seed_bath_vanities(fake, wet=any(name in shots for name in ('twin-bath-wet', 'twin-bath-shower', 'twin-bath-shower-semi', 'twin-bath-tub')),
                               publish='twin-bath-vanity-lights' in shots)
        if 'twin-bath-model-mirror' in shots:
            from tools.demo_seed import seed_bath_model_mirror
            seed_bath_model_mirror()
        if 'twin-kitchen-stacked-tall' in shots:
            from tools.demo_seed import seed_kitchen_stacked_tall
            seed_kitchen_stacked_tall()
        if 'twin-kitchen-panels' in shots:
            from tools.demo_seed import seed_kitchen_panels
            seed_kitchen_panels()
        if 'twin-kitchen-appliances' in shots:
            from tools.demo_seed import seed_kitchen_appliances
            seed_kitchen_appliances()
        if 'twin-kitchen-end-pantry' in shots:
            from tools.demo_seed import seed_kitchen_end_pantry
            seed_kitchen_end_pantry()
        if 'twin-kitchen-models' in shots:
            from tools.demo_seed import seed_kitchen_models
            seed_kitchen_models()
        if any(shot in shots for shot in KITCHEN_OVEN_MODEL_CAMERAS):
            from tools.demo_seed import seed_kitchen_oven_models
            seed_kitchen_oven_models()
        if any(shot in shots for shot in KITCHEN_APPLIANCE_MODEL_CAMERAS):
            from tools.demo_seed import seed_kitchen_appliance_models
            seed_kitchen_appliance_models()
        if 'twin-kitchen-fixtures' in shots:
            from tools.demo_seed import seed_kitchen_fixtures
            seed_kitchen_fixtures()
        if 'twin-built-ins' in shots or 'twin-mudroom' in shots:
            from tools.demo_seed import seed_built_ins
            seed_built_ins()
        if 'twin-laundry-single' in shots:
            from tools.demo_seed import seed_laundry_single
            seed_laundry_single()
        if any(name in shots for name in PIECE_HOST_SHOTS):
            from tools.demo_seed import seed_piece_hosts
            seed_piece_hosts()
        if any(name in shots for name in YARD_PIECE_HOST_SHOTS):
            from tools.demo_seed import seed_yard_piece_hosts
            seed_yard_piece_hosts()
        if any(name in shots for name in ('twin-room-fireplace', *ROOM_FIREPLACE_LAMP_SHOTS)):
            from tools.demo_seed import seed_room_fireplace
            seed_room_fireplace()
        if 'twin-yard-fireplace' in shots:
            from tools.demo_seed import seed_yard_fireplace
            seed_yard_fireplace()
        if 'twin-porch-fireplace' in shots:
            from tools.demo_seed import seed_porch_fireplace
            seed_porch_fireplace()
        if 'twin-porch-screened' in shots:
            from tools.demo_seed import seed_porch_screened
            seed_porch_screened()
        if 'twin-porch-ends' in shots:
            from tools.demo_seed import seed_porch_ends
            seed_porch_ends()
        if 'twin-flat-ceiling' in shots:
            from tools.demo_seed import seed_flat_ceiling
            seed_flat_ceiling()
        if 'twin-stairs-stacked' in shots or 'twin-stairs-stacked-before' in shots:
            from tools.demo_seed import seed_stacked_stairs
            seed_stacked_stairs(before='twin-stairs-stacked-before' in shots)
        if any(shot.startswith('twin-stairs-landings') for shot in shots):
            from tools.demo_seed import seed_stair_landings
            seed_stair_landings(before='twin-stairs-landings-before' in shots)
        if 'twin-dormer-interior' in shots:
            from tools.demo_seed import seed_dormer_open
            seed_dormer_open()
        if any(shot in WALL_FIT_SHOTS for shot in shots):
            from tools.demo_seed import seed_stair_wall_fit
            seed_stair_wall_fit('band' if 'twin-stairs-band-up' in shots else 'auto' if 'twin-stairs-auto' in shots else 'wallfit')
        if any(shot.startswith('twin-stairs-railings') for shot in shots):
            from tools.demo_seed import seed_stair_railings
            seed_stair_railings(before='twin-stairs-railings-before' in shots)
        if 'twin-stairwell-ceiling' in shots:
            from tools.demo_seed import seed_stairwell_ceiling
            seed_stairwell_ceiling()
        if 'path_widths' in shots:
            from tools.demo_seed import seed_path_widths
            seed_path_widths()
        if 'twin-line-corner' in shots:
            from tools.demo_seed import seed_line_corner
            seed_line_corner()
        if 'twin-tv-glow' in shots:
            from tools.demo_seed import seed_tv_glow
            seed_tv_glow()
        if 'twin-street-editor' in shots:
            from tools.demo_seed import seed_street_editor
            seed_street_editor()
        if 'twin-editor-light-preview' in shots:
            from tools.demo_seed import seed_editor_light_preview
            seed_editor_light_preview()
        if 'twin-light-on-model' in shots:
            from tools.demo_seed import seed_light_on_model
            seed_light_on_model()
        if 'twin-shade-match' in shots:
            from tools.demo_seed import seed_shade_match
            seed_shade_match()
        if 'twin-water-drive' in shots:
            from tools.demo_seed import seed_water_drive
            seed_water_drive(fake)
        if 'twin-sound' in shots:
            from tools.demo_seed import seed_sound
            seed_sound(fake, capture_time=now.isoformat())
        if 'twin-robot-mower' in shots:
            from tools.demo_seed import seed_robot_mower
            seed_robot_mower(fake)
        if 'twin-mower-equipment-editor' in shots:
            from tools.demo_seed import seed_mower_equipment_editor
            seed_mower_equipment_editor(fake)
        if 'twin-mowing-zone-editor' in shots:
            from tools.demo_seed import seed_mow_zones
            seed_mow_zones(fake)
        if 'twin-mowing-mode' in shots:
            from tools.demo_seed import seed_mowing_mode
            seed_mowing_mode(fake)
        if any(shot in shots for shot in ('twin-cleaning-mode', 'twin-cleaning-map', 'twin-robot-card')):
            from tools.demo_seed import seed_cleaning_mode
            seed_cleaning_mode(fake, capture_time=now)
        if 'twin-cleaning-upstairs' in shots:
            from tools.demo_seed import seed_cleaning_upstairs
            seed_cleaning_upstairs(fake, capture_time=now)
        if 'twin-cleaning-live' in shots:
            from tools.demo_seed import seed_cleaning_live
            seed_cleaning_live(fake, capture_time=now)
        if 'twin-mowing-coverage' in shots:
            from tools.demo_seed import seed_mowing_coverage
            seed_mowing_coverage(fake)
        if 'twin-garage-link' in shots:
            from tools.demo_seed import seed_garage_link
            seed_garage_link(fake)
        if any(shot in shots for shot in ('twin-yard-look', 'twin-lawn-blades', 'twin-grass-distance')):
            from tools.demo_seed import seed_yard_look
            seed_yard_look()
        if 'twin-slow-frame-guard' in shots:
            from tools.demo_seed import seed_slow_frame_guard
            data['slow_frame_guard'] = seed_slow_frame_guard()
        if 'twin-grass-distance' in shots:
            from tools.demo_seed import seed_grass_distance
            seed_grass_distance()
        if 'twin-lawn-blades' in shots:
            from tools.demo_seed import seed_lawn_blades
            seed_lawn_blades()
        if 'twin-pad-edge-focus' in shots:
            from tools.demo_seed import seed_pad_edge_focus
            seed_pad_edge_focus()
        if any(shot in shots for shot in ('twin-grade-marks', 'twin-grade-marks-close')):
            from tools.demo_seed import seed_grade_marks
            seed_grade_marks()
        if any(shot in shots for shot in REFERENCE_SLOPE_SHOTS):
            from tools.demo_seed import seed_reference_slope
            seed_reference_slope()
        if 'twin-publish-draft' in shots:
            from tools.demo_seed import seed_publish_draft
            seed_publish_draft()
        if 'twin-low-model-status' in shots or 'twin-copy-on-low' in shots:
            from tools.demo_seed import seed_low_model_status
            seed_low_model_status(copy_settings='twin-copy-on-low' in shots)
        if 'twin-editor-pc-bake' in shots:
            from tools.demo_seed import seed_editor_pc_bake
            data['editor_pc_bake'] = seed_editor_pc_bake()
        if any(s in shots for s in ('config-argyle-look', 'argyle-dressing-phone')):
            from tools.demo_seed import seed_argyle_look
            seed_argyle_look()
        if 'config-bake-runner' in shots:
            from tools.demo_seed import seed_bake_runner_token
            seed_bake_runner_token()
        if 'twin-bake-runner' in shots:
            from tools.demo_seed import seed_bake_runner_page
            seed_bake_runner_page()
        if any(s in shots for s in ('twin-house-pieces', 'twin-house-pieces-before')):
            from tools.demo_seed import seed_house_pieces
            seed_house_pieces('twin-house-pieces' in shots)
        if 'twin-shutters' in shots:
            from tools.demo_seed import seed_shutters
            seed_shutters()
        if 'twin-window-types' in shots:
            from tools.demo_seed import seed_house_pieces
            seed_house_pieces(details=False, real_windows=True)
        if 'twin-sloped-pad' in shots:
            from tools.demo_seed import seed_sloped_pad
            seed_sloped_pad()
        if 'argyle_home_built' in shots:
            from tools.demo_seed import seed_argyle_home_built
            data['argyle_home_built'] = seed_argyle_home_built(now.date())
        if 'argyle-ideas-settings' in shots or 'argyle-fun-settings' in shots:
            from tools.demo_seed import seed_argyle_ideas_settings
            seed_argyle_ideas_settings()
        if any(s in shots for s in ('argyle-home-offer', 'argyle-home-memory', 'argyle-home-celebration', 'argyle-home-followup')):
            from tools.demo_seed import argyle_home_suggestions_demo
            data['argyle_suggestions'] = argyle_home_suggestions_demo(now.date())
        if 'argyle-home-project-board' in shots:
            from tools.demo_seed import seed_argyle_project_card
            data['argyle_project_card'] = seed_argyle_project_card()
        if any(s in shots for s in ('house-learned', 'house-automatic', 'house-habits', 'house-drives', 'argyle-home-house-ask')):
            from tools.demo_seed import seed_house_watch
            data['house_watch'] = seed_house_watch(fake)
            if any(s in shots for s in ('house-habits', 'house-drives')):
                from tools.demo_seed import seed_house_habits
                seed_house_habits(fake)
        if any(s in shots for s in ('argyle-home-mission-ask', 'argyle-home-board-ready')):
            from tools.demo_seed import seed_argyle_waiting
            data['argyle_waiting'] = {s: seed_argyle_waiting(s) for s in
                ('argyle-home-mission-ask', 'argyle-home-board-ready') if s in shots}
        if 'argyle_home_offer' in shots:
            from tools.demo_seed import seed_argyle_home_offer
            data['argyle_home_offer'] = seed_argyle_home_offer(now.date())
        if 'argyle-phone-action' in shots:
            from tools.demo_seed import argyle_phone_action_demo
            data['argyle-phone-action'] = argyle_phone_action_demo(now.date())
        if any(shot in RICH_PART_SHOTS for shot in shots):
            from tools.demo_seed import argyle_rich_parts_demo
            data['argyle_rich_parts'] = argyle_rich_parts_demo()
        data['capture_time'] = now.isoformat()
        data['_isolation'] = guard
        data['_fake'] = fake
        with serve_demo(data, now) as (served, token):
            # Load extension modules (notably pandas' datetime C API) before
            # freezing wall clocks. Runtime timers remain real and bounded.
            from tools.demo_isolation import fixed_clock
            with fixed_clock(now):
                _capture_pages(served, data, token, Path(out), shots)
    except BaseException as error:
        Path(os.environ['CHAUFFEUR_DATA_DIR'], 'capture-error.txt').write_text(
            ' '.join(str(error).split()) or type(error).__name__, encoding='utf-8')
        raise SystemExit(1)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def main(argv=None):
    try:
        parser = Parser(description=__doc__)
        parser.add_argument('--out')
        parser.add_argument('--shot', action='append', default=[])
        parser.add_argument('--list', action='store_true')
        parser.add_argument('--clip', action='store_true', help='also record a four second WebM for each fire shot')
        # Validate after --list so listing never depends on a capture deadline.
        parser.add_argument('--timeout', default='82', metavar='SECONDS',
                            help='worker deadline in seconds (30-600; default: 82)')
        args = parser.parse_args(argv)
        unknown = [name for name in args.shot if name not in ALL_SHOTS]
        if unknown:
            raise ValueError('unknown shot: ' + unknown[0])
        if args.list:
            print('\n'.join([*SHOTS, *(f'{name} (opt-in)' for name in OPT_IN_SHOTS)]))
            return 0
        try:
            timeout = int(args.timeout)
        except ValueError:
            raise ValueError('--timeout must be an integer from 30 to 600 seconds') from None
        if not 30 <= timeout <= 600:
            raise ValueError('--timeout must be an integer from 30 to 600 seconds')
        if not args.out:
            raise ValueError('--out is required')
    except ValueError as error:
        print('demo_capture: ' + ' '.join(str(error).split()), file=sys.stderr)
        return 2
    try:
        options = dict(timeout=timeout)
        if args.clip:
            options['clip'] = True
        capture(args.out, list(dict.fromkeys(args.shot)) or list(SHOTS), **options)
        return 0
    except BaseException as error:
        print('demo_capture: ' + (' '.join(str(error).split()) or type(error).__name__), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
