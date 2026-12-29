"""Metered crop reads and whole-building reads in dimensioned building feet."""
from copy import deepcopy
import json
import math
import re
from unicodedata import numeric as unicode_numeric

from services import llm, llm_budget, model_pools, storage, twin_cost, twin_place
from services.twin_draft import FINISHES_PROMPT
from services.twin_model_supports import normalize_support
from services.twin_roof_derive import pitch_from_evidence, ridge_form


KINDS = ('sheet_roles', 'outline', 'walls', 'openings', 'rooms', 'registration',
         'roof', 'pitch', 'plot', 'site', 'finishes', 'photo_parts',
         'draft', 'draft_level', 'draft_rooms', 'roof_check', 'photo_map', 'roof_observe', 'heights',
         'draft_tiles', 'stair_detail', 'porch_measure', 'roof_measure', 'facade_measure', 'gable_trace')
MAX_OUTPUT = {'sheet_roles': 2048, 'outline': 4096, 'walls': 16384,
              'openings': 16384, 'rooms': 16384, 'registration': 4096,
              'roof': 8192, 'pitch': 2048, 'plot': 8192, 'site': 8192,
              'finishes': 8192, 'photo_parts': 2048,
              'draft': 64000, 'draft_level': 32000, 'draft_rooms': 32000, 'roof_check': 16000,
              'photo_map': 4000, 'roof_observe': 16000, 'heights': 3000,
              'draft_tiles': 12000, 'stair_detail': 1500, 'porch_measure': 10000, 'roof_measure': 14000,
              'facade_measure': 10000, 'gable_trace': 8000}
THINKING = {'draft': 'medium', 'draft_level': 'medium', 'draft_rooms': 'medium', 'roof_check': 'medium',
            'photo_map': 'low', 'roof_observe': 'medium', 'heights': 'low', 'porch_measure': 'medium',
            'roof_measure': 'medium', 'facade_measure': 'medium', 'gable_trace': 'medium'}
TIMEOUT = {'draft': 600, 'draft_level': 300, 'draft_rooms': 300, 'roof_check': 240,
           'photo_map': 120, 'roof_observe': 240, 'heights': 120,
           'draft_tiles': 600, 'stair_detail': 120, 'porch_measure': 300, 'roof_measure': 300,
           'facade_measure': 300, 'gable_trace': 300}
OUTPUT_CAP = {'anthropic': 64000, 'openai': 64000, 'gemini': 65536}
DETAIL_KINDS = ('draft_tiles', 'stair_detail')
PHOTO_MEASURES = ('porch_measure', 'roof_measure', 'facade_measure', 'gable_trace')
PHOTO_BATCH_LIMIT = 8
ROOF_MEASURE_IMAGE_LIMIT = 1 + 2 * PHOTO_BATCH_LIMIT  # Diagram, clean photos, then overlays.
GABLE_TRACE_IMAGE_LIMIT = 12
DIAGNOSTIC_KINDS = (*DETAIL_KINDS, *PHOTO_MEASURES)
DRAFT_STREAM_KINDS = THINKING.keys() - set(PHOTO_MEASURES)

_DIM_NUMBER = r'\d+(?:\.\d+)?'
_FEET_MARK = r"['′’]|ft\b\.?|feet\b"
_INCH_MARK = r"""['‘’′]{2}|["″”]|in\.|inches\b"""
_FRACTION_CHAR = r'[\u00bc-\u00be\u2150-\u215e]'
_INCH_DENOMINATORS = (2, 4, 8, 16, 32, 64)
_PROJECTION_PAIR = re.compile(r"""(?<=[\d'′’"″”])[ \t]*[x×][ \t]*(?=\d)""", re.IGNORECASE)
_PROJECTION_DIMENSION = re.compile(rf"""
    (?<![\w./+-])
    (?:
        (?:(?P<feet>{_DIM_NUMBER})\s*(?:{_FEET_MARK})(?P<separator>\s*(?P<dash>-)?\s*))?
        (?=\d|{_FRACTION_CHAR})
        (?:(?P<inches>{_DIM_NUMBER})(?![\d.]|\s*/))?
        (?:\s*(?:-(?=\s*\d+\s*/)\s*)?
            (?:(?P<numerator>\d+)\s*/\s*(?P<denominator>\d+)|(?P<fraction>{_FRACTION_CHAR})))?
        (?:\s*(?P<inch_mark>{_INCH_MARK}|(?(feet)in\b|(?!)))
          | (?(dash)(?![\w./-]|\s*(?:{_FEET_MARK}|\d|/))|(?!)))
      | (?P<whole_feet>{_DIM_NUMBER})\s*(?:{_FEET_MARK})
      | (?P<decimal>\d+\.\d+)(?![\w.]|\s*(?:{_INCH_MARK}|in\b))
    )
    """, re.IGNORECASE | re.VERBOSE)


def _projection_label_matches(label, feet):
    for dimension in _PROJECTION_DIMENSION.finditer(_PROJECTION_PAIR.sub(' x ', label)):
        value = float(dimension['feet'] or dimension['whole_feet'] or dimension['decimal'] or 0)
        inches = float(dimension['inches'] or 0)
        fraction = 0
        valid_fraction = True
        if dimension['denominator']:
            denominator = float(dimension['denominator'])
            numerator = float(dimension['numerator'])
            valid_fraction = denominator in _INCH_DENOMINATORS and numerator < denominator
            if valid_fraction:
                fraction = numerator / denominator
        elif dimension['fraction']:
            fraction = unicode_numeric(dimension['fraction'])
            valid_fraction = fraction < 1 and (fraction * 64).is_integer()
        inches += fraction
        if dimension['feet']:
            if (valid_fraction and inches < 12
                    and (dimension['inch_mark'] or dimension['separator'] == '-')):
                value += inches / 12
        elif valid_fraction:
            value += inches / 12
        else:
            continue
        if abs(value - feet) <= .01 or round(value, 1) == feet:
            return True
    return False


# Reuse P0's reading/JSON rules, but its world-coordinate rules do not apply.
_CROP_RULES = """
Coordinates are crop-normalised [u,v], origin top-left, u right and v down,
from 0 to 1 within the supplied cropped image, never page or world coordinates.
Boxes are [u0,v0,u1,v1]. Physical lengths are feet unless named thickness_in
(inches); roof pitch is rise per 12. Context supplies settled pieces and IDs.
The example numbers explain the schema; they are not evidence about this house.
Read only what the drawings show. For uncertain required fields, give the best
reading with lower confidence and explain the uncertainty in why when available,
rather than omitting required fields. Omit optional features that are absent.
Return only the requested JSON fragment, with no prose or Markdown.
"""
_DIMENSION_RULES = """
dimension.a and dimension.b (scale.a and scale.b for a plot) are the two endpoints
of the drawn dimension line in crop coordinates; feet is its stated length in
feet, not a coordinate or the distance between arbitrary footprint corners.
Architect notation: 70'-0" means 70.0 ft; 65'-4" means 65.333 ft;
150.20' means 150.2 ft. Convert inches to feet by dividing by 12.
"""
_FLOOR_RULES = """
Trace the footprint of enclosed walls only. Exclude open porches and decks
from outline and lower_outline; they may still be named as wings.
On a floor sheet, dashed lines show another floor and must never be traced as
this floor's outline. In registration, return the dashed lower floor as
lower_outline and the current upper floor as outline, both in this crop.
A wing is the tight bounding box of one projecting mass of this floor's
footprint, such as a garage or side wing. Boxes must not overlap more than
needed; the whole house is not a wing unless its footprint is a plain rectangle.
"""
_DIMENSION = '"dimension":{"a":[0.1,0.9],"b":[0.9,0.9],"feet":70.0}'
_OUTLINE = '"outline":[[0.1,0.1],[0.9,0.1],[0.9,0.9],[0.1,0.9]]'
_WINGS = '"wings":[{"name":"garage","box":[0.6,0.5,0.9,0.9]}]'
PROMPTS = {
    'sheet_roles': '''Sort drawing sheets by visible content. Mixed sheets may
have multiple entries for one page, with a crop box for each region. Page is
one-based; role is floor, roof, plot, survey, landscape, elevation or other;
level is a name or null; box is null for the full page. Context lists the
source's part and all parts of the place. A building section, wall section or
framing section is a height source: when a page's main content is such a
section, give it role "elevation", never "other". Context also lists the
original page_numbers in image order. Use those page numbers in the answer. Only when a page clearly shows
another listed part, include optional elsewhere with that part's id. Return
{"pages":[{"page":1,"role":"floor","level":"Main floor","box":null}]}.''',
    'outline': 'Read one floor footprint and a readable dimension to set scale. '
               'Trace the outline with at least three points; name visible wings. '
               + _DIMENSION_RULES + _FLOOR_RULES
               + 'Return {' + _DIMENSION + ',' + _OUTLINE + ',' + _WINGS
               + ',"confidence":0.8,"why":""}.',
    'walls': '''Read walls in the cropped region, using the settled outline in
context. Return {"walls":[{"from":[0.1,0.1],"to":[0.9,0.1],
"exterior":true,"thickness_in":6}],"confidence":0.8,"why":""}.''',
    'openings': '''Read visible openings. The engine snaps each opening to the
nearest settled wall; at is its crop-normalised centre, never a wall distance.
kind is window, door, slider, bifold, passage or garage. Sill and head are
heights above the floor. Return {"openings":[{"at":[0.3,0.1],"kind":"window",
"width_ft":3.0,"sill_ft":2.0,"head_ft":7.0}]}.''',
    'rooms': '''Read room boundaries with at least three polygon points. Use
visible names; leave an unreadable name blank. Return
{"rooms":[{"name":"","polygon":[[0.1,0.1],[0.5,0.1],[0.5,0.6]]}]}.''',
    'registration': 'Read this upper floor, its dimension and the lower-floor '
                    'outline visible on this sheet, using context to identify '
                    'the floors. Both outlines use this crop, not settled world '
                    'coordinates. ' + _DIMENSION_RULES + _FLOOR_RULES
                    + 'Return {' + _DIMENSION + ','
                    '"lower_outline":[[0.1,0.1],[0.9,0.1],[0.9,0.9]],'
                    + _OUTLINE + ',' + _WINGS + ',"confidence":0.8,"why":""}.',
    'roof': 'Read the footprint of enclosed walls beneath the roof and individual sections. '
            'The outline excludes open porches and decks; section boxes may include their roofs. '
            'Section kind is '
            "hip, gable or shed. ridge 'x' means the ridge line runs along x "
            "(image horizontal); ridge 'y' means it runs along y (image vertical). "
            'low_side is null except for shed, where it names the eave edge '
            'the shed slopes down toward: x0 = left edge of the section box, '
            'x1 = right edge, y0 = top edge, y1 = bottom edge in image terms. '
            'Return {' + _OUTLINE + ',"sections":['
            '{"kind":"hip","box":[0.1,0.1,0.9,0.9],"ridge":"x",'
            '"low_side":null}],"confidence":0.8}.',
    'pitch': '''Estimate pitches from photos for the section IDs in context.
Do not invent section IDs. Pitch is numeric rise per 12. Return
{"pitches":[{"section":"roof-3","pitch":8,"confidence":0.6,"why":""}]}.''',
    'plot': '''Read the lot perimeter, printed lot edge lengths, buildings and
street edge. street_edge is two adjacent zero-based lot indices [i,j] naming
the lot edge along the street (the last and first vertices are adjacent too).
Identify it from street labels or the drawn road. The sheet may be rotated:
the street may be on the right edge, not the bottom. For each lot edge with a
printed length, return edges: [{edge:i, feet:n}]. Edge i runs from lot[i] to
lot[(i+1) % len(lot)], including the closing edge. Read its printed length in
feet from the boundary label, including bearing labels. These lengths set scale.
scale is optional: for drawings with a graphic scale and no printed edge lengths,
obtain scale from a drawn dimension or the printed scale, such as 1"=30'.
When using a printed scale,
choose a measurable line segment in the crop as scale.a/b and derive its feet
from that scale, accounting for the drawing's printed size and scan resolution;
do not treat crop fractions as paper inches. For each building, outline is
the outer ring as drawn. If that ring includes an overhang or porch, also
give body_outline: trace the enclosed walls separately in the same crop,
following the bearing wall line past open porches and roof projections.
For each building, give printed body_dimensions {width_ft,depth_ft} along its
enclosed walls and two independent lot_ties [{edge,feet}] to distinct lot lines
when printed from the enclosed body. Use the lot edge indices above.
Optional projections [{edge,feet,label}] transcribe printed porch, overhang or
deck depths measured outward from the enclosed wall. For projections, edge i
runs from body_outline[i] to body_outline[(i+1) % len(body_outline)]. Copy the
printed text as label. If the edge index is unavailable and the side is clear,
use side (front faces the street, rear faces away, left and right as seen from
the street). Omit unprinted measurements, including any estimated from the
distance between the two outlines. Return
{"scale":{"a":[0.1,0.1],"b":[0.1,0.9],"feet":150.2},
"edges":[{"edge":0,"feet":100},{"edge":1,"feet":150.2}],
"lot":[[0.1,0.1],[0.9,0.1],[0.9,0.9],[0.1,0.9]],"street_edge":[0,1],
"buildings":[{"name":"house","outline":[[0.3,0.3],[0.6,0.3],[0.6,0.6]],
"body_outline":[[0.35,0.35],[0.55,0.35],[0.55,0.55]],
"projections":[{"edge":0,"feet":6.5,"label":"6.5' PORCH"}]}],
"confidence":0.8}.''' + _DIMENSION_RULES,
    'site': '''Read only visible site features; omit absent features. Do not
invent planting or furnishings. Return {"pool":{"polygon":[[0.1,0.1],
[0.3,0.1],[0.3,0.4]],"depth_ft":5},"hardscape":[{"kind":"patio",
"polygon":[[0.4,0.1],[0.8,0.1],[0.8,0.5]]}],"fire_pit":{"at":[0.5,0.7],
"radius_ft":3},"retaining_walls":[{"line":[[0.1,0.8],[0.9,0.8]],
"height_ft":2}]}. A retaining wall's line is a list of exactly two points,
its two ends.''',
}
PROMPTS = {kind: prompt + _CROP_RULES for kind, prompt in PROMPTS.items()}
PROMPTS['finishes'] = FINISHES_PROMPT
PROMPTS['draft_tiles'] = '''Inventory the floor detail in image 0. Image 1 is
the registered level overview with this crop marked. Use context.tile.owned
[left,top,right,bottom] in image 0 pixels, left/top inclusive, right/bottom
exclusive. Use the overlap to read junctions and continue owned wall traces;
omit runs wholly outside the owned region. Own opening symbols by their
centres. Report all points in image 0 pixels, with the origin at the top left.
The settled frame is in building feet and is for reference only. Include visible
settled perimeter runs as exterior traces so this tile can be checked against them.
Return JSON with walls [{id,from,to,class,exterior,thickness,junctions,confidence}],
and openings [{wall,centre,width,kind,swing,sill,head,leaf_count,confidence}].
Give thickness, width, sill and head in feet when supported by the drawing.
Trace each solid face pair as one centreline, including short returns. Label
class solid or dashed. Dashed reference lines are never walls. Mark exterior
true for perimeter proposals. Interior partitions and opening positions may
be added or corrected. Give each door leaf, passage, window or other opening
symbol a tile wall id or a settled wall id. Where a symbol shows a cut in a
continuous wall, describe its carrier and the cut separately. Keep isolated
traces on opposite sides of an unverified gap separate. For a pair in one frame use
leaf_count:2. Use kind door, passage, window, slider, bifold or garage. Give
swing as observed, and sill/head only with evidence. Omit uncertain fields and
use confidence from 0 to 1. Reply with the JSON object only.'''
PROMPTS['stair_detail'] = '''Read the specified stair flight in the registered
floor crops. All crops share image 0's pixel frame, with the origin at the
top left. Use context.views to identify the lower, upper and optional higher
sheet. Use context.stair.from and to (building feet) only to locate the flight.
First, on the upper sheet, identify which end of the aperture is open directly
to the floor and report that point as open_landing with landing_confidence.
A closed aperture edge is not a landing. Second, on the lower sheet, locate
the circle at the start of the UP arrow and report arrow_start with
arrow_confidence, plus arrow_tip if visible. Prefer these two observations
over tread breaks or upper-sheet arrows, which may point down. Report every
point in image 0 pixels. Return JSON {"views":[{image,open_landing,
landing_confidence,arrow_start,arrow_tip,arrow_confidence,breaks:[{from,to}]}]}.
Use confidence from 0 to 1. For a higher sheet, include same_aperture:true
only when it clearly shows this flight's aperture and landing. Omit unseen features.
Reply with the JSON object only.'''
PROMPTS['photo_parts'] = '''Suggest which of the context parts each photo shows.
Use only part ids from context. Photo index is zero-based in the supplied images.
For buildings without drawings, suggest a shell only when visible evidence supports it.
Storeys is an integer from 1 to 4; roof is gable, hip, shed or flat; pitch is rise
per 12 from 0 to 24. Confidence is from 0 to 1. Explain uncertainty in why.
These are suggestions for a person to accept, never changes to their place. Return
{"photos":[{"index":0,"parts":["part-id"]}],"shells":[{"building":"part-id",
"storeys":1,"roof":"gable","pitch":6,"confidence":0.5,"why":""}]}.
'''

