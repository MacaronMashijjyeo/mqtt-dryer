import contextlib
import io
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch
from usb_mqtt_bridge import USBFrames,FIELDS
import usb_telemetry

DEVICE='e072a1e79cd0'

def packet(**overrides):
    d={'schema':1,'device_id':DEVICE,'boot_id':'fixture','seq':0,'fields':FIELDS,'samples':[[0,0,0,1,0,0,0,25]]}
    d.update(overrides)
    return json.dumps(d).encode()+b'\n'


class USBTests(unittest.TestCase):
    def test_fragmented_json_and_boot_messages(self):
        p=USBFrames(DEVICE);data=b'USB_START\r\n'+packet()
        self.assertEqual(p.feed(data[:19]),[])
        result=p.feed(data[19:])
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]['transport'],'usb')
        self.assertEqual(result[0]['samples'][0],[0,0,0,1,0,0,0,25])

    def test_multiple_frames_in_one_chunk(self):
        p=USBFrames(DEVICE)
        self.assertEqual(len(p.feed(packet()+packet(seq=1))),2)

    def test_wrong_device_or_contract_rejected(self):
        for overrides in ({'device_id':'e072a1e6e010'},{'schema':True},{'seq':True},
                          {'samples':[]},{'fields':[]},{'samples':[[0]*7]},
                          {'samples':[[0,True,0,1,0,0,0,25]]},{'samples':[[0,float('nan'),0,1,0,0,0,25]]}):
            with self.subTest(overrides=overrides):
                p=USBFrames(DEVICE);self.assertEqual(p.feed(packet(**overrides)),[]);self.assertEqual(p.invalid,1)

    def test_backwards_times_and_sensor_outliers_rejected(self):
        for rows in ([[20,0,0,1,0,0,0,25],[0,0,0,1,0,0,0,25]],[[0,99,0,1,0,0,0,25]]):
            p=USBFrames(DEVICE);self.assertEqual(p.feed(packet(samples=rows)),[])

    def test_oversized_partial_buffer_is_bounded(self):
        p=USBFrames(DEVICE);self.assertEqual(p.feed(b'x'*65537),[])
        self.assertEqual(p.buffer,b'');self.assertEqual(p.invalid,1)
        self.assertEqual(len(p.feed(packet())),1)

    def test_board_status_is_not_treated_as_a_sensor_packet(self):
        p=USBFrames(DEVICE)
        raw={'device_id':DEVICE,'type':'usb_status','sensor_ready':True,'state':'usb_streaming','password':'ignored-fixture'}
        self.assertEqual(p.feed(json.dumps(raw).encode()+b'\n'),[])
        self.assertNotIn('password',p.status)
        self.assertTrue(p.status['sensor_ready'])

    def test_finite_firmware_runner_cleans_up_without_any_radio(self):
        class Clock:
            def __init__(self):self.now=0
            def ticks_ms(self):self.now+=2;return self.now
            def ticks_diff(self,a,b):return a-b
            def sleep_ms(self,n):self.now+=n
        t=SimpleNamespace(last_error=None,sensor_ready=True,queue=[],published=0,sampled=0,missed_slots=0,max_gap_ms=20,led=Mock())
        def sample():t.queue.append({});t.sampled+=1
        t.step=sample
        bus=Mock()
        with patch.object(usb_telemetry,'time',Clock()),patch.object(usb_telemetry,'hardware_service',return_value=(t,bus)),contextlib.redirect_stdout(io.StringIO()):
            usb_telemetry.run(duration_s=.04,emit=False)
        self.assertGreater(t.sampled,0);self.assertLess(t.sampled,30)
        bus.deinit.assert_called_once();t.led.off.assert_called_once()
        self.assertEqual(t.state,'usb_streaming')
        self.assertFalse(usb_telemetry.NoRadio().isconnected())


if __name__=='__main__':unittest.main()
