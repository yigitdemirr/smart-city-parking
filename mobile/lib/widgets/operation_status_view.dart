import 'package:flutter/material.dart';

import '../operations/operation_runner.dart';
import '../util/format.dart';
import 'banners.dart';

/// Shows the state of a data-changing operation. "Done" is shown only after
/// the server confirmed it – never just because the user tapped.
class OperationStatusView extends StatelessWidget {
  const OperationStatusView({super.key, required this.runner, this.successText, this.showSuccess = true});

  final OperationRunner runner;
  final String Function(Map<String, dynamic> body)? successText;
  final bool showSuccess;

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: runner,
      builder: (context, _) => _content(),
    );
  }

  Widget _content() {
    final label = runner.pending?.label ?? 'Operation';
    final phase = runner.phase;
    if (phase == OpPhase.sending) {
      return InfoBanner(kind: BannerKind.info, title: '$label: sending…');
    }
    if (phase == OpPhase.checking) {
      return InfoBanner(kind: BannerKind.warning, title: '$label: checking with the server…');
    }
    if (phase == OpPhase.unknown) {
      final next = runner.nextCheckAt;
      return InfoBanner(
        kind: BannerKind.warning,
        title: '$label: result unknown – checking…',
        message: '${runner.networkError?.message ?? runner.error?.message ?? 'No answer from the server.'} '
            'The server may already have done it, so it is not repeated blindly. '
            '${next == null ? '' : 'Next check at ${hhmm(next)}.'}',
        actions: [TextButton(onPressed: runner.checkNow, child: const Text('Check now'))],
      );
    }
    if (phase == OpPhase.rejected && runner.error != null) {
      return InfoBanner(kind: BannerKind.error, title: '$label: not done', message: runner.error!.message);
    }
    if (phase == OpPhase.succeeded && showSuccess && runner.result != null) {
      final r = runner.result!;
      return InfoBanner(
        kind: BannerKind.success,
        title: r.replayed ? '$label: confirmed by the server (already done earlier)' : '$label: confirmed by the server',
        message: successText?.call(r.body),
      );
    }
    return const SizedBox.shrink();
  }
}
