import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:photonicat/access_points.dart';

void main() {
  testWidgets('two active radios fit narrow screens, stale IPs are hidden', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final data = {
      'access_points': [
        {
          'ssid': 'A long wireless name for a narrow screen',
          'freq': 5180,
          'engine': 'Mihomo',
          'profile': 'US · XHTTP',
          'ip': '192.0.2.101',
        },
        {
          'ssid': 'Guest',
          'freq': 2412,
          'engine': 'Direct',
          'ip': '198.51.100.250',
        },
      ],
    };
    Future<void> show(bool live) => tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: Padding(
            padding: const EdgeInsets.all(24),
            child: AccessPoints(data: data, fresh: live),
          ),
        ),
      ),
    );
    await show(true);
    expect(find.text('192.0.2.101'), findsOneWidget);
    expect(find.text('198.51.100.250'), findsOneWidget);
    expect(find.text('5 ГГц'), findsOneWidget);
    expect(find.text('2,4 ГГц'), findsOneWidget);
    expect(find.text('Direct'), findsOneWidget);
    expect(tester.takeException(), isNull);
    await show(false);
    expect(find.text('192.0.2.101'), findsNothing);
    expect(find.text('198.51.100.250'), findsNothing);
  });
}
