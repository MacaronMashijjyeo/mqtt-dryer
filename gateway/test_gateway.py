import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from classifier import VibrationClassifier, vibration_features
from server import Store, FIELDS, handler_for


def payload(seq=0, boot='test', samples=None):
    return json.dumps({'schema':1,'boot_id':boot,'seq':seq,'fields':FIELDS,
                       'samples':samples if samples is not None else [[0,0,0,1,0,0,0,25]]}).encode()


class GatewayTests(unittest.TestCase):
    def test_no_data_never_available_or_invented_timestamp(self):
        store=Store()
        self.assertEqual(store.snapshot(),{'schema':1,'source':'real','machines':[]})
        self.assertEqual(VibrationClassifier().update([[0]*8]),'unknown')

    def test_valid_telemetry_unknown_stale_and_disconnect(self):
        clock=[1800000000]
        store=Store(clock=lambda:clock[0])
        self.assertTrue(store.accept(payload()))
        self.assertEqual(store.snapshot()['machines'][0]['state'],'unknown')
        self.assertFalse(store.accept(payload()))
        self.assertFalse(store.accept(payload(1),retained=True))
        clock[0]+=31
        self.assertEqual(store.snapshot()['machines'][0]['state'],'offline')
        self.assertTrue(store.accept(payload(1)))
        store.connection_lost()
        self.assertEqual(store.snapshot()['machines'][0]['state'],'offline')

    def test_classifier_extension_and_fail_closed(self):
        class Fake(VibrationClassifier):
            def update(self,rows):return 'running'
        store=Store(classifier=Fake())
        store.accept(payload())
        self.assertEqual(store.snapshot()['machines'][0]['state'],'running')
        class Broken(VibrationClassifier):
            def update(self,rows):raise ValueError('not calibrated')
        store=Store(classifier=Broken());store.accept(payload())
        self.assertEqual(store.snapshot()['machines'][0]['state'],'unknown')

    def test_invalid_values_never_establish_observation(self):
        store=Store()
        for data in (b'[]',b'{',payload(samples=[[0]*7]),payload(samples=[[0,True,0,1,0,0,0,25]]),payload(samples=[[0,float('nan'),0,1,0,0,0,25]])):
            self.assertFalse(store.accept(data))
        self.assertEqual(store.snapshot()['machines'],[])

    def test_feature_extraction_not_classification(self):
        self.assertEqual(vibration_features([])['count'],0)
        result=vibration_features([[0,-1,0,1,0,0,0,25],[20,1,0,1,0,0,0,25]])
        self.assertEqual(result['accel_rms_g'],1)

    def test_http_only_sanitized_get_and_cors(self):
        store=Store()
        store.accept(payload())
        origin='https://macaronmashijjyeo.github.io'
        server=ThreadingHTTPServer(('127.0.0.1',0),handler_for(store,origin))
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            url='http://127.0.0.1:'+str(server.server_port)+'/api/status'
            with urlopen(Request(url,headers={'Origin':origin})) as response:
                text=response.read().decode()
                self.assertEqual(response.headers['Access-Control-Allow-Origin'],origin)
                self.assertNotIn('boot_id',text);self.assertNotIn('samples',text)
                self.assertNotIn('password',text);self.assertNotIn('e072',text)
            with urlopen(Request(url,headers={'Origin':'https://evil.example'})) as response:
                self.assertIsNone(response.headers.get('Access-Control-Allow-Origin'))
            with self.assertRaises(HTTPError) as error:
                urlopen(Request(url,data=b'{}',method='POST'))
            self.assertEqual(error.exception.code,405)
            error.exception.close()
        finally:
            server.shutdown();server.server_close();thread.join()


if __name__=='__main__':unittest.main()
