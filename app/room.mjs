// Physical layout of the 5F laundry room. Front view, counted from the left.
// Each column is one washer with one dryer stacked on top of it.
// Only the leftmost dryer is the project's monitoring target; the public API
// calls it dryer-1. This mapping is the plan, not something the code can
// guarantee: confirm which sensor is fitted to which dryer after installation
// (docs/API_PROPOSAL.md §7).
export const ROOM = Object.freeze({
  name: '기숙사 5층 세탁실',
  floor: '5F',
  targetId: 'dryer-1',
  targetName: '가장 왼쪽 건조기',
});

const ORDINALS = ['첫', '두', '세', '네'];

export const COLUMNS = Object.freeze(ORDINALS.map((ordinal, index) => Object.freeze({
  column: index + 1,
  position: `왼쪽에서 ${ordinal} 번째`,
  dryer: Object.freeze({monitored: index === 0, id: index === 0 ? ROOM.targetId : null}),
  washer: Object.freeze({monitored: false}),
})));

export const UNMONITORED_DRYERS = Object.freeze(COLUMNS.filter(c => !c.dryer.monitored));