PROMPTS['photo_map'] = '''Match one photo to the building's blocks. The first
image is a top-view block diagram with block ids and the street/front marked;
the second is the photo. Context supplies blocks with id, rect and storey,
and the building. Use only those block ids. Report which side the camera is
on as from_side: front, rear, left, right, front-left, front-right, rear-left
or rear-right. Name visible blocks in left-to-right PHOTO order, and each
block's visible sides from front, rear, left and right, relative to the diagram.
Match visible walls, openings, storeys and projections; never guess an unseen
block. If this photo shows none of the building's blocks, return
{"from_side":"none","blocks":[]}. Otherwise return
{"from_side":"front-left","blocks":[{"id":"block-id","sides":["front","left"]}]}.
Describe only what is seen. Return only JSON, within 4000 tokens.
'''

HEIGHT_REFERENCE_INCHES = {'garage_7': 84, 'garage_8': 96, 'entry': 80, 'brick_3': 8}
HEIGHT_REFERENCE_OPENINGS = {'entry': ('door', 'slider'), 'garage_7': ('garage',), 'garage_8': ('garage',)}
PROMPTS['heights'] = '''Measure storey heights in the attached building photos.
Return only JSON {photos:[{photo, reference:{kind,bottom,top,inches?,opening?,corners?,square_on?},
levels:{L1:{floor,plate},L2:{floor,plate}}}],unsupported:[{photo,level,reason}]}.
photo is the zero-based index
of the attached photo. Report PIXEL rows in that photo's own pixels, origin
at the top and increasing downward. For each photo use a vertical line close
to the features and on the same facade and depth as the scale reference.
Avoid foreshortened faces. Mark bottom and top of a known reference in pixels.
Reference kinds are garage_7 (standard 84-inch garage door), garage_8 (96-inch
door), entry (an entry door of any height), brick_3 (8 inches across
three standard brick courses), printed (known printed height) and siding
(printed exposure). For printed or siding also give the reference's inches.
For siding, measure exactly the number of exposures represented by inches.
For entry, garage_7 or garage_8, use the opening id in context if you can
match it to the plan. Give corners as four [x,y] points in photo pixels:
top left, top right, bottom right, bottom left. Mark the whole opening
covered by the plan width. Include both leaves or sidelights if that width
includes them, and mark just the leaf if the width is for the leaf alone.
An entry or garage door matched to the plan with its corners marked is a reliable scale at ANY height: its real height is
worked out later from its plan width. Never reject a door because it looks taller than 80 inches or because its height is
unknown; mark it. A door set back on a porch still scales the wall it is in: mark the floor and plate lines of that wall.
Leave opening and corners out if the edges are hidden or the match is
uncertain. Use square_on:true only when the camera faces the wall straight
on. A slanted view must give square_on:false.
Use the level ids in context. Check every visible storey in each photo. Mark
both floor and plate: the slab, floor band or other actual floor line, and
the plate (rafter bearing or eave) line for that same storey. If either line is
obscured, or its facade lacks a usable scale, list that photo and level in
unsupported with the reason. Omit its rows. Leave photos without a reliable reference
out of photos, but list their visible unsupported storeys in unsupported.
Use photos:[] if no measurement is supported. Report pixel marks only for
measured features. Do not calculate heights.'''
PROMPTS['facade_measure'] = '''Mark one house in a photo so that its size can be worked out later.
The first image is a sketch of the drawn outside walls seen from about the
same side as the photo: wall ids (W) in blue, corner ids (c) in red. Ground
floor walls are blue, upper floor walls are orange. The sketch has no roofs or
windows, shows only the drawn doors, and its viewpoint is not exact. The
second image is the photo. It shows this house, seen from the side named in
context. Roofs, trees and porches may hide parts of walls.

Points are [x,y] pixels from the top left of the photo at photo_size. Place
every point as exactly as you can.

First match each wall in the sketch to a wall face in the photo, left to right,
using the steps forward and back, the upper floor and the doors. Then return
JSON {walls_matched:[{wall,seen}],corners:[{corner,points}],floors:[{wall,points}],
eaves:[{wall,points}],openings:[{wall,kind,corners,bay?}]}.

corners: each red corner whose vertical wall edge you can see, on both floors.
Give two well separated points on that edge, top then bottom. Mark the edge
of the wall itself, not a downspout beside it or a porch post.
floors: two points along the sill of a door to the house. Not garage doors,
porch steps or the ground.
eaves: for each wall with a level eave above it, on both floors, two points
along the line where the wall or its top trim board meets the underside of
the eave. Not the gutter, not a sloping gable edge, not a porch, bay or
dormer roof.
openings: every outside window and door on a listed wall, on any floor. A row
of windows joined in one frame is one opening. Give bottom-left, bottom-right,
top-right and top-left corners of the outer edge of the frame, without
shutters or flat trim boards. If a corner is hidden, give null for it. kind is
window, door or garage. A window high in a gable belongs to the wall under
that gable. For a window on a bay that sticks out from the wall, give the wall
behind it and bay:true.
Leave out anything you cannot see. Do not estimate dimensions.
Reply with the JSON object only, no text before or after it.'''

PROMPTS['porch_measure'] = '''Mark drawn openings and porch posts in each attached photo.
Use zero-based photo indices and photo_sizes. All points are [x,y] pixels
from the top left of that image, at the supplied pixel size.

Return JSON {photos:[{photo,openings:[{id,corners}],porches:[{porch,
posts:[{shaft:[[x,y],[x,y]],base?}],hidden_possible}]}],
unsupported:[{photo,porch?,reason}]}.

Mark every drawn opening you can identify with confidence on any storey
or side. Use the opening's bottom-left, bottom-right, top-right and
top-left corners as seen in the photo. Leave out an opening you are unsure
of. Do not guess ids or mark shutters or trim.
Mark every visible post of each identified porch, left to right, including
posts along the sides and on other rows. Do not mark wall pilasters.
For shaft, give two well-separated points on its centre line. Give base
only when the post's contact with the porch floor is visible. Set
hidden_possible if a post could be obscured, including behind another post.
Use unsupported for photos or porches you cannot reliably identify.
Output pixel marks and ids only. Do not estimate dimensions.'''
PROMPTS['roof_measure'] = '''Mark the visible roof features in photos of one building.
The first image is the block diagram; it has no photo index. Then come the
photos, with zero-based indices in photo_sizes and photo_map. Last come
overlays: copies of the photos listed in overlay_photos, in that order. On an
overlay each coloured line is the top of a block's walls, computed from the
drawings, labelled with the block id. Lines may be a few feet off and may pass
behind nearer parts. Use the overlay to tell which block is which. Mark
pixels on the clean photo.

All points are [x,y] pixels from the top left at the supplied size. Return JSON:
{photos:[{photo,openings:[{id,corners}],roofs:[{blocks:[id],ridge?:{points,ends_seen},
peak?:{side,point},eaves?:[{side,points}]}],breaks:[[id,id]],
gables:[{block,side,main,peak,low}]}],
unsupported:[{photo,block,reason}]}.

Go through each photo and list every main roof surface you can see: every
ridge line, every gable apex and every eave line. Then give each the block or
blocks it covers. Expect several per photo. Small porch, bay and dormer roofs
are not block roofs; leave them out of roofs, but include their gables in gables.
A block's roof often starts at a lower wall top than its own: when one unbroken slope runs
from a low block's eave up past the wall-top line of a higher block to one
ridge, list all the blocks under that whole roof, front and rear, in blocks.
When you see a wall, eave or step between two blocks' roofs, list that pair in breaks.
ridge: two points as far apart as possible along the visible ridge.
ends_seen[i] is true only where the ridge really ends; false where it is
hidden or cut off.
peak: the apex of a gable that stands on a block's end wall, with that side.
eaves: two points along a visible eave. Sides are front, rear, left or right
as on the diagram.
gables: every triangular gable you can see in a photo, large or small, also on
a cross gable, a dormer or a porch, and also a high one partly covered by a
lower roof in front of it, where only the top and one sloped edge show. Go
through every ridge line you see: look at each end of it and list the gable
there. Leave out other houses. For each give {block,side,main,peak,low}.
block is the block whose wall it stands on or stands out from; side is the side
of the house the triangle faces. main is true when the triangle is the end of
that block's own roof, false for a smaller gable. peak is the top point where
the two sloped edges meet. low is [left,right] as seen in the photo: on each
sloped edge a point as far down as the edge is clearly seen, but above its
bottom corner. All three points lie on the outermost top line of the roof
edge, where the roofing meets the sky or what is behind it; not on the trim
board, its lower edge, the wall or a gutter. Give each as exactly as you can.
The edge from peak to a low point must be one straight visible line; stop
before a tree or another roof covers it. Give null for an edge you cannot
see; one edge is enough. The clean photo must show it: never copy an overlay
line. If the block is unclear, give null for block and still mark the gable.
Openings: for photos in known_openings return an empty list. For all other
photos, also those with an overlay, mark the drawn openings you recognise, bottom-left, bottom-right,
top-right, top-left.
Use only supplied ids. For roofs, leave out a feature only when you cannot tell which
block it belongs to; put that block in unsupported. A block that is not in
the photo needs no entry. Output JSON only, no feet, pitches or roof forms.'''
PROMPTS['gable_trace'] = '''Trace the sloped roof edges of one gable in each enlarged photo crop.
Images are crops, in the order of context.crops, each with its size in pixels.
Each crop is about one gable: the triangle where the end of a pitched roof
meets a wall. context gives which way it faces and roughly where its peak is.
A lower roof, a tree or the crop border may hide part of it.

Points are [x,y] pixels from the top left of the crop. Reply with JSON
{gables:[{crop,peak,left,right,sure}]}, one entry per crop.
left and right are the two sloped edges as seen in the crop. For each give
[upper,middle,lower]: three points on the same straight edge, on its outermost
top line, where the roofing ends against the sky, trees or a wall behind it.
Not on the white trim board, its lower edge, the soffit or a gutter.
Put upper a little below the peak, middle about halfway, and lower as far
down as the edge is clearly seen as one straight line, above its bottom corner.
Check that all three points lie on one line; move lower up when they do not.
Give null for an edge you cannot see.
peak is the top point where the two edges meet, or null when hidden.
sure is false when you are not certain which lines belong to this gable.
Place every point as exactly as you can. Reply with the JSON object only.'''
PROMPTS['roof_observe'] = '''Observe the visible roof features of each block,
without choosing a roof form. The first image is the top-view block diagram
with the street/front marked; all remaining images are photos in order.
Context supplies blocks, the building and photo_map keyed by zero-based photo
index (the diagram is not a photo). Use the map to identify blocks and sides;
never attribute a feature to a neighbouring block. Use only context block ids.
For each block, report each side (front, rear, left, right) as exactly one of:
- gable_end: a triangular wall;
- clipped_gable_end: a triangular wall with its top cut by a small sloped roof;
- dormer: a front-facing triangle on a sloped side, with rough centre and width;
- slope: the roof slopes down to the eave on that side;
- hidden: that side cannot be seen in the photos.
Judge every side from visible evidence, never assume an unseen end matches
another. Include photo, the zero-based index of the photo used for each seen
side. Dormer centre is a building coordinate along that side (x for front/rear,
y for left/right), and width is feet along it, using the diagram's block rect.
If two photos show different kinds on one side, report that side as a list
of observations, each with its kind and photo index; code checks the conflict.
Give a pitch per block as numeric rise per 12 only when measurable in the
photos. If the entire roof is visibly a single plane without a ridge, include
low_side as its lowest edge (x0 left, x1 right, y0 front, y1 rear). Leave this
field out when only one face of a multi-plane roof is visible. Also give
slope_vs_neighbours as lower, same or steeper when the comparison is visible.
Return {"blocks":{"block-id":{"sides":{"front":{"kind":"slope","photo":0},
"rear":{"kind":"hidden"},"left":{"kind":"dormer","centre":10,"width":5,"photo":1},
"right":{"kind":"gable_end","photo":1}},"pitch":6,"slope_vs_neighbours":"same"}}}.
Numbers and ids in the example explain the schema, never this building.
Return only JSON. Fit reasoning and reply within 16000 tokens.
'''

