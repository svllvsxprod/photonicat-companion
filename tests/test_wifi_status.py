import unittest
import sys
from pathlib import Path
from unittest.mock import patch, Mock
from concurrent.futures import Future

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'router'))
import wifi_status as ws


class SummaryTests(unittest.TestCase):
    def test_only_cached_for_same_exit_and_tun_generation(self):
        cache = ws.WifiStatus()
        first, second, third = Future(), Future(), Future()
        cache.pool.submit = Mock(side_effect=[first, second, third])
        old = ('pcmh0',23500,23,'US')
        other = ('pcmh0',23500,23,'DE')
        recreated = ('pcmh0',23500,31,'DE')
        def row(key):
            return cache.update([({'ssid':'W'},key)],1)[0]
        self.assertTrue(row(old)['checking'])
        first.set_result('1.2.3.4')
        self.assertEqual(row(old)['ip'],'1.2.3.4')
        self.assertIsNone(row(other)['ip'])
        second.set_result('1.2.3.5')
        self.assertEqual(row(other)['ip'],'1.2.3.5')
        self.assertIsNone(row(recreated)['ip'])
        self.assertIsNone(row(None)['ip'])
        self.assertTrue(third.cancelled())

    def test_shared_exit_probed_once_and_failed_refresh_has_no_stale_ip(self):
        cache = ws.WifiStatus()
        first, second = Future(), Future()
        cache.pool.submit = Mock(side_effect=[first,second])
        points = [({'ssid':name},('pcmh1',23503,47,'CA')) for name in ('A','B')]
        cache.update(points,1)
        self.assertEqual(cache.pool.submit.call_count,1)
        first.set_result('1.2.3.4')
        self.assertEqual([a['ip'] for a in cache.update(points,5)],['1.2.3.4']*2)
        self.assertTrue(cache.update(points,95)[0]['checking'])
        second.set_result(None)
        self.assertIsNone(cache.update(points,96)[0]['ip'])

    def test_never_probe_direct_on_missing_vpn(self):
        with patch.object(ws.subprocess,'check_output',return_value=b'[{"dev":"eth0"}]'), patch.object(ws.socket,'socket') as sock:
            self.assertIsNone(ws.probe(('pcmh1',23503,41,'DE')))
            sock.assert_not_called()
