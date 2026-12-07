import csv
from dataclasses import asdict
import importlib.util
import json
import math
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.request import urlopen

from vibration import FilterConfig, NoiseProfile, VibrationPipeline

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('vibration_monitor',ROOT/'tools/vibration_monitor.py')
monitor=importlib.util.module_from_spec(spec);spec.loader.exec_module(monitor)


def row(i, ax=0, ay=0, az=1, gx=0):return [i*20,ax,ay,az,gx,0,0,26]

def sine_rows(seconds=12, amplitude=.04, frequency=5):
    return [row(i,ax=amplitude*math.sin(2*math.pi*frequency*i/50)) for i in range(int(seconds*50))]

def points(rows,config=None):
    pipeline=VibrationPipeline(config)
    return [pipeline.push(r) for r in rows]


def rotate(v,rx,ry,rz):
    x,y,z=v
    x,y,z=x,y*math.cos(rx)-z*math.sin(rx),y*math.sin(rx)+z*math.cos(rx)
    x,y,z=x*math.cos(ry)+z*math.sin(ry),y,-x*math.sin(ry)+z*math.cos(ry)
    return [x*math.cos(rz)-y*math.sin(rz),x*math.sin(rz)+y*math.cos(rz),z]


class FilterTests(unittest.TestCase):
    def test_stationary_any_orientation_and_no_startup_spike(self):
        for a in ((0,0,1),(1,0,0),(.4,.3,math.sqrt(.75))):
            data=points([row(i,*a) for i in range(500)])
            self.assertAlmostEqual(data[-1]['magnitude_g'],1,places=10)
            self.assertEqual(data[-1]['vibration_g'],0)
            self.assertTrue(data[-1]['window_ready'])
            self.assertEqual(data[0]['quality'],'warming_up')

    def test_orientation_invariance_fixed_rotations(self):
        original=sine_rows()
        reference=points(original)
        for angles in ((.4,.8,1.2),(2.2,.1,-1.4),(0,math.pi/2,0)):
            transformed=[]
            for r in original:transformed.append([r[0]]+rotate(r[1:4],*angles)+r[4:])
            result=points(transformed)
            for a,b in zip(reference,result):
                self.assertAlmostEqual(a['vibration_g'],b['vibration_g'],places=11)
            self.assertAlmostEqual(reference[-1]['window_rms_g'],result[-1]['window_rms_g'],places=11)

    def test_vector_filter_keeps_transverse_vibration_norm_first_would_hide(self):
        data=points(sine_rows(amplitude=.1))
        settled=data[-100:]
        self.assertGreater(settled[-1]['window_rms_g'],.03)
        raw_norm_range=max(p['magnitude_g'] for p in settled)-min(p['magnitude_g'] for p in settled)
        self.assertLess(raw_norm_range,.006)

    def test_passband_rejects_slow_changes_and_reduces_high_frequency(self):
        def rms(freq):return points(sine_rows(seconds=20,frequency=freq))[-1]['window_rms_g']
        self.assertLess(rms(.05),rms(5)*.2)
        self.assertLess(rms(20),rms(5)*.9)

    def test_gap_resets_and_does_not_make_a_false_motion_spike(self):
        pipeline=VibrationPipeline()
        pipeline.push(row(0))
        p=pipeline.push(row(500,ax=1,az=0))
        self.assertEqual(p['quality'],'gap')
        self.assertEqual(p['vibration_g'],0)
        self.assertFalse(p['window_ready'])

    def test_invalid_backward_duplicate_and_nonfinite_samples(self):
        pipeline=VibrationPipeline();pipeline.push(row(1))
        for bad in (row(1),row(0),[0]*7,row(2,ax=float('nan')),row(2,ax=True),row(2,ax=1e200)):
            with self.assertRaises(ValueError):pipeline.push(bad)

    def test_clipping_handling_and_window_quality(self):
        pipeline=VibrationPipeline()
        self.assertEqual(pipeline.push(row(0,ax=2))['quality'],'clipped')
        self.assertEqual(pipeline.push(row(1,gx=50))['quality'],'handling')
        self.assertFalse(pipeline.push(row(2))['window_ready'])

    def test_missing_slots_counted_without_inventing_samples(self):
        pipeline=VibrationPipeline();pipeline.push(row(0))
        p=pipeline.push(row(3))
        self.assertEqual(p['lost_slots'],2)
        self.assertEqual(len(pipeline.window),2)

    def test_filter_config_validation(self):
        for kwargs in ({'lowpass_hz':25},{'highpass_hz':20},{'sample_hz':True},
                       {'window_seconds':100},{'gap_seconds':.001},{'lowpass_hz':float('inf')}):
            with self.assertRaises(ValueError):FilterConfig(**kwargs)

    def test_opt_in_gateway_adapter_extracts_features_without_claiming_a_state(self):
        from server import Store
        from vibration_adapter import FeatureOnlyVibrationClassifier
        adapter=FeatureOnlyVibrationClassifier()
        store=Store(classifier=adapter)
        payload=json.dumps({'schema':1,'boot_id':'example','seq':0,'fields':monitor.FIELDS,'samples':[row(i) for i in range(50)]}).encode()
        self.assertTrue(store.accept(payload))
        self.assertIsNotNone(adapter.features())
        self.assertEqual(store.snapshot()['machines'][0]['state'],'unknown')
        self.assertFalse(adapter.validated)
        adapter.reset();self.assertIsNone(adapter.features())

    def test_memory_window_bounded(self):
        pipeline=VibrationPipeline()
        for i in range(20000):pipeline.push(row(i))
        self.assertLessEqual(len(pipeline.window),101)


