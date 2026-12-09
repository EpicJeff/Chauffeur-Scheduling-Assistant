"""Invented SVG artwork for rich-card captures; no import-time file reads.

Regenerate the standalone static preview assets from chauffeur/ with:
    python -m tools.demo_rich_art
"""

_ART = {'map.svg': '<svg xmlns="http://www.w3.org/2000/svg" width="780" height="390" viewBox="0 0 780 '
            '390"><rect width="780" height="390" fill="#e4eddf"/><path d="M0 80L780 170M150 0L100 '
            '390M540 0L620 390M0 320L780 260" stroke="#fff" stroke-width="24"/><path d="M118 '
            '300L145 110L480 148L600 278" fill="none" stroke="#397f91" stroke-width="9" '
            'stroke-linejoin="round"/><circle cx="118" cy="300" r="12" fill="#397f91" '
            'stroke="#fff" stroke-width="4"/><path d="M600 238c-19 0-30 13-30 29 0 23 30 48 30 '
            '48s30-25 30-48c0-16-11-29-30-29" fill="#97596a" stroke="#fff" '
            'stroke-width="4"/><circle cx="600" cy="265" r="9" fill="#fff"/></svg>',
 'dish.svg': '<svg xmlns="http://www.w3.org/2000/svg" width="780" height="440" viewBox="0 0 780 '
             '440"><rect width="780" height="440" fill="#e9d4b4"/><ellipse cx="390" cy="220" '
             'rx="215" ry="175" fill="#fcfaf5"/><ellipse cx="390" cy="220" rx="165" ry="128" '
             'fill="#f0e9d8"/><g fill="none" stroke="#dfad45" stroke-width="16" '
             'stroke-linecap="round"><path d="M290 165q160-30 190 80M280 205q100 85 210 0M310 '
             '275q120-150 160-90M315 140q-50 160 95 140M360 120q140 150-15 170"/></g><g '
             'fill="#7b9d63"><circle cx="310" cy="195" r="13"/><circle cx="470" cy="260" '
             'r="12"/><circle cx="420" cy="145" r="12"/></g><g fill="#ce7054"><circle cx="355" '
             'cy="240" r="16"/><circle cx="450" cy="195" r="15"/><circle cx="370" cy="150" '
             'r="13"/></g></svg>',
 'board.svg': '<svg xmlns="http://www.w3.org/2000/svg" width="780" height="440" viewBox="0 0 780 '
              '440"><rect width="780" height="440" fill="#dce6eb"/><path d="M0 350L190 120L340 '
              '300L500 80L780 350V440H0Z" fill="#728f84"/><path d="M0 390L250 245L470 390L650 '
              '250L780 350V440H0Z" fill="#a8bca1"/><circle cx="650" cy="85" r="38" '
              'fill="#f7df9d"/></svg>',
 'avatar.svg': '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="120" viewBox="0 0 120 '
               '120"><rect width="120" height="120" rx="60" fill="#dfeae7"/><circle cx="60" '
               'cy="43" r="22" fill="#668e86"/><path d="M18 119v-12c0-45 84-45 84 0v12" '
               'fill="#668e86"/></svg>'}


def rich_part_art(name):
    """Look up demo-owned SVG text by its exact filename; unknown names raise KeyError."""
    return _ART[name]


def write_preview():
    """Generate the static preview's data and art from the capture's single source."""
    import json
    from pathlib import Path
    from tools.demo_seed import argyle_rich_parts_demo

    folder = Path(__file__).resolve().parents[1] / 'tests' / 'fixtures' / 'argyle_rich'
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'cards.json').write_text(
        json.dumps(argyle_rich_parts_demo(), indent=2) + '\n', encoding='utf-8')
    for name, svg in _ART.items():
        (folder / name).write_text(svg, encoding='utf-8')


if __name__ == '__main__':
    write_preview()
