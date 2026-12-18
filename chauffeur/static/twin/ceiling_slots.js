export const flatCeilingOn = room => room?.flat_ceiling !== false;

export const roomCeilingZ = (room, level) => (level?.elevation || 0)
  + (Number.isFinite(room?.ceiling) ? room.ceiling : level?.ceiling ?? 9);

// A roof bearing at/above a flat ceiling sits on the walls above the room.
// Its slab thickness must not create an interior bevel. The generator and
// run fit/top queries share this decision; roof level labels do not decide it.
export const roofLowersCeiling = (section, room, level) => !flatCeilingOn(room)
  || section.plate < roomCeilingZ(room, level);

export const vaultedCeilingSlot = (plan, building, level, room) => room?.ceiling_material
  || (level?.materials?.ceiling ?? building?.materials?.ceiling) || plan?.materials?.ceiling;
