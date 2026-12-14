import sys
import unittest
from pathlib import Path
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / 'router'), str(root / 'vpn-service')]
import extra_wifi as wifi
import control
import vpn_control


class ExtraWifiTests(unittest.TestCase):
    def setUp(self):
        self.config = {'radio1': {'band': '5g', 'path': 'platform/pci/0'},
                       'main': {'device': 'radio1', 'mode': 'ap', 'ssid': 'Home'}}
        self.args = {'ssid': 'Office', 'enabled': True, 'password': 'test-only', 'node': 'DE'}

    def test_dual_ap_only_for_owned_interface(self):
        guest = dict(device='radio1', mode='ap', network='pcextra', pcat_owner='1',
                     ssid='Office', key='test-only', disabled='1', pcat_node='DE')
        self.config[wifi.SECTION] = guest
        with patch.object(control, 'wifi_config', return_value=self.config):
            self.assertEqual(control.wifi_target('radio1'), 'main')
            self.assertNotIn('key', wifi.snapshot(self.config))
            self.assertEqual(wifi.validate(dict(self.args, password=''), self.config)[1], guest['key'])
            guest.pop('pcat_owner')
            with self.assertRaises(control.ControlError):
                control.wifi_target('radio1')
            with self.assertRaises(wifi.ExtraError):
                wifi.primary(self.config)

    def test_reject_duplicate_long_name_and_empty_key(self):
        for changes in ({'ssid': 'Home'}, {'ssid': 'Я'*17}, {'password': ''}, {'enabled': '0'}):
            with self.assertRaises(wifi.ExtraError):
                wifi.validate(dict(self.args, **changes), self.config)

    def test_tun_performance_matches_but_routes_and_credentials_are_isolated(self):
        tun = {'stack': 'mips', 'mtu': 1500, 'gso': True, 'type': 'tun', 'device': 'pcmh0'}
        config = {'listeners': [tun], 'secret': 'private', 'interface-name': 'eth0',
                  'proxy-providers': {}, 'external-controller': '127.0.0.1:19090'}
        proxy = {'name': 'DE', 'type': 'vless', 'server': 'example.org', 'network': 'xhttp'}
        with patch.object(wifi, 'read', return_value=config), patch.object(
                wifi, 'selected_proxy', return_value=proxy):
            output, _ = wifi.build('DE')
        listener, = output['listeners']
        for key in ('stack','mtu','gso'):
            self.assertEqual(listener[key], tun[key])
        self.assertEqual(output['interface-name'], 'eth0')
        self.assertNotEqual(listener['device'], 'pcmh0')
        self.assertNotIn(listener['iproute2-table-index'], {2022, 23500, 23501, 23502})
        self.assertFalse(listener['auto-route'])
        self.assertEqual(output['rules'], ['MATCH,Extra'])
        self.assertNotIn('secret', output)
        self.assertNotIn('external-controller', output)
        self.assertNotIn('proxy-providers', output)
        self.assertEqual(output['proxies'][0]['network'], 'xhttp')

    def test_no_direct_forwarding(self):
        rules = wifi.sections('172.16.64.1')['firewall']
        self.assertEqual([options['dest'] for kind, options in rules.values()
                          if kind == 'forwarding'], ['pcexit'])
        for closed in (True, False):
            script = wifi.guard(closed)
            self.assertIn('oifname != "pcmh1" counter drop', script)
            self.assertIn('dnat ip6', script)
            self.assertIn('dnat ip to', script)
            self.assertNotIn('pcmh0', script)
            self.assertEqual('icmpv6 type no-route' in script, closed)

    def test_removed_node_can_be_disabled_but_never_started(self):
        state = {'available':True, 'extra_wifi':{'version':'V', 'node':'DE'},
                 'revision':'R','mihomo':{'nodes':['US']}}
        action = dict(self.args, action='extra-wifi', revision='R')
        with patch.object(vpn_control, 'snapshot', return_value=state), patch.object(vpn_control, 'call') as call:
            with self.assertRaises(vpn_control.VpnError):
                vpn_control.execute(action, lambda _: 'R')
            call.assert_not_called()
            vpn_control.execute(dict(action,enabled=False), lambda _: 'R')
            self.assertEqual(call.call_args.kwargs['program'].name, 'extra_wifi.py')
            self.assertEqual(call.call_args.kwargs['payload']['version'], 'V')
