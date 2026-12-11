// Physical layout of the monitored wall in the 5F laundry room, front view.
// Source: the Gaussian-splat capture (assets/laundry-room.spz) and the user's
// photo of the target dryer, 2026-12-11.
// Four machines stand in a row under a shelf; a two-tier stacked tower stands
// to their right. The monitored dryer (public API id dryer-1) is the
// rightmost machine under the shelf, immediately left of the tower.
// The other machines' types are not confirmed, so they are drawn only as
// "not monitored" units.
export const ROOM = Object.freeze({
  name: '기숙사 5층 세탁실',
  floor: '5F',
  targetId: 'dryer-1',
  targetName: '2단 타워 옆 건조기',
});

const unit = (group, index, extra = {}) => Object.freeze({group, index, monitored: false, id: null, width: 1, ...extra});

// Under the shelf, left to right. `width` is the relative footprint read off the capture.
export const SHELF_ROW = Object.freeze([
  unit('shelf', 1, {width: 0.8}),
  unit('shelf', 2, {width: 0.8}),
  unit('shelf', 3, {width: 1.15}),
  unit('shelf', 4, {width: 1, monitored: true, id: ROOM.targetId}),
]);

// Stacked tower right of the target, listed top to bottom.
export const TOWER = Object.freeze([unit('tower', 1), unit('tower', 2)]);

export const MACHINES = Object.freeze([...SHELF_ROW, ...TOWER]);
export const UNMONITORED = Object.freeze(MACHINES.filter(machine => !machine.monitored));