# These rules use the successful whole-set spike's dimensioned frame, never
# _CROP_RULES. Keep the same geometry rules in the per-level fallback.
_DRAFT_RULES = '''
UNITS AND MEASURING
- Work in decimal feet from the PRINTED DIMENSION STRINGS (31'-0" = 31.0,
  5'-8" = 5.667, 4" = 0.333). Chain partial strings against the overall string
  beside them; report strings that do not add up in checks and notes.
- Never take a position from pixel distances when a dimension string or a size
  callout gives it. Only an element with no dimension may be scaled from the
  nearest dimension strings; name every scaled element in notes.
- Size callouts are width x height: 2^8 x 5^2 means 2'-8" by 5'-2";
  12^0 x 8^0 SLIDER means 12'-0" wide by 8'-0" tall.
- Sheet notes (CLG. HGT., SET WINDOWS @ ... for head height, door height,
  PLATE HGT., knee walls), elevations and building sections when present are
  the first sources for heights. When no sheet note, section or elevation gives
  a height, MEASURE it in photos. Use these scale references in order:
  1. Identify in the photo a window or door whose size callout is printed on
     the plan. Use window size callout heights first (e.g. a 3^0 x 5^2 window
     = 5'-2" tall), then door heights from the schedule.
  2. When no opening callout is printed, use a horizontal length printed on the
     plan for a wall seen square-on in the photo, such as its overall front
     width. Using a PLAN length to scale a photo is allowed; never take a
     horizontal plan dimension FROM a photo. Do not scale a foreshortened wall.
  3. Use a standard entry door (6'-8") or garage door (7'-0" single/double
     unless printed). A printed or clearly identifiable 8'-0" door takes
     precedence over an assumed standard door height.
  4. Use siding courses with known exposure or brick courses with known spacing.
  Use the reference's known length and its photo span as the vertical scale for
  that photo. Measure L1 floor to L1 window head, to the floor line/band between
  storeys, and to the eave. Take the median over photos for each height.
  Typical values are the last resort when no usable scale can be established;
  label them "typical" and list each assumed height in notes.
- Upper-level elevation = lower elevation + ceiling + floor framing. Use the
  printed framing depth, or default to 1.08 ft for a 2x10/2x12 deck with subfloor
  when no framing depth is printed; name that default in notes.
- Require checks.heights: [{level,field:"elevation"|"ceiling"|"plate",value,
  source:"note"|"section"|"elevation"|"photo"|"typical",scale_ref,photo?}].
  If framing depth is printed, also use field:"framing" on the floor above it.
  Record each height in feet with its level id, source and scale_ref (the printed
  note, size, plan wall length, standard door, or course spacing actually used;
  for typical values state why measurement was impossible). For photo sources
  include photo, the zero-based attached image index. Distinguish measured
  heights from framing defaults in scale_ref.

ONE FRAME FOR THE WHOLE BUILDING
- Repeated floor pages with the same level name (ignoring case and spaces) are
  extra evidence for ONE level, not additional storeys. Use all of those pages
  together and register each to that same level id.
- Origin (0,0) is the front-left corner of the OVERALL dimension box of the
  enclosed ground floor: x=0 at the leftmost exterior wall face, y=0 at the
  frontmost face as seen standing in front. It need not be a wall corner.
  +x runs right along the front; +y runs toward the rear. Match the front photo
  by entry door, porch and gables. Plans may put the front at the bottom of the
  sheet, so +y then runs UP the sheet.
- Every level uses this same frame. Place upper levels using strings shared
  with the floor below, aligned wall lines and the stair. State in checks which
  strings fixed each upper level's x and y offsets.
- Keep each staggered wing's own front and rear y from side and partial strings;
  only the frontmost wall lies at y=0. A porch sits in front of its own wall.
  List every wing's front and rear y and the strings used in checks.wing_y.
- Overall dimensions are to the outside wall face. Outline points and exterior
  wall endpoints lie on that face.

LEVELS AND WALLS
- levels: [{id, name, elevation, ceiling, outline:[[x,y],...]}]. Use L1, L2, ...
  in elevation order; use the page's level name from context as name. L1 is at
  elevation 0, top of slab. Each upper elevation includes the floor framing
  depth from the section; ceiling is the level's ceiling height from the notes.
- Outline traces ENCLOSED walls only, with at least three corners, without
  repeating the first point. Open porches and decks are never in an outline.
  A screened porch is an open porch with a roof, not an enclosed room.
  Include upper floor stair strips and landings. Treat voids as internal stair
  holes; keep them out of the perimeter trace and locate them with the stairs.
- A storey-and-a-half area with rooms under the roof is still a level with
  half: true and an outline of the floor area inside the knee walls. Give it a
  floor even if no full-height exterior walls surround it. Knee walls have
  exterior: false and their own height; the roof above remains the roof.
- walls: [{id, level, from:[x,y], to:[x,y], height, thickness, exterior, role}].
  Build a closed perimeter wall graph on each storey from the dimension chains.
  Walk the enclosed perimeter corner to corner and trace every perimeter run,
  including short returns and jogs. Include interior runs only where they host
  openings. Exterior walls follow the outline exactly. Use the same
  coordinates at all shared junctions; perimeter runs share endpoints exactly
  and close the outline. Split runs at junctions and use those segments as hosts.
  Label each run with role: exterior (weather-facing), roof_bounded (knee or
  under-roof enclosure), or interior (partition). Set exterior:true for
  weather-facing walls and exterior:false for the other roles. All lengths,
  including thickness, are feet. Height is above its own floor.
- GABLE ENDS apply only to gable sections, never hips. Do not write an upper
  wall along a gable end when the section's plate is below the top of that
  upper wall: the roof generator supplies the triangle from plate to ridge.
  Under hips, and under gables with plate on the upper floor's own plate, write
  every upper exterior wall so the floor closes. Rooms under a low gable are
  bounded by knee walls and the gable ends themselves.

OPENINGS
- Walk each perimeter sector and every room boundary. Inventory every door,
  window, cased opening and pass-through, including closet, pocket, bifold and
  garage-to-house doors. Reconcile shared walls so each opening appears once.
  Cross-check every door swing and cased opening against that inventory.
  Give a pair in one frame one opening with leaf_count:2; separate swings
  in separate frames are separate openings. Count the drawn leaves or operable
  panels; use leaf_count:0 for a passage and a positive count for other kinds.
  Omit the count if unclear.
  Distinguish vehicle doors (garage), leafless passages (passage), and folding
  or sliding windows (window).
  Every opening sits on a wall
  and names it (except the gable form below). For every interior opening, include its interior host wall
  with its level and full endpoints in walls, even though other partitions
  are left for the rooms read. Never attach an interior opening to an exterior
  wall just to supply a host. Check every drawn opening has been included.
- openings: [{id, wall, kind, at, width, sill, head, leaf_count?}]. kind is window, door,
  slider, bifold, passage or garage. at is the distance in feet from the wall's
  from point to the opening's CENTRE. Sill and head are above its level's floor;
  head never exceeds wall height. Doors and sliders have sill 0. Use size
  callouts, window/door schedules and head notes; include openings visible in
  elevations too. Count every exterior window per elevation-facing wall run
  against the elevations. Derive sill as head minus the printed window height; never
  replace a printed opening size with a typical size. For wall-hosted windows
  with no individual head printed, use the level's measured window head height
  above its floor, using the same photo scale reference as checks.heights;
  name that measurement in notes rather than substituting a typical head.
  Printed callouts and schedule tags take priority over guessed sizes: "3050"
  means 3'0" wide by 5'0" high; "2868" means 2'8" by 6'8". Include size_tag
  for such a four-digit tag, or height and size_source:"callout" for a printed
  height. Resolve named schedule tags against the schedule, never as feet.
  If no head is measured or printed, default to this level's door head: 6'8"
  below a 9 ft ceiling, 7'0" at 9 ft, and 8'0" at 10 ft or more, using a
  printed door head on this level when available. Sill = head minus window
  height; never substitute a flat "typical 3 ft" sill when height is known.
  Record which source each opening size came from in notes: callout, tag, default.
  at always measures from THIS host wall's from endpoint, even on reversed walls;
  never copy an offset measured from the opposite end without converting it.
- A gable opening is {id, gable:"front"|"rear", section, kind, x, width, sill,
  head, leaf_count?} for ridge "y": x is the centre along the building x axis, front is the
  y0 end, rear the y1 end. For ridge "x", give y instead of x: y is the centre
  along the building y axis, front is the x0 end, rear the x1 end. Gable sill
  and head are measured above the section's PLATE, not the level's floor.
  Cross-check each elevation and attic plan. Identify the storey whose floor
  is directly below the sill, even if the roof plate belongs to a lower storey.
  Emit the opening once, on the actual wall or gable containing it.

FIXTURES
- Rooms are closed by walls. Fixtures are anchors: read lights, switches,
  outlets, fans and smoke alarms shown on plans as
  fixtures:[{kind, level, at:[x,y], surface:'ceiling'|'wall'|'floor', wall?}].
  Use kind light, switch, outlet, fan, camera or sensor; a smoke alarm is a sensor.
  A wall fixture names its wall.

ROOF
- roof: {sections:[...], extensions:[...]}. Each section is {id, kind, rect,
  ridge, ends, low_side, pitch, pitch_source, plate, overhang}; kind is gable,
  hip, shed or flat. For a gable or hip give the observed style of each ridge
  end in ends:{x0,x1} for ridge x or ends:{y0,y1} for ridge y. Use gable, hip
  or clip. Omit an end when neither drawing nor photo shows its style. Use
  kind gable with one gable end and one hip end for a mixed roof.
  rect=[x0,y0,x1,y1] follows the bearing wall lines, excluding overhang; give
  overhang separately in feet. ridge is the axis the ridge LINE runs along:
  x runs side to side with gable ends left/right; y runs front to rear. A shed's
  low_side is its lowest rect edge: x0, x1, y0 or y1. A shed has one plane
  with no ridge line. Omit ridge and ends for shed and flat. Pitch is rise per 12;
  plate is the rafters' bearing elevation above the L1 floor.
- One section per roof mass: each storey block, wing, cross gable, porch roof
  and lean-to. Sections may overlap; their HIGHEST surface wins. Run lower
  wings into the taller roof's footprint toward its ridge/wall so valleys form.
  A cross gable on a hip is its own section, spanning its width into the hip.
  Trace the drawn ridge and valley limits. Give measured ridge_line:[[x,y],[x,y]],
  valley_lines:[[[x,y],[x,y]],...] and hip_lines in the same list format wherever
  drawn. Give bearing_deg along the measured ridge or shed eave, from +x toward
  +y. Establish the bearing rect and plate using the bearing walls.
  For each attached cross-gable or dormer, give dormer_of (the parent section
  id), span (structural width at the junction, excluding overhang) and centre
  (station along the parent ridge, as a building-frame x for ridge x or y for
  ridge y, in feet). Give pitch_source for every section.
- Read roof plans by the conventions reference section 1.6 (rules R1-R12):
  the outermost closed solid line is the roof edge, not a wall; dashed lines
  inside it are walls below and give bearing rects. Hips run from both eave
  corners of an end to the ridge end; valleys run from inside corners. If the
  ridge reaches the end edge without diagonals meeting it, that end is a gable.
  Look for the straight eave-to-ridge edge of a gable end. Follow the hip
  diagonals to the outer corners to distinguish them from valleys.
  A small centred triangle narrower than the end, with its apex on the ridge
  set back from the end and base on the end edge, is a clipped-gable mark:
  a gable wall topped by a small hip, to confirm against elevations. Diagonals
  from the corners ending on a short line across the ridge mark a gablet above
  a hip. Read ridge direction from the ridge line itself, never the block shape.
  Equal pitches imply 45-degree hips/valleys; flag other angles when pitches
  are unknown rather than forcing them. Slope arrows point downhill unless
  labelled UP. A triangle with 12 on one leg is a pitch annotation, never roof
  geometry; a small triangle/diamond behind a chimney or wall is a cricket.
  Report shingle pitches under 2:12 or any roof under 1/4:12 as drawing errors.
  Overhang dimensions are horizontal: record their starting line, assuming
  framing with low confidence only when unstated.
- Read roof form from the roof plan, including when the roof plan is a box
  on a floor sheet. Use visible photos to confirm its end styles and slopes.
- Give each section its own plate: a one-storey wing on its own plate, a taller
  block on the upper elevation plus upper plate height. Use pitches:{x0,x1,y0,y1}
  for printed pitches that differ by side. Use pitch_source:"printed" for a
  printed pitch, pitch_source:"elevation" for a pitch measured on an elevation
  drawing, or pitch_source:"photos" for a pitch measured from photos.
  Without pitch evidence, use pitch_source:"default" and
  state the default in notes: 8:12 for gable/hip, 3:12 for shed, 0 for flat.
  Check each ridge height against
  photos: plate + half span * pitch/12 for hips and gables.
- A bracketed awning is an ordinary shed section with support:{kind:"bracket",
  count:2,inset_ft:0.6,size_ft:0.3}, thickness_ft:0.3 and fascia:false. Give its
  actual rect, low_side, pitch, plate and level; plate is its LOW eave height,
  and the roof rises toward its host wall. Use overhang:0 for its exact outline.
  host:{wall:"wall-id",edge:2} names the parallel wall and the section's edge:
  canonical edge order is y0=0, x1=1, y1=2, x0=3. Use the actual host edge;
  omit host when no wall supports it. Other support kinds are corbel, brace,
  cable and post. Count is an integer 0..40, never true/false; absent means 2,
  and 0 is a cantilever with no visible supports. A normal lean-to
  carried by walls is another ordinary shed section without support. Do not
  emit roof extensions. Optional edges[i].overhang_ft overrides the uniform
  overhang; gutters:{y0:true} and downspouts:{y0:[0,{"at":0.5},1]} use section side names.
  Downspouts: at most 8 numbers 0..1 (snap to a corner) or {"at":f} (exact fraction, no other key).

PORCH, STAIRS AND PHOTOS
- porches: [{id, polygon, floor, columns:[{at:[x,y],size}], screened}] for
  EVERY front, rear and side porch, open or screened; floor 0 for a slab porch.
  Trace the porch floor edge at the slab edge independently of the steps and
  roof lines. Locate its depth from printed dimension strings,
  distinguishing the slab or deck edge, the post centre line, fascia/eave, and
  bearing/framing lines. Follow the extension lines to see which edge a string
  measures. If an overhang is dimensioned from a post or framing line, apply it
  only to the feature it measures. Locate each post centre from common control points
  on the plan using dimension strings or post offsets; do not assume an inset from the eave.
  Include every drawn post, with size in feet; screened is a boolean.
- stairs: [{id, level, from:[x,y], to:[x,y], width, rise_to, to_level?,
  riser_count?, riser_height_in?, risers?, risers_source?, up_end?, arrives_at?}]. Identify each flight by
  its from-floor and to-floor. Read UP/DN relative to the sheet's own floor:
  follow UP toward the top, and reverse DN to get the uphill direction.
  Cross-check both floor sheets, aligning treads, landings and the break line
  before emitting each flight once on its starting level. Give up_end ("from"
  or "to") from the lower sheet's UP arrow and arrives_at:[x,y] for the landing
  where you step off on the upper sheet. Omit evidence missing from either
  drawing. When arrows disagree, the upper landing fixes the ascent direction. from is the foot
  (lowest tread) and to is the top. Measure the full tread run and width,
  using the stair itself, not the floor aperture. rise_to is the reached
  elevation in building feet. For a storey-to-storey flight give explicit
  to_level. Copy printed riser_count and/or riser_height_in and set
  risers_source:"drawn". When only the count is printed, also copy it to risers.
  Omit any unprinted count or riser height.
- Photos confirm the front, roof forms and look, and supply unprinted HEIGHTS
  by the measuring rule in UNITS AND MEASURING. Never take a horizontal plan
  dimension from a photo. Example numbers explain the schema, never this building's dimensions.
- When a drawing is ambiguous, prefer the reading where walls, floors and roofs meet.

PAGE REGISTRATIONS AND CHECKS
- Request pages: [{image, level, anchors:[{px:[u,v], at:[x,y]}]}], one per floor
  page and the roof page. Use the supplied image index and level id. Give 3-4
  outline corners per page: u and v are fractions of that supplied image,
  origin top-left, u right, v down, in [0,1]; at is the same corner in building
  feet. These anchors align the sheet only; geometry still uses dimensions.
- checks: {front_edge, level_sizes:{L1:[width,depth]}, upper_offsets:{L2:
  "which strings placed it"}, wing_y:[{wing,front,rear,strings}], heights:[...]}.
- notes lists assumed heights/pitches, scaled elements and strings that disagree.
'''
_DRAFT_OUTPUT = '''
Write compact JSON, numbers to at most 2 decimals. The first character is {
and the last is }. No code fences or text before or after.
'''
PROMPTS['draft'] = '''Read the complete architectural set for ONE building as
one 3D plan in feet. All relevant sheets and photos are attached: read them
together, including elevations and sections when present. Write exterior walls,
knee walls and the host walls of interior openings; leave other interior
partitions for the rooms read, and rooms: []. Return
{building:{id,name,position:[0,0],rotation:0,base:0,levels,walls,openings,fixtures,
roof:{sections,extensions},rooms,porches,stairs},pages,checks,notes}.
Write the building keys in that order.
''' + _DRAFT_RULES + '''
Your whole reply, reasoning included, must fit in 64000 tokens: stop reasoning
by about 45000 and leave the rest for the JSON.
''' + _DRAFT_OUTPUT
PROMPTS['draft_level'] = '''Read ONLY the requested level, or ONLY the roof
when context requests the roof. Settled lower levels in context fix the frame
and dimensions; preserve them and their ids. Use shared dimension strings to
place the requested level in that same frame; never restart at a local origin.
Return {building:{levels,walls,openings,fixtures,rooms:[],porches,stairs},pages,checks,notes}
restricted to that one level (exterior and knee walls plus interior opening
host walls; leave the remaining partitions for the rooms read).
For a roof-only request return {building:{roof:{sections,extensions},openings,porches},
pages,checks,notes}, with only roof and gable openings, given all settled levels.
Omit geometry outside the requested scope; never repeat or revise settled levels.
''' + _DRAFT_RULES + '''
Your whole reply, reasoning included, must fit in 32000 tokens: stop reasoning
by about 20000 and leave the rest for the JSON.
''' + _DRAFT_OUTPUT
PROMPTS['draft_rooms'] = '''Read ONE named level, identified by context.level and
context.level_name, from ONLY that level's floor pages. Read its room boundaries
and EVERY partition wall, including closets. Read INTERIOR walls
given that level's settled outline, exterior walls, openings, stairs and the
host walls of settled interior openings in context.
These host walls are settled and fixed; do not return them.
When context.stitched_floor_details is true, use the stitched wall and opening
graph to close room polygons and add only partitions or symbols it missed.
Recheck context.tentative_floor_details against the sheet and return supported
partitions with any corrections. The tentative wall positions can change.
Keep its level ids, outlines and shared coordinate frame exactly.
Return {rooms:[{name,level,polygon:[[x,y],...],virtual?}],walls:[{id,level,
from:[x,y],to:[x,y],height,thickness,exterior:false,role:"interior"}],
openings:[{id,wall,kind,at,width,sill,head,leaf_count?}]} in building feet.
Build one wall/opening graph from the same dimension chains as the draft.
Dimension-chain each partition from printed strings.
Emit every partition not already in context, including closets, bath partitions,
jogs and returns, with endpoints and each opening it carries. List every water-closet return
and short separation as its own run. Classify each line as solid wall or
dashed roof, attic or eave line. Dashed lines are never walls.
A dashed line across a wall gap is a header. Record the passage.
Use a checklist for each perimeter sector, then walk the adjacent rooms and
interior partitions to verify every closet and bath is accounted for.
Sweep every room boundary for missing interior openings, including closets,
pocket and bifold doors, the garage-to-house door (kind "door") and cased passages.
Skip openings already shown in context.settled. Name a settled interior wall or a new
interior wall from this reply. Measure at from that wall's from endpoint to
the opening centre; sill and head are above its floor. Kinds are door, slider,
bifold, passage or window. Use window for folding or sliding glazing when
the opening is a window. Use the printed size if shown. List every door and
cased passage as its own opening. A pair in one frame is one opening with
leaf_count:2, and only where two swings are drawn. Swings in separate frames
are separate openings. Use leaf_count:0 for a passage and a positive count for
other kinds. Omit the count if unclear.
Give each room its name exactly as printed on the plan (e.g. BEDROOM 2,
KITCHEN); use "Room" only when nothing is printed. Trace each room inside
its level's outline, without overlapping other rooms, covering the enclosed
floor area. Include interior partitions, no exterior walls.
Do not return or revise levels, exterior openings, roofs, porches or stairs.
Measure in decimal feet from PRINTED DIMENSION STRINGS. Chain partial strings
against the overall dimensions; use nearby strings to scale only undimensioned
boundaries. Never use pixel distances when a dimension gives the position.
Keep the settled building's origin: +x runs right along the front, +y toward
the rear. Upper floors keep their settled offsets; do not use a local origin.
Wall height is above its own floor and thickness is in feet. Read ceiling
heights from sheet notes and sections; use a typical height only
when none is given. Wall endpoints should meet adjoining walls exactly.
Rooms are closed by walls. Build room polygons from that graph, with at
least three corners and without repeating the first point. Mark virtual
boundaries for open-plan splits in virtual:[i,...], where edge i runs
from polygon[i] to the next vertex, including the closing edge. A virtual
boundary closes a polygon without adding a wall. Treat a shower or tub
enclosure as a fixture inside the bath unless full-height walls enclose it.
The walls key is optional when there are no interior walls to return.
Your whole reply, reasoning included, must fit in 32000 tokens: stop reasoning
by about 20000 and leave the rest for the JSON.
''' + _DRAFT_OUTPUT


