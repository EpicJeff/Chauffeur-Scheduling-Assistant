"""In-memory roof profiling hooks shared by focused tests and tools."""
import re

HOOK = r"""
registerHooks({load(url,ctx,next){
 const p=Object.keys(input.roofSources).find(p=>file(p)===url);
 return p?{format:'module',shortCircuit:true,source:input.roofSources[p]}:next(url,ctx);
}});
"""


def instrument(src):
    wrapped = set()
    for p, s in src.items():
        wrappers = []
        for name in ('joinedSections', 'roofSolids', 'solidPieces', 'roofRemovedPolygons', 'trimRoofPart',
                     'roofValleyEdge', 'buildingRoofMesh', 'splitRoofEdges', 'visibleRoofAt',
                     'isDormerOf', 'dormerParentsMap', 'clipTrianglesAboveSections', 'clipTrianglesOutsideSlabs', 'createSectionClipper'):
            pattern = r'(export )?function ' + name + r'\('
            m = re.search(pattern, s)
            if not m:
                continue
            label = ('eave_streams.' if name == 'buildingRoofMesh' else '') + name
            wrapped.add(label)
            s = s[:m.start()] + 'function __profile_' + name + '(' + s[m.end():]
            wrappers.append(f'''{m[1] or ''}function {name}(...args){{
 const t=performance.now();try{{return __profile_{name}(...args);}}
 finally{{const r=globalThis.__roofProfile['{label}']||=[0,0];r[0]+=performance.now()-t;r[1]++;}}
}}''')
        # These were inline in the incoming implementation.
        if 'const boundary = [...edges.values()]' in s and 'function __profile_splitRoofEdges' not in s:
            s = s.replace('const boundary = [...edges.values()]',
                          'const __splitStart=performance.now();const boundary = [...edges.values()]')
            s = s.replace('      for (const [a, c, finish, triangle] of edges.values()) {',
                          "      {const r=globalThis.__roofProfile.splitRoofEdges||=[0,0];r[0]+=performance.now()-__splitStart;r[1]++;}\n      for (const [a, c, finish, triangle] of edges.values()) {")
        if 'const kept = (j, direction) => {' in s:
            s = s.replace('const kept = (j, direction) => {',
                          'const kept = (j, direction) => {const __vStart=performance.now();try{')
            s = s.replace('...point));\n          };',
                          "...point));}finally{const r=globalThis.__roofProfile.visibleRoofAt||=[0,0];r[0]+=performance.now()-__vStart;r[1]++;}\n          };")
        # Attribute the gutter cold caller as well as the shared implementation.
        if p.endswith('/gutters.js') and 'buildingRoofMesh(b,sections)' in s:
            s = s.replace('buildingRoofMesh(b,sections)',
                          "(()=>{const t=performance.now();try{return buildingRoofMesh(b,sections);}finally{const r=globalThis.__roofProfile['gutters.buildingRoofMesh']||=[0,0];r[0]+=performance.now()-t;r[1]++;}})()")
        src[p] = s + '\n' + '\n'.join(wrappers)
    return src, wrapped

