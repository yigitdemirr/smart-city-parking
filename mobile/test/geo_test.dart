import 'package:flutter_test/flutter_test.dart';
import 'package:smart_city_parking/location/geo_fix.dart';

void main() {
  GeoFix fix(double lat, double lon, DateTime t) =>
      GeoFix(lat: lat, lon: lon, accuracyM: 10, observedAt: t, source: FixSource.gps);

  test('haversine matches the service (M1 example: 622 m)', () {
    expect(haversineM(51.77, 19.46, 51.769, 19.4689).round(), 622);
  });

  test('mixed INFORM rule: 60 s or 100 m', () {
    final t = DateTime(2026, 12, 1, 9);
    final last = fix(51.77, 19.46, t);
    const maxAge = Duration(seconds: 60);
    expect(needsNewFix(last: null, now: t, maxAge: maxAge), isTrue);
    expect(needsNewFix(last: last, now: t.add(const Duration(seconds: 30)), maxAge: maxAge), isFalse);
    expect(needsNewFix(last: last, now: t.add(const Duration(seconds: 61)), maxAge: maxAge), isTrue);
    expect(needsNewFix(last: last, now: t, maxAge: maxAge, movedM: 150), isTrue);
  });

  test('result is rejected when the user moved more than 100 m (NS-05)', () {
    final t = DateTime(2026, 12, 1, 9);
    final q = fix(51.77, 19.46, t);
    expect(resultOutdatedByMovement(q, fix(51.7705, 19.46, t.add(const Duration(seconds: 6)))), isFalse); // ~56 m
    expect(resultOutdatedByMovement(q, fix(51.772, 19.46, t.add(const Duration(seconds: 6)))), isTrue); // ~222 m
  });
}
