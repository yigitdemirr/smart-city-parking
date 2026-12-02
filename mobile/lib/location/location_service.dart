import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:geolocator/geolocator.dart';

import '../config.dart';
import 'geo_fix.dart';

/// Position could not be obtained (external-data failure, Lab 08).
class LocationUnavailable implements Exception {
  LocationUnavailable(this.message, {this.permanent = false});

  final String message;

  /// true: the user must change a setting (permission denied forever).
  final bool permanent;

  @override
  String toString() => message;
}

/// F3 – position acquisition with the mixed INFORM rule (M1 3.3).
/// While the search screen is open, a new fix is taken when the user moved
/// more than 100 m (position stream with distanceFilter) or the last fix is
/// older than 60 s (timer). Nothing is uploaded in the background (N5, N7):
/// the position is only sent as a parameter of a search.
class LocationService extends ChangeNotifier {
  GeoFix? _fix;
  GeoFix? _demo;
  StreamSubscription<Position>? _moves;
  Timer? _ageTimer;
  String? lastError;

  /// Current fix (a demo position wins while it is selected).
  GeoFix? get fix => _demo ?? _fix;
  bool get usingDemo => _demo != null;

  void useDemo(GeoFix? demo) {
    _demo = demo;
    notifyListeners();
  }

  Future<void> _ensurePermission() async {
    if (!await Geolocator.isLocationServiceEnabled()) {
      throw LocationUnavailable('Location services are turned off. Turn on GPS or use a demo position.');
    }
    var permission = await Geolocator.checkPermission();
    if (permission == LocationPermission.denied) {
      permission = await Geolocator.requestPermission();
    }
    if (permission == LocationPermission.denied) {
      throw LocationUnavailable('Location permission was denied. Allow it or use a demo position.');
    }
    if (permission == LocationPermission.deniedForever) {
      throw LocationUnavailable('Location permission is blocked. Enable it in system settings or use a demo position.',
          permanent: true);
    }
  }

  GeoFix _fromPosition(Position p, FixSource source) => GeoFix(
        lat: p.latitude,
        lon: p.longitude,
        accuracyM: p.accuracy,
        observedAt: p.timestamp.toLocal(),
        source: source,
      );

  /// Returns a usable position for a search. Rule from M1: if the fix is older
  /// than 2 min or less accurate than 100 m, try a fresh fix for up to 5 s;
  /// otherwise fall back to the last known position (and say so).
  Future<GeoFix> positionForSearch() async {
    if (_demo != null) {
      // a demo position is "observed" now
      _demo = GeoFix(lat: _demo!.lat, lon: _demo!.lon, accuracyM: _demo!.accuracyM,
          observedAt: DateTime.now(), source: FixSource.demo, label: _demo!.label);
      return _demo!;
    }
    final now = DateTime.now();
    final current = _fix;
    final good = current != null &&
        current.age(now) <= staleAfter &&
        current.accuracyM <= maxUsefulAccuracyM &&
        !needsNewFix(last: current, now: now, maxAge: informMaxAge);
    if (good) return current!;
    return refresh();
  }

  /// Takes a fresh fix (max 5 s), falling back to the last known position.
  Future<GeoFix> refresh() async {
    try {
      await _ensurePermission();
    } on LocationUnavailable catch (e) {
      lastError = e.message;
      notifyListeners();
      rethrow;
    }
    try {
      final p = await Geolocator.getCurrentPosition(
        locationSettings: const LocationSettings(accuracy: LocationAccuracy.high, timeLimit: freshFixTimeout),
      );
      _fix = _fromPosition(p, FixSource.gps);
      lastError = null;
    } catch (_) {
      final last = await Geolocator.getLastKnownPosition();
      if (last == null) {
        lastError = 'No GPS fix within 5 s and no last known position.';
        notifyListeners();
        throw LocationUnavailable('${lastError!} Try outdoors or use a demo position.');
      }
      _fix = _fromPosition(last, FixSource.lastKnown);
      lastError = 'No fresh GPS fix - using the last known position.';
    }
    notifyListeners();
    return _fix!;
  }

  /// Start the INFORM rule (search screen visible).
  Future<void> startInform() async {
    stopInform();
    try {
      await _ensurePermission();
    } on LocationUnavailable catch (e) {
      lastError = e.message;
      notifyListeners();
      return;
    }
    _moves = Geolocator.getPositionStream(
      locationSettings: LocationSettings(accuracy: LocationAccuracy.high, distanceFilter: informDistanceM.round()),
    ).listen((p) {
      _fix = _fromPosition(p, FixSource.gps);
      notifyListeners();
    }, onError: (Object e) {
      lastError = 'Location updates stopped: $e';
      notifyListeners();
    });
    _ageTimer = Timer.periodic(informMaxAge, (_) {
      if (_demo == null && needsNewFix(last: _fix, now: DateTime.now(), maxAge: informMaxAge)) {
        // errors are already stored in lastError and shown on the search screen
        refresh().then<void>((_) {}, onError: (Object _) {});
      }
    });
  }

  void stopInform() {
    _moves?.cancel();
    _moves = null;
    _ageTimer?.cancel();
    _ageTimer = null;
  }

  @override
  void dispose() {
    stopInform();
    super.dispose();
  }
}

GeoFix demoFix(int index) {
  final d = demoPositions[index];
  return GeoFix(lat: d.lat, lon: d.lon, accuracyM: 10, observedAt: DateTime.now(), source: FixSource.demo, label: d.name);
}
