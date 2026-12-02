import 'dart:async';

import 'package:flutter/material.dart';

import '../api/api_client.dart';
import '../app_state.dart';
import '../config.dart';
import '../location/geo_fix.dart';
import '../location/location_service.dart';
import '../util/format.dart';
import '../widgets/banners.dart';
import 'facility_screen.dart';

/// UC3 / F4 – nearest parking with free spaces for a chosen period.
class SearchScreen extends StatefulWidget {
  const SearchScreen({super.key, required this.app, this.active = true});

  final AppState app;

  /// false while another tab is shown (tabs stay alive in an IndexedStack)
  final bool active;

  @override
  State<SearchScreen> createState() => _SearchScreenState();
}

class _SearchScreenState extends State<SearchScreen> {
  late DateTime _start;
  int _hours = 2;
  int _radius = 1000;
  bool _loading = false;
  Object? _error;
  String? _notice;
  Timer? _ticker;

  LocationService get _location => widget.app.location;

  @override
  void initState() {
    super.initState();
    _start = nextQuarter(DateTime.now());
    _location.addListener(_onLocation);
    if (widget.active) _location.startInform(); // mixed INFORM rule only while this screen is visible
    _ticker = Timer.periodic(const Duration(seconds: 30), (_) {
      if (mounted) setState(() {}); // refresh age labels
    });
  }