PROMPTS['roof_check'] = '''Check every roof section in context against the roof
plan, elevations and photos. Work in the draft's shared building frame in
decimal feet: +x runs right along the front, +y toward the rear, elevation up.
A ridge whose ends split into two diagonals is a hip. Diagonals from outside
corners are hips. A ridge ending at the eave in a gable bracket or triangle
has a gable end. Determine ridge direction from the ridge line: x runs side
to side, y runs front to rear. Never simplify a hip to a gable.
A front-facing gable over upper windows on a hip roof is a dormer or cross gable.
Add it as its own gable section: its rect spans the dormer's width and runs
from its gable-end wall back into the main roof, ridge toward the main ridge,
plate at the upper floor's plate. Include every missed dormer and cross gable.
Check kind, ridge axis, pitch (rise per 12), plate elevation, rect and low_side.
low_side names the shed's low eave: x0, x1, y0 or y1 in the building frame.
The context lists `issues` found from the geometry. Resolve every issue against
the roof plan and photos, by changing, adding or removing sections; say in notes
how each was resolved. Each wing roof on either side of a raised block is its
own section; read whether it is a hip or a gable from the roof plan, and give a
hip the ridge direction the plan shows (a hip's ridge runs along its longer side).
Reply with corrections only, naming existing section ids for changes/removals:
{"changes":[{"id":"section-id","kind":"hip","ridge":"x"}],
"add":[{"id":"new-section-id","kind":"gable","ridge":"y",
"rect":[0,0,8,12],"plate":18,"pitch":8,"overhang":1}],
"remove":["section-to-remove"],"notes":[]}.
Each change may supply kind, ridge, low_side, pitch, plate or rect; omit fields
that are correct. Added sections need a unique id, kind (hip, gable, shed or
flat), rect [x0,y0,x1,y1], plate, pitch (0..24), overhang, and ridge for hip or
gable, low_side for shed. Return empty lists when the roof is right.
The example numbers are schema examples, never evidence about this building.
Return only JSON. Fit reasoning and reply within 16000 tokens.
'''


def _number(value):
    # Reject bool, non-finite JSON extensions and arbitrarily large integers.
    return type(value) in (int, float) and -1e308 <= value <= 1e308


class _Validator:
    def __init__(self):
        self.problems = []

    def bad(self, path, message):
        self.problems.append(f'{path}: {message}')

    def object(self, value, path):
        if not isinstance(value, dict):
            self.bad(path, 'expected an object')
            return None
        return value

    def point(self, value, path):
        if not isinstance(value, list) or len(value) != 2 or not all(map(_number, value)):
            self.bad(path, 'expected a numeric [u,v] point')
            return None
        if any(v < -0.05 or v > 1.05 for v in value):
            self.bad(path, 'point outside crop-normalised bounds')
            return None
        # Small rounding overshoots are tolerated, but output stays in 0..1.
        return [min(1, max(0, v)) for v in value]

    def box(self, value, path):
        if not isinstance(value, list) or len(value) != 4:
            self.bad(path, 'expected [u0,v0,u1,v1]')
            return None
        a, b = self.point(value[:2], path + '[:2]'), self.point(value[2:], path + '[2:]')
        if a is None or b is None:
            return None
        if a[0] >= b[0] or a[1] >= b[1]:
            self.bad(path, 'box must have positive width and height')
            return None
        return a + b

    def polygon(self, value, path):
        if not isinstance(value, list):
            self.bad(path, 'expected a polygon list with at least 3 points')
            return None
        points = [self.point(p, f'{path}[{i}]') for i, p in enumerate(value)]
        points = [p for p in points if p is not None]
        if len(points) < 3:
            self.bad(path, 'outline/polygon needs at least 3 points')
            return None
        return points

    def numeric(self, value, path, *, minimum=0, positive=False, maximum=None):
        if (not _number(value) or value < minimum or (positive and value <= 0)
                or (maximum is not None and value > maximum)):
            self.bad(path, 'expected a finite number in range')
            return None
        return value

    def text(self, value, path):
        if not isinstance(value, str):
            self.bad(path, 'expected a string')
            return None
        return value

    def choice(self, value, path, choices):
        if value not in choices:
            self.bad(path, f'unknown value {value!r}')
            return None
        return value

    def dimension(self, value, path):
        value = self.object(value, path)
        if value is None:
            return None
        a, b = self.point(value.get('a'), path + '.a'), self.point(value.get('b'), path + '.b')
        feet = self.numeric(value.get('feet'), path + '.feet', positive=True)
        if a is None or b is None or feet is None:
            return None
        if a == b:
            self.bad(path, 'dimension endpoints are coincident')
            return None
        return {'a': a, 'b': b, 'feet': feet}

    def fields(self, value, path, required, optional=None):
        value = self.object(value, path)
        if value is None:
            return None
        out = {}
        valid = True
        for name, validate in required.items():
            parsed = validate(value.get(name), path + '.' + name)
            if parsed is None:
                valid = False
            else:
                out[name] = parsed
        for name, validate in (optional or {}).items():
            if name in value:
                parsed = validate(value[name], path + '.' + name)
                if parsed is not None:
                    out[name] = parsed
        return out if valid else None

    def items(self, value, path, validate):
        if not isinstance(value, list):
            self.bad(path, 'expected a list')
            return None
        out = []
        for i, item in enumerate(value):
            parsed = validate(item, f'{path}[{i}]')
            if parsed is not None:
                out.append(parsed)
        return out


def _draft_opening_size(value, building, context, notes):
    """Resolve explicit printed sizes before the ordinary numeric validation."""
    if not isinstance(value, dict):
        return value
    out = deepcopy(value)
    out.pop('size_source', None)
    if ('wall' in value) == ('gable' in value):
        return out
    tag = value.get('size_tag')
    size = None
    if isinstance(tag, str) and re.fullmatch(r'[0-9]{4}', tag.strip()):
        a, b, c, d = map(int, tag.strip())
        if a+b/12 > 0 and c+d/12 > 0:
            size = (a+b/12, c+d/12)
    height = size[1] if size else value.get('height')
    known_height = _number(height) and height > 0
    needs_head = value.get('head') is None
    if not size and not known_height and not needs_head:
        return out
    def rows(owner, key):
        items = owner.get(key) if isinstance(owner, dict) else None
        return [p for p in items if isinstance(p, dict)] if isinstance(items, list) else []
    settled = (context or {}).get('settled', {})
    levels = {l['id']: l for l in [*rows(settled, 'levels'), *rows(building, 'levels')]
              if isinstance(l.get('id'), str) and _number(l.get('elevation')) and _number(l.get('ceiling'))}
    walls = {w['id']: w for w in [*rows(settled, 'walls'), *rows(building, 'walls')]
             if isinstance(w.get('id'), str) and isinstance(w.get('level'), str)}
    wall = walls.get(value.get('wall'), {}) if isinstance(value.get('wall'), str) else {}
    level = levels.get(wall.get('level'))
    plate = None
    if 'gable' in value:
        sections = [*rows(settled.get('roof') if isinstance(settled, dict) else None, 'sections'),
                    *rows(building.get('roof'), 'sections')]
        section = next((s for s in sections if s.get('id') == value.get('section')), {})
        plate = section.get('plate')
        if _number(plate) and _number(value.get('sill')):
            sill_z = plate + value['sill']
            level = max((l for l in levels.values() if l['elevation'] <= sill_z),
                        key=lambda l: l['elevation'], default=None)
        else:
            plate = None
    opening_id = value.get('id')
    label = opening_id if isinstance(opening_id, str) and opening_id else (
        f"{value.get('kind', 'opening')} at {value.get('at', '?')}")
    if size:
        out['width'] = size[0]
        out['size_source'] = 'tag'
        notes.append(f"Opening {label}: width and height from tag {tag}.")
    elif known_height:
        out['size_source'] = 'callout'
        notes.append(f"Opening {label}: height from a printed callout.")
    if 'wall' in value and value.get('kind') != 'window' and known_height:
        out.update(sill=0, head=height)
    else:
        if needs_head and level:
            heads = []
            for door in [*rows(settled, 'openings'), *rows(building, 'openings')]:
                if door.get('kind') not in ('door', 'slider', 'bifold', 'passage'):
                    continue
                if not isinstance(door.get('wall'), str) or walls.get(door['wall'], {}).get('level') != level['id']:
                    continue
                head = door.get('head')
                door_tag = door.get('size_tag')
                if not _number(head) and isinstance(door_tag, str) and re.fullmatch(r'[0-9]{4}', door_tag):
                    head = int(door_tag[2])+int(door_tag[3])/12
                if _number(head) and head > 0:
                    heads.append(head)
            ceiling = level.get('ceiling', 9)
            head = max(sorted(set(heads)), key=heads.count) if heads else (8 if ceiling >= 10 else 7 if ceiling >= 9 else 6+8/12)
            out['head'] = head + (level['elevation']-plate if plate is not None else 0)
            if value.get('kind') in ('door', 'window') and 'wall' in value:
                out['head_defaulted'] = True
            notes.append(f"Opening {label}: head default to level door head {head:g} ft.")
        if known_height and _number(out.get('head')):
            out['sill'] = out['head']-height
            notes.append(f"Opening {label}: sill from head minus printed height.")
    return out


_OPENING_KIND_ALIASES = {
    'pocket door': 'slider', 'sliding door': 'slider',
    'bifold door': 'bifold', 'bi fold door': 'bifold', 'folding door': 'bifold',
    'bifold window': 'window', 'bi fold window': 'window', 'folding window': 'window',
    'sliding window': 'window', 'cased opening': 'passage', 'opening': 'passage',
    'garage door': 'garage', 'overhead garage door': 'garage',
}


