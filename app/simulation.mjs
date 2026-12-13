import {emptyMachines} from './state.mjs?v=20261213-status1';
// Pure, isolated source. No transport, credentials, storage or physical-device calls.
export function simulationSnapshot(scenario = 'mixed', elapsedSeconds = 0) {
  const states = {
    mixed: ['available', 'running', 'complete'],
    busy: ['running', 'running', 'running'],
    available: ['available', 'available', 'available'],
    offline: ['offline', 'unknown', 'running'],
    cycle: elapsedSeconds % 24 < 12 ? ['running','available','running'] : ['complete','available','available'],
  };
  if (!Object.hasOwn(states, scenario)) throw new TypeError('Unknown simulation scenario');
  return emptyMachines().map((m, i) => ({...m, source:'simulation', state:states[scenario][i], observedAt:null}));
}
