import json
import math
import unittest
from types import SimpleNamespace

from pose_bridge import PoseFilter, PoseRelay


def row(ms=0, ax=0, ay=0, az=1, gx=0, gy=0):
    return [ms, ax, ay, az, gx, gy, 0, 25]


def packet(seq=0, boot='boot', samples=None):
    return {'device_id': 'device', 'boot_id': boot, 'seq': seq,
            'samples': samples if samples is not None else [row()]}


class Client:
    def __init__(self):
        self.messages = []
        self.connected = True

    def is_connected(self):
        return self.connected

    def publish(self, topic, payload, **kwargs):
        self.messages.append((topic, json.loads(payload), kwargs))
        return SimpleNamespace(rc=0, is_published=lambda: True)


class PoseTests(unittest.TestCase):
    def test_level_and_tilt(self):
        level = PoseFilter().sample(row())
        self.assertEqual(level['rx'], 0)
        self.assertEqual(level['rz'], 0)
        angle = math.sqrt(.5)
        tilted = PoseFilter().sample(row(ay=angle, az=angle))
        self.assertAlmostEqual(tilted['rz'], -45)
        self.assertEqual(tilted['ry'], 0)

    def test_shake_bounded_and_no_position_drift(self):
        f = PoseFilter()
        f.sample(row())
        pose = f.sample(row(20, ax=10))
        self.assertEqual(pose['x'], .15)
        for i in range(1, 300):
            pose = f.sample(row(20 + i * 20))
        self.assertLess(abs(pose['x']), .001)
        self.assertEqual(pose['ry'], 0)

    def test_time_gap_resets_and_old_samples_ignored(self):
        f = PoseFilter()
        f.sample(row(100))
        self.assertIsNone(f.sample(row(99)))
        self.assertEqual(f.sample(row(1000, gy=100))['rx'], 0)

    def test_roll_crosses_180_without_full_turn_jump(self):
        f = PoseFilter()
        poses = [f.sample(row(0, ay=.01, az=-1))]
        for i in range(1, 201):
            poses.append(f.sample(row(i * 20, ay=-.01, az=-1)))
        angles = [p['rz'] for p in poses]
        self.assertLess(max(abs(b-a) for a,b in zip(angles, angles[1:])), 1)
        self.assertLess(max(angles)-min(angles), 2)
        self.assertLess(angles[-1], -180)

    def test_gap_preserves_roll_equivalent_angle(self):
        f = PoseFilter()
        before = f.sample(row(0, ay=.01, az=-1))
        after = f.sample(row(1000, ay=-.01, az=-1))
        self.assertLess(abs(after['rz']-before['rz']), 2)

    def test_full_roll_remains_continuous(self):
        f = PoseFilter()
        angles = []
        for i in range(226):
            theta = math.radians(i*2)
            pose = f.sample(row(i*20, ay=math.sin(theta), az=math.cos(theta), gx=100))
            angles.append(pose['rz'])
        self.assertAlmostEqual(angles[-1], -450, delta=1)
        self.assertLess(max(abs(b-a) for a,b in zip(angles,angles[1:])), 3)

    def test_latest_batch_only_not_historical_playback(self):
        relay = PoseRelay('e072a1e6e010')
        client = Client()
        relay.accept(packet(samples=[row(i * 20) for i in range(50)]), now=10)
        for i in range(100):
            relay.tick(client, now=10 + i * .01)
        self.assertEqual(len(client.messages), 1)
        self.assertEqual(len(relay.pending), 0)
        topic, payload, options = client.messages[0]
        self.assertEqual(topic, 'khu/pcomp/e072a1e6e010/pose')
        self.assertEqual(set(payload), {'x', 'y', 'z', 'rx', 'ry', 'rz', 't'})
        self.assertEqual(options, {'qos': 1, 'retain': False})

    def test_duplicates_old_sequence_and_boot_reset(self):
        relay = PoseRelay('test')
        relay.accept(packet(2), now=10)
        before = list(relay.pending)
        relay.accept(packet(1), now=20)
        self.assertEqual(list(relay.pending), before)
        relay.accept(packet(0, 'new'), now=30)
        self.assertEqual(relay.pending[0][0], 30)

    def test_disconnected_and_stale_poses_not_replayed(self):
        relay, client = PoseRelay('test'), Client()
        relay.accept(packet(), now=0)
        relay.tick(client, now=3)
        self.assertEqual(client.messages, [])
        relay.accept(packet(1, samples=[row(20)]), now=4)
        client.connected = False
        relay.tick(client, now=4)
        client.connected = True
        relay.tick(client, now=5)
        self.assertEqual(client.messages, [])

    def test_newest_batch_replaces_backlog(self):
        relay = PoseRelay('test')
        relay.accept(packet(samples=[row(i * 20) for i in range(100)]), now=0)
        relay.accept(packet(1, samples=[row(2000)]), now=1)
        self.assertEqual(len(relay.pending), 1)

    def test_waits_for_puback_and_replaces_unsent_pose(self):
        class SlowClient(Client):
            def __init__(self):
                super().__init__()
                self.acked = False
            def publish(self, topic, payload, **kwargs):
                self.messages.append((topic, json.loads(payload), kwargs))
                return SimpleNamespace(rc=0, is_published=lambda: self.acked)
        relay, client = PoseRelay('test'), SlowClient()
        relay.accept(packet(), now=0)
        relay.tick(client, now=0)
        for seq in range(1, 6):
            relay.accept(packet(seq, samples=[row(seq*1000, ay=seq*.2)]), now=seq*.2)
            relay.tick(client, now=seq*.2)
        self.assertEqual(len(client.messages), 1)
        self.assertEqual(len(relay.pending), 1)
        client.acked = True
        relay.tick(client, now=1.1)
        self.assertEqual(len(client.messages), 2)
        self.assertAlmostEqual(client.messages[-1][1]['rz'], -45, delta=.01)

    def test_pose_send_rate_is_bounded(self):
        relay, client = PoseRelay('test'), Client()
        for seq in range(100):
            relay.accept(packet(seq, samples=[row(seq*20)]), now=seq*.01)
            relay.tick(client, now=seq*.01)
        self.assertGreaterEqual(len(client.messages), 3)
        self.assertLessEqual(len(client.messages), 5)

    def test_invalid_id(self):
        for value in ('', '../', '+', 'x' * 13):
            with self.assertRaises(ValueError):
                PoseRelay(value)


if __name__ == '__main__':
    unittest.main()
