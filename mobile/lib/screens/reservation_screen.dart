import 'dart:async';

import 'package:flutter/material.dart';

import '../api/api_client.dart';
import '../app_state.dart';
import '../operations/operation_runner.dart';
import '../util/format.dart';
import '../widgets/banners.dart';
import '../widgets/operation_status_view.dart';

/// Reservation details: hold countdown (server holdExpiresAt, N9),
/// F7 simulated payment, F8 cancel.
class ReservationScreen extends StatefulWidget {
  const ReservationScreen({super.key, required this.app, required this.reservationId, this.initial});

  final AppState app;
  final String reservationId;
  final Map<String, dynamic>? initial;

  @override
  State<ReservationScreen> createState() => _ReservationScreenState();
}

class _ReservationScreenState extends State<ReservationScreen> {
  late final OperationRunner _op = OperationRunner(widget.app.api);
  Map<String, dynamic>? _r;
  Object? _error;
  Timer? _tick;
  bool _decline = false;
  DateTime? _lastExpiryReload;

  @override
  void initState() {
    super.initState();
    _r = widget.initial;
    _op.addListener(_onOp);
    _tick = Timer.periodic(const Duration(seconds: 1), (_) {
      if (!mounted) return;
      setState(() {});
      final r = _r;
      final now = DateTime.now();
      if (r != null && r['status'] == 'HELD' && parseTime(r['holdExpiresAt']).isBefore(now)) {
        // the server decides; ask it at most every 10 s until it reports EXPIRED
        final last = _lastExpiryReload;
        if (last == null || now.difference(last) > const Duration(seconds: 10)) {
          _lastExpiryReload = now;
          _reload();
        }
      }
    });
    if (_r == null) _reload();
  }

  @override
  void dispose() {
    _tick?.cancel();
    _op.removeListener(_onOp);
    _op.dispose();
    super.dispose();
  }

  bool _reloading = false;

  Future<void> _reload() async {
    if (_reloading) return;
    _reloading = true;
    try {
      _r = await widget.app.api.getJson('/reservations/${widget.reservationId}');
      _error = null;
    } catch (e) {
      _error = e;
    } finally {
      _reloading = false;
      if (mounted) setState(() {});
    }
  }

  void _onOp() {
    if (!mounted) return;
    final body = _op.result?.body;
    if (_op.phase == OpPhase.succeeded && body != null) {
      // payment returns {reservation: {...}}, cancel returns the reservation
      _r = (body['reservation'] as Map?)?.cast<String, dynamic>() ?? body;
    } else if (_op.phase == OpPhase.rejected) {
      _reload();
    }
    setState(() {});
  }

  void _pay() => _op.start('Payment', 'POST', '/reservations/${widget.reservationId}/payment',
      body: {'method': 'SIMULATED_CARD', 'simulateOutcome': _decline ? 'DECLINE' : 'SUCCESS'});

  void _cancel() => _op.start('Cancel', 'POST', '/reservations/${widget.reservationId}/cancel');

  @override
  Widget build(BuildContext context) {
    final r = _r;
    final online = widget.app.online;
    return Scaffold(
      appBar: AppBar(title: const Text('Reservation'), actions: [
        IconButton(onPressed: _reload, icon: const Icon(Icons.refresh)),
      ]),
      body: r == null
          ? Center(
              child: _error == null
                  ? const CircularProgressIndicator()
                  : InfoBanner(kind: BannerKind.error, title: 'Could not load', message: _error.toString()))
          : ListView(padding: const EdgeInsets.all(16), children: _details(r, online)),
    );
  }

  List<Widget> _details(Map<String, dynamic> r, bool online) {
    final status = r['status'] as String;
    final held = status == 'HELD';
    final left = parseTime(r['holdExpiresAt']).difference(DateTime.now());
    final canCancel = held || (status == 'CONFIRMED' && parseTime(r['startTime']).isAfter(DateTime.now()));
    final blocked = !online || _op.unresolved;
    return [
      Text('${r['facilityName']} · space ${r['spaceLabel']}', style: Theme.of(context).textTheme.titleLarge),
      Text('${r['facilityAddress'] ?? ''}'),
      const SizedBox(height: 8),
      Text('${dayAndTime(parseTime(r['startTime']))} – ${hhmm(parseTime(r['endTime']))}'),
      Text('Total: ${money(r['totalAmount'] as num)}'),
      const SizedBox(height: 8),
      Chip(label: Text(status)),
      if (held)
        InfoBanner(
          kind: BannerKind.warning,
          title: 'Held for ${countdown(left)}',
          message: 'Pay before ${hhmm(parseTime(r['holdExpiresAt']))} (server time) or the space is released.',
        ),
      if (status == 'EXPIRED')
        InfoBanner(kind: BannerKind.error, title: 'Your hold expired at ${hhmm(parseTime(r['holdExpiresAt']))}',
            message: 'Search again to book a space.'),
      if (status == 'CONFIRMED') const InfoBanner(kind: BannerKind.success, title: 'Confirmed (SIMULATED payment)'),
      if (_error is NetworkException)
        const InfoBanner(kind: BannerKind.warning, title: 'Offline – showing the last known state'),
      if (!online)
        const InfoBanner(kind: BannerKind.warning, title: 'You are offline – payment and cancel need a connection'),
      OperationStatusView(runner: _op),
      if (held) ...[
        const SizedBox(height: 8),
        const SimulatedLabel(),
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          title: const Text('Simulate a declined payment (test)'),
          value: _decline,
          onChanged: blocked ? null : (v) => setState(() => _decline = v),
        ),
        FilledButton(
          onPressed: blocked || left.isNegative ? null : _pay,
          child: Text('Pay ${money(r['totalAmount'] as num)} (SIMULATED)'),
        ),
      ],
      if (canCancel)
        OutlinedButton(onPressed: blocked ? null : _cancel, child: const Text('Cancel reservation')),
      const SizedBox(height: 12),
      Text('Reservation ${r['reservationId']}\nOperation ${r['operationId']}',
          style: const TextStyle(fontSize: 11, color: Colors.grey)),
    ];
  }
}
