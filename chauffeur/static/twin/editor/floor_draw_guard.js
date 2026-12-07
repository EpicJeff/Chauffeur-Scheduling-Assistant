// Floor-plane rays are parallel to the ground in a straight-on side view.
// Both building and yard drawing use the existing drawing status line.
export function refuseSideDrawing(view) {
  if (!/^ortho-(front|back|left|right)$/.test(view.state?.camera || '')) return false;
  const note = document.getElementById('draw-note'), status = document.getElementById('draw-tools');
  if (note && status) {
    note.textContent = 'Draw from Top or 3D ';
    const top = document.createElement('button'); top.type = 'button'; top.textContent = 'Top';
    top.addEventListener('click', () => { view.setOrtho('top'); note.replaceChildren(); status.hidden = true; }, { once: true });
    note.append(top); status.hidden = false;
  }
  return true;
}
