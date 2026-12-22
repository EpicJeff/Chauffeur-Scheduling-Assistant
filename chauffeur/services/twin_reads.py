"""Metered crop reads and whole-building reads in dimensioned building feet."""
from copy import deepcopy
import json
import math
import re

from services import llm, llm_budget, model_pools, storage, twin_cost, twin_place
from services.twin_draft import FINISHES_PROMPT
from services.twin_model_supports import normalize_support
from services.twin_roof_derive import pitch_from_evidence, ridge_form


KINDS = ('sheet_roles', 'outline', 'walls', 'openings', 'rooms', 'registration',
         'roof', 'pitch', 'plot', 'site', 'finishes', 'photo_parts',
         'draft', 'draft_level', 'draft_rooms', 'roof_check', 'photo_map', 'roof_observe', 'heights')
MAX_OUTPUT = {'sheet_roles': 2048, 'outline': 4096, 'walls': 16384,
              'openings': 16384, 'rooms': 16384, 'registration': 4096,
              'roof': 8192, 'pitch': 2048, 'plot': 8192, 'site': 8192,
              'finishes': 8192, 'photo_parts': 2048,
              'draft': 64000, 'draft_level': 32000, 'draft_rooms': 32000, 'roof_check': 16000,
              'photo_map': 4000, 'roof_observe': 16000, 'heights': 3000}
THINKING = {'draft': 'medium', 'draft_level': 'medium', 'draft_rooms': 'medium', 'roof_check': 'medium',
            'photo_map': 'low', 'roof_observe': 'medium', 'heights': 'low'}
TIMEOUT = {'draft': 600, 'draft_level': 300, 'draft_rooms': 300, 'roof_check': 240,
           'photo_map': 120, 'roof_observe': 240, 'heights': 120}
OUTPUT_CAP = {'anthropic': 64000, 'openai': 64000, 'gemini': 65536}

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
do not treat crop fractions as paper inches. Return
{"scale":{"a":[0.1,0.1],"b":[0.1,0.9],"feet":150.2},
"edges":[{"edge":0,"feet":100},{"edge":1,"feet":150.2}],
"lot":[[0.1,0.1],[0.9,0.1],[0.9,0.9],[0.1,0.9]],"street_edge":[0,1],
"buildings":[{"name":"house","outline":[[0.3,0.3],[0.6,0.3],[0.6,0.6]]}],
"confidence":0.8}.''' + _DIMENSION_RULES,
    'site': '''Read only visible site features; omit absent features. Do not
