import json
from pathlib import Path
import ssl
import tempfile
import unittest
from runtime_config import load_settings, tls_context
from server import Store, FIELDS


class RuntimeTests(unittest.TestCase):
    def env(self, **extra):
        return dict(MQTT_USERNAME='fixture-user', MQTT_PASSWORD='fixture-secret-not-real', **extra)

    def test_defaults_use_current_sensor_and_loopback_port(self):
        settings = load_settings(self.env())
        self.assertEqual(settings.device_id, 'e072a1e79cd0')
        self.assertEqual(settings.port, 8787)
        self.assertEqual(settings.allowed_origin, 'https://macaronmashijjyeo.github.io')
        self.assertNotIn('fixture-user', repr(settings))
        self.assertNotIn('fixture-secret-not-real', repr(settings))

    def test_private_json_without_copying_or_mutating_environment(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'private.json'
            path.write_text(json.dumps({'mqtt_username':'file-user', 'mqtt_password':'file-secret'}))
            env = {'MQTT_CONFIG_FILE':str(path)}
            settings = load_settings(env)
            self.assertEqual(settings.username, 'file-user')
            self.assertEqual(settings.password, 'file-secret')
            self.assertEqual(env, {'MQTT_CONFIG_FILE':str(path)})
            overridden = load_settings(self.env(MQTT_CONFIG_FILE=str(path)))
            self.assertEqual(overridden.username, 'fixture-user')

    def test_bad_private_file_does_not_echo_contents(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'private.json'
            for contents in ('[]', '{"mqtt_password":"sensitive-fixture",', '\ufffd'):
                path.write_text(contents)
                with self.assertRaises(ValueError) as error:
                    load_settings({'MQTT_CONFIG_FILE':str(path)})
                self.assertNotIn('sensitive-fixture', str(error.exception))
            with self.assertRaises(ValueError):
                load_settings({'MQTT_CONFIG_FILE':str(path / 'missing')})

    def test_missing_or_placeholder_secrets_fail_closed(self):
        for env in ({}, {'MQTT_USERNAME':'x'}, {'MQTT_USERNAME':'x','MQTT_PASSWORD':True},
                    {'MQTT_USERNAME':'REPLACE_WITH_ACCOUNT','MQTT_PASSWORD':'fixture'},
                    {'MQTT_USERNAME':'x','MQTT_PASSWORD':' '}):
            with self.assertRaises(ValueError):
                load_settings(env)

    def test_device_and_port_validation(self):
        self.assertEqual(load_settings(self.env(MQTT_DEVICE_ID='E072A1E79CD0', PORT='0')).device_id,'e072a1e79cd0')
        for key, values in [('PORT', ('-1','65536','x')), ('MQTT_DEVICE_ID', ('old-board','../private','e072a1e79cd0/extra'))]:
            for value in values:
                with self.subTest(key=key,value=value), self.assertRaises(ValueError):
                    load_settings(self.env(**{key:value}))

    def test_origin_must_not_have_credentials_paths_or_wildcards(self):
        for origin in ('*','http://public.example','https://user:secret@example.com',
                       'https://example.com/path','https://example.com?q=x','https://example.com#x','https://example.com:bad'):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                load_settings(self.env(DORMDRY_ALLOWED_ORIGIN=origin))
        self.assertEqual(load_settings(self.env(DORMDRY_ALLOWED_ORIGIN='https://example.com/')).allowed_origin,'https://example.com')
        self.assertEqual(load_settings(self.env(DORMDRY_ALLOWED_ORIGIN='http://127.0.0.1:8000')).allowed_origin,'http://127.0.0.1:8000')

    def test_prototype_is_off_by_default_and_requires_explicit_installation(self):
        self.assertIsNone(load_settings(self.env()).experimental_profile)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'prototype.json';path.write_text('{}')
            with self.assertRaises(ValueError):
                load_settings(self.env(DORMDRY_EXPERIMENTAL_PROFILE=str(path)))
            settings=load_settings(self.env(DORMDRY_EXPERIMENTAL_PROFILE=str(path),DORMDRY_INSTALLATION_ID='mount-1'))
            self.assertEqual(settings.experimental_profile,path)
            self.assertEqual(settings.installation_id,'mount-1')
        with self.assertRaises(ValueError):
            load_settings(self.env(DORMDRY_INSTALLATION_ID='mount-1'))

    def test_tls_always_verifies_and_missing_ca_fails(self):
        context = tls_context(load_settings(self.env()))
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode,ssl.CERT_REQUIRED)
        self.assertGreaterEqual(context.minimum_version,ssl.TLSVersion.TLSv1_2)
        with self.assertRaises(ValueError):
            load_settings(self.env(MQTT_CA_FILE='/does-not-exist/ca.der'))


class ProductionStoreTests(unittest.TestCase):
    def packet(self, seq=0, boot='a', device='e072a1e79cd0', schema=1):
        return json.dumps({'schema':schema,'device_id':device,'boot_id':boot,'seq':seq,
                           'fields':FIELDS,'samples':[[seq*20,0,0,1,0,0,0,25]]}).encode()

    def test_production_store_only_accepts_configured_device(self):
        store = Store(device_id='e072a1e79cd0')
        self.assertFalse(store.accept(self.packet(device='e072a1e6e010')))
        self.assertFalse(store.accept(self.packet(schema=True)))
        self.assertEqual(store.snapshot()['machines'],[])
        self.assertTrue(store.accept(self.packet()))
        self.assertEqual(store.snapshot()['machines'][0]['id'],'dryer-1')
        self.assertEqual(store.snapshot()['machines'][0]['state'],'unknown')

    def test_old_boot_cannot_revive_retired_session(self):
        store = Store()
        self.assertTrue(store.accept(self.packet(boot='a')))
        self.assertTrue(store.accept(self.packet(boot='b')))
        self.assertFalse(store.accept(self.packet(seq=1,boot='a')))
        self.assertEqual(store.boot,'b')

    def test_short_reconnect_keeps_history_but_stale_recovery_resets(self):
        class Probe:
            def __init__(self):self.resets=0
            def reset(self):self.resets+=1
            def update(self, samples):return 'unknown'
        clock=[1800000000]; classifier=Probe()
        store=Store(classifier,clock=lambda:clock[0])
        store.accept(self.packet())
        store.connection_lost()
        self.assertEqual(store.snapshot()['machines'][0]['state'],'offline')
        store.accept(self.packet(seq=1))
        self.assertEqual(classifier.resets,1)
        clock[0]+=31
        self.assertEqual(store.snapshot()['machines'][0]['state'],'offline')
        store.accept(self.packet(seq=2))
        self.assertEqual(classifier.resets,2)
        self.assertEqual(store.snapshot()['machines'][0]['state'],'unknown')


if __name__ == '__main__':
    unittest.main()
