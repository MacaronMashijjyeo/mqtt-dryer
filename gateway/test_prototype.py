from dataclasses import asdict
import csv
import importlib.util
import json
import math
from pathlib import Path
import tempfile
import unittest
from prototype_classifier import PrototypeClassifier, PrototypeProfile
from vibration import FilterConfig
from server import Store, FIELDS


def profile(**overrides):
    fields=dict(device_id='simulation',installation_id='fixture-mount',origin='simulation',
                filter_config=asdict(FilterConfig()),stop_below_g=.004,start_above_g=.01)
    fields.update(overrides)
    return PrototypeProfile(**fields)


def row(index, amplitude=0):
    t=index/50
    return [index*20,amplitude*math.sin(2*math.pi*8*t),0,1,0,0,0,25]


class PrototypeTests(unittest.TestCase):
    def classifier(self):
        return PrototypeClassifier(profile(),'simulation','fixture-mount','simulation')

    def feed(self,c,start,seconds,amplitude=0):
        states=[]
        for i in range(start,start+round(seconds*50)):
            states.append(c.update([row(i,amplitude)]))
        return states

    def test_startup_unknown_then_running_and_stopped_with_debounce(self):
        c=self.classifier()
        self.assertEqual(self.feed(c,0,5,.03)[-1],'unknown')
        self.assertEqual(self.feed(c,250,11,.03)[-1],'running')
        early=self.feed(c,800,3,0)
        self.assertNotIn('available',early)
        self.assertEqual(self.feed(c,950,17,0)[-1],'available')
        self.assertFalse(c.validated)

    def test_stationary_one_g_is_not_running(self):
        c=self.classifier()
        self.assertEqual(self.feed(c,0,16)[-1],'available')
        self.assertNotEqual(c.state,'running')

    def test_single_shock_does_not_become_running(self):
        c=self.classifier();self.feed(c,0,16)
        states=[c.update([[16000,.3,0,1,0,0,0,25]])]
        states+=self.feed(c,801,12)
        self.assertNotIn('running',states)

    def test_short_pause_does_not_claim_stopped(self):
        c=self.classifier();self.feed(c,0,16,.03)
        states=self.feed(c,800,1)
        states+=self.feed(c,850,5,.03)
        self.assertNotIn('available',states)
        self.assertEqual(states[-1],'running')

    def test_short_quality_fault_holds_recent_state_but_corrupt_input_clears(self):
        for kind in ('gap','handling','clipped','bad'):
            with self.subTest(kind=kind):
                c=self.classifier();self.feed(c,0,16,.03)
                if kind=='gap':c.update([row(1000,.03)])
                elif kind=='handling':c.update([[16000,0,0,1,30,0,0,25]])
                elif kind=='clipped':c.update([[16000,2,0,1,0,0,0,25]])
                else:
                    with self.assertRaises(ValueError):c.update([[float('nan')]*8])
                self.assertEqual(c.state,'unknown' if kind=='bad' else 'running')

    def test_repeated_short_quality_faults_do_not_flicker(self):
        c=self.classifier();self.feed(c,0,16,.03)
        states=[]
        for i in range(800,1800):
            sample=row(i,.03)
            if i%250<10:sample[4]=30
            states.append(c.update([sample]))
        self.assertEqual(set(states),{'running'})

    def test_persistent_unusable_data_expires_the_hold(self):
        c=self.classifier();self.feed(c,0,16,.03)
        for i in range(800,1700):
            sample=row(i,.03);sample[4]=30;c.update([sample])
        self.assertEqual(c.state,'unknown')

    def test_hold_does_not_bridge_partial_start_evidence(self):
        c=self.classifier();self.feed(c,0,6,.03)
        self.assertEqual(c.state,'unknown')
        c.update([row(400,.03)])
        self.assertEqual(self.feed(c,401,5,.03)[-1],'unknown')

    def test_contradictory_fragments_cannot_hold_old_state_forever(self):
        c=self.classifier();self.feed(c,0,16,.03)
        for i in range(800,2100):
            sample=row(i)
            if i%250<10:sample[4]=30
            c.update([sample])
        self.assertNotEqual(c.state,'running')

    def test_hold_does_not_prevent_a_confirmed_stop(self):
        c=self.classifier();self.feed(c,0,16,.03)
        for i in range(800,850):
            sample=row(i,.03);sample[4]=30
            self.assertEqual(c.update([sample]),'running')
        self.assertEqual(self.feed(c,850,13)[-1],'available')

    def test_empty_and_explicit_reset_do_not_reuse_a_decision(self):
        c=self.classifier();self.feed(c,0,16,.03)
        self.assertEqual(c.update([]),'unknown')
        c.reset();self.assertEqual(c.state,'unknown');self.assertIsNone(c.latest)

    def test_profile_validation_and_binding(self):
        for settings in ({'validated':True},{'stop_below_g':.02},{'start_above_g':float('nan')},
                         {'start_seconds':0},{'quality_hold_seconds':61},{'quality_hold_seconds':True},{'schema':True},{'filter_config':{}},
                         {'calibration_files':['../private.json']}):
            with self.subTest(settings=settings),self.assertRaises(ValueError):profile(**settings)
        for device,installation,origin in [('wrong','fixture-mount','simulation'),('simulation','new-mount','simulation'),('simulation','fixture-mount','real')]:
            with self.assertRaises(ValueError):PrototypeClassifier(profile(),device,installation,origin)
        self.assertEqual(PrototypeProfile.from_dict(profile().to_dict()),profile())

    def test_raw_batches_to_server_api_states_and_disconnect(self):
        c=self.classifier();store=Store(classifier=c,device_id='simulation')
        for seq in range(20):
            packet={'schema':1,'device_id':'simulation','boot_id':'fixture','seq':seq,'fields':FIELDS,
                    'samples':[row(i,.03) for i in range(seq*50,(seq+1)*50)]}
            self.assertTrue(store.accept(json.dumps(packet).encode()))
        self.assertEqual(store.snapshot()['machines'][0]['state'],'running')
        store.connection_lost()
        self.assertEqual(store.snapshot()['machines'][0]['state'],'offline')
        for seq in range(20,40):
            packet={'schema':1,'device_id':'simulation','boot_id':'fixture','seq':seq,'fields':FIELDS,
                    'samples':[row(i) for i in range(seq*50,(seq+1)*50)]}
            store.accept(json.dumps(packet).encode())
        self.assertEqual(store.snapshot()['machines'][0]['state'],'available')
        self.assertFalse(store.snapshot()['machines'][0]['classifier']['validated'])

    def test_server_metadata_is_internal_truthful_and_not_raw_features(self):
        c=self.classifier();store=Store(classifier=c)
        store.accept(json.dumps({'schema':1,'boot_id':'fixture','seq':0,'fields':FIELDS,'samples':[row(0)]}).encode())
        machine=store.snapshot()['machines'][0]
        self.assertEqual(machine['classifier'],{'id':c.id,'validated':False})
        self.assertNotIn('window_rms_g',machine)
        self.assertEqual(machine['state'],'unknown')


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path=Path(__file__).resolve().parents[1]/'tools/prototype_replay.py'
        spec=importlib.util.spec_from_file_location('prototype_replay',path)
        cls.tool=importlib.util.module_from_spec(spec);spec.loader.exec_module(cls.tool)

    def make_csv(self,path,label,amplitude,seconds=20):
        with path.open('w',newline='') as f:
            writer=csv.writer(f)
            writer.writerow(['device_id','source','label','boot_id']+FIELDS)
            for i in range(seconds*50):writer.writerow(['simulation','simulation',label,'fixture']+row(i,amplitude))

    def test_fit_and_replay_report_unknown_coverage_without_claiming_validation(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);run=root/'run.csv';stop=root/'stop.csv'
            self.make_csv(run,'dryer_running',.03);self.make_csv(stop,'dryer_stopped',.0003)
            p,summaries=self.tool.fit([run],[stop],'simulation','fixture-mount','simulation')
            self.assertLess(p.stop_below_g,p.start_above_g)
            for path in (run,stop):
                result=self.tool.replay(path,p,'fixture-mount',root)
                self.assertFalse(result['validated'])
                self.assertEqual(result['scope'],'calibration_replay')
                self.assertGreater(result['unknown_samples'],0)
                self.assertGreater(result['decided_samples'],0)
                self.assertEqual(result['agreement_among_decided'],1)
                self.assertLess(result['decided_fraction'],1)
            with self.assertRaises(ValueError):self.tool.replay(stop,p,'another-mount',root)

    def test_overlapping_classes_and_wrong_origin_are_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);run=root/'run.csv';stop=root/'stop.csv'
            self.make_csv(run,'dryer_running',.03);self.make_csv(stop,'dryer_stopped',.03)
            with self.assertRaises(ValueError):self.tool.fit([run],[stop],'simulation','fixture-mount','simulation')
            with self.assertRaises(ValueError):list(self.tool.recording(run,'simulation','real'))


if __name__=='__main__':unittest.main()
