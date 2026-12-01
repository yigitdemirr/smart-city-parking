import 'package:flutter/material.dart';

enum BannerKind { info, success, warning, error }

class InfoBanner extends StatelessWidget {
  const InfoBanner({super.key, required this.kind, required this.title, this.message, this.actions = const []});

  final BannerKind kind;
  final String title;
  final String? message;
  final List<Widget> actions;

  @override
  Widget build(BuildContext context) {
    final (Color bg, Color fg, IconData icon) = switch (kind) {
      BannerKind.info => (const Color(0xFFE6EEFF), const Color(0xFF0B4FD0), Icons.info_outline),
      BannerKind.success => (const Color(0xFFE5F6EA), const Color(0xFF1B6E35), Icons.check_circle_outline),
      BannerKind.warning => (const Color(0xFFFFF4D6), const Color(0xFF8A5A00), Icons.hourglass_top),
      BannerKind.error => (const Color(0xFFFDE7E7), const Color(0xFFB3261E), Icons.error_outline),
    };
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.symmetric(vertical: 6),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(8),
        border: Border(left: BorderSide(color: fg, width: 4)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(children: [
            Icon(icon, color: fg, size: 20),
            const SizedBox(width: 8),
            Expanded(child: Text(title, style: TextStyle(color: fg, fontWeight: FontWeight.bold))),
          ]),
          if (message != null) ...[
            const SizedBox(height: 4),
            Text(message!),
          ],
          if (actions.isNotEmpty) Wrap(spacing: 8, children: actions),
        ],
      ),
    );
  }
}

/// "SIMULATED – no real money" label required by F7 / N9.
class SimulatedLabel extends StatelessWidget {
  const SimulatedLabel({super.key});

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
      decoration: BoxDecoration(color: Colors.amber.shade100, borderRadius: BorderRadius.circular(4)),
      child: const Text('SIMULATED – no real money', style: TextStyle(fontWeight: FontWeight.bold)),
    );
  }
}

/// Label for read data: "Updated 09:41" or "Saved 09:41 – may be out of date".
class FreshnessLabel extends StatelessWidget {
  const FreshnessLabel({super.key, required this.text, required this.stale});

  final String text;
  final bool stale;

  @override
  Widget build(BuildContext context) {
    return Row(children: [
      Icon(stale ? Icons.history : Icons.update, size: 16, color: stale ? Colors.orange.shade800 : Colors.grey),
      const SizedBox(width: 4),
      Flexible(
        child: Text(text, style: TextStyle(fontSize: 12, color: stale ? Colors.orange.shade800 : Colors.grey.shade700)),
      ),
    ]);
  }
}
