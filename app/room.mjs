// Illustrative room layout, not a measured physical installation map.
// The marked model slot represents the sensor-equipped prototype (dryer-1).
// Its position in the diagram is not a claim about the actual dryer's location.
export const ROOM = Object.freeze({
  name: '기숙사 건조기 모니터',
  floor: 'MODEL',
  targetId: 'dryer-1',
  targetName: '센서 부착 건조기',
});

const ORDINALS = ['첫', '두', '세', '네'];

export const COLUMNS = Object.freeze(ORDINALS.map((ordinal, index) => Object.freeze({
  column: index + 1,
  position: `왼쪽에서 ${ordinal} 번째`,
  dryer: Object.freeze({monitored: index === 0, id: index === 0 ? ROOM.targetId : null}),
  washer: Object.freeze({monitored: false}),
})));

export const UNMONITORED_DRYERS = Object.freeze(COLUMNS.filter(c => !c.dryer.monitored));
