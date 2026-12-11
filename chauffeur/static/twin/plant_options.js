// The same table as plant_options.json, which services/twin_plants.py reads;
// tests/test_twin_plant_options.py keeps the two equal.
export default {
 "_note": "Every EZ-Tree setting a plant species may set. The server validator (services/twin_plants.py) and the Library controls (static/twin/plant_species.js) both read this table. Paths are EZ-Tree TreeOptions paths; level fields carry their branch level.",
 "groups": [
  "Shape",
  "Branches",
  "Bark",
  "Leaves"
 ],
 "cost_warn_ratio": 1.5,
 "fields": [
  {
   "path": "type",
   "label": "Branching form",
   "group": "Shape",
   "enum_labels": {"deciduous": "Spreading", "evergreen": "Conical (single leader)"},
   "enum": [
    "deciduous",
    "evergreen"
   ]
  },
  {
   "path": "branch.levels",
   "label": "Branch levels",
   "group": "Shape",
   "min": 0,
   "max": 3,
   "step": 1,
   "int": true
  },
  {
   "path": "branch.force.direction.x",
   "label": "Lean X",
   "group": "Shape",
   "min": -1,
   "max": 1,
   "step": 0.01
  },
  {
   "path": "branch.force.direction.y",
   "label": "Lean up",
   "group": "Shape",
   "min": -1,
   "max": 1,
   "step": 0.01
  },
  {
   "path": "branch.force.direction.z",
   "label": "Lean Z",
   "group": "Shape",
   "min": -1,
   "max": 1,
   "step": 0.01
  },
  {
   "path": "branch.force.strength",
   "label": "Lean strength",
   "group": "Shape",
   "min": -0.1,
   "max": 0.1,
   "step": 0.001
  },
  {
   "path": "branch.angle.1",
   "label": "Angle",
   "group": "Branches",
   "min": 0,
   "max": 180,
   "step": 1,
   "level": 1
  },
  {
   "path": "branch.angle.2",
   "label": "Angle",
   "group": "Branches",
   "min": 0,
   "max": 180,
   "step": 1,
   "level": 2
  },
  {
   "path": "branch.angle.3",
   "label": "Angle",
   "group": "Branches",
   "min": 0,
   "max": 180,
   "step": 1,
   "level": 3
  },
  {
   "path": "branch.children.0",
   "label": "Children",
   "group": "Branches",
   "min": 0,
   "max": 100,
   "step": 1,
   "level": 0,
   "int": true
  },
  {
   "path": "branch.children.1",
   "label": "Children",
   "group": "Branches",
   "min": 0,
   "max": 100,
   "step": 1,
   "level": 1,
   "int": true
  },
  {
   "path": "branch.children.2",
   "label": "Children",
   "group": "Branches",
   "min": 0,
   "max": 100,
   "step": 1,
   "level": 2,
   "int": true
  },
  {
   "path": "branch.gnarliness.0",
   "label": "Gnarliness",
   "group": "Branches",
   "min": -0.5,
   "max": 0.5,
   "step": 0.01,
   "level": 0
  },
  {
   "path": "branch.gnarliness.1",
   "label": "Gnarliness",
   "group": "Branches",
   "min": -0.5,
   "max": 0.5,
   "step": 0.01,
   "level": 1
  },
  {
   "path": "branch.gnarliness.2",
   "label": "Gnarliness",
   "group": "Branches",
   "min": -0.5,
   "max": 0.5,
   "step": 0.01,
   "level": 2
  },
  {
   "path": "branch.gnarliness.3",
   "label": "Gnarliness",
   "group": "Branches",
   "min": -0.5,
   "max": 0.5,
   "step": 0.01,
   "level": 3
  },
  {
   "path": "branch.length.0",
   "label": "Length",
   "group": "Branches",
   "min": 0.1,
   "max": 100,
   "step": 0.1,
   "level": 0
  },
  {
   "path": "branch.length.1",
   "label": "Length",
   "group": "Branches",
   "min": 0.1,
   "max": 100,
   "step": 0.1,
   "level": 1
  },
  {
   "path": "branch.length.2",
   "label": "Length",
   "group": "Branches",
   "min": 0.1,
   "max": 100,
   "step": 0.1,
   "level": 2
  },
  {
   "path": "branch.length.3",
   "label": "Length",
   "group": "Branches",
   "min": 0.1,
   "max": 100,
   "step": 0.1,
   "level": 3
  },
  {
   "path": "branch.radius.0",
   "label": "Radius",
   "group": "Branches",
   "min": 0.01,
   "max": 5,
   "step": 0.01,
   "level": 0
  },
  {
   "path": "branch.radius.1",
   "label": "Radius",
   "group": "Branches",
   "min": 0.01,
   "max": 5,
   "step": 0.01,
   "level": 1
  },
  {
   "path": "branch.radius.2",
   "label": "Radius",
   "group": "Branches",
   "min": 0.01,
   "max": 5,
   "step": 0.01,
   "level": 2
  },
  {
   "path": "branch.radius.3",
   "label": "Radius",
   "group": "Branches",
   "min": 0.01,
   "max": 5,
   "step": 0.01,
   "level": 3
  },
  {
   "path": "branch.sections.0",
   "label": "Sections",
   "group": "Branches",
   "min": 1,
   "max": 20,
   "step": 1,
   "level": 0,
   "int": true
  },
  {
   "path": "branch.sections.1",
   "label": "Sections",
   "group": "Branches",
   "min": 1,
   "max": 20,
   "step": 1,
   "level": 1,
   "int": true
  },
  {
   "path": "branch.sections.2",
   "label": "Sections",
   "group": "Branches",
   "min": 1,
   "max": 20,
   "step": 1,
   "level": 2,
   "int": true
  },
  {
   "path": "branch.sections.3",
   "label": "Sections",
   "group": "Branches",
   "min": 1,
   "max": 20,
   "step": 1,
   "level": 3,
   "int": true
  },
  {
   "path": "branch.segments.0",
   "label": "Segments",
   "group": "Branches",
   "min": 3,
   "max": 12,
   "step": 1,
   "level": 0,
   "int": true
  },
  {
   "path": "branch.segments.1",
   "label": "Segments",
   "group": "Branches",
   "min": 3,
   "max": 12,
   "step": 1,
   "level": 1,
   "int": true
  },
  {
   "path": "branch.segments.2",
   "label": "Segments",
   "group": "Branches",
   "min": 3,
   "max": 12,
   "step": 1,
   "level": 2,
   "int": true
  },
  {
   "path": "branch.segments.3",
   "label": "Segments",
   "group": "Branches",
   "min": 3,
   "max": 12,
   "step": 1,
   "level": 3,
   "int": true
  },
  {
   "path": "branch.start.1",
   "label": "Start",
   "group": "Branches",
   "min": 0,
   "max": 1,
   "step": 0.01,
   "level": 1
  },
  {
   "path": "branch.start.2",
   "label": "Start",
   "group": "Branches",
   "min": 0,
   "max": 1,
   "step": 0.01,
   "level": 2
  },
  {
   "path": "branch.start.3",
   "label": "Start",
   "group": "Branches",
   "min": 0,
   "max": 1,
   "step": 0.01,
   "level": 3
  },
  {
   "path": "branch.taper.0",
   "label": "Taper",
   "group": "Branches",
   "min": 0,
   "max": 1,
   "step": 0.01,
   "level": 0
  },
  {
   "path": "branch.taper.1",
   "label": "Taper",
   "group": "Branches",
   "min": 0,
   "max": 1,
   "step": 0.01,
   "level": 1
  },
  {
   "path": "branch.taper.2",
   "label": "Taper",
   "group": "Branches",
   "min": 0,
   "max": 1,
   "step": 0.01,
   "level": 2
  },
  {
   "path": "branch.taper.3",
   "label": "Taper",
   "group": "Branches",
   "min": 0,
   "max": 1,
   "step": 0.01,
   "level": 3
  },
  {
   "path": "branch.twist.0",
   "label": "Twist",
   "group": "Branches",
   "min": -0.5,
   "max": 0.5,
   "step": 0.01,
   "level": 0
  },
  {
   "path": "branch.twist.1",
   "label": "Twist",
   "group": "Branches",
   "min": -0.5,
   "max": 0.5,
   "step": 0.01,
   "level": 1
  },
  {
   "path": "branch.twist.2",
   "label": "Twist",
   "group": "Branches",
   "min": -0.5,
   "max": 0.5,
   "step": 0.01,
   "level": 2
  },
  {
   "path": "branch.twist.3",
   "label": "Twist",
   "group": "Branches",
   "min": -0.5,
   "max": 0.5,
   "step": 0.01,
   "level": 3
  },
  {
   "path": "bark.type",
   "label": "Bark",
   "group": "Bark",
   "enum": [
    "birch",
    "oak",
    "pine",
    "willow"
   ]
  },
  {
   "path": "bark.tint",
   "label": "Bark tint",
   "group": "Bark",
   "color": true
  },
  {
   "path": "bark.flatShading",
   "label": "Flat shading",
   "group": "Bark",
   "bool": true
  },
  {
   "path": "bark.textured",
   "label": "Textured",
   "group": "Bark",
   "bool": true
  },
  {
   "path": "bark.textureScale.x",
   "label": "Texture scale across",
   "group": "Bark",
   "min": 0.1,
   "max": 10,
   "step": 0.1
  },
  {
   "path": "bark.textureScale.y",
   "label": "Texture scale along",
   "group": "Bark",
   "min": 0.1,
   "max": 10,
   "step": 0.1
  },
  {
   "path": "leaves.type",
   "label": "Leaf",
   "group": "Leaves",
   "enum": [
    "ash",
    "aspen",
    "pine",
    "oak"
   ]
  },
  {
   "path": "leaves.billboard",
   "label": "Leaf cards",
   "group": "Leaves",
   "enum": [
    "single",
    "double"
   ]
  },
  {
   "path": "leaves.angle",
   "label": "Leaf angle",
   "group": "Leaves",
   "min": 0,
   "max": 100,
   "step": 1
  },
  {
   "path": "leaves.count",
   "label": "Leaves per branch",
   "group": "Leaves",
   "min": 0,
   "max": 100,
   "step": 1,
   "int": true
  },
  {
   "path": "leaves.start",
   "label": "Leaf start",
   "group": "Leaves",
   "min": 0,
   "max": 1,
   "step": 0.01
  },
  {
   "path": "leaves.size",
   "label": "Leaf size",
   "group": "Leaves",
   "min": 0,
   "max": 10,
   "step": 0.05
  },
  {
   "path": "leaves.sizeVariance",
   "label": "Size variance",
   "group": "Leaves",
   "min": 0,
   "max": 1,
   "step": 0.01
  },
  {
   "path": "leaves.tint",
   "label": "Leaf tint",
   "group": "Leaves",
   "color": true
  },
  {
   "path": "leaves.alphaTest",
   "label": "Cutoff",
   "group": "Leaves",
   "min": 0,
   "max": 1,
   "step": 0.01
  }
 ]
};
