import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:photonicat/wifi_vpn_panel.dart';
import 'package:photonicat/control_panel.dart';
import 'control_panel_test.dart' show TestRouter;

class _ProfileRouter extends TestRouter {
  int reads = 0;
  @override
  Future<Map<String, dynamic>> readBackground(String op) async {
    expect(op, 'vpn_get');
    reads++;
    return {'vpn': vpn};
  }
}

void main() {
  final toggleExtra = find.byKey(const ValueKey('extra-wifi-toggle'));
  testWidgets('Wi-Fi VPN switch uses fresh settings and preserves AP state', (
    tester,
  ) async {
    final router = TestRouter();
    router.settings!['wifi'][0]['vpn'] = {'enabled': false, 'engine': 'mihomo'};
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(child: WifiVpnPanel(router: router)),
        ),
      ),
    );
    expect(find.text('Добавить сеть'), findsNothing);
    final toggle = find.byKey(const ValueKey('wifi-vpn-pcie7'));
    await tester.ensureVisible(toggle);
    await tester.tap(find.descendant(of: toggle, matching: find.text('VPN')));
    await tester.pumpAndSettle();
    expect(router.sent.map((r) => r['op']), ['settings', 'wifi_set']);
    expect(router.sent.last['args'], {
      'revision': 'fresh',
      'id': 'pcie7',
      'ssid': 'Changed elsewhere',
      'enabled': true,
      'internet_mode': 'vpn',
    });
  });

  Future<_ProfileRouter> mount(
    WidgetTester tester, {
    bool configured = false,
    bool missing = false,
    bool awg = false,
    bool direct = false,
    bool paused = false,
  }) async {
    await tester.binding.setSurfaceSize(const Size(340, 800));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final router = _ProfileRouter();
    router.settings!['wifi'][0]['vpn'] = {
      'enabled': !direct,
      'engine': 'mihomo',
    };
    router.vpn = {
      'revision': 'reviewed',
      'active': awg ? 'amneziawg' : 'mihomo',
      'amneziawg': {
        'selected': 'a',
        'profiles': [
          {'id': 'a', 'label': 'WG One'},
          {'id': 'b', 'label': 'WG Two'},
        ],
      },
      'mihomo': {
        'nodes': ['Germany', 'Canada'],
        'selected': 'Germany',
        'auto': {'name': 'PC-Auto'},
      },
      'extra_wifi': {
        'device': 'pcie7',
        'band': '5g',
        'ssid': configured ? 'Guest' : '',
        'configured': configured,
        'enabled': configured,
        'node': configured ? (missing ? 'Missing' : 'Canada') : '',
        'ready': configured && !missing,
        'paused': paused,
      },
    };
    await tester.pumpWidget(
      MaterialApp(
        theme: ThemeData.dark(),
        home: Scaffold(
          body: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: ControlPanel(router: router),
          ),
        ),
      ),
    );
    return router;
  }

  testWidgets(
    'new SSID requires a unique name, password and independent server',
    (tester) async {
      final router = await mount(tester);
      expect(find.text('Germany'), findsOneWidget);
      expect(find.text('Вторая сеть · 5 ГГц'), findsOneWidget);
      await tester.tap(toggleExtra);
      await tester.pumpAndSettle();
      final fields = find.byType(TextFormField);
      await tester.enterText(fields.first, 'My AP');
      await tester.enterText(fields.last, 'short');
      await tester.tap(find.text('Создать'));
      await tester.pumpAndSettle();
      expect(find.textContaining('другое имя'), findsOneWidget);
      expect(find.textContaining('8–63'), findsOneWidget);
      expect(router.sent, isEmpty);
      await tester.enterText(fields.first, 'Guest');
      await tester.enterText(fields.last, 'secret-123');
      await tester.tap(find.text('Выбрать сервер Mihomo'));
      await tester.pumpAndSettle();
      expect(find.text('Автовыбор'), findsNothing);
      await tester.tap(find.text('Canada'));
      await tester.pumpAndSettle();
      expect(find.textContaining('ненадолго отключиться'), findsOneWidget);
      await tester.tap(find.text('Создать'));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      expect(router.sent.single, {
        'op': 'vpn_set',
        'args': {
          'action': 'extra-wifi',
          'revision': 'reviewed',
          'ssid': 'Guest',
          'password': 'secret-123',
          'enabled': true,
          'node': 'Canada',
        },
      });
    },
  );

  testWidgets(
    'server-only change preserves password, name and reviewed revision',
    (tester) async {
      final router = await mount(tester, configured: true);
      await tester.tap(find.text('Canada'));
      await tester.pumpAndSettle();
      router.vpn = {...router.vpn!, 'revision': 'updated'};
      await tester.tap(find.text('Germany').last);
      await tester.pumpAndSettle();
      expect(router.sent.single['args'], {
        'action': 'extra-wifi',
        'revision': 'reviewed',
        'ssid': 'Guest',
        'password': '',
        'enabled': true,
        'node': 'Germany',
      });
      expect(find.byType(AlertDialog), findsNothing);
    },
  );

  testWidgets(
    'can switch off with a missing node only after confirming the Wi-Fi interruption',
    (tester) async {
      final router = await mount(tester, configured: true, missing: true);
      await tester.tap(toggleExtra);
      await tester.pumpAndSettle();
      expect(router.sent, isEmpty);
      await tester.tap(find.text('Отмена'));
      await tester.pumpAndSettle();
      expect(router.sent, isEmpty);
      await tester.tap(toggleExtra);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Выключить'));
      await tester.pumpAndSettle();
      expect(router.sent.single['args'], {
        'action': 'extra-wifi',
        'revision': 'reviewed',
        'ssid': 'Guest',
        'password': '',
        'enabled': false,
        'node': 'Missing',
      });
    },
  );

  for (final awg in [false, true]) {
    testWidgets(
      'shared profile confirms effect on LAN and keeps current engine (AWG=$awg)',
      (tester) async {
        final router = await mount(tester, awg: awg);
        final current = find.text(awg ? 'WG One' : 'Germany');
        final other = find.text(awg ? 'WG Two' : 'Canada');
        for (final accept in [false, true]) {
          await tester.tap(current);
          await tester.pumpAndSettle();
          await tester.tap(other);
          await tester.pumpAndSettle();
          expect(find.textContaining('LAN'), findsOneWidget);
          expect(router.sent, isEmpty);
          await tester.tap(find.text(accept ? 'Сменить' : 'Отмена'));
          await tester.pumpAndSettle();
        }
        expect(router.reads, 1);
        expect(router.sent.single, {
          'op': 'vpn_set',
          'args': {
            'revision': 'reviewed',
            'action': awg ? 'awg' : 'node',
            'value': awg ? 'b' : 'Canada',
          },
        });
      },
    );
  }
  testWidgets('Direct points to VPN tab while extra Wi-Fi can be paused', (
    tester,
  ) async {
    await mount(tester, configured: true, direct: true, paused: true);
    expect(
      find.textContaining('Direct · Режим меняется во вкладке «VPN»'),
      findsOneWidget,
    );
    expect(find.textContaining('Общий профиль'), findsNothing);
    expect(find.textContaining('Mihomo на паузе'), findsOneWidget);
    expect(find.textContaining('Защита VPN включена'), findsNothing);
  });
}
