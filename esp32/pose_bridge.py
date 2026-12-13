"""Host-only sensor -> existing mqtt-dryer pose protocol. No website edit needed.
Tilt/shake visualization, NOT a position tracker or absolute heading estimate.
"""
from collections import deque
import json
import math
import threading
import time


def clamp(value, limit):
    return max(-limit, min(limit, value))


class PoseFilter:
    def __init__(self):
        self.reset()

    def reset(self):
        self.roll = self.pitch = None
        self.gravity = None
        self.last_ms = None

    def sample(self, row):
        ms, ax, ay, az, gx, gy, gz, temp = row
        dt = 0 if self.last_ms is None else (ms - self.last_ms) / 1000
        if self.last_ms is not None and dt <= 0:
            return None
        self.last_ms = ms
        norm = math.sqrt(ax * ax + ay * ay + az * az)
        roll_acc = math.degrees(math.atan2(ay, az))
        pitch_acc = math.degrees(math.atan2(-ax, math.hypot(ay, az)))
        if self.roll is None or dt > .2:
            if self.roll is not None:
                # A reconnect/gap must not reset +179 degrees to -179 degrees.
                roll_acc += 360 * round((self.roll - roll_acc) / 360)
            self.roll, self.pitch = roll_acc, pitch_acc
            self.gravity = [ax, ay, az]
            dt = 0
        else:
            # Complementary tilt estimate. Do not trust acceleration as gravity
            # during strong shaking. Heading is deliberately fixed, not integrated.
            self.roll += gx * dt
            self.pitch += gy * dt
            if .8 <= norm <= 1.2:
                alpha = math.exp(-dt / .5)
                delta = (roll_acc - self.roll + 180) % 360 - 180
                self.roll += (1 - alpha) * delta
                self.pitch = alpha * self.pitch + (1 - alpha) * pitch_acc
        # Keep the transmitted angle continuous across +/-180. The existing
        # web twin linearly interpolates Euler numbers; wrapping here would
        # turn a tiny movement into an almost 360-degree animation.
        # A bounded high-pass acceleration effect, never double-integrate it.
        beta = 1 - math.exp(-dt / .15)
        acceleration = [ax, ay, az]
        for i in range(3):
            self.gravity[i] += beta * (acceleration[i] - self.gravity[i])
        shake = [clamp((acceleration[i] - self.gravity[i]) * .12, .15) for i in range(3)]
        return {'x': round(shake[0], 4), 'y': round(shake[2], 4),
                'z': round(-shake[1], 4), 'rx': round(self.pitch, 2),
                'ry': 0, 'rz': round(-self.roll, 2)}


class PoseRelay:
    """Latest-pose relay, never a historical animation queue.

    Filter every sensor row, but transmit only the newest pose of each batch.
    One QoS1 publish awaits PUBACK before sending another. The current board
    batches at 1Hz, so this does not pretend to be a real-time 20Hz source.
    """
    def __init__(self, pose_id):
        if not 1 <= len(pose_id) <= 12 or not pose_id.isalnum():
            raise ValueError('pose ID must be 1-12 alphanumeric characters')
        self.topic = 'khu/pcomp/' + pose_id + '/pose'
        self.lock = threading.Lock()
        self.filter = PoseFilter()
        self.session = None
        self.seq = -1
        self.pending = deque(maxlen=1)
        self.pending_publish = None
        self.sent = 0
        self.failures = 0
        self.last_sent = float('-inf')

    def accept(self, packet, now=None):
        now = time.monotonic() if now is None else now
        with self.lock:
            session = (packet['device_id'], packet['boot_id'])
            if session != self.session:
                self.session, self.seq = session, -1
                self.filter.reset()
                self.pending.clear()
            if packet['seq'] <= self.seq:
                return
            self.seq = packet['seq']
            latest = None
            for row in packet['samples']:
                pose = self.filter.sample(row)
                if pose is not None:
                    latest = pose
            if latest is not None:
                self.pending.clear()
                self.pending.append((now, latest))

    def tick(self, client, now=None):
        now = time.monotonic() if now is None else now
        if not client.is_connected():
            # Do not queue poses for later reconnect replay.
            with self.lock:
                self.pending.clear()
            return
        pose = None
        with self.lock:
            if now - self.last_sent < .2:
                return
            if self.pending_publish is not None:
                if not self.pending_publish.is_published():
                    return
                self.pending_publish = None
            if not self.pending:
                return
            due, pose = self.pending.popleft()
            if now - due > 1.5:
                return
            self.last_sent = now
        pose['t'] = int(time.time() * 1000)
        result = client.publish(self.topic, json.dumps(pose, allow_nan=False), qos=1, retain=False)
        if result.rc == 0:
            self.pending_publish = result
            self.sent += 1
        else:
            self.failures += 1