class ProfileTests(unittest.TestCase):
    def rest(self):
        rng=random.Random(12)
        return points([row(i,ax=rng.gauss(0,.0008),ay=rng.gauss(0,.0008),az=1+rng.gauss(0,.0008)) for i in range(750)])

    def make(self,origin='real',device='testdevice'):
        return NoiseProfile.calibrate(self.rest(),device,origin,'sensor_rest',FilterConfig())

    def test_profile_serialization_and_gate(self):
        profile=self.make()
        self.assertEqual(NoiseProfile.from_dict(profile.to_dict()),profile)
        pipeline=VibrationPipeline(profile=profile)
        data=[pipeline.push(r) for r in sine_rows(amplitude=.05)]
        self.assertGreater(data[-1]['window_rms_g'],profile.rms_g)
        self.assertTrue(all(p['noise_excess_g']>=0 for p in data))
        self.assertTrue(all(p['noise_excess_g']<=p['vibration_g'] for p in data))
        self.assertLessEqual(data[-1]['rms_above_noise_g'],data[-1]['window_rms_g'])

    def test_no_profile_does_not_invent_a_noise_threshold(self):
        p=VibrationPipeline().push(row(0))
        self.assertIsNone(p['noise_excess_g']);self.assertIsNone(p['noise_floor_g'])

    def test_calibration_requires_rest_label_steady_duration_and_reasonable_noise(self):
        config=FilterConfig()
        for data,label in ((self.rest(),'dryer_running'),(self.rest()[:150],'sensor_rest'),
                           (points([row(i,gx=50) for i in range(750)]),'sensor_rest'),
                           (points(sine_rows(seconds=15,amplitude=.5)),'sensor_rest')):
            with self.assertRaises(ValueError):NoiseProfile.calibrate(data,'device','real',label,config)

    def test_config_mismatch_rejected(self):
        with self.assertRaises(ValueError):VibrationPipeline(FilterConfig(lowpass_hz=10),self.make())

    def test_profile_input_validation(self):
        data=self.make().to_dict()
        for field,value in (('origin','unknown'),('schema',True),('floor_g',1),('samples',True),('rms_g',float('inf'))):
            wrong={**data,field:value}
            with self.assertRaises(ValueError):NoiseProfile.from_dict(wrong)

    def test_simulation_profile_never_accepted_for_real_collector(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                monitor.Collector(Path(directory),'real','real','sensor_rest','testdevice',FilterConfig(),self.make('simulation'))

    def test_moved_sensor_window_cannot_be_used_as_rest(self):
        with tempfile.TemporaryDirectory() as directory:
            collector=monitor.Collector(Path(directory),'simulation','simulation','handling','simulation',FilterConfig())
            try:
                for seq in range(15):collector.ingest(monitor.demo_rows(seq*50,50,50,True),'boot',seq)
                with self.assertRaises(ValueError):collector.calibrate()
            finally:collector.close()


class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.collector=monitor.Collector(Path(self.temp.name),'real','real','unknown','e072a1e79cd0',FilterConfig())
        self.addCleanup(self.collector.close)

    def packet(self,seq=0):
        return json.dumps({'schema':1,'device_id':'e072a1e79cd0','boot_id':'boot','seq':seq,
                           'fields':monitor.FIELDS,'samples':[row(seq)]}).encode()

    def test_contract_csv_raw_and_derived_fields_preserved(self):
        self.assertTrue(self.collector.mqtt_packet(self.packet()))
        with self.collector.path.open() as f:rows=list(csv.DictReader(f))
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['az_g'],'1')
        self.assertIn('vibration_g',rows[0]);self.assertIn('dynamic_x_g',rows[0])
        self.assertEqual(rows[0]['source'],'real');self.assertEqual(rows[0]['label'],'unknown')
        self.assertEqual(self.collector.snapshot()['machine_state'],'unknown')
        self.assertFalse(self.collector.snapshot()['classifier_validated'])

    def test_duplicates_retained_boot_reset_and_no_partial_bad_batch(self):
        self.assertTrue(self.collector.mqtt_packet(self.packet()))
        self.assertFalse(self.collector.mqtt_packet(self.packet()))
        self.assertFalse(self.collector.mqtt_packet(self.packet(1),True))
        self.assertFalse(self.collector.ingest([row(2),row(3,ax=float('nan'))],'boot',2))
        self.assertEqual(self.collector.samples,1)
        self.assertTrue(self.collector.ingest([row(0)],'newboot',0))
        self.assertEqual(len(self.collector.points),1)

    def test_late_batch_from_a_previous_boot_does_not_reset_current_analysis(self):
        self.collector.ingest([row(0)],'boot-a',0)
        self.collector.ingest([row(0)],'boot-b',0)
        self.assertFalse(self.collector.ingest([row(1)],'boot-a',1))
        self.assertEqual(self.collector.boot,'boot-b')
        self.assertEqual(self.collector.samples,2)

    def test_cross_packet_backward_timestamp_rejected(self):
        self.collector.ingest([row(10)],'boot',0)
        self.assertFalse(self.collector.ingest([row(9)],'boot',1))

    def test_wrong_contract_rejected(self):
        d=json.loads(self.packet())
        for change in ({'source':'x','device_id':'other'},{'fields':[]},{'schema':True}):
            self.assertFalse(self.collector.mqtt_packet(json.dumps({**d,**change}).encode()))

    def test_local_read_only_dashboard_has_no_credentials(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),monitor.handler_for(self.collector))
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            base='http://127.0.0.1:'+str(server.server_port)
            with urlopen(base+'/api/signal') as response:
                d=json.load(response)
                self.assertEqual(d['source'],'real');self.assertNotIn('password',json.dumps(d))
            with urlopen(base+'/') as response:self.assertIn(b'<canvas',response.read())
        finally:server.shutdown();server.server_close();thread.join()

    def test_demo_cli_exports_csv_snapshot_and_graph(self):
        result=subprocess.run([sys.executable,str(ROOT/'tools/vibration_monitor.py'),'--demo','--seconds','.1','--port','0','--output',self.temp.name],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        files=list(Path(self.temp.name).glob('*.snapshot.json'))
        self.assertEqual(len(files),1)
        d=json.loads(files[0].read_text())
        self.assertEqual(d['source'],'simulation');self.assertEqual(d['view_mode'],'snapshot')
        self.assertEqual(d['samples'],50)
        self.assertIn('window.__VIBRATION_SNAPSHOT',next(Path(self.temp.name).glob('*.html')).read_text())

    def test_replay_is_explicit_and_not_treated_as_new_live_data(self):
        self.collector.ingest([row(i) for i in range(50)],'boot',0)
        batches=list(monitor.replay_batches(self.collector.path,'e072a1e79cd0'))
        self.assertEqual(len(batches),1);self.assertEqual(len(batches[0][1]),50)
        output=Path(self.temp.name)/'replay'
        result=subprocess.run([sys.executable,str(ROOT/'tools/vibration_monitor.py'),'--replay',str(self.collector.path),'--seconds','1','--port','0','--output',str(output)],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        d=json.loads(next(output.glob('*.snapshot.json')).read_text())
        self.assertEqual(d['source'],'replay');self.assertIsNone(d['origin'])
        self.assertEqual(d['machine_state'],'unknown')

    def test_real_tool_has_no_application_publish(self):
        source=(ROOT/'tools/vibration_monitor.py').read_text()
        self.assertNotIn('.publish(',source)
        self.assertNotIn('machine.Pin',source)


if __name__=='__main__':unittest.main()
