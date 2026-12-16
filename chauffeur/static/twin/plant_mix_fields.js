// Browser mirror of plant_mix_fields.json; the scatter test checks equality.
export default {
  "_note": "Planting mix ranges and defaults shared by services/twin_plant_mixes.py and the browser. plant_mix_fields.js mirrors this table; test_twin_bed_scatter_js.py checks equality. Pair fields store [min, max].",
  "mix_fields": [
    {"path": "fill", "label": "Fill", "min": 0.1, "max": 1, "step": 0.05, "default": 0.8},
    {"path": "inset_ft", "label": "Inset (ft)", "min": 0, "max": 3, "step": 0.1, "default": 0.5}
  ],
  "row_fields": [
    {"path": "height_ft", "label": "Height (ft)", "min": 0.2, "max": 60, "step": 0.1, "pair": true, "default": [1.5, 2.5]},
    {"path": "width_ft", "label": "Width (ft)", "min": 0.2, "max": 60, "step": 0.1, "pair": true, "default": [1.5, 2.5]},
    {"path": "depth_ft", "label": "Depth (ft)", "min": 0.2, "max": 60, "step": 0.1, "pair": true, "default": [1.5, 2.5]},
    {"path": "keep_proportions", "label": "Keep proportions", "bool": true, "default": true},
    {"path": "weight", "label": "Weight", "min": 0, "max": 10, "step": 0.1, "default": 1},
    {"path": "clump", "label": "Clump size", "min": 1, "max": 12, "step": 1, "int": true, "pair": true, "default": [1, 3]},
    {"path": "clump_spread", "label": "Clump spread", "min": 0, "max": 1, "step": 0.05, "default": 0.5},
    {"path": "place", "label": "Place", "enum": ["edge", "centre", "anywhere"], "default": "anywhere"},
    {"path": "edge_band_ft", "label": "Edge band (ft)", "min": 0.5, "max": 10, "step": 0.1, "default": 2},
    {"path": "spacing", "label": "Spacing", "min": 0.5, "max": 2, "step": 0.05, "default": 1},
    {"path": "random_facing", "label": "Random facing", "bool": true, "default": true}
  ]
};
