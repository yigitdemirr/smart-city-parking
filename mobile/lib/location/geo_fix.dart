import 'dart:math' as math;

enum FixSource { gps, lastKnown, demo }

/// A position is never used without its observation time (M1 class `Position`).
class GeoFix {
  const GeoFix({
    required this.lat,
    required this.lon,
    required this.accuracyM,
    required this.observedAt,
    required this.source,
    this.label,
  });

  final double lat;
  final double lon;
  final double accuracyM;
  final DateTime observedAt;
  final FixSource source;
  final String? label;

  Duration age([DateTime? now]) => (now ?? DateTime.now()).difference(observedAt);

  String get sourceText {
    switch (source) {
      case FixSource.gps:
        return 'GPS';
      case FixSource.lastKnown:
        return 'last known position';
      case FixSource.demo:
        return 'demo position${label == null ? '' : ' ($label)'}';
    }
  }
}

/// Same straight-line model as the service (haversine, metres).
double haversineM(double lat1, double lon1, double lat2, double lon2) {
  const r = 6371008.8;
  double rad(double d) => d * math.pi / 180;
  final dPhi = rad(lat2 - lat1);
  final dLmb = rad(lon2 - lon1);
  final a = math.pow(math.sin(dPhi / 2), 2) +
      math.cos(rad(lat1)) * math.cos(rad(lat2)) * math.pow(math.sin(dLmb / 2), 2);
  return 2 * r * math.asin(math.min(1.0, math.sqrt(a)));
}

/// Mixed INFORM rule (M1 3.3): a new fix is needed when the user moved more
/// than [distanceM] or the last fix is older than [maxAge].
bool needsNewFix({
  required GeoFix? last,
  required DateTime now,
  required Duration maxAge,
  double? movedM,
  double distanceM = 100,
}) {
  if (last == null) return true;
  if (now.difference(last.observedAt) > maxAge) return true;
  if (movedM != null && movedM > distanceM) return true;
  return false;
}

/// "Migration of responses" (slides 17-18, NS-05): a search result is
/// rejected when the user moved more than [limitM] since the query position.
bool resultOutdatedByMovement(GeoFix queryPosition, GeoFix? current, {double limitM = 100}) {
  if (current == null || !current.observedAt.isAfter(queryPosition.observedAt)) return false;
  return haversineM(queryPosition.lat, queryPosition.lon, current.lat, current.lon) > limitM;
}

/// Documented test substitute for GPS (Lab 08): fixed points in Łódź, used
/// when location is unavailable or for a repeatable demo.
const List<({String name, double lat, double lon})> demoPositions = [
  (name: 'Centrum (M1 example)', lat: 51.7700, lon: 19.4600),
  (name: 'Manufaktura', lat: 51.7790, lon: 19.4480),
  (name: 'Łódź Fabryczna', lat: 51.7688, lon: 19.4680),
  (name: 'Outside the city', lat: 51.9000, lon: 19.2000),
];
