import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:photonicat/router_scaffold.dart';

void main() {
  Future<void> mount(
    WidgetTester tester,
    double width, {
    double scale = 1,
  }) async {
    await tester.binding.setSurfaceSize(Size(width, 720));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    var tab = 0;
    await tester.pumpWidget(
      MaterialApp(
        home: MediaQuery(
          data: MediaQueryData(
            size: Size(width, 720),
            textScaler: TextScaler.linear(scale),
            padding: const EdgeInsets.only(bottom: 24),
          ),
          child: StatefulBuilder(
            builder: (context, setState) => RouterScaffold(
              tab: tab,
              onSelect: (value) => setState(() => tab = value),
              child: Column(
                children: [
                  Text('Page $tab'),
                  const SizedBox(height: 1100),
                  const Text('End'),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  testWidgets('scroll reaches behind the dock, then clears it at the end', (
    tester,
  ) async {
    await mount(tester, 390);
    final scroll = find.byType(SingleChildScrollView);
    final vpn = find.byIcon(Icons.shield_outlined);
    final position = tester.getCenter(vpn);
    expect(tester.getBottomLeft(scroll).dy, 720);
    expect(position.dy, lessThan(720 - 24 - 24));
    expect(find.text('Устройства'), findsOneWidget);
    await tester.drag(scroll, const Offset(0, -900));
    await tester.pumpAndSettle();
    expect(tester.getCenter(vpn), position);
    expect(
      tester.getBottomLeft(find.text('End')).dy,
      lessThan(position.dy - 31),
    );
    await tester.tap(find.byIcon(Icons.speed_outlined));
    await tester.pumpAndSettle();
    expect(tester.getTopLeft(find.text('Page 0')).dy, 24);
    for (final icon in [
      Icons.devices_outlined,
      Icons.shield_outlined,
      Icons.router_outlined,
      Icons.sms_outlined,
      Icons.speed_outlined,
    ].indexed) {
      await tester.tap(find.byIcon(icon.$2));
      await tester.pumpAndSettle();
      expect(find.text('Page ${(icon.$1 + 1) % 5}'), findsOneWidget);
    }
    expect(tester.takeException(), isNull);
  });

  testWidgets('long names have breathing room within the rounded tabs', (
    tester,
  ) async {
    await mount(tester, 411);
    for (final label in ['Состояние', 'Устройства']) {
      final text = find.text(label);
      await tester.tap(text);
      await tester.pumpAndSettle();
      final tab = tester.getRect(
        find.ancestor(of: text, matching: find.byType(InkWell)),
      );
      final caption = tester.getRect(
        find.ancestor(of: text, matching: find.byType(FittedBox)),
      );
      expect(tab.width, greaterThan(85));
      expect(caption.left - tab.left, greaterThanOrEqualTo(10));
      expect(tab.right - caption.right, greaterThanOrEqualTo(10));
    }
    expect(tester.takeException(), isNull);
  });

  testWidgets('compact dock keeps the selected label and all touch targets', (
    tester,
  ) async {
    await mount(tester, 320);
    expect(find.text('Состояние'), findsOneWidget);
    expect(find.text('Устройства'), findsNothing);
    await tester.tap(find.byIcon(Icons.devices_outlined));
    await tester.pumpAndSettle();
    expect(find.text('Устройства'), findsOneWidget);
    expect(find.text('Состояние'), findsNothing);
    for (final button in find.byType(InkWell).evaluate()) {
      expect(button.size!.width, greaterThanOrEqualTo(48));
    }
    expect(tester.takeException(), isNull);
  });

  testWidgets(
    'accessibility scale keeps all five destinations labelled for readers',
    (tester) async {
      await mount(tester, 320, scale: 2.5);
      expect(find.text('Состояние'), findsNothing);
      expect(find.bySemanticsLabel('Состояние'), findsOneWidget);
      await tester.tap(find.bySemanticsLabel('СМС'));
      await tester.pumpAndSettle();
      expect(find.text('Page 4'), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );
}