  @override
  void didUpdateWidget(SearchScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.active && !oldWidget.active) _location.startInform();
    if (!widget.active && oldWidget.active) _location.stopInform();
  }

  @override
  void dispose() {
    _ticker?.cancel();
    _location.removeListener(_onLocation);
    _location.stopInform();
    super.dispose();
  }

  void _onLocation() {
    if (mounted) setState(() {});
  }

  DateTime get _end => _start.add(Duration(hours: _hours));

  Future<void> _pickStart() async {
    final picked = await showTimePicker(context: context, initialTime: TimeOfDay.fromDateTime(_start));
    if (picked == null || !mounted) return;
    final now = DateTime.now();
    var start = DateTime(now.year, now.month, now.day, picked.hour, picked.minute);
    if (start.isBefore(now.subtract(const Duration(minutes: 10)))) {
      start = start.add(const Duration(days: 1)); // a time that has passed means tomorrow
    }
    setState(() => _start = start);
  }

  Future<void> _search({bool reissued = false}) async {
    setState(() {
      _loading = true;
      _error = null;
      if (!reissued) _notice = null;
    });
    try {
      if (_start.isBefore(DateTime.now().subtract(const Duration(minutes: 10)))) {
        _start = nextQuarter(DateTime.now());
      }
      final fix = await _location.positionForSearch();
      final data = await widget.app.api.getJson('/facilities/nearby', query: {
        'lat': fix.lat.toStringAsFixed(6),
        'lon': fix.lon.toStringAsFixed(6),
        'observedAt': isoUtc(fix.observedAt),
        'accuracyM': fix.accuracyM.toStringAsFixed(0),
        'radiusM': '$_radius',
        'from': isoUtc(_start),
        'to': isoUtc(_end),
        'limit': '20',
      });
      // NS-05 migration of responses: the user moved > 100 m while waiting
      if (!reissued && resultOutdatedByMovement(fix, _location.fix)) {
        setState(() => _notice = 'You have moved – updating results…');
        await _search(reissued: true);
        return;
      }
      widget.app.remember('search', data);
      if (reissued) _notice = null;
    } on LocationUnavailable catch (e) {
      _error = e;
    } on ApiException catch (e) {
      _error = e;
    } on NetworkException catch (e) {
      _error = e;
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final cached = widget.app.cache['search'];
    final err = _error;
    return RefreshIndicator(
      onRefresh: _search,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          _positionCard(),
          _periodCard(),
          FilledButton.icon(
            onPressed: _loading ? null : _search,
            icon: _loading
                ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                : const Icon(Icons.search),
            label: const Text('Find nearest free parking'),
          ),
          if (_notice != null) InfoBanner(kind: BannerKind.info, title: _notice!),
          if (err is LocationUnavailable)
            InfoBanner(
              kind: BannerKind.error,
              title: 'Location unavailable',
              message: '${err.message}\nPick a demo position above to continue.',
            ),
          if (err is NetworkException)
            InfoBanner(
              kind: BannerKind.warning,
              title: 'You are offline',
              message: cached == null
                  ? err.message
                  : '${err.message} Showing the last saved results.',
            ),
          if (err is ApiException) InfoBanner(kind: BannerKind.error, title: 'Search failed', message: err.message),
          if (cached != null) ..._results(cached),
        ],
      ),
    );
  }

  Widget _positionCard() {
    final fix = _location.fix;
    final demoIndex = _location.usingDemo
        ? demoPositions.indexWhere((d) => d.name == fix?.label)
        : -1;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('Your position', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 4),
            if (fix == null)
              const Text('No position yet – it is taken when you search.')
            else
              Text('${fix.lat.toStringAsFixed(5)}, ${fix.lon.toStringAsFixed(5)}  '
                  '±${fix.accuracyM.toStringAsFixed(0)} m\n'
                  'Source: ${fix.sourceText}, ${ageText(fix.age())}'),
            if (_location.lastError != null && !_location.usingDemo)
              Text(_location.lastError!, style: TextStyle(color: Colors.orange.shade900)),
            const SizedBox(height: 8),
            Row(children: [
              const Text('Demo position: '),
              const SizedBox(width: 8),
              Expanded(
                child: DropdownButton<int>(
                  isExpanded: true,
                  value: demoIndex,
                  items: [
                    const DropdownMenuItem(value: -1, child: Text('Off (use GPS)')),
                    for (var i = 0; i < demoPositions.length; i++)
                      DropdownMenuItem(value: i, child: Text(demoPositions[i].name)),
                  ],
                  onChanged: (i) => _location.useDemo(i == null || i < 0 ? null : demoFix(i)),
                ),
              ),
            ]),
          ],
        ),
      ),
    );
  }

  Widget _periodCard() {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('When', style: Theme.of(context).textTheme.titleMedium),
            Row(children: [
              TextButton.icon(onPressed: _pickStart, icon: const Icon(Icons.schedule), label: Text('From ${dayAndTime(_start)}')),
              Text('to ${hhmm(_end)}'),
            ]),
            Wrap(spacing: 6, children: [
              for (final h in [1, 2, 3, 4, 8])
                ChoiceChip(label: Text('$h h'), selected: _hours == h, onSelected: (_) => setState(() => _hours = h)),
            ]),
            Row(children: [
              const Text('Radius: '),
              DropdownButton<int>(
                value: _radius,
                items: [for (final r in [500, 1000, 2000, 5000]) DropdownMenuItem(value: r, child: Text(distance(r)))],
                onChanged: (r) => setState(() => _radius = r ?? 1000),
              ),
            ]),
          ],
        ),
      ),
    );
  }

  List<Widget> _results(CachedRead cached) {
    final data = cached.data;
    final results = (data['results'] as List).cast<Map<String, dynamic>>();
    final query = (data['query'] as Map).cast<String, dynamic>();
    final position = (query['position'] as Map).cast<String, dynamic>();
    final period = (query['period'] as Map).cast<String, dynamic>();
    final age = DateTime.now().difference(cached.generatedAt);
    final stale = age > staleAfter;
    return [
      const SizedBox(height: 8),
      FreshnessLabel(
        stale: stale,
        text: '${stale ? 'Saved' : 'Updated'} ${hhmm(cached.generatedAt)}'
            '${stale ? ' – may be out of date' : ''} · position from ${hhmm(parseTime(position['observedAt']))} '
            '±${(position['accuracyM'] ?? 0)} m · straight-line distance',
      ),
      if (results.isEmpty)
        const Padding(
          padding: EdgeInsets.all(16),
          child: Text('No facility with a free space in this radius and period. Try a larger radius or another time.'),
        ),
      for (final r in results)
        Card(
          child: ListTile(
            title: Text(r['name'] as String),
            subtitle: Text('${r['address']}\n${r['freeSpaces']} free · from ${money(r['minPricePerHour'] as num)}/h'),
            isThreeLine: true,
            trailing: Text(
              r['withinAccuracy'] == true ? 'about here' : distance((r['distanceM'] as num).toInt()),
              style: const TextStyle(fontWeight: FontWeight.bold),
            ),
            onTap: () => Navigator.of(context).push(MaterialPageRoute(
              builder: (_) => FacilityScreen(
                app: widget.app,
                facilityId: r['facilityId'] as String,
                title: r['name'] as String,
                start: parseTime(period['from']),
                end: parseTime(period['to']),
              ),
            )),
          ),
        ),
    ];
  }
}
