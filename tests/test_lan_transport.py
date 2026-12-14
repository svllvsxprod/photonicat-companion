import asyncio
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'router'))
import companion
from lan_transport import LanTransport, client_addresses
from crypto import Crypto


class LanTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.crypto = Crypto(bytes(range(32)))
        self.engine = companion.Engine(self.crypto, SimpleNamespace(notifying=False))
        self.engine.cached = {'battery': 55}
        self.lan = LanTransport(self.engine)
        self.lan.allowed = {'127.0.0.1'}
        self.server = await asyncio.start_server(self.lan.accept, '127.0.0.1', 0, limit=49152)
        self.port = self.server.sockets[0].getsockname()[1]

    async def asyncTearDown(self):
        self.server.close()
        await self.server.wait_closed()
        await asyncio.sleep(.02)

    async def connect(self):
        return await asyncio.open_connection('127.0.0.1', self.port)

    async def request(self, r, w, payload):
        w.write(self.crypto.seal(payload) + b'\n'); await w.drain()
        return self.crypto.open((await asyncio.wait_for(r.readline(), 1)).strip())

    async def test_authenticated_status_and_replay_rejected(self):
        r,w = await self.connect()
        hello = await self.request(r,w,{'seq':1,'op':'hello','challenge':'a'*32})
        self.assertEqual(hello['challenge'],'a'*32)
        req={'seq':2,'op':'status','sid':hello['sid']}
        result=await self.request(r,w,req)
        self.assertEqual(result['status']['battery'],55)
        w.write(self.crypto.seal(req)+b'\n');await w.drain()
        self.assertEqual(await asyncio.wait_for(r.readline(),1),b'')
        w.close(); await w.wait_closed()
        self.assertEqual(self.engine.pending,0)

    async def test_wrong_key_and_no_handshake_cannot_read(self):
        for frame in [Crypto(b'x'*32).seal({'seq':1,'op':'hello','challenge':'a'*32}),
                      self.crypto.seal({'seq':1,'op':'status','sid':'bad'})]:
            r,w=await self.connect();w.write(frame+b'\n');await w.drain()
            self.assertEqual(await asyncio.wait_for(r.readline(),1),b'')
            w.close();await w.wait_closed()

    async def test_uplink_address_refused(self):
        self.lan.allowed=set()
        r,w=await self.connect()
        self.assertEqual(await asyncio.wait_for(r.readline(),1),b'')
        w.close();await w.wait_closed()

    def test_only_owned_client_addresses(self):
        def link(name,ip):return {'ifname':name,'addr_info':[{'family':'inet','local':ip}]}
        actual=client_addresses([link('br-pcwifi','172.16.48.1'),link('br-pcextra','198.51.100.1'),link('eth0','192.0.2.51'),link('eth2','10.1.1.1'),link('eth0','172.16.16.1')])
        self.assertEqual(actual,{'172.16.48.1','198.51.100.1'})
        config={'wan_device':'eth0','share_address':'172.20.2.1','lan_bridge':'br-custom'}
        links=[link('eth0','172.20.2.1'),link('eth0','192.0.2.51'),link('br-custom','192.168.8.1')]
        self.assertEqual(client_addresses(links,config,False),{'192.168.8.1'})
        self.assertEqual(client_addresses(links,config,True),{'192.168.8.1','172.20.2.1'})
