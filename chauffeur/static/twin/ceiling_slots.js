export const flatCeilingOn = room => room?.flat_ceiling !== false;

export const vaultedCeilingSlot = (plan, building, level, room) => room?.ceiling_material
  || (level?.materials?.ceiling ?? building?.materials?.ceiling) || plan?.materials?.ceiling;