def _parse_draft(kind, answer, v, context=None):
    """Check world-coordinate shapes; settling/normalize owns geometric gates.

    Partial level/roof reads may reference pieces in the settled context, so
    references are retained here rather than checked against this reply alone.
    """
    signed = lambda x, p: v.numeric(x, p, minimum=-1e308)
    positive = lambda x, p: v.numeric(x, p, positive=True)
    evidence_notes = []
    building = None

    def boolean(value, path):
        if type(value) is not bool:
            v.bad(path, 'expected a boolean')
            return None
        return value

    def downspouts(value, path):
        from services.twin_plan import _downspout_entry
        def entry(value, path):
            if not _downspout_entry(value):
                v.bad(path, 'expected 0..1 or {at: 0..1} with no other key')
                return None
            return deepcopy(value)
        if isinstance(value, list) and len(value) > 8:
            v.bad(path, 'expected at most 8 downspouts')
            return None
        return v.items(value, path, entry)

    def integer(value, path):
        if type(value) is not int or value < 0:
            v.bad(path, 'expected a nonnegative integer')
            return None
        return value

    def riser_count(value, path):
        if type(value) is not int or value <= 0:
            v.bad(path, 'expected a positive integer')
            return None
        return value

    def point(value, path):
        if not isinstance(value, list) or len(value) != 2 or not all(map(_number, value)):
            v.bad(path, 'expected a finite [x,y] point in feet')
            return None
        return list(value)

    def polygon(value, path):
        points = v.items(value, path, point)
        if points is None:
            return None
        if len(points) < 3 or len(points) != len(value):
            v.bad(path, 'polygon needs at least three valid points')
            return None
        return points

    def rect(value, path):
        if (not isinstance(value, list) or len(value) != 4 or not all(map(_number, value))
                or value[0] >= value[2] or value[1] >= value[3]):
            v.bad(path, 'expected a finite [x0,y0,x1,y1] with positive size')
            return None
        return list(value)

    def level(value, path):
        return v.fields(value, path, {'id': v.text, 'name': v.text, 'elevation': signed,
                                     'ceiling': positive, 'outline': polygon}, {'half': boolean})

    def wall(value, path):
        out = v.fields(value, path, {'level': v.text, 'from': point, 'to': point,
                                    'height': positive, 'thickness': positive, 'exterior': boolean},
                       {'id': v.text, 'role': lambda x, p: v.choice(
                           x, p, ('exterior', 'roof_bounded', 'interior'))})
        if out is not None and kind == 'draft_rooms' and out['exterior']:
            v.bad(path + '.exterior', 'rooms read may only return interior walls')
            return None
        if (out is not None and 'role' in out and (
                out['exterior'] != (out['role'] == 'exterior')
                or kind == 'draft_rooms' and out['role'] != 'interior')):
            v.bad(path + '.role', 'inconsistent with the wall exterior flag or read scope')
            del out['role']
        return out

    def opening(value, path):
        if isinstance(value, dict) and isinstance(value.get('kind'), str):
            label = ' '.join(value['kind'].lower().replace('-', ' ').split())
            value = {**value, 'kind': _OPENING_KIND_ALIASES.get(label, label)}
        notes = []
        value = _draft_opening_size(value, building or {}, context, notes)
        out = v.fields(value, path, {
            'kind': lambda x, p: v.choice(x, p, ('window', 'door', 'slider', 'bifold', 'passage', 'garage')),
            'width': positive, 'sill': v.numeric, 'head': positive},
            {'id': v.text, 'leaf_count': integer})
        if out is None:
            return None
        if ('wall' in value) == ('gable' in value):
            v.bad(path, 'reference exactly one wall or gable')
            return None
        if 'wall' in value:
            reference = v.fields(value, path, {'wall': v.text, 'at': v.numeric})
        else:
            if ('x' in value) == ('y' in value):
                v.bad(path, 'gable opening needs exactly one centre axis, x or y')
                return None
            axis = 'x' if 'x' in value else 'y'
            reference = v.fields(value, path, {
                'gable': lambda x, p: v.choice(x, p, ('front', 'rear')),
                'section': v.text, axis: signed})
        if reference is None:
            return None
        source = value.get('size_source')
        if source:
            # Keep the printed inputs so the build's second parse can verify the label.
            out['size_source'] = source
            if source == 'tag':
                out['size_tag'] = value['size_tag']
            if _number(value.get('height')) and value['height'] > 0:
                out['height'] = value['height']
        if 'leaf_count' in out and (out['leaf_count'] == 0) != (out['kind'] == 'passage'):
            v.bad(path + '.leaf_count', 'expected zero for a passage and at least one for other openings')
            del out['leaf_count']
        if value.get('head_defaulted') is True and out['kind'] in ('door', 'window') and 'wall' in reference:
            out['head_defaulted'] = True
        evidence_notes.extend(notes)
        return {**out, **reference}

    def roof_line(value, path):
        if not isinstance(value, list) or len(value) != 2:
            v.bad(path, 'expected two roof line endpoints')
            return None
        points = v.items(value, path, point)
        if len(points) != 2:
            return None
        if points[0] == points[1]:
            v.bad(path, 'roof line endpoints are coincident')
            return None
        return points

    def pitch_source(value, path):
        if value == 'printed':
            return 'drawn'
        return v.choice(value, path, ('drawn', 'photos', 'elevation', 'person', 'card', 'default'))

    def section(value, path):
        out = v.fields(value, path, {
            'id': v.text, 'kind': lambda x, p: v.choice(x, p, ('gable', 'hip', 'shed', 'flat')),
            'rect': rect, 'plate': signed, 'overhang': v.numeric}, {
            'pitch': lambda x, p: v.numeric(
                x, p, minimum=-1e308 if value.get('kind') in ('gable', 'hip')
                and value.get('pitch_source') in ('drawn', 'printed') else 0, maximum=24) if x is not None else None,
            'name': v.text, 'level': v.text,
            'dormer_of': v.text, 'span': positive, 'centre': signed,
            'ridge_line': roof_line,
            'valley_lines': lambda x, p: v.items(x, p, roof_line),
            'hip_lines': lambda x, p: v.items(x, p, roof_line),
            'bearing_deg': lambda x, p: v.numeric(x, p, maximum=360),
            'support': v.object,
            'host': lambda x, p: v.fields(x, p, {'wall': v.text, 'edge': integer}),
            'thickness_ft': lambda x, p: v.numeric(x, p, minimum=.05, maximum=2),
            'fascia': boolean,
            'edges': lambda x, p: v.items(x, p, lambda edge, q: v.fields(edge, q, {}, {
                'setting': lambda x, p: v.choice(x, p, ('sloped', 'gable', 'clip')),
                'pitch': lambda x, p: v.numeric(x, p, maximum=24),
                'overhang_ft': lambda x, p: v.numeric(x, p, maximum=6),
                'gutter': boolean, 'downspouts': downspouts,
                'wall': v.text, 'wall_offset': signed, 'wall_along_offset': signed})),
            'gutters': lambda x, p: v.fields(x, p, {}, {side: boolean for side in ('x0', 'x1', 'y0', 'y1')}),
            'downspouts': lambda x, p: v.fields(x, p, {}, {side: downspouts for side in ('x0', 'x1', 'y0', 'y1')}),
            'pitch_source': pitch_source,
            'gambrel': lambda x, p: v.fields(x, p, {
                'break_ft': lambda x, p: v.numeric(x, p, minimum=1, maximum=12),
                'lower_pitch': lambda x, p: v.numeric(x, p, minimum=8, maximum=30)}),
            'pitches': lambda x, p: v.fields(x, p, {}, {
                side: lambda x, p: v.numeric(x, p, maximum=24) for side in ('x0', 'x1', 'y0', 'y1')})})
        if out is None:
            return None
        gable_ends = value.get('gable_ends')
        if out['kind'] in ('gable', 'hip'):
            if gable_ends is not None and not isinstance(gable_ends, list):
                v.bad(path + '.gable_ends', 'expected a list')
            extra = v.fields(value, path, {'ridge': lambda x, p: v.choice(x, p, ('x', 'y'))})
            if extra is not None:
                ridge = extra['ridge']
                keys = (ridge + '0', ridge + '1')
                styles = None
                gables = (v.items(gable_ends, path + '.gable_ends',
                                  lambda x, p: v.choice(x, p, keys))
                          if isinstance(gable_ends, list) else None)
                if 'ends' in value and v.object(value['ends'], path + '.ends') is not None:
                    styles = {}
                    for end, style in value['ends'].items():
                        if (v.choice(end, path + '.ends', keys) is not None
                                and v.choice(style, path + '.ends.' + end, ('gable', 'hip', 'clip')) is not None):
                            styles[end] = style
                elif gables is not None and len(gables) == len(gable_ends):
                    styles = {end: 'gable' if end in gables else 'hip' for end in keys}
                if styles:
                    out['kind'], extra['ends'] = ridge_form(out['kind'], ridge, styles)
        elif out['kind'] == 'shed':
            extra = v.fields(value, path, {
                'low_side': lambda x, p: v.choice(x, p, ('x0', 'x1', 'y0', 'y1'))})
        else:
            extra = {}
        if extra is None:
            return None
        out = deepcopy({**out, **extra})
        source, pitch = out.get('pitch_source'), out.get('pitch')
        if pitch is None or source in ('drawn', 'photos', 'elevation', 'default'):
            out['pitch'], out['pitch_source'] = pitch_from_evidence(
                out['kind'], drawn=pitch if source == 'drawn' else None,
                elevation=pitch if source == 'elevation' else None,
                photos=pitch if source == 'photos' else None)
        if (out['kind'] in ('gable', 'hip') and source == 'drawn'
                and pitch is not None and pitch <= 0 and out['pitch_source'] == 'default'):
            evidence_notes.append(
                f"Roof {out['id']}: drawn pitch {pitch:g}:12 replaced by default {out['pitch']:g}:12.")
        notes = []
        normalize_support(out, notes)
        for note in notes:
            v.bad(path, note)
        if out.get('host', {}).get('edge', 0) > 3:
            out.pop('host')
            v.bad(path + '.host.edge', 'expected an edge index in 0..3')
        return out

    def extension(value, path):
        if v.object(value, path) is None:
            return None
        if value.get('kind') == 'awning':
            fields = {'x0': signed, 'x1': signed, 'depth': positive,
                      'eave': signed, 'brackets': integer}
        elif value.get('kind') == 'shed_continuation':
            fields = {'to_x': signed}
        else:
            v.bad(path + '.kind', 'unknown roof extension')
            return None
        return v.fields(value, path, {'kind': v.text, 'section': v.text, 'pitch': positive, **fields},
                        {'id': v.text, 'wall': v.text, 'overhang': v.numeric})

    def room(value, path):
        out = v.fields(value, path, {'name': v.text, 'level': v.text, 'polygon': polygon}, {'id': v.text})
        if out is not None and 'virtual' in value:
            edges = value['virtual']
            if (isinstance(edges, list)
                    and all(type(i) is int and 0 <= i < len(out['polygon']) for i in edges)
                    and len(set(edges)) == len(edges)):
                out['virtual'] = list(edges)
            else:
                v.bad(path + '.virtual', 'expected unique zero-based polygon edge indices')
        return out

    fixture = lambda x, p: v.fields(x, p, {
        'kind': v.text, 'level': v.text, 'at': point,
        'surface': lambda x, p: v.choice(x, p, ('ceiling', 'wall', 'floor'))},
        {'id': v.text, 'wall': v.text})
    stair = lambda x, p: v.fields(x, p, {
        'level': v.text, 'from': point, 'to': point, 'width': positive,
        'rise_to': signed}, {'id': v.text, 'to_level': v.text, 'risers': positive,
                            'riser_count': riser_count,
                            'riser_height_in': positive,
                            'up_end': lambda x, p: v.choice(x, p, ('from', 'to')),
                            'arrives_at': point,
                            'risers_source': lambda x, p: v.choice(x, p, ('drawn', 'estimated'))})
    roof = lambda x, p: v.fields(x, p, {
        'sections': lambda x, p: v.items(x, p, section)}, {
        'extensions': lambda x, p: v.items(x, p, extension)})

    def porch(value, path):
        return v.fields(value, path, {'polygon': polygon}, {
            'id': v.text, 'name': v.text, 'level': v.text, 'screened': boolean,
            'floor': signed, 'columns': lambda x, p: v.items(x, p, lambda x, p: v.fields(
                x, p, {'at': point, 'size': positive}, {'id': v.text}))})

    def anchor(value, path):
        def fraction_point(value, path):
            if (not isinstance(value, list) or len(value) != 2
                    or not all(_number(x) and 0 <= x <= 1 for x in value)):
                v.bad(path, 'expected image fractions [u,v] in 0..1')
                return None
            return list(value)
        return v.fields(value, path, {'px': fraction_point, 'at': point})

    def page(value, path):
        out = v.fields(value, path, {'image': integer, 'level': v.text,
                                    'anchors': lambda x, p: v.items(x, p, anchor)})
        if out is not None and len(out['anchors']) < 2:
            v.bad(path + '.anchors', 'at least two valid anchors are needed')
            return None
        return out

    if kind == 'roof_check':
        def additions(value, path):
            if context is None or not isinstance(value, list):
                return v.items(value, path, section)
            known = {s['id'] for s in context.get('sections', [])}
            parsed, dropped = [], set()
            for i, item in enumerate(value):
                checked = section(item, f'{path}[{i}]')
                parsed.append(checked)
                if checked is None:
                    dropped.add(i)
                elif checked['id'] in known:
                    v.bad(f'{path}[{i}]', f'duplicate section id {checked["id"]!r}')
                    dropped.add(i)
                else:
                    known.add(checked['id'])
            return [s for i, s in enumerate(parsed) if i not in dropped]

        def change(value, path):
            if v.object(value, path) is None:
                return None
            before = len(v.problems)
            out = v.fields(value, path, {'id': v.text}, {
                'kind': lambda x, p: v.choice(x, p, ('gable', 'hip', 'shed', 'flat')),
                'ridge': lambda x, p: v.choice(x, p, ('x', 'y')),
                'low_side': lambda x, p: None if x is None else v.choice(x, p, ('x0', 'x1', 'y0', 'y1')),
                'rect': rect, 'plate': signed, 'pitch': lambda x, p: v.numeric(x, p, maximum=24)})
            if out is not None and 'low_side' in value and value['low_side'] is None:
                out['low_side'] = None
            return out if len(v.problems) == before else None

        checked = v.fields(answer, kind, {
            'changes': lambda x, p: v.items(x, p, change),
            'add': additions,
            'remove': lambda x, p: v.items(x, p, v.text)}, {
            'notes': lambda x, p: v.items(x, p, v.text)}) or {}
        if evidence_notes:
            checked['notes'] = list(dict.fromkeys([*checked.get('notes', []), *evidence_notes]))
        return checked

    if kind == 'draft_rooms':
        building = answer
        out = v.fields(answer, kind, {'rooms': lambda x, p: v.items(x, p, room)},
                       {'walls': lambda x, p: v.items(x, p, wall),
                        'openings': lambda x, p: v.items(x, p, opening)}) or {}
        notes = answer.get('notes') if isinstance(answer, dict) else None
        if isinstance(notes, list):
            out['notes'] = [note for note in notes if isinstance(note, str)]
        out.setdefault('walls', [])
        for item in out.get('rooms', []):
            if not item['name'].strip():
                item['name'] = 'Room'
        if context and context.get('level'):
            for key in ('rooms', 'walls'):
                kept = []
                for i, item in enumerate(out.get(key, [])):
                    if item['level'] != context['level']:
                        v.bad(f'draft_rooms.{key}[{i}].level',
                              f"outside the requested level {context['level']}")
                    else:
                        kept.append(item)
                if key in out:
                    out[key] = kept
        if evidence_notes:
            out['notes'] = list(dict.fromkeys([*out.get('notes', []), *evidence_notes]))
        return out

    building_fields = {
        'levels': lambda x, p: v.items(x, p, level),
        'walls': lambda x, p: v.items(x, p, wall),
        'openings': lambda x, p: v.items(x, p, opening),
        'fixtures': lambda x, p: v.items(x, p, fixture),
        'rooms': lambda x, p: v.items(x, p, room), 'roof': roof,
        'porch': lambda x, p: None if x is None else porch(x, p),
        'porches': lambda x, p: v.items(x, p, porch),
        'stairs': lambda x, p: v.items(x, p, stair),
    }
    building = v.object(answer.get('building'), kind + '.building')
    out = {'pages': v.items(answer.get('pages', []), kind + '.pages', page) or []}
    if building is not None:
        checked = v.fields(building, kind + '.building', {}, {
            **building_fields, 'id': v.text, 'name': v.text, 'position': point,
            'rotation': signed, 'base': signed})
        if building.get('porch') is None and 'porch' in building:
            # Null explicitly describes an absent optional porch.
            checked['porch'] = None
        if kind == 'draft':
            for name in ('levels', 'walls', 'openings', 'rooms', 'roof', 'stairs'):
                if name not in building:
                    v.bad(kind + '.building.' + name, 'missing field')
        elif len(checked.get('levels', [])) > 1:
            v.bad(kind + '.building.levels', 'per-level read must contain only one level')
            checked['levels'] = []
        out['building'] = checked
    for name, validate in (('checks', v.object), ('notes', lambda x, p: v.items(x, p, v.text))):
        if name in answer:
            parsed = validate(answer[name], kind + '.' + name)
            if parsed is not None:
                # Do not share mutable checks with the caller's answer.
                out[name] = json.loads(json.dumps(parsed))
    if 'heights' in out.get('checks', {}):
        def nonempty(value, path):
            text = v.text(value, path)
            if text is not None and not text.strip():
                v.bad(path, 'expected nonempty text')
                return None
            return text

        def height(value, path):
            before = len(v.problems)
            checked = v.fields(value, path, {
                'level': nonempty,
                'field': lambda x, p: v.choice(x, p, ('elevation', 'ceiling', 'plate', 'framing')),
                'value': signed,
                'source': lambda x, p: v.choice(x, p, ('note', 'section', 'elevation', 'photo', 'typical')),
                'scale_ref': nonempty}, {'photo': lambda x, p: integer(x, p) if x is not None else None})
            return checked if len(v.problems) == before else None

        checked = v.items(out['checks']['heights'], kind + '.checks.heights', height)
        if checked is None:
            out['checks'].pop('heights')
        else:
            out['checks']['heights'] = checked
    if evidence_notes:
        out['notes'] = list(dict.fromkeys([*out.get('notes', []), *evidence_notes]))
    return out


