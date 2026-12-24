// r187 compileAsync checks currentProgram. A later draw or a different
// geometry using the same material can overwrite it before the link completes.
export function submittedPrograms(renderer, materials) {
  return [...materials].flatMap(material => [...(renderer.properties?.get(material)?.programs || [])]
    .map(([key, program]) => ({material, key, program})));
}

export function programReady(program) {
  if (program && Object.hasOwn(program, 'program') && program.program === undefined) return true;
  try { return program?.isReady?.() !== false; }
  catch { return true; }
}

export function ownsProgram(renderer, {material, key, program}) {
  return renderer.properties?.get(material)?.programs?.get(key) === program;
}

export function programsReady(renderer, programs, released = () => false) {
  return programs.every(entry => released(entry.material) || !ownsProgram(renderer, entry) || programReady(entry.program));
}

export function waitForLinks(ready, cancelled = () => false, stops = null) {
  return new Promise(resolve => {
    let timer;
    const finish = () => { clearTimeout(timer); stops?.delete(finish); resolve(); };
    stops?.add(finish);
    const check = () => {
      if (cancelled() || ready()) finish();
      else timer = setTimeout(check, 10);
    };
    check();
  });
}
