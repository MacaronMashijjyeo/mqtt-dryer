import assert from 'node:assert/strict';
import { LEDRemote, poseToRGB, RGB_MAX } from './led-remote.mjs';
assert.equal(RGB_MAX, 24);
for (const [pose, expected] of [
  [{rx:0,ry:0,rz:0}, [0,0,0]],
  [{rx:180,ry:0,rz:0}, [24,0,0]],
  [{rx:0,ry:180,rz:0}, [0,24,0]],
  [{rx:0,ry:0,rz:-180}, [0,0,24]],
  [{rx:90,ry:-45,rz:22.5}, [12,6,3]],
  [{rx:180,ry:180,rz:0}, [24,24,0]],
  [{rx:999,ry:-999,rz:180}, [24,24,24]],
]) assert.deepEqual(poseToRGB(pose), expected);
for (const pose of [null, {}, {rx:NaN,ry:0,rz:0}, {rx:Infinity,ry:0,rz:0}, {rx:'90',ry:0,rz:0}]) {
  assert.throws(() => poseToRGB(pose), TypeError);
}
let now = 10000;
const messages = [];
const client = {connected: true, publish: (...args) => messages.push(args)};
const led = new LEDRemote(() => client, () => now);
const red = {rx:180,ry:0,rz:0};
led.reset('e072a1e6e010');
assert.equal(led.send('pulse', red), false);
// Old single-color firmware must not appear ready for RGB commands.
led.status({online:true,device_id:led.device,boot_id:'old',led:{commands:0}});
assert.equal(led.send('pulse', red), false);
led.status({online:true, device_id:led.device, boot_id:'boot', led:{commands:0,rgb_max:24}});
assert.equal(led.send('pulse', red), true);
assert.equal(led.send('pulse', red), false);
now += 100;
assert.equal(led.send('pulse', {rx:0,ry:0,rz:180}), true);
assert.equal(led.send('off'), true);
assert.equal(messages[0][0], 'esp32/e072a1e6e010/led/set');
assert.deepEqual(messages[0][2], {qos:0, retain:false});
assert.equal(JSON.parse(messages[0][1]).ttl_ms, 600);
assert.equal(JSON.parse(messages[0][1]).boot_id, 'boot');
assert.deepEqual(JSON.parse(messages[0][1]).rgb, [24,0,0]);
assert.deepEqual(JSON.parse(messages[1][1]).rgb, [0,0,24]);
assert.equal('rgb' in JSON.parse(messages[2][1]), false);
assert.equal(led.send('invalid', red), false);
assert.equal(led.send('pulse', {rx:NaN,ry:0,rz:0}), false);
client.connected = false;
assert.equal(led.send('pulse', red), false);
client.connected = true;
led.status({online:false});
assert.equal(led.send('pulse', red), false);
led.reset();
assert.equal(led.send('off'), false);
console.log('PASS: RGB axis mapping, limits, invalid angles, firmware gating, rate limit, disconnect, boot gating, no retain');
