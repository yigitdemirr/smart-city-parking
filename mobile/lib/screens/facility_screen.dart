import 'package:flutter/material.dart';

import '../api/api_client.dart';
import '../app_state.dart';
import '../config.dart';
import '../operations/operation_runner.dart';
import '../util/format.dart';
import '../widgets/banners.dart';
import '../widgets/operation_status_view.dart';
import 'reservation_screen.dart';

/// F5 spaces with availability + F6 hold (UC5).
class FacilityScreen extends StatefulWidget {
  const FacilityScreen({
    super.key,
    required this.app,
    required this.facilityId,
    required this.title,
    required this.start,
    required this.end,
  });

  final AppState app;
  final String facilityId;
  final String title;
  final DateTime start;
  final DateTime end;

  @override
  State<FacilityScreen> createState() => _FacilityScreenState();
}

class _FacilityScreenState extends State<FacilityScreen> {
  late final OperationRunner _hold = OperationRunner(widget.app.api);
  Map<String, dynamic>? _data;
  DateTime? _loadedAt;
  Object? _error;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _hold.addListener(_onHold);
    _load();
  }

  @override
  void dispose() {
    _hold.removeListener(_onHold);
    _hold.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      _data = await widget.app.api.getJson('/facilities/${widget.facilityId}/spaces',
          query: {'from': isoUtc(widget.start), 'to': isoUtc(widget.end)});
      _loadedAt = DateTime.now();
      _error = null;
    } catch (e) {
      _error = e;
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  void _onHold() {
    if (!mounted) return;
    if (_hold.phase == OpPhase.succeeded && _hold.result != null) {
      final reservation = _hold.result!.body;
      Navigator.of(context).pushReplacement(MaterialPageRoute(
        builder: (_) => ReservationScreen(app: widget.app, reservationId: reservation['reservationId'] as String, initial: reservation),
      ));
    } else if (_hold.phase == OpPhase.rejected) {
      _load(); // e.g. SPACE_UNAVAILABLE: show the current availability
    }
    setState(() {});
  }

  void _holdSpace(Map<String, dynamic> space) {
    _hold.start('Hold ${space['label']}', 'POST', '/reservations', body: {
      'spaceId': space['spaceId'],
      'startTime': isoUtc(widget.start),
      'endTime': isoUtc(widget.end),
    });
  }

  @override
  Widget build(BuildContext context) {
    final data = _data;
    final online = widget.app.online;
    final generated = data == null ? null : DateTime.tryParse(data['generatedAt'] as String);
    final stale = generated != null && DateTime.now().difference(generated) > staleAfter;
    final alternatives = _hold.error?.details['alternatives'];
    return Scaffold(
      appBar: AppBar(title: Text(widget.title)),
      body: RefreshIndicator(
        onRefresh: _load,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Text('${dayAndTime(widget.start)} – ${hhmm(widget.end)}', style: Theme.of(context).textTheme.titleMedium),
            if (generated != null)
              FreshnessLabel(
                stale: stale,
                text: 'Availability at ${hhmm(generated)}${stale ? ' – may be out of date' : ''}. '
                    'The server checks again when you hold.',
              ),
            if (!online)
              const InfoBanner(
                kind: BannerKind.warning,
                title: 'You are offline – holding a space needs a connection',
              ),
            OperationStatusView(runner: _hold, showSuccess: false),
            if (alternatives is List && alternatives.isNotEmpty)
              InfoBanner(
                kind: BannerKind.info,
                title: 'Free alternatives in this facility',
                message: alternatives.map((a) => '${a['label']} (${money(a['pricePerHour'] as num)}/h)').join(', '),
              ),
            if (_loading && data == null) const Padding(padding: EdgeInsets.all(24), child: Center(child: CircularProgressIndicator())),
            if (_error is NetworkException || _error is ApiException)
              InfoBanner(kind: BannerKind.error, title: 'Could not load spaces', message: _error.toString(),
                  actions: [TextButton(onPressed: _load, child: const Text('Retry'))]),
            if (data != null)
              for (final s in (data['spaces'] as List).cast<Map<String, dynamic>>())
                Card(
                  child: ListTile(
                    leading: Icon(
                      s['type'] == 'EV' ? Icons.ev_station : s['type'] == 'DISABLED' ? Icons.accessible : Icons.local_parking,
                      color: s['available'] == true ? Colors.green : Colors.grey,
                    ),
                    title: Text('${s['label']} · ${s['type']}'),
                    subtitle: Text('${money(s['pricePerHour'] as num)}/h · ${s['available'] == true ? 'free' : 'taken'}'),
                    trailing: s['available'] == true
                        ? FilledButton(
                            onPressed: online && !_hold.unresolved ? () => _holdSpace(s) : null,
                            child: const Text('Hold'),
                          )
                        : null,
                  ),
                ),
            if (_loadedAt != null) Text('Loaded ${hhmm(_loadedAt!)}', style: const TextStyle(fontSize: 12)),
          ],
        ),
      ),
    );
  }
}
