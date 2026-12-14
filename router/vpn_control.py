"""Allowlisted bridge to the root-only VPN manager; no secrets returned to BLE."""
import json
from pathlib import Path
import subprocess
import sys
import socket
MANAGER = Path('/opt/photonicat-vpn/manager.py')

class VpnError(Exception): pass

def call(action, value=None, payload=None, *, program=MANAGER):
    if not MANAGER.is_file(): raise VpnError('VPN-служба на этом роутере не установлена.')
    command = ['/usr/bin/python3', str(program), action]
    if value is not None: command.append(value)
    try:
        result = subprocess.run(command, input=None if payload is None else json.dumps(payload),
                                capture_output=True, text=True, timeout=35)
        if result.returncode:
            try: message = json.loads(result.stderr).get('error')
            except ValueError: message = None
            raise VpnError(message or 'Не удалось применить VPN. Обнови состояние.')
        return json.loads(result.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        raise VpnError('VPN-служба не ответила. Обнови состояние перед повтором.') from None


def read_status():
    # Import only the root-owned installed helpers. These four reads run
    # in the companion's control thread. Writes stay in isolated subprocesses.
    if MANAGER.parent.is_dir() and MANAGER.with_name('extra_wifi.py').is_file():
        directory = str(MANAGER.parent)
        if directory not in sys.path:
            sys.path.append(directory)
        try:
            import manager, catalog, ports, extra_wifi, uci
            raw = manager.status()
            subscriptions = catalog.subscriptions()
            links = ports.status()
            extra = None
            if links.get('installed'):
                try:
                    config = uci.Uci().get_all('wireless')
                    extra = dict(extra_wifi.snapshot(config), version=extra_wifi.version(config))
                except (ValueError, KeyError, OSError):
                    pass
            return raw, subscriptions, links, extra
        except (ImportError, AttributeError):
            pass  # Older installations still have the CLI.
        except Exception as error:
            raise VpnError('Не удалось прочитать состояние VPN.') from error
    return call('status'), call('catalog'), call('ports-status'), None


def snapshot(revision):
    if not MANAGER.is_file(): return {'available':False}
    raw, subscriptions, links, extra = read_status()
    output = {'available':True, 'active':raw['active'], 'routing_scope':'unassigned'}
    for engine in ('amneziawg','mihomo'):
        fields = ('selected','applied','running','last_handshake_time_sec','rx_bytes','tx_bytes','version','auto')
        output[engine] = {k:raw[engine][k] for k in fields if k in raw[engine]}
    output['amneziawg']['profiles'] = raw['amneziawg']['profiles']
    output['mihomo']['nodes'] = raw['mihomo']['nodes'][:64]
    output['nodes_truncated'] = len(raw['mihomo']['nodes']) > 64
    output['subscriptions'] = subscriptions
    output['ports'] = links
    if links.get('installed'):
        output['routing_scope'] = 'lan'
    if extra is not None:
        output['extra_wifi'] = extra
    output['revision'] = revision({k:output[k] for k in ('active','subscriptions')} | {
        'wifi_version': output.get('extra_wifi', {}).get('version'),
        'awg':output['amneziawg']['selected'],'mihomo':output['mihomo']['selected'],
        'profiles':output['amneziawg']['profiles'],'nodes':output['mihomo']['nodes'],
        'auto':output['mihomo'].get('auto', {}).get('name'),
        'ports': {k:output['ports'].get(k) for k in ('installed','wan_mode','lan_enabled','lan_mode','wan_share_mode')}})
    return output


def execute(args, revision):
    if not isinstance(args, dict): raise VpnError('Некорректные параметры VPN.')
    action = args.get('action')
    schemas = {'extra-pause':{'paused'},'extra-check':set(),'extra-wifi':{'ssid','password','enabled','node'}, 'engine':{'value'},'awg':{'value'},'node':{'value'},'check':{'value'},
               'import-awg':{'label','text'},'delete-awg':{'id'},'add-subscription':{'label','url'},
               'delete-subscription':{'id'},'update-subscription':{'id'},'ports':{'setting','value'}}
    if action not in schemas or set(args) != schemas[action] | {'action','revision'}:
        raise VpnError('Неизвестные параметры VPN.')
    if action not in ('ports','extra-wifi','extra-pause') and any(not isinstance(args[k],str) for k in schemas[action]): raise VpnError('Некорректные значения VPN.')
    current = snapshot(revision)
    if not current.get('available'): raise VpnError('VPN-служба не установлена.')
    # Refresh resolves a stale catalog; it targets a stable subscription ID,
    # checked again by the manager under its lock. Selections/deletions still
    # require the exact revision that the user reviewed.
    if action != 'update-subscription' and args['revision'] != current['revision']:
        raise VpnError('Список VPN изменился. Обнови его и повтори действие.')
    value = args.get('value')
    if action in ('extra-pause', 'extra-check'):
        extra = current.get('extra_wifi')
        if not extra or not extra.get('enabled'):
            raise VpnError('Вторая сеть Wi-Fi выключена.')
        if action == 'extra-pause':
            if type(args['paused']) is not bool:
                raise VpnError('Некорректное состояние.')
            return call('pause', program=MANAGER.with_name('extra_wifi.py'),
                        payload={'args':args['paused'], 'version':extra['version']})
        if not extra.get('running'):
            raise VpnError('Mihomo 2 не запущен.')
        from wifi_status import probe
        try:
            address = probe(('pcmh1', 23503, socket.if_nametoindex('pcmh1'), extra['node']))
        except OSError:
            address = None
        return {'check':dict(engine='extra', selected=extra['node'], ok=bool(address), ip=address)}
    if action == 'extra-wifi':
        extra = current.get('extra_wifi')
        if not extra or type(args['enabled']) is not bool or not all(
                isinstance(args[k], str) for k in ('ssid', 'password', 'node')):
            raise VpnError('Вторая сеть недоступна.')
        if (args['enabled'] or args['node'] != extra['node']) and args['node'] not in current['mihomo']['nodes']:
            raise VpnError('Сервер не найден.')
        return call('apply', program=MANAGER.with_name('extra_wifi.py'),
                    payload={'args': {k: args[k] for k in schemas[action]}, 'version': extra['version']})
    if action == 'ports':
        if args['setting'] == 'wan_mode' and value in ('auto','uplink','share'):
            return call('ports-set',payload={'setting':args['setting'],'value':value})
        if args['setting'] in ('lan_mode','wan_share_mode') and value in ('direct','vpn','gearup'):
            return call('ports-set',payload={'setting':args['setting'],'value':value})
        if args['setting'] == 'lan_enabled' and type(value) is bool:
            return call('ports-set',payload={'setting':args['setting'],'value':value})
        raise VpnError('Некорректная настройка порта.')
    if action in ('engine','check') and value not in ('amneziawg','mihomo'): raise VpnError('Неизвестное ядро.')
    if action in ('awg','delete-awg') and (value or args.get('id')) not in {p['id'] for p in current['amneziawg']['profiles']}:
        raise VpnError('Профиль не найден.')
    if action == 'node' and value not in current['mihomo']['nodes'] and value != current['mihomo'].get('auto', {}).get('name'):
        raise VpnError('Сервер не найден.')
    if action == 'check': return {'check':call('check',value)}
    if action in ('engine','awg','node'):
        call({'engine':'select-engine','awg':'select-awg','node':'select-node'}[action],value)
        return {'message':'Выбор сохранён.'}
    return call('manage',payload={'action':action,'args':{k:args[k] for k in schemas[action]}})
