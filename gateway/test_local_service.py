from pathlib import Path
import signal
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock, patch
import local_service as service


class LocalServiceTests(unittest.TestCase):
    def test_missing_or_invalid_process_identity_cannot_be_signalled(self):
        with patch.object(service.subprocess,'run') as run, patch.object(service.os,'kill') as kill:
            for entry in ({},{'pid':0,'signature':'x'},{'pid':123,'signature':''},[],None):
                self.assertFalse(service.owned_process(entry))
                service.stop_entry(entry)
            run.assert_not_called();kill.assert_not_called()

    def test_recycled_unrelated_pid_is_not_owned(self):
        with patch.object(service.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout='unrelated program')), patch.object(service.os,'kill') as kill:
            service.stop_entry({'pid':12345,'signature':'/private/run.py'})
            kill.assert_not_called()

    def test_owned_process_uses_interrupt_not_unconditional_force_kill(self):
        with patch.object(service,'owned_process',side_effect=[True,False,False]), patch.object(service.os,'kill') as kill:
            service.stop_entry({'pid':12345,'signature':'fixture'})
            kill.assert_called_once_with(12345,signal.SIGINT)

    def test_corrupt_state_is_not_trusted(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'state.json'
            with patch.object(service,'STATE',path):
                self.assertEqual(service.read_state(),{})
                for data in ('[1]','{'):
                    path.write_text(data);self.assertEqual(service.read_state(),{})

    def test_start_refuses_to_replace_existing_managed_process(self):
        with patch.object(service,'read_state',return_value={'api':{'pid':123}}), patch.object(service,'owned_process',return_value=True), patch.object(service.subprocess,'Popen') as popen:
            with self.assertRaises(ValueError):service.start(SimpleNamespace())
            popen.assert_not_called()

    def test_failed_api_start_does_not_leave_state_or_start_tunnel(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);binary=root/'cloudflared';binary.write_text('fixture');binary.chmod(0o700)
            runtime=root/'runtime';state=runtime/'service.json'
            args=SimpleNamespace(config=str(root/'private.json'),username='fixture',ca=str(root/'ca.der'),
                                 cloudflared=str(binary),port=0,device='e072a1e79cd0',experimental_profile=None,installation=None)
            child=Mock();child.poll.return_value=1
            with patch.object(service,'RUNTIME',runtime),patch.object(service,'STATE',state),patch.object(service.subprocess,'Popen',return_value=child) as popen:
                with self.assertRaises(ValueError):service.start(args)
                self.assertEqual(popen.call_count,1)
                self.assertFalse(state.exists())
                child.send_signal.assert_not_called()


if __name__=='__main__':unittest.main()