def _parse_heights(answer, v, context):
    context = context or {}
    level_order = [l['id'] for l in context.get('levels', [])]
    openings = {o['id']: o['kind'] for o in context.get('openings', [])}
    sizes = context.get('photo_sizes', [])
    row = lambda x, p: v.numeric(x, p, maximum=100_000)
    seen = set()

    def photo(value, path):
        def index(x, p):
            if type(x) is int and 0 <= x < context.get('photo_count', math.inf) and x not in seen:
                return x
            v.bad(p, 'expected a unique attached photo index')

        def reference(x, p):
            parsed = v.fields(x, p, {'kind': lambda x, p: v.choice(
                x, p, (*HEIGHT_REFERENCE_INCHES, 'printed', 'siding')), 'bottom': row, 'top': row})
            if parsed is None:
                return None
            if parsed['bottom'] - parsed['top'] < 1:
                v.bad(p, 'reference bottom must be at least one pixel below its top')
                return None
            if parsed['kind'] not in HEIGHT_REFERENCE_INCHES:
                inches = v.numeric(x.get('inches'), p + '.inches', positive=True, maximum=1200)
                if inches is None:
                    return None
                parsed['inches'] = inches
            return parsed

        parsed = v.fields(value, path, {'photo': index, 'reference': reference, 'levels': v.object})
        if parsed is None:
            return None
        ref = parsed['reference']
        raw_ref = value['reference']
        allowed = HEIGHT_REFERENCE_OPENINGS.get(ref['kind'], ())
        ref_path = path + '.reference.'
        if 'opening' in raw_ref:
            oid = raw_ref['opening']
            if _known(oid, openings) and openings[oid] in allowed:
                ref['opening'] = oid
            else:
                v.bad(ref_path + 'opening', 'expected a matching opening id from context')
        if 'corners' in raw_ref:
            size = sizes[parsed['photo']] if parsed['photo'] < len(sizes) else (math.inf, math.inf)
            if allowed and _height_reference_corners(raw_ref['corners'], size):
                ref['corners'] = raw_ref['corners']
            else:
                v.bad(ref_path + 'corners', 'expected in-photo corners in top-left clockwise order, at least 8 pixels per edge')
        if 'square_on' in raw_ref:
            if allowed and type(raw_ref['square_on']) is bool:
                ref['square_on'] = raw_ref['square_on']
            else:
                v.bad(ref_path + 'square_on', 'expected true or false for a door reference')
        levels = {}
        for lid, measurement in parsed['levels'].items():
            p = f'{path}.levels.{lid}'
            if level_order and lid not in level_order:
                v.bad(p, 'unknown level')
                continue
            before = len(v.problems)
            rows = v.fields(measurement, p, {}, {'floor': row, 'plate': row})
            if len(v.problems) != before:
                return None
            if rows:
                levels[lid] = rows
        last = math.inf
        kept = set()
        for lid in (level_order or levels):
            if lid not in levels:
                continue
            rows = levels[lid]
            ordered = [rows[field] for field in ('floor', 'plate') if field in rows]
            if any(a <= b for a, b in zip([last, *ordered], ordered)):
                v.bad(f'{path}.levels.{lid}', 'floor and plate rows must ascend in storey order')
                continue
            kept.add(lid)
            last = ordered[-1]
        if levels and not kept:
            return None
        seen.add(parsed['photo'])
        return {**parsed, 'levels': {lid: rows for lid, rows in levels.items() if lid in kept}}

    photos = v.items(answer.get('photos'), 'heights.photos', photo)
    out = {'photos': photos} if photos is not None else {}
    if 'unsupported' in answer:
        measured = {(p['photo'], lid) for p in photos or [] for lid in p['levels']}

        def unsupported(value, path):
            item = v.fields(value, path, {'photo': v.numeric, 'level': v.text, 'reason': v.text})
            if item is None:
                return None
            index, lid = item['photo'], item['level']
            if type(index) is not int or index >= context.get('photo_count', math.inf):
                v.bad(path + '.photo', 'expected an attached photo index')
                return None
            if not lid.strip() or (level_order and lid not in level_order):
                v.bad(path + '.level', 'unknown level')
                return None
            if not item['reason'].strip():
                v.bad(path + '.reason', 'expected a reason')
                return None
            if (index, lid) in measured:
                v.bad(path, 'storey already has measured rows in this photo')
                return None
            return item

        items = v.items(answer['unsupported'], 'heights.unsupported', unsupported)
        if items is not None:
            out['unsupported'] = items
    return out


def _photo_point(point, size):
    return (isinstance(point, list) and len(point) == 2 and all(map(_number, point))
            and 0 <= point[0] < size[0] and 0 <= point[1] < size[1])


def _photo_points(value, size, count):
    return (isinstance(value, list) and len(value) == count and all(_photo_point(p, size) for p in value)
            and len({tuple(p) for p in value}) == count)


def _height_reference_corners(corners, size):
    if not _photo_points(corners, size, 4):
        return False
    edges = [(b[0] - a[0], b[1] - a[1]) for a, b in zip(corners, corners[1:] + corners[:1])]
    top, right, bottom, left = edges
    return (top[0] > 0 and right[1] > 0 and bottom[0] < 0 and left[1] < 0
            and all(math.hypot(*edge) >= 8 for edge in edges)
            and all(a[0] * b[1] > a[1] * b[0] for a, b in zip(edges, edges[1:] + edges[:1])))


def _known(value, ids):
    return isinstance(value, str) and value in ids


def _photo_openings(raw, out, size, ids, v, path):
    seen = {item['id'] for item in out}
    for j, opening in enumerate(raw):
        if (not isinstance(opening, dict) or not _known(opening.get('id'), ids)
                or opening['id'] in seen or not _photo_points(opening.get('corners'), size, 4)):
            v.bad(f'{path}.openings[{j}]', 'dropped an unknown, duplicate or invalid opening mark')
            continue
        corners = opening['corners']
        edges = [(b[0] - a[0], b[1] - a[1]) for a, b in zip(corners, corners[1:] + corners[:1])]
        turns = [a[0] * b[1] - a[1] * b[0] for a, b in zip(edges, edges[1:] + edges[:1])]
        if max(turns) >= -1:
            v.bad(f'{path}.openings[{j}]', 'dropped corners outside the supplied rectangular order')
            continue
        out.append({'id': opening['id'], 'corners': corners})
        seen.add(opening['id'])


def _parse_facade_measure(answer, v, context):
    from services.twin_facade_photos import parse_marks

    fragment, problems = parse_marks(answer, context)
    v.problems.extend(problems)
    return fragment


def _parse_roof_measure(answer, v, context):
    sizes = context.get('photo_sizes', [])
    openings = {row['id'] for row in context.get('openings', [])}
    blocks = {row['id'] for row in context.get('blocks', [])}
    sides = ('front', 'rear', 'left', 'right')
    if not all(isinstance(answer.get(key), list) for key in ('photos', 'unsupported')):
        v.bad('roof_measure', 'expected photos and unsupported lists')
        return {}

    def photo_row(row):
        return isinstance(row, dict) and type(row.get('photo')) is int and 0 <= row['photo'] < len(sizes)

    def block_list(ids):
        return (isinstance(ids, list) and ids and all(_known(key, blocks) for key in ids)
                and len(set(ids)) == len(ids))

    photos, unsupported = {}, []
    for i, row in enumerate(answer['photos']):
        path = f'roof_measure.photos[{i}]'
        if not photo_row(row):
            v.bad(path, 'expected a photo index')
            continue
        if not any(isinstance(row.get(key), list) for key in ('openings', 'roofs', 'breaks')):
            v.bad(path, 'expected opening, roof and break lists')
            continue
        index = row['photo']
        size = sizes[index]
        out = photos.setdefault(index, {'photo': index, 'openings': [], 'roofs': [], 'breaks': []})
        lists = {}
        for key in ('openings', 'roofs', 'breaks'):
            value = row.get(key)
            if not isinstance(value, list):
                v.bad(f'{path}.{key}', 'expected a list')
                value = []
            lists[key] = value
        _photo_openings(lists['openings'], out['openings'], size, openings, v, path)
        if 'gables' in row:
            out.setdefault('gables', [])
            if not isinstance(row['gables'], list):
                v.bad(path + '.gables', 'expected a list')
            else:
                for j, gable in enumerate(row['gables']):
                    low = gable.get('low') if isinstance(gable, dict) else None
                    if (not isinstance(gable, dict) or gable.get('side') not in sides
                            or type(gable.get('main')) is not bool or not _photo_point(gable.get('peak'), size)
                            or not isinstance(low, list) or len(low) != 2 or not any(p is not None for p in low)
                            or not all(p is None or _photo_point(p, size) for p in low)):
                        v.bad(f'{path}.gables[{j}]', 'dropped an invalid gable mark')
                        continue
                    out['gables'].append({'block': gable['block'] if _known(gable.get('block'), blocks) else None,
                                          'side': gable['side'], 'main': gable['main'],
                                          'peak': gable['peak'], 'low': low})
        for j, pair in enumerate(lists['breaks']):
            if block_list(pair) and len(pair) == 2:
                out['breaks'].append(pair)
            else:
                v.bad(f'{path}.breaks[{j}]', 'expected two distinct block ids')
        for j, roof in enumerate(lists['roofs']):
            where = f'{path}.roofs[{j}]'
            if not isinstance(roof, dict) or not block_list(roof.get('blocks')):
                v.bad(where, 'expected distinct known block ids')
                continue
            item = {'blocks': roof['blocks']}
            if (ridge := roof.get('ridge')) is not None:
                seen = ridge.get('ends_seen') if isinstance(ridge, dict) else None
                if (isinstance(seen, list) and len(seen) == 2 and all(type(end) is bool for end in seen)
                        and _photo_points(ridge.get('points'), size, 2)):
                    item['ridge'] = {'points': ridge['points'], 'ends_seen': seen}
                else:
                    v.bad(f'{where}.ridge', 'invalid ridge mark')
            if (peak := roof.get('peak')) is not None:
                if (isinstance(peak, dict) and peak.get('side') in sides
                        and _photo_point(peak.get('point'), size)):
                    item['peak'] = {'side': peak['side'], 'point': peak['point']}
                else:
                    v.bad(f'{where}.peak', 'invalid peak mark')
            eaves = roof.get('eaves', [])
            if not isinstance(eaves, list):
                v.bad(f'{where}.eaves', 'expected a list of eave marks')
                eaves = []
            for k, eave in enumerate(eaves):
                if (isinstance(eave, dict) and eave.get('side') in sides
                        and _photo_points(eave.get('points'), size, 2)):
                    item.setdefault('eaves', []).append({'side': eave['side'], 'points': eave['points']})
                else:
                    v.bad(f'{where}.eaves[{k}]', 'invalid eave mark')
            out['roofs'].append(item)
    for i, row in enumerate(answer['unsupported']):
        if (photo_row(row) and _known(row.get('block'), blocks)
                and isinstance(row.get('reason'), str) and row['reason'].strip()):
            unsupported.append({'photo': row['photo'], 'block': row['block'], 'reason': row['reason'].strip()[:400]})
        else:
            v.bad(f'roof_measure.unsupported[{i}]', 'expected a photo index, block id and reason')
    if not photos and answer['photos'] and not unsupported:
        return {}
    return {'photos': list(photos.values()), 'unsupported': unsupported}


def _parse_gable_trace(answer, v, context):
    if not isinstance(answer.get('gables'), list):
        v.bad('gable_trace.gables', 'expected a list')
        return {}
    crops = {c['crop']: c for c in context.get('crops', []) if isinstance(c, dict) and type(c.get('crop')) is int}
    out, seen = [], set()
    for i, row in enumerate(answer['gables']):
        path = f'gable_trace.gables[{i}]'
        index = row.get('crop') if isinstance(row, dict) else None
        if type(index) is not int or index not in crops or index in seen:
            v.bad(path, 'unknown or repeated crop index')
            continue
        seen.add(index)
        size = crops[index]['size']
        if (type(row.get('sure')) is not bool or any(key not in row for key in ('peak', 'left', 'right'))
                or row.get('peak') is not None and not _photo_point(row['peak'], size)
                or any(row.get(key) is not None and (not isinstance(row[key], list)
                    or len(row[key]) not in (2, 3) or not _photo_points(row[key], size, len(row[key])))
                       for key in ('left', 'right'))):
            v.bad(path, 'expected in-crop points, two or three points per edge, and sure true or false')
            continue
        out.append({key: row[key] for key in ('crop', 'peak', 'left', 'right', 'sure')})
    return {'gables': out}


def _parse_porch_measure(answer, v, context):
    sizes = context.get('photo_sizes', [])
    porch_ids = {p['id'] for p in context.get('porches', [])}
    opening_ids = {r['id'] for r in context.get('openings', [])}
    if not all(isinstance(answer.get(field), list) for field in ('photos', 'unsupported')):
        v.bad('porch_measure', 'expected photos and unsupported lists')
        return {}
    if any(isinstance(r, dict) and ('whole_front' in r or 'wall_ref' in r) for r in [*answer['photos'], *answer['unsupported']]):
        v.bad('porch_measure', 'recording uses the retired porch photo contract')
        return {}

    def known(value, ids):
        return isinstance(value, str) and value in ids

    def photo_index(value):
        return type(value) is int and 0 <= value < len(sizes)

    photos, unsupported = {}, []
    for i, row in enumerate(answer['photos']):
        path = f'porch_measure.photos[{i}]'
        if (not isinstance(row, dict) or not photo_index(row.get('photo'))
                or not isinstance(row.get('openings'), list) or not isinstance(row.get('porches'), list)):
            v.bad(path, 'expected a photo index and opening and porch lists')
            continue
        index = row['photo']
        size = sizes[index]
        out = photos.setdefault(index, {'photo': index, 'openings': [], 'porches': []})
        _photo_openings(row['openings'], out['openings'], size, opening_ids, v, path)
        seen_porches = {item['porch']: item for item in out['porches']}
        for j, porch in enumerate(row['porches']):
            if not isinstance(porch, dict) or not known(porch.get('porch'), porch_ids):
                v.bad(f'{path}.porches[{j}]', 'unknown porch')
                continue
            pid = porch['porch']
            if pid in seen_porches:
                seen_porches[pid]['hidden_possible'] = True
                v.bad(f'{path}.porches[{j}]', 'duplicate porch makes its count undecided')
                continue
            uncertain = type(porch.get('hidden_possible')) is not bool or porch['hidden_possible']
            posts = []
            seen_shafts = set()
            marks = porch.get('posts')
            if not isinstance(marks, list):
                uncertain, marks = True, []
                v.bad(f'{path}.porches[{j}].posts', 'expected a list of post marks')
            for k, mark in enumerate(marks):
                shaft = mark.get('shaft') if isinstance(mark, dict) else None
                if (not _photo_points(shaft, size, 2) or math.dist(*shaft) < 6
                        or mark.get('base') is not None and not _photo_point(mark['base'], size)):
                    v.bad(f'{path}.porches[{j}].posts[{k}]', 'bad post mark makes its porch count undecided')
                    uncertain = True
                    continue
                signature = tuple(sorted(map(tuple, shaft)))
                if signature in seen_shafts:
                    v.bad(f'{path}.porches[{j}].posts[{k}]', 'duplicate shaft makes its porch count undecided')
                    uncertain = True
                    continue
                seen_shafts.add(signature)
                posts.append({'shaft': shaft, **({'base': mark['base']} if mark.get('base') is not None else {})})
            item = {'porch': pid, 'posts': posts, 'hidden_possible': uncertain}
            out['porches'].append(item)
            seen_porches[pid] = item

    for i, row in enumerate(answer['unsupported']):
        if (not isinstance(row, dict) or not photo_index(row.get('photo'))
                or row.get('porch') is not None and not known(row['porch'], porch_ids)
                or not isinstance(row.get('reason'), str) or not row['reason'].strip()):
            v.bad(f'porch_measure.unsupported[{i}]', 'expected a photo index, optional porch and reason')
            continue
        unsupported.append({'photo': row['photo'], 'reason': row['reason'].strip()[:400],
                            **({'porch': row['porch']} if row.get('porch') is not None else {})})
    if not photos and answer['photos'] and not unsupported:
        return {}
    return {'photos': list(photos.values()), 'unsupported': unsupported}