invent planting or furnishings. Return {"pool":{"polygon":[[0.1,0.1],
[0.3,0.1],[0.3,0.4]],"depth_ft":5},"hardscape":[{"kind":"patio",
"polygon":[[0.4,0.1],[0.8,0.1],[0.8,0.5]]}],"fire_pit":{"at":[0.5,0.7],
"radius_ft":3},"retaining_walls":[{"from":[0.1,0.8],"to":[0.9,0.8],
"height_ft":2}]}.''',
}
PROMPTS = {kind: prompt + _CROP_RULES for kind, prompt in PROMPTS.items()}
PROMPTS['finishes'] = FINISHES_PROMPT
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
PROMPTS['heights'] = '''Measure storey heights in the attached building photos.
Return only JSON {photos:[{photo, reference:{kind,bottom,top,inches?},
levels:{L1:{floor,plate},L2:{floor,plate}}}]}. photo is the zero-based index
of the attached photo. Report PIXEL rows in that photo's own pixels, origin
at the top and increasing downward. For each photo use a vertical line close
to the features and on the same facade and depth as the scale reference.
Avoid foreshortened faces. Mark bottom and top of a known reference in pixels.
Reference kinds are garage_7 (standard 84-inch garage door), garage_8 (96-inch
door, only if identified), entry (80-inch entry door), brick_3 (8 inches across
three standard brick courses), printed (known printed height) and siding
(printed exposure). For printed or siding also give the reference's inches.
For siding, measure exactly the number of exposures represented by inches.
Use the level ids in context. Mark floor at each visible slab, floor band or
sill line that indicates the floor, and plate at each visible bearing/eave
line. Assign each row to its own storey. Omit hidden rows and leave out photos
without a reliable reference. Give pixel measurements only for the features;
do not calculate or report any height in feet.'''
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
- A storey-and-a-half area with rooms under the roof is still a level with
  half: true and an outline of the floor area inside the knee walls. Give it a
  floor even if no full-height exterior walls surround it. Knee walls have
  exterior: false and their own height; the roof above remains the roof.
- walls: [{id, level, from:[x,y], to:[x,y], height, thickness, exterior}]. All
  lengths, including thickness, are feet. Exterior walls follow the outline
  exactly, share endpoints exactly and close it. Height is above its own floor.
- GABLE ENDS apply only to gable sections, never hips. Do not write an upper
  wall along a gable end when the section's plate is below the top of that
  upper wall: the roof generator supplies the triangle from plate to ridge.
  Under hips, and under gables with plate on the upper floor's own plate, write
  every upper exterior wall so the floor closes. Rooms under a low gable are
  bounded by knee walls and the gable ends themselves.

OPENINGS
- Read every door swing and cased opening drawn on the plan, including ALL
  interior doors and passages on interior walls. Sweep every room perimeter
  and count each separate opening, including closets, pocket and bifold doors,
  and the garage-to-house door. For paired leaves in one opening, give one
  record for their shared opening. Distinguish vehicle doors (garage), passage
  openings with no leaf (passage), and folding or sliding windows (window).
  Every opening sits on a wall
  and names it (except the gable form below). Include each interior host wall
  with its level and full endpoints in walls, even though other partitions
  are left for the rooms read. Never attach an interior opening to an exterior
  wall just to supply a host. Check every drawn opening has been included.
- openings: [{id, wall, kind, at, width, sill, head}]. kind is window, door,
  slider, bifold, passage or garage. at is the distance in feet from the wall's
  from point to the opening's CENTRE. Sill and head are above its level's floor;
  head never exceeds wall height. Doors and sliders have sill 0. Use size
  callouts, window/door schedules and head notes; include openings visible in
  elevations too. Derive sill as head minus the printed window height; never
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
  head} for ridge "y": x is the centre along the building x axis, front is the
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
  for printed pitches that differ by side. Use pitch_source:"drawn" only
  for a printed pitch. Next use a pitch measured in photos and mark it
  pitch_source:"photos". With neither, use pitch_source:"default" and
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
  Trace the actual porch floor edge. Locate its depth from printed dimension strings,
  distinguishing the slab or deck edge, the post centre line, fascia/eave, and
  bearing/framing lines. Follow the extension lines to see which edge a string
  measures. If an overhang is dimensioned from a post or framing line, apply it
  only to the feature it measures. Locate each post centre independently from
  the dimension strings or post offsets; do not assume an inset from the eave.
  Include every drawn post, with size in feet; screened is a boolean.
- stairs: [{id, level, from:[x,y], to:[x,y], width, rise_to, to_level?,
  risers?, risers_source?}]. Follow each flight's UP arrow tail to tip.
  from is the foot and to the top in the uphill walking direction, including
  on plans that show a DN arrow pointing the other way. Cross-check stacked
  flights across their floor plans, then emit each on its starting level.
  rise_to is the reached elevation in building feet. If it lands at another
  storey, name it with to_level. Give risers and risers_source:"drawn" only
  when the drawing explicitly prints the count. Otherwise omit both.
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
Keep its level ids, outlines and shared coordinate frame exactly.
Return {rooms:[{name,level,polygon:[[x,y],...]}],walls:[{id,level,
from:[x,y],to:[x,y],height,thickness,exterior:false}],
openings:[{id,wall,kind,at,width,sill,head}]} in building feet.
Sweep every room boundary for missing interior openings, including closets,
pocket and bifold doors, the garage-to-house door (kind "door") and cased passages.
Skip openings already shown in context. Name a settled interior wall or a new
interior wall from this reply. Measure at from that wall's from endpoint to
the opening centre; sill and head are above its floor. Kinds are door, slider,
bifold, passage or window. Use window for folding or sliding glazing when
the opening is a window. Use the printed size if shown.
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
Rooms are closed by walls. Use at least three polygon corners, without repeating the first point.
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
    label = value.get('id') or f"{value.get('kind', 'opening')} at {value.get('at', '?')}"
    if size:
        out['width'] = size[0]
        notes.append(f"Opening {label}: width and height from tag {tag}.")
    elif known_height:
        notes.append(f"Opening {label}: width and height from {value.get('size_source', 'callout')}.")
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
            if value.get('kind') == 'door' and 'wall' in value:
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
                       {'id': v.text})
        if out is not None and kind == 'draft_rooms' and out['exterior']:
            v.bad(path + '.exterior', 'rooms read may only return interior walls')
            return None
        return out

    def opening(value, path):
        if isinstance(value, dict) and isinstance(value.get('kind'), str):
            label = ' '.join(value['kind'].lower().replace('-', ' ').split())
            value = {**value, 'kind': _OPENING_KIND_ALIASES.get(label, label)}
        notes = []
        value = _draft_opening_size(value, building or {}, context, notes)
        out = v.fields(value, path, {
            'kind': lambda x, p: v.choice(x, p, ('window', 'door', 'slider', 'bifold', 'passage', 'garage')),
            'width': positive, 'sill': v.numeric, 'head': positive}, {'id': v.text})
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
        if value.get('head_defaulted') is True and out['kind'] == 'door' and 'wall' in reference:
            out['head_defaulted'] = True
        evidence_notes.extend(notes)
        return {**out, **reference}

    def section(value, path):
        out = v.fields(value, path, {
            'id': v.text, 'kind': lambda x, p: v.choice(x, p, ('gable', 'hip', 'shed', 'flat')),
            'rect': rect, 'plate': signed, 'overhang': v.numeric}, {
            'pitch': lambda x, p: v.numeric(
                x, p, minimum=-1e308 if value.get('kind') in ('gable', 'hip')
                and value.get('pitch_source') == 'drawn' else 0, maximum=24) if x is not None else None,
            'name': v.text, 'level': v.text,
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
            'pitch_source': lambda x, p: v.choice(x, p, ('drawn', 'photos', 'person', 'card', 'default')),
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
        if pitch is None or source in ('drawn', 'photos', 'default'):
            out['pitch'], out['pitch_source'] = pitch_from_evidence(
                out['kind'], drawn=pitch if source == 'drawn' else None,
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

    room = lambda x, p: v.fields(x, p, {'name': v.text, 'level': v.text, 'polygon': polygon}, {'id': v.text})
    fixture = lambda x, p: v.fields(x, p, {
        'kind': v.text, 'level': v.text, 'at': point,
        'surface': lambda x, p: v.choice(x, p, ('ceiling', 'wall', 'floor'))},
        {'id': v.text, 'wall': v.text})
    stair = lambda x, p: v.fields(x, p, {
        'level': v.text, 'from': point, 'to': point, 'width': positive,
        'rise_to': signed}, {'id': v.text, 'to_level': v.text, 'risers': positive,
                            'risers_source': lambda x, p: v.choice(x, p, ('drawn', 'estimated'))})
    roof = lambda x, p: v.fields(x, p, {
        'sections': lambda x, p: v.items(x, p, section)}, {
        'extensions': lambda x, p: v.items(x, p, extension)})

    def porch(value, path):
        return v.fields(value, path, {'polygon': polygon}, {
            'id': v.text, 'screened': boolean,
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
            out['notes'] = list(dict.fromkeys(evidence_notes))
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
        ordered = [levels[lid][field] for lid in (level_order or list(levels)) if lid in levels
                   for field in ('floor', 'plate') if field in levels[lid]]
        if any(a <= b for a, b in zip(ordered, ordered[1:])):
            v.bad(path + '.levels', 'floor and plate rows must ascend in storey order')
            return None
        seen.add(parsed['photo'])
        return {**parsed, 'levels': levels}

    photos = v.items(answer.get('photos'), 'heights.photos', photo)
    return {'photos': photos} if photos is not None else {}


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

    def plot_edge(value, path):
        def index(value, path):
            lot = answer.get('lot')
            if (type(value) is not int or not isinstance(lot, list)
                    or not 0 <= value < len(lot) or len(out.get('lot', [])) != len(lot)):
                v.bad(path, 'expected an index into a lot with no dropped vertices')
                return None
            return value
        return v.fields(value, path, {'edge': index, 'feet': positive})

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
        'buildings': lambda x, p: v.fields(x, p, {'name': v.text, 'outline': v.polygon}),
        'hardscape': lambda x, p: v.fields(x, p, {'kind': v.text, 'polygon': v.polygon}),
        'retaining_walls': lambda x, p: v.fields(x, p, {**segment, 'height_ft': positive}),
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
    """Meter every request; draft/photo reads retry parse failures once at the same size.

    Only legacy crop reads retry a truncated reply, at twice the output limit.
    A paired draft's caller may check the checkpoint once for both reads.
    """
    if not isinstance(kind, str) or kind not in KINDS:
        return {'error': 'Unknown twin read kind.'}
    try:
        settings = storage.get_settings()
        model, key = model_pools.credentials('twin', settings)
    except twin_cost.CheckpointReached:
        raise
    except Exception as exc:
        return {'error': str(exc)}
    if not key:
        return {'error': 'No model key is configured for twin reads.'}
    draft = kind in THINKING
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
    for attempt in range(2):
        usage, provider_usage = [], []
        if not checkpoint_checked or attempt:
            twin_cost.require_clear()
        try:
            # HTTP-attempt rows preserve refusal status; keep the compatibility
            # fallback for mocked/older providers. Each attempt is charged once.
            with llm.collect_usage() as provider_usage:
                answer = model_pools.call_pool_json(
                    'twin', key, PROMPTS[kind], user_prompt, images=images,
                    strict_json='lenient' if draft else True, max_models=1,
                    thinking_level=THINKING.get(kind, 'low'),
                    max_output_tokens=output_limit * (1 if draft else attempt + 1), timeout_s=TIMEOUT.get(kind, 120),
                    usage=usage, settings=settings)
        except twin_cost.CheckpointReached:
            raise
        except Exception as exc:
            answer = {'error': str(exc)}
        finally:
            twin_cost.record(f'step:{kind}', provider_usage or usage, run)
        error = str(answer.get('error', '')) if isinstance(answer, dict) else ''
        truncated = (draft and isinstance(answer, dict) and bool(answer.get('truncated'))) or bool(
            re.search(r'(?:finish\s*=\s*[\"\']?max_tokens\b|reason\s*=\s*max_output_tokens\b)',
                      error, re.IGNORECASE))
        parse_failure = 'Failed to parse LLM JSON' in error or 'Two JSON objects' in error
        if attempt or (draft and (truncated or not parse_failure)) or (not draft and not truncated):
            break
    if isinstance(answer, dict) and 'error' in answer:
        return {'error': str(answer['error']), **({'truncated': True} if draft and truncated else {})}
    fragment, problems = parse(kind, answer, context)
    if not _usable(kind, fragment, problems):
        return {'error': '; '.join(problems) or f'{kind} returned no usable fragment.'}
    if problems:
        fragment['problems'] = problems
    return _migrate_read_fragment(fragment, context)


class Cancelled(RuntimeError):
    """The person stopped a read; its cost has already been recorded."""


def read_stream(kind, context, images, *, cancel, on_text, run, step, on_reset=None):
    """Read one model answer with live text and the usual twin validation.

    on_reset, when given, is called before a second attempt (a refused or truncated reply): the
    text already sent through on_text belongs to an attempt that is not the answer."""
    from services import llm_stream

    if not isinstance(kind, str) or kind not in KINDS:
        return {'error': 'Unknown twin read kind.'}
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
    draft = kind in THINKING
    cap = OUTPUT_CAP.get(provider, 0)
    if draft and (cap <= 0 or (kind == 'draft' and cap < 32000)):
        return {'error': 'too small', 'truncated': True}
    limit = min(MAX_OUTPUT[kind], cap) if draft and cap else MAX_OUTPUT[kind]
    try:
        user = json.dumps({'step': step, 'context': context}, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError, OverflowError) as exc:
        return {'error': str(exc)}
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
                        strict_json='lenient' if draft else True):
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
            return {'error': error, **({'truncated': True} if draft and truncated else {}),
                    **({'dropped': True} if dropped and not truncated else {})}
        if not cancel.usage['complete']:
            reason = cancel.usage.get('finish_reason')
            if reason == 'refusal':
                return {'error': f'refused: {reason}'}
            truncated = reason in ('max_tokens', 'MAX_TOKENS', 'incomplete')
            if truncated and not draft and not attempt:
                limit *= 2
                continue
            return {'error': 'The model reply ended before it was complete.',
                    **({'truncated': True} if draft and truncated else {}),
                    **({'dropped': True} if not truncated else {})}
        try:
            answer = _stream_answer(''.join(parts), draft)
        except (ValueError, TypeError) as exc:
            if draft and not attempt:
                continue
            return {'error': f'Failed to parse LLM JSON: {exc}'}
        break
    fragment, problems = parse(kind, answer, context)
    if not _usable(kind, fragment, problems):
        return {'error': '; '.join(problems) or f'{kind} returned no usable fragment.'}
    if problems:
        fragment['problems'] = problems
    return _migrate_read_fragment(fragment, context)


def _stream_answer(reply, draft):
    reply = reply.strip()
    if not draft:
        return json.loads(reply)
    # Same lenient wrappers as the blocking draft path.
    reply = re.sub(r'```+\s*$', '', reply).strip()
    start = reply.find('{')
    if start < 0:
        raise ValueError('Expected a JSON object')
    reply = reply[start:]
    answer, end = json.JSONDecoder().raw_decode(reply)
    trailing = reply[end:].strip()
    if trailing.startswith('{'):
        second, _ = json.JSONDecoder().raw_decode(trailing)
        if isinstance(second, dict):
            raise ValueError('Two JSON objects in one reply')
    if trailing not in ('', '}'):
        raise ValueError('Extra data')
    return answer
