import 'package:flutter/material.dart';

import '../api/api_client.dart';
import '../app_state.dart';
import '../util/format.dart';
import '../widgets/banners.dart';
import 'reservation_screen.dart';

/// F9 – reservation history (authenticated read). Offline: last saved list
/// with its time (NS-22).
class HistoryScreen extends StatefulWidget {
  const HistoryScreen({super.key, required this.app});

  final AppState app;

  @override
  State<HistoryScreen> createState() => _HistoryScreenState();
}

class _HistoryScreenState extends State<HistoryScreen> {
  Object? _error;
  bool _loading = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      widget.app.remember('history', await widget.app.api.getJson('/reservations'));
      _error = null;
    } catch (e) {
      _error = e;
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final cached = widget.app.cache['history'];
    final items = cached == null ? const <Map<String, dynamic>>[] : (cached.data['items'] as List).cast<Map<String, dynamic>>();
    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          if (_error is NetworkException)
            InfoBanner(
              kind: BannerKind.warning,
              title: cached == null ? 'Offline' : 'Offline – saved ${hhmm(cached.savedAt)}',
              message: 'Statuses are shown as last known.',
            ),
          if (_error is ApiException) InfoBanner(kind: BannerKind.error, title: 'Could not load', message: _error.toString()),
          if (_loading && cached == null) const Center(child: CircularProgressIndicator()),
          if (cached != null)
            FreshnessLabel(stale: _error != null, text: 'Updated ${hhmm(cached.generatedAt)} · ${cached.data['total']} reservations'),
          if (cached != null && items.isEmpty) const Padding(padding: EdgeInsets.all(16), child: Text('No reservations yet.')),
          for (final r in items)
            Card(
              child: ListTile(
                title: Text('${r['facilityName']} · ${r['spaceLabel']}'),
                subtitle: Text('${dayAndTime(parseTime(r['startTime']))} – ${hhmm(parseTime(r['endTime']))} · ${money(r['totalAmount'] as num)}'),
                trailing: Chip(label: Text(r['status'] as String)),
                onTap: () => Navigator.of(context)
                    .push(MaterialPageRoute(
                      builder: (_) => ReservationScreen(app: widget.app, reservationId: r['reservationId'] as String),
                    ))
                    .then((_) => _load()),
              ),
            ),
        ],
      ),
    );
  }
}