def _parse_photo_read(kind, answer, v, context):
    """Keep observed sides only; roof-form derivation belongs to the caller."""
    sides = ('front', 'rear', 'left', 'right')
    known = ({b.get('id') for b in context.get('blocks', [])
              if isinstance(b, dict) and isinstance(b.get('id'), str)}
             if context is not None else None)

    def block_id(value, path):
        value = v.text(value, path)
        if value is None:
            return None
        if not value or (known is not None and value not in known):
            v.bad(path, f'unknown block id {value!r}')
            return None
        return value

    if kind == 'photo_map':
        def block(value, path):
            return v.fields(value, path, {
                'id': block_id,
                'sides': lambda x, p: v.items(x, p, lambda s, q: v.choice(s, q, sides))})

        # Validate independently so one bad field does not discard good blocks.
        return v.fields(answer, kind, {}, {
            'from_side': lambda x, p: v.choice(x, p, sides + (
                'front-left', 'front-right', 'rear-left', 'rear-right', 'none')),
            'blocks': lambda x, p: v.items(x, p, block)}) or {}

    def photo_index(value, path):
        if type(value) is not int or value < 0:
            v.bad(path, 'expected a nonnegative photo integer index')
            return None
        return value

    def observation(value, path):
        return v.fields(value, path, {
            'kind': lambda x, p: v.choice(x, p, (
                'gable_end', 'clipped_gable_end', 'dormer', 'slope', 'hidden'))}, {
            'centre': v.numeric,
            'width': lambda x, p: v.numeric(x, p, positive=True),
            'photo': photo_index})

    def side_map(value, path):
        if v.object(value, path) is None:
            return None
        out = {}
        for side, item in value.items():
            if v.choice(side, path + '.' + str(side), sides) is None:
                continue
            checked = (v.items(item, path + '.' + side, observation) if isinstance(item, list)
                       else observation(item, path + '.' + side))
            if checked is not None:
                out[side] = checked
        return out

    blocks = v.object(answer.get('blocks'), kind + '.blocks')
    if blocks is None:
        return {}
    out = {}
    for bid, item in blocks.items():
        path = kind + '.blocks.' + str(bid)
        if block_id(bid, path) is None:
            continue
        checked = v.fields(item, path, {'sides': side_map}, {
            'pitch': lambda x, p: v.numeric(x, p, maximum=24),
            'low_side': lambda x, p: v.choice(x, p, ('x0', 'x1', 'y0', 'y1')),
            'slope_vs_neighbours': lambda x, p: v.choice(x, p, ('lower', 'same', 'steeper'))})
        if checked is not None:
            out[bid] = checked
    return {'blocks': out}


def _parse_detail(kind, answer, v, context):
    def point(value, path):
        if not isinstance(value, list) or len(value) != 2 or not all(map(_number, value)):
            v.bad(path, 'expected a finite [x,y] point in pixels')
            return None
        return value

    def boolean(value, path):
        if type(value) is not bool:
            v.bad(path, 'expected a boolean')
            return None
        return value

    def image_index(value, path):
        if type(value) is not int or value < 0 or (context is not None and value >= len(views)):
            v.bad(path, 'expected an index of a supplied image')
            return None
        return value

    def items(validate):
        return lambda value, path: v.items(value, path, validate)

    def positive(value, path):
        return v.numeric(value, path, positive=True)

    def confidence(value, path):
        return v.numeric(value, path, maximum=1)

    segment = {'from': point, 'to': point}
    if kind == 'stair_detail':
        views = (context or {}).get('views', [])
        def view(value, path):
            result = v.fields(value, path, {'image': image_index},
                              {'arrow_start': point, 'arrow_tip': point, 'open_landing': point,
                               'breaks': items(lambda x, p: v.fields(x, p, segment)),
                               'same_aperture': boolean,
                               'landing_confidence': confidence, 'arrow_confidence': confidence,
                               'confidence': confidence})
            if result is not None and context is not None:
                result['level'] = views[result['image']]['level']
                result['role'] = views[result['image']].get('role')
            return result
        return v.fields(answer, kind, {}, {'views': items(view)})

    def wall(value, path):
        return v.fields(value, path, {**segment, 'class': lambda x, p: v.choice(x, p, ('solid', 'dashed')),
                                      'exterior': boolean},
                        {'id': v.text, 'thickness': positive, 'junctions': items(point),
                         'confidence': confidence})

    def opening(value, path):
        return v.fields(value, path, {'centre': point, 'width': positive,
                        'kind': lambda x, p: v.choice(x, p, ('window', 'door', 'slider', 'bifold', 'passage', 'garage'))},
                        {'wall': v.text, 'swing': v.text, 'head': positive, 'sill': v.numeric,
                         'leaf_count': lambda x, p: v.choice(x, p, (1, 2)), 'confidence': confidence})

    def dimension(value, path):
        return v.fields(value, path, {'a': point, 'b': point, 'feet': positive},
                        {'text': v.text, 'confidence': confidence})

    return v.fields(answer, kind, {}, {'walls': items(wall), 'openings': items(opening),
                                      'dimensions': items(dimension)})


def parse(kind, answer, context=None):
    """Validate a JSON value without I/O or input mutation; drop invalid pieces.

    Problems name the affected field/index. Missing/invalid top-level fields are
    omitted; an explicitly supplied list remains a list even if all items fail.
    """
    v = _Validator()
    if not isinstance(kind, str) or kind not in KINDS:
        return {}, ['kind: unknown read kind']
    if v.object(answer, kind) is None:
        return {}, v.problems
    if kind == 'heights':
        return _parse_heights(answer, v, context), v.problems
    if kind == 'porch_measure':
        return _parse_porch_measure(answer, v, context or {}) or {}, v.problems
    if kind == 'roof_measure':
        return _parse_roof_measure(answer, v, context or {}), v.problems
    if kind == 'gable_trace':
        return _parse_gable_trace(answer, v, context or {}), v.problems
    if kind == 'facade_measure':
        return _parse_facade_measure(answer, v, context or {}), v.problems
    if kind in ('draft_tiles', 'stair_detail'):
        return _parse_detail(kind, answer, v, context), v.problems
    if kind in ('photo_map', 'roof_observe'):
        fragment = _parse_photo_read(kind, answer, v, context)
        return fragment, v.problems
    if kind in THINKING:
        fragment = _parse_draft(kind, answer, v, context)
        if kind == 'roof_check' and context is not None:
            known = {s['id'] for s in context.get('sections', [])}
            for key in ('changes', 'remove'):
                kept = []
                for i, item in enumerate(fragment.get(key, [])):
                    sid = item['id'] if key == 'changes' else item
                    if sid not in known:
                        v.bad(f'roof_check.{key}[{i}]', f'unknown section id {sid!r}')
                    else:
                        kept.append(item)
                if key in fragment:
                    fragment[key] = kept
        return fragment, v.problems

    positive = lambda value, path: v.numeric(value, path, positive=True)
    confidence = lambda value, path: v.numeric(value, path, maximum=1)
    nullable_text = lambda value, path: '' if value is None else v.text(value, path)
    wing = lambda value, path: v.fields(value, path, {'name': v.text, 'box': v.box})
    segment = {'from': v.point, 'to': v.point}

    def nullable_box(value, path):
        return None if value is None else v.box(value, path)

    def page(value, path):
        if v.object(value, path) is None:
            return None
        before = len(v.problems)
        number = value.get('page')
        if type(number) is not int or number < 1:
            v.bad(path + '.page', 'expected a positive page integer')
        role = v.choice(value.get('role'), path + '.role',
                        ('floor', 'roof', 'plot', 'survey', 'landscape', 'elevation', 'other'))
        level = nullable_text(value.get('level'), path + '.level')
        box = nullable_box(value.get('box'), path + '.box')
        if len(v.problems) != before:
            return None
        out = {'page': number, 'role': role, 'level': None if value.get('level') is None else level, 'box': box}
        if value.get('elsewhere') is not None:
            elsewhere = v.text(value['elsewhere'], path + '.elsewhere')
            if elsewhere is not None:
                out['elsewhere'] = elsewhere
        return out

    def wall(value, path):
        def boolean(value, path):
            if type(value) is not bool:
                v.bad(path, 'expected a boolean')
                return None
            return value
        return v.fields(value, path, {**segment, 'exterior': boolean}, {'thickness_in': positive})

    def section(value, path):
        out = v.fields(value, path, {
            'kind': lambda x, p: v.choice(x, p, ('hip', 'gable', 'shed')),
            'box': v.box, 'ridge': lambda x, p: v.choice(x, p, ('x', 'y'))})
        if out is None:
            return None
        low = value.get('low_side')
        if low is not None and v.choice(low, path + '.low_side', ('x0', 'x1', 'y0', 'y1')) is None:
            return None
        out['low_side'] = low
        return out

    def materials(value, path):
        if v.object(value, path) is None:
            return None
        out = {}
        for role, material in value.items():
            if not isinstance(role, str):
                v.bad(path, 'material role must be a string')
                continue
            parsed = v.fields(material, path + '.' + role, {'id': v.text}, {'color': v.text})
            if parsed is not None:
                if 'color' in parsed and not re.fullmatch(r'#[0-9a-fA-F]{6}', parsed['color']):
                    v.bad(path + '.' + role + '.color', 'expected #rrggbb')
                    del parsed['color']
                out[role] = parsed
        return out

    def photo(value, path):
        def index(value, path):
            if type(value) is not int or value < 0:
                v.bad(path, 'expected a nonnegative photo index')
                return None
            return value

        return v.fields(value, path, {'index': index, 'parts': lambda x, p: v.items(x, p, v.text)})

    def shell(value, path):
        out = v.fields(value, path, {'building': v.text, 'storeys': v.numeric,
                                    'roof': v.text, 'pitch': v.numeric,
                                    'confidence': confidence, 'why': v.text})
        if out is not None:
            try:
                checked = twin_place.check_shell(out)
            except ValueError as exc:
                v.bad(path, str(exc))
                return None
            out['pitch'] = checked['pitch']
        return out

    def plot_edge(value, path, *, distance=False):
        def index(value, path):
            lot = answer.get('lot')
            if (type(value) is not int or not isinstance(lot, list)
                    or not 0 <= value < len(lot) or len(out.get('lot', [])) != len(lot)):
                v.bad(path, 'expected an index into a lot with no dropped vertices')
                return None
            return value
        return v.fields(value, path, {'edge': index, 'feet': v.numeric if distance else positive})

    def lot_ties(value, path):
        ties = v.items(value, path, lambda x, p: plot_edge(x, p, distance=True))
        if ties is not None and len(ties) != len({tie['edge'] for tie in ties}):
            v.bad(path, 'expected ties to distinct lot edges')
            return None
        return ties

    def plot_building(value, path):
        building = v.fields(value, path, {'name': v.text, 'outline': v.polygon}, {
            'body_outline': v.polygon, 'lot_ties': lot_ties,
            'body_dimensions': lambda x, p: v.fields(x, p, {}, {'width_ft': positive, 'depth_ft': positive})})
        if building is None or 'projections' not in value:
            return building
        body = building.get('body_outline') or []
        stable_indices = len(body) >= 3 and len(body) == len(value['body_outline'])

        def projection(row, path):
            parsed = v.fields(row, path, {'feet': positive, 'label': v.text})
            if parsed is None:
                return None
            if parsed['feet'] >= 40:
                v.bad(path + '.feet', 'projection must be under 40 feet')
                return None
            if not _projection_label_matches(parsed['label'], parsed['feet']):
                v.bad(path + '.label', 'expected a printed dimension matching feet')
                return None
            key = 'edge' if 'edge' in row or type(row.get('side')) is int else 'side'
            side = row.get('edge', row.get('side'))
            if key == 'edge':
                if (not stable_indices or type(side) is not int or not 0 <= side < len(body)
                        or body[side] == body[(side + 1) % len(body)]):
                    v.bad(path + '.edge', 'expected an existing body edge with no dropped vertices')
                    return None
            elif not stable_indices or side not in ('front', 'rear', 'left', 'right'):
                v.bad(path + '.side', 'expected front, rear, left or right on an enclosed body outline')
                return None
            return {key: side, **parsed}

        rows = v.items(value['projections'], path + '.projections', projection)
        if rows is not None:
            building['projections'] = rows
        return building

    def retaining_wall(row, path):
        required = {**segment, 'height_ft': positive}
        if isinstance(row, dict) and 'line' in row:
            line = row['line']
            line_path = path + '.line'
            if isinstance(line, list) and len(line) == 2:
                start = v.point(line[0], line_path)
                end = v.point(line[1], line_path)
                if start is not None and end is not None:
                    return v.fields({**row, 'from': start, 'to': end}, path, required)
            else:
                v.bad(line_path, 'expected a list of exactly two points')
            if 'from' not in row or 'to' not in row:
                return None
        return v.fields(row, path, required)

    lists = {
        'edges': plot_edge,
        'photos': photo, 'shells': shell,
        'pages': page,
        'wings': wing,
        'walls': wall,
        'openings': lambda x, p: v.fields(x, p, {
            'at': v.point, 'kind': lambda x, p: v.choice(x, p, ('window', 'door', 'slider', 'bifold', 'passage', 'garage')),
            'width_ft': positive, 'sill_ft': v.numeric, 'head_ft': positive}),
        'rooms': lambda x, p: v.fields(x, p, {'name': v.text, 'polygon': v.polygon}),
        'sections': section,
        # A reader may echo the section context object instead of just its id.
        'pitches': lambda x, p: v.fields(x, p, {'section': lambda x, p: v.text(x.get('id') if isinstance(x, dict) else x, p), 'pitch': v.numeric},
                                        {'confidence': confidence, 'why': v.text}),
        'buildings': plot_building,
        'hardscape': lambda x, p: v.fields(x, p, {'kind': v.text, 'polygon': v.polygon}),
        'retaining_walls': retaining_wall,
    }
    fields = {
        'sheet_roles': ('pages',),
        'outline': ('dimension', 'outline', 'wings'),
        'walls': ('walls',), 'openings': ('openings',), 'rooms': ('rooms',),
        'registration': ('dimension', 'lower_outline', 'outline', 'wings'),
        'roof': ('outline', 'sections'), 'pitch': ('pitches',),
        'plot': ('scale', 'lot', 'edges', 'street_edge', 'buildings'),
        'site': ('pool', 'hardscape', 'fire_pit', 'retaining_walls'),
        'finishes': ('materials',),
        'photo_parts': ('photos', 'shells'),
    }[kind]
    out = {}
    for name in fields:
        path = kind + '.' + name
        if name not in answer:
            # Wings and individual site features are optional.
            if (name != 'wings' and kind != 'site'
                    and not (kind == 'plot' and name in ('scale', 'edges'))
                    and not (kind == 'registration' and name == 'lower_outline')):
                v.bad(path, 'missing field')
            continue
        value = answer[name]
        if kind == 'plot' and name in ('scale', 'edges') and value is None:
            continue
        if name in lists:
            parsed = v.items(value, path, lists[name])
        elif name in ('dimension', 'scale'):
            parsed = v.dimension(value, path)
        elif name in ('outline', 'lower_outline', 'lot'):
            parsed = v.polygon(value, path)
        elif name == 'materials':
            parsed = materials(value, path)
        elif name == 'pool':
            parsed = v.fields(value, path, {'polygon': v.polygon}, {'depth_ft': positive})
        elif name == 'fire_pit':
            parsed = v.fields(value, path, {'at': v.point, 'radius_ft': positive})
        else:  # Clamping keeps indices; dropping a vertex shifts them.
            parsed = None
            lot = answer.get('lot')
            if (isinstance(value, list) and len(value) == 2 and isinstance(lot, list)
                    and all(type(i) is int and 0 <= i < len(lot) for i in value)
                    and value[0] != value[1] and len(out.get('lot', [])) == len(lot)):
                parsed = list(value)
            else:
                v.bad(path, 'expected two distinct indices into a lot with no dropped vertices')
        if parsed is not None:
            if kind == 'plot' and name == 'edges':
                unique = {}
                for row in parsed:
                    unique.setdefault(row['edge'], row)
                parsed = list(unique.values())
            out[name] = parsed
    if (kind == 'plot' and not (out.get('edges') or out.get('scale'))
            and not any(p.startswith(('plot.scale:', 'plot.scale.')) for p in v.problems)):
        v.bad('plot.scale', 'expected printed edges or a scale dimension')
    for name, validate in (('confidence', confidence), ('why', v.text)):
        if name in answer:
            parsed = validate(answer[name], kind + '.' + name)
            if parsed is not None:
                out[name] = parsed
    return out, v.problems


