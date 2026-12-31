const transparentOrder = item => (item.renderOrder === 0 && item.material?.userData?.viewingOpaque && item.material.depthWrite) ? -1 : item.renderOrder;
export function transparentSort(a, b) {
  if (a.groupOrder !== b.groupOrder) return a.groupOrder - b.groupOrder;
  const ao = transparentOrder(a), bo = transparentOrder(b);
  if (ao !== bo) return ao - bo;
  if (a.z !== b.z) return b.z - a.z;
  return a.id - b.id;
}
