// No credentials stored here. Only live, non-retained, device-session-bound commands.
export const RGB_MAX = 24;

// rx/ry/rz degrees -> R/G/B. Negative angles have the same intensity.
export function poseToRGB(pose) {
  const angles = ['rx', 'ry', 'rz'].map(key => pose?.[key]);
  if (!angles.every(value => typeof value === 'number' && Number.isFinite(value))) {
    throw new TypeError('Rotation must contain finite rx, ry, rz numbers');
  }
  return angles.map(angle => Math.round(RGB_MAX * Math.min(Math.abs(angle), 180) / 180));
}

export class LEDRemote {
  constructor(getClient, now = () => Date.now()) {
    this.getClient = getClient;
    this.now = now;
    this.device = '';
    this.boot = null;
    this.lastPulse = -Infinity;
  }
  reset(device = this.device) {
    this.device = device;
    this.boot = null;
    this.lastPulse = -Infinity;
  }
  status(data) {
    this.boot = data && data.online === true && data.device_id === this.device &&
      typeof data.boot_id === 'string' && data.led?.rgb_max === RGB_MAX ? data.boot_id : null;
  }
  send(cmd, pose) {
    if (cmd !== 'pulse' && cmd !== 'off') return false;
    let rgb;
    if (cmd === 'pulse') {
      try { rgb = poseToRGB(pose); } catch { return false; }
    }
    const client = this.getClient();
    if (!client?.connected || !this.boot || !/^[a-f0-9]{12}$/i.test(this.device)) return false;
    const t = this.now();
    if (cmd === 'pulse' && t - this.lastPulse < 100) return false;
    if (cmd === 'pulse') this.lastPulse = t;
    client.publish(`esp32/${this.device}/led/set`,
      JSON.stringify({cmd, boot_id: this.boot, t, ttl_ms: 600, ...(rgb ? {rgb} : {})}), {qos: 0, retain: false});
    return true;
  }
}
