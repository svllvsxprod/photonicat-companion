import 'package:flutter/material.dart';
import 'app_haptics.dart';
import 'app_style.dart';

class RouterScaffold extends StatefulWidget {
  const RouterScaffold({
    super.key,
    required this.tab,
    required this.onSelect,
    required this.child,
  });

  final int tab;
  final ValueChanged<int> onSelect;
  final Widget child;

  @override
  State<RouterScaffold> createState() => _RouterScaffoldState();
}

class _RouterScaffoldState extends State<RouterScaffold> {
  final scroll = ScrollController(keepScrollOffset: false);

  @override
  void dispose() {
    scroll.dispose();
    super.dispose();
  }

  void select(int index) {
    if (index != widget.tab) {
      AppHaptics.select();
      widget.onSelect(index);
    } else if (scroll.hasClients) {
      scroll.animateTo(
        0,
        duration: const Duration(milliseconds: 250),
        curve: Curves.easeOutCubic,
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      extendBody: true,
      bottomNavigationBar: MediaQuery.viewInsetsOf(context).bottom > 0
          ? null
          : _RouterDock(tab: widget.tab, onSelect: select),
      body: SafeArea(
        bottom: false,
        child: Builder(
          builder: (context) => SingleChildScrollView(
            key: ValueKey(widget.tab),
            controller: scroll,
            // With extendBody, this inset includes the measured dock and safe area.
            padding: EdgeInsets.fromLTRB(
              24,
              24,
              24,
              16 + MediaQuery.paddingOf(context).bottom,
            ),
            child: widget.child,
          ),
        ),
      ),
    );
  }
}

class _RouterDock extends StatelessWidget {
  const _RouterDock({required this.tab, required this.onSelect});

  final int tab;
  final ValueChanged<int> onSelect;

  // Give the two long captions extra room inside the curved ends.
  static const destinations = [
    ('Состояние', Icons.speed_outlined, 23),
    ('Устройства', Icons.devices_outlined, 24),
    ('VPN', Icons.shield_outlined, 17),
    ('Роутер', Icons.router_outlined, 19),
    ('СМС', Icons.sms_outlined, 17),
  ];

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      top: false,
      child: Align(
        heightFactor: 1,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 460),
          child: Padding(
            padding: const EdgeInsets.fromLTRB(14, 0, 14, 12),
            child: Material(
              color: const Color(0xff191a14),
              elevation: 8,
              shadowColor: Colors.black,
              surfaceTintColor: Colors.transparent,
              shape: const StadiumBorder(side: BorderSide(color: rule)),
              clipBehavior: Clip.antiAlias,
              child: Padding(
                padding: const EdgeInsets.all(4),
                child: LayoutBuilder(builder: tabs),
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget tabs(BuildContext context, BoxConstraints constraints) {
    final labelWidth =
        61 * MediaQuery.textScalerOf(context).scale(11) / 11 + 20;
    final allLabels = constraints.maxWidth * 0.24 >= labelWidth;
    // On narrow screens give the selected tab a wider target and label.
    final compactWidth = constraints.maxWidth / (destinations.length + 0.8);
    final activeOnly =
        !allLabels && compactWidth >= 48 && compactWidth * 1.8 >= labelWidth;
    return Row(
      children: [
        for (var index = 0; index < destinations.length; index++)
          Expanded(
            flex: allLabels
                ? destinations[index].$3
                : activeOnly && index == tab
                ? 18
                : 10,
            child: item(index, allLabels || activeOnly && index == tab),
          ),
      ],
    );
  }

  Widget item(int index, bool showLabel) {
    final (label, icon, _) = destinations[index];
    final selected = index == tab;
    final color = selected ? yellow : const Color(0xffc6c7bb);
    return Semantics(
      label: label,
      button: true,
      selected: selected,
      child: Tooltip(
        message: label,
        excludeFromSemantics: true,
        child: Material(
          color: selected ? const Color(0xff393613) : Colors.transparent,
          shape: const StadiumBorder(),
          clipBehavior: Clip.antiAlias,
          child: InkWell(
            onTap: () => onSelect(index),
            child: SizedBox(
              height: 54,
              child: Column(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Icon(icon, color: color, size: 23),
                  if (showLabel) ...[
                    const SizedBox(height: 2),
                    ExcludeSemantics(
                      child: Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 10),
                        child: FittedBox(
                          fit: BoxFit.scaleDown,
                          child: Text(
                            label,
                            maxLines: 1,
                            style: TextStyle(
                              color: color,
                              fontSize: 11,
                              height: 1.2,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                        ),
                      ),
                    ),
                  ],
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
