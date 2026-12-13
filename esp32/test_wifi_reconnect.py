import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
from wifi_reconnect import ProfileStore, AutoWiFi
from test_wifi_control import FakeWLAN


class Clock:
    def __init__(self):self.now=0
    def ticks_ms(self):return self.now
    def ticks_diff(self,a,b):return a-b


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'wifi_profiles.json';self.store=ProfileStore(str(self.path))

    def test_initial_missing_file_and_exact_byte_roundtrip(self):
        self.assertIsNone(self.store.error)
        raw='한글 e\u0301 '.encode()
        self.assertTrue(self.store.save('primary',raw,'fixture-secret'))
        self.assertTrue(self.store.save('fallback',b'phone','fixture-hotspot'))
        loaded=ProfileStore(str(self.path))
        self.assertEqual(loaded.profiles['primary'],(raw,'fixture-secret'))
        self.assertEqual(loaded.profiles['fallback'],(b'phone','fixture-hotspot'))

    def test_invalid_and_oversized_profiles_fail_closed(self):
        for data in ('{','[]',json.dumps({'schema':True}),json.dumps({'schema':1,'primary':{'ssid_hex':'zz','password':'fixture'}}),'x'*4097):
            self.path.write_text(data)
            loaded=ProfileStore(str(self.path))
            self.assertEqual(loaded.profiles,{})
            self.assertEqual(loaded.error,'profile_invalid')

    def test_failed_atomic_save_preserves_previous_disk_and_memory(self):
        self.store.save('primary',b'original','fixture-old')
        before=self.path.read_bytes()
        with patch('wifi_reconnect.os.rename',side_effect=OSError('fixture-private-content')):
            self.assertFalse(self.store.save('primary',b'new','fixture-new'))
        self.assertEqual(self.path.read_bytes(),before)
        self.assertEqual(self.store.profiles['primary'],(b'original','fixture-old'))
        self.assertEqual(self.store.error,'profile_save_failed')
        self.assertFalse(Path(str(self.path)+'.tmp').exists())

    def test_forget_and_invalid_inputs(self):
        self.store.save('primary',b'network','fixture')
        self.assertTrue(self.store.forget())
        self.assertEqual(ProfileStore(str(self.path)).profiles,{})
        for role,ssid,password in [('other',b'ok','x'),('primary',b'','x'),('primary',b'x'*33,'x'),('primary',b'ok','x'*65)]:
            with self.assertRaises(ValueError):self.store.save(role,ssid,password)


class ReconnectTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=ProfileStore(str(Path(self.temp.name)/'wifi_profiles.json'))
        self.clock=Clock();self.wlan=FakeWLAN();self.results=[]
        self.net=AutoWiFi(self.wlan,self.store,self.clock,lambda *a,**kw:self.results.append((a,kw)))

    def advance(self,ms):
        self.clock.now+=ms;self.net.step()

    def save(self):self.store.save('primary',b'base','fixture-base-secret')

    def online(self):
        self.net.step();self.advance(300);self.wlan.connected=True;self.net.step()

    def test_boot_connects_saved_profile_without_rewriting_flash(self):
        self.save()
        with patch.object(self.store,'save',wraps=self.store.save) as save:
            self.online();save.assert_not_called()
        self.assertEqual(self.wlan.connect_calls,[(b'base','fixture-base-secret')])
        self.assertEqual(self.net.active_role,'primary')
        self.assertEqual(self.results,[])

    def test_link_loss_recovers_without_ble_after_driver_grace(self):
        self.save();self.online();self.wlan.connected=False
        self.advance(100);self.advance(2900)
        self.assertIsNone(self.net.pending)
        self.advance(100);self.assertIsNotNone(self.net.pending)
        self.advance(300);self.assertEqual(len(self.wlan.connect_calls),2)
        self.wlan.connected=True;self.net.step();self.assertIsNone(self.net.pending)

    def test_native_recovery_avoids_unnecessary_radio_reset(self):
        self.save();self.online();self.wlan.connected=False;self.advance(100)
        self.wlan.connected=True;self.advance(1000)
        self.assertEqual(len(self.wlan.connect_calls),1)

    def test_fallback_does_not_overwrite_primary_or_switch_a_working_link(self):
        self.save();self.store.save('fallback',b'phone','fixture-phone')
        self.net.step();self.advance(300);self.advance(20000);self.advance(1000);self.advance(300)
        self.assertEqual(self.wlan.connect_calls[-1],(b'phone','fixture-phone'))
        self.wlan.connected=True;self.net.step()
        self.assertEqual(self.net.active_role,'fallback')
        self.advance(60000);self.assertEqual(len(self.wlan.connect_calls),2)
        self.assertEqual(self.store.profiles['primary'][0],b'base')
        self.wlan.connected=False;self.advance(1);self.advance(3000);self.advance(300)
        self.assertEqual(self.wlan.connect_calls[-1][0],b'base')

    def test_retries_are_timed_and_backoff_caps_at_one_minute(self):
        self.save();self.net.step();delays=[]
        for _ in range(8):
            self.advance(300);self.advance(20000)
            self.assertIsNone(self.net.pending)
            self.advance(1000);delays.append(self.net.delay_ms)
            self.advance(self.net.delay_ms)
            self.assertIsNotNone(self.net.pending)
        self.assertEqual(delays,[5000,10000,20000,40000,60000,60000,60000,60000])

    def test_manual_success_saves_only_after_ip_and_survives_new_store(self):
        self.net.connect(7,b'base','fixture-private','primary')
        self.assertEqual(self.store.profiles,{})
        self.advance(300);self.assertNotIn('password',self.net.pending)
        self.wlan.connected=True;self.net.step()
        self.assertTrue(self.results[-1][1]['saved'])
        self.assertEqual(ProfileStore(self.store.path).profiles['primary'],(b'base','fixture-private'))

    def test_manual_failure_does_not_replace_working_profile(self):
        self.save();before=Path(self.store.path).read_bytes()
        self.net.connect(7,b'bad','fixture-wrong','primary')
        self.advance(300);self.wlan.current_status=202;self.advance(20000)
        self.assertEqual(Path(self.store.path).read_bytes(),before)
        self.assertEqual(self.results[-1][1]['status'],202)

    def test_once_mode_does_not_persist(self):
        self.net.connect(7,b'once','fixture',None);self.advance(300)
        self.wlan.connected=True;self.net.step()
        self.assertEqual(self.store.profiles,{})
        self.assertFalse(self.results[-1][1]['saved'])

    def test_manual_selection_can_preempt_automatic_attempt(self):
        self.save();self.net.step()
        self.assertTrue(self.net.pending['automatic'])
        self.assertTrue(self.net.connect(9,b'phone','fixture','fallback'))
        self.advance(300);self.assertEqual(self.wlan.connect_calls[-1][0],b'phone')
        self.wlan.connected=True;self.net.step()
        self.assertEqual(set(self.store.profiles),{'primary','fallback'})

    def test_ble_departure_cancels_manual_not_auto(self):
        self.save();self.net.step();self.net.departed_client()
        self.assertIsNotNone(self.net.pending)
        self.net.connect(3,b'new','fixture','primary');self.net.departed_client()
        self.assertIsNone(self.net.pending)
        self.assertEqual(self.store.profiles['primary'][0],b'base')

    def test_ble_departure_during_connected_check_does_not_save_cancelled_attempt(self):
        self.net.connect(7,b'new','fixture','primary');self.advance(300)
        def stale_connected():
            self.net.departed_client()
            return True
        self.wlan.isconnected=stale_connected
        self.net.step()
        self.assertIsNone(self.net.pending)
        self.assertEqual(self.store.profiles,{})

    def test_explicit_disconnect_pauses_until_manual_action_or_reboot(self):
        self.save();self.online();self.net.pause();self.advance(600000)
        self.assertIsNone(self.net.pending)
        self.assertFalse(self.net.status()['enabled'])
        new=AutoWiFi(self.wlan,self.store,self.clock,lambda *a,**kw:None)
        new.step();self.assertIsNotNone(new.pending)

    def test_scan_preempts_only_auto_and_defers_next_attempt(self):
        self.save();self.net.step();self.assertTrue(self.net.prepare_scan())
        self.advance(10000);self.assertIsNone(self.net.pending)
        self.advance(20000);self.assertIsNotNone(self.net.pending)
        self.net.connect(8,b'manual','fixture')
        self.assertFalse(self.net.prepare_scan())

    def test_errors_and_status_never_echo_secret_or_ssid(self):
        self.save();self.net.step()
        self.wlan.connect=Mock(side_effect=OSError('fixture-base-secret'))
        output=io.StringIO()
        with contextlib.redirect_stdout(output):self.advance(300)
        snapshot=json.dumps(self.net.status())+output.getvalue()
        self.assertNotIn('fixture-base-secret',snapshot)
        self.assertNotIn('ssid',snapshot)
        self.assertEqual(self.net.last_error,'wifi_start_failed')

    def test_transient_radio_error_is_delayed_not_a_controller_crash(self):
        self.save();original=self.wlan.isconnected
        self.wlan.isconnected=Mock(side_effect=OSError('fixture'))
        self.net.step();self.assertEqual(self.net.delay_ms,5000)
        self.wlan.isconnected=original
        self.advance(4999);self.assertIsNone(self.net.pending)
        self.advance(1);self.assertIsNotNone(self.net.pending)


if __name__=='__main__':unittest.main()