def _usable(kind, fragment, problems):
    if kind == 'gable_trace':
        return isinstance(fragment.get('gables'), list)
    if kind == 'facade_measure':
        return all(key in fragment for key in ('corners', 'floors', 'eaves', 'openings'))
    if kind in PHOTO_MEASURES:
        return 'photos' in fragment and 'unsupported' in fragment
    if kind in ('draft_tiles', 'stair_detail'):
        return not problems or any(fragment.values())
    if kind == 'heights':
        return 'photos' in fragment and (bool(fragment['photos']) or not problems)
    if kind == 'photo_map':
        return ('from_side' in fragment and 'blocks' in fragment
                and (bool(fragment['blocks']) or not problems))
    if kind == 'roof_check':
        return (all(key in fragment for key in ('changes', 'add', 'remove'))
                and (not problems or any(fragment[key] for key in ('changes', 'add', 'remove'))))
    if kind in ('draft', 'draft_level'):
        building = fragment.get('building', {})
        return bool(building.get('levels')) or (
            kind == 'draft_level' and bool(building.get('roof', {}).get('sections')))
    if kind == 'draft_rooms':
        return any(key in fragment and (fragment[key] or not problems) for key in ('rooms', 'walls'))
    if kind in ('outline', 'registration'):
        return bool(fragment.get('outline')) and bool(fragment.get('dimension'))
    if kind == 'roof':
        return bool(fragment.get('outline')) and bool(fragment.get('sections'))
    if kind == 'plot':
        return bool(fragment.get('lot')) and bool(fragment.get('edges') or fragment.get('scale'))
    # Explicit empty collections can faithfully describe an absent feature.
    keys = {'sheet_roles': ('pages',), 'walls': ('walls',), 'openings': ('openings',),
            'rooms': ('rooms',), 'pitch': ('pitches',), 'finishes': ('materials',),
            'photo_parts': ('photos', 'shells'), 'roof_observe': ('blocks',),
            'site': ('pool', 'hardscape', 'fire_pit', 'retaining_walls')}[kind]
    return any(key in fragment and (fragment[key] or not problems) for key in keys)


def _migrate_read_fragment(fragment, context, *, final=False, parent_fields=None):
    """Convert historical attachments with complete building geometry at merge.

    A live answer may not contain its parent, walls or settled material context.
    Keep it in the old shape until the merge has that context, rather than
    fixing its position or finish at a guess. Context parents supply geometry only; they
    are not incoming rereads. parent_fields carries their ordinary field edits.
    """
    owned = fragment.get('building')
    if not isinstance(owned, dict):
        return fragment
    roof = owned.get('roof', {})
    extensions = roof.get('extensions', [])
    legacy = [e for e in extensions if isinstance(e, dict)
              and e.get('kind') in ('awning', 'shed_continuation')]
    if not legacy:
        return fragment
    from services.twin_awning_migration import migrate_awnings
    context = context or {}
    base, settled = context.get('building'), context.get('settled')
    base = {**deepcopy(base if isinstance(base, dict) else {}),
            **deepcopy(settled if isinstance(settled, dict) else {})}
    incoming = roof.get('sections', [])
    incoming_ids = {s.get('id') for s in incoming}
    needed = {e.get('section') for e in legacy}
    parents = [s for s in base.get('roof', {}).get('sections', [])
               if s.get('id') in needed and s.get('id') not in incoming_ids]
    sections = [*deepcopy(parents), *deepcopy(incoming)]
    combined = {**base, **deepcopy(owned), 'materials': deepcopy(base.get('materials', {}))}
    if final and 'walls' in base:
        combined['walls'] = deepcopy(base['walls'])
    combined['roof'] = {**deepcopy(base.get('roof', {})), **deepcopy(roof), 'sections': sections}
    complete_house = all(key in base for key in ('levels', 'walls', 'roof'))
    if not final and ('materials' not in context or not complete_house
                      or not combined.get('walls') or not needed.issubset(incoming_ids)):
        return fragment
    migrated, notes = migrate_awnings({'materials': context.get('materials', {}), 'buildings': [combined]})
    result = migrated['buildings'][0]
    context_ids = {s.get('id') for s in parents}
    converted = deepcopy(fragment)
    converted['building']['roof'] = {**result['roof'], 'sections': [
        s for s in result['roof'].get('sections', []) if s.get('id') not in context_ids]}
    if parent_fields is not None:
        for section in result['roof'].get('sections', []):
            if section.get('id') in context_ids:
                parent_fields[section['id']] = ({'gable_beam': True} if section.get('gable_beam') else {})
    new_flags = [flag for flag in result.get('flags', []) if flag not in combined.get('flags', [])]
    if new_flags:
        converted['building'].setdefault('flags', []).extend(new_flags)
    if notes:
        converted.setdefault('notes', []).extend(notes)
    return converted


def read(kind, images, context, *, run, step, checkpoint_checked=False):
    """Meter every request. A paired draft may check the checkpoint once."""
    if not isinstance(kind, str) or kind not in KINDS:
        return {'error': 'Unknown twin read kind.'}
    if kind == 'facade_measure' and len(images or []) != 2:
        return {'error': 'Facade measurement requires one sketch and one photo.'}
    if kind == 'stair_detail' and not images:
        return {'error': 'Stair detail requires drawing crop images.'}
    if kind == 'gable_trace' and not 1 <= len(images or []) <= GABLE_TRACE_IMAGE_LIMIT:
        return {'error': f'Gable tracing requires 1 to {GABLE_TRACE_IMAGE_LIMIT} crop images.'}
    if kind == 'roof_measure' and len(images or []) > ROOF_MEASURE_IMAGE_LIMIT:
        return {'error': f'Roof measurement accepts at most {ROOF_MEASURE_IMAGE_LIMIT} images.'}
    try:
        settings = storage.get_settings()
        model, key = model_pools.credentials('twin', settings)
    except twin_cost.CheckpointReached:
        raise
    except Exception as exc:
        return {'error': str(exc)}
    if not key:
        return {'error': 'No model key is configured for twin reads.'}
    draft = kind in DRAFT_STREAM_KINDS
    detail = kind in DIAGNOSTIC_KINDS
    lenient = draft or detail
    output_limit = MAX_OUTPUT[kind]
    if draft:
        provider, _ = model_pools.split_model(model)
        cap = OUTPUT_CAP.get(provider, 0)
        if cap <= 0 or (kind == 'draft' and cap < 32000):
            return {'error': 'too small', 'truncated': True}
        output_limit = min(output_limit, cap)
    try:
        user_prompt = json.dumps({'step': step, 'context': context}, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError, OverflowError) as exc:
        return {'error': str(exc)}
    truncated = False
    diagnostics = []
    for attempt in range(2):
        usage, provider_usage = [], []
        if not checkpoint_checked or attempt:
            twin_cost.require_clear()
        try:
            # HTTP-attempt rows preserve refusal status; keep the compatibility
            # fallback for mocked/older providers. Each attempt is charged once.
            with llm.collect_usage() as provider_usage, llm.capture_json_reply(detail) as replies:
                answer = model_pools.call_pool_json(
                    'twin', key, PROMPTS[kind], user_prompt, images=images,
                    strict_json='lenient' if lenient else True, max_models=1,
                    thinking_level=THINKING.get(kind, 'low'),
                    max_output_tokens=output_limit, timeout_s=TIMEOUT.get(kind, 120),
                    usage=usage, settings=settings)
        except twin_cost.CheckpointReached:
            raise
        except llm.JSONReplyError as exc:
            answer = {'error': str(exc), 'raw_reply': exc.raw_reply}
        except Exception as exc:
            answer = {'error': str(exc)}
        finally:
            twin_cost.record(f'step:{kind}', provider_usage or usage, run)
        error = str(answer.get('error', '')) if isinstance(answer, dict) else ''
        truncated = (lenient and isinstance(answer, dict) and bool(answer.get('truncated'))) or bool(
            re.search(r'(?:finish\s*=\s*[\"\']?max_tokens\b|reason\s*=\s*max_output_tokens\b)',
                      error, re.IGNORECASE))
        parse_failure = 'Failed to parse LLM JSON' in error or 'Two JSON objects' in error
        if detail and error and 'raw_reply' in answer:
            diagnostics.append({'error': error, 'raw_reply': answer['raw_reply']})
        # Retry once after a malformed or truncated reply where the read allows it.
        if attempt or not ((truncated and not draft) or (parse_failure and not truncated)):
            break
        if truncated:
            output_limit *= 2
    if isinstance(answer, dict) and 'error' in answer:
        result = {'error': str(answer['error']), **({'truncated': True} if lenient and truncated else {})}
        return _with_diagnostics(result, diagnostics)
    return _finish_read(kind, answer, context, diagnostics, raw_reply=replies[-1] if replies else None)


def _with_diagnostics(result, diagnostics):
    if diagnostics:
        result['read_diagnostics'] = diagnostics
    return result


def _finish_read(kind, answer, context, diagnostics, *, raw_reply=None):
    fragment, problems = parse(kind, answer, context)
    if not _usable(kind, fragment, problems):
        error = '; '.join(problems) or f'{kind} returned no usable fragment.'
        if kind in DIAGNOSTIC_KINDS and raw_reply is not None:
            diagnostics.append({'error': error, 'raw_reply': raw_reply[:20000]})
        return _with_diagnostics({'error': error}, diagnostics)
    if problems:
        fragment['problems'] = problems
    return _with_diagnostics(_migrate_read_fragment(fragment, context), diagnostics)


class Cancelled(RuntimeError):
    """The person stopped a read; its cost has already been recorded."""


def read_stream(kind, context, images, *, cancel, on_text, run, step, on_reset=None):
    """Read one model answer with live text and the usual twin validation.

    on_reset, when given, is called before retrying a malformed or truncated reply: the
    text already sent through on_text belongs to an attempt that is not the answer."""
    from services import llm_stream

    if not isinstance(kind, str) or kind not in KINDS:
        return {'error': 'Unknown twin read kind.'}
    if kind == 'facade_measure' and len(images or []) != 2:
        return {'error': 'Facade measurement requires one sketch and one photo.'}
    if kind == 'stair_detail' and not images:
        return {'error': 'Stair detail requires drawing crop images.'}
    if kind == 'gable_trace' and not 1 <= len(images or []) <= GABLE_TRACE_IMAGE_LIMIT:
        return {'error': f'Gable tracing requires 1 to {GABLE_TRACE_IMAGE_LIMIT} crop images.'}
    if kind == 'roof_measure' and len(images or []) > ROOF_MEASURE_IMAGE_LIMIT:
        return {'error': f'Roof measurement accepts at most {ROOF_MEASURE_IMAGE_LIMIT} images.'}
    if cancel.cancelled:
        raise Cancelled('Read stopped.')
    try:
        settings = storage.get_settings()
        model, key = model_pools.credentials('twin', settings)
    except twin_cost.CheckpointReached:
        raise
    except Exception as exc:
        return {'error': str(exc)}
    if not key:
        return {'error': 'No model key is configured for twin reads.'}
    provider, bare = model_pools.split_model(model)
    draft = kind in DRAFT_STREAM_KINDS
    detail = kind in DIAGNOSTIC_KINDS
    lenient = draft or detail
    cap = OUTPUT_CAP.get(provider, 0)
    if draft and (cap <= 0 or (kind == 'draft' and cap < 32000)):
        return {'error': 'too small', 'truncated': True}
    limit = min(MAX_OUTPUT[kind], cap) if draft and cap else MAX_OUTPUT[kind]
    try:
        user = json.dumps({'step': step, 'context': context}, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError, OverflowError) as exc:
        return {'error': str(exc)}
    diagnostics = []
    for attempt in range(2):
        if cancel.cancelled:
            raise Cancelled('Read stopped.')
        if attempt and on_reset is not None:
            on_reset()
        twin_cost.require_clear()
        parts, error, dropped = [], None, False
        try:
            with llm_budget.request_scope('twin', False):
                for delta in llm_stream.stream_json(
                        provider, settings.get('llm_ollama_url') or '', key, bare, PROMPTS[kind], user,
                        images=images, max_output_tokens=limit, thinking_level=THINKING.get(kind, 'low'),
                        timeout_s=TIMEOUT.get(kind, 120), cancel=cancel,
                        strict_json='lenient' if lenient else True):
                    parts.append(delta)
                    on_text(delta)
        except llm_budget.Deferred as exc:
            error = str(exc)
        except Exception as exc:
            error = str(exc)
            dropped = bool(cancel.produced_chars and not cancel.usage.get('finish_reason'))
            if not cancel.cancelled:
                model_pools.note_failure(model, error)
        finally:
            usage = cancel.usage
            if usage.get('dispatched'):
                row = dict(usage, model=model, images=len(images or []),
                           prompt_chars=len(PROMPTS[kind]) + len(user), max_output_tokens=limit)
                # Q11: dropped streams have known received characters too.
                twin_cost.record(f'step:{kind}', [row], run,
                                 cancelled=cancel.cancelled or (provider in ('anthropic', 'gemini')
                                                              and not usage['complete']),
                                 produced_chars=cancel.produced_chars)
        if cancel.cancelled:
            raise Cancelled('Read stopped.')
        if error:
            truncated = bool(re.search(
                r'(?:finish\s*=\s*[\"\']?max_tokens\b|reason\s*=\s*max_output_tokens\b)',
                error, re.IGNORECASE))
            if truncated and not draft and not attempt:
                limit *= 2
                continue
            return _with_diagnostics(
                {'error': error, **({'truncated': True} if lenient and truncated else {}),
                 **({'dropped': True} if dropped and not truncated else {})}, diagnostics)
        if not cancel.usage['complete']:
            reason = cancel.usage.get('finish_reason')
            if reason == 'refusal':
                return _with_diagnostics({'error': f'refused: {reason}'}, diagnostics)
            truncated = reason in ('max_tokens', 'MAX_TOKENS', 'incomplete')
            if truncated and not draft and not attempt:
                limit *= 2
                continue
            return _with_diagnostics(
                {'error': 'The model reply ended before it was complete.',
                 **({'truncated': True} if lenient and truncated else {}),
                 **({'dropped': True} if not truncated else {})}, diagnostics)
        try:
            raw_reply = ''.join(parts)
            answer = llm.decode_json_reply(raw_reply, lenient=lenient)
        except llm.JSONReplyError as exc:
            if detail:
                diagnostics.append({'error': str(exc), 'raw_reply': exc.raw_reply})
            if not attempt:
                continue
            return _with_diagnostics({'error': str(exc)}, diagnostics)
        break
    return _finish_read(kind, answer, context, diagnostics, raw_reply=raw_reply)
