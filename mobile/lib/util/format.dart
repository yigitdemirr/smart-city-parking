String two(int n) => n.toString().padLeft(2, '0');

/// Local clock time, e.g. 09:41 (times are stored in UTC, shown in local time).
String hhmm(DateTime t) {
  final l = t.toLocal();
  return '${two(l.hour)}:${two(l.minute)}';
}

String dayAndTime(DateTime t) {
  final l = t.toLocal();
  return '${two(l.day)}.${two(l.month)} ${hhmm(l)}';
}

String money(num value) => '${value.toStringAsFixed(2)} PLN';

String distance(int metres) => metres < 1000 ? '$metres m' : '${(metres / 1000).toStringAsFixed(1)} km';

String ageText(Duration d) {
  if (d.inSeconds < 60) return 'just now';
  if (d.inMinutes < 60) return '${d.inMinutes} min ago';
  return '${d.inHours} h ago';
}

String countdown(Duration d) {
  if (d.isNegative) return '00:00';
  return '${two(d.inMinutes)}:${two(d.inSeconds % 60)}';
}

DateTime parseTime(Object? value) => DateTime.parse(value as String);

/// ISO-8601 in UTC with 'Z' (what the service expects).
String isoUtc(DateTime t) => t.toUtc().toIso8601String();

/// Next quarter hour from [now] (default start of a search period).
DateTime nextQuarter(DateTime now) {
  final add = 15 - now.minute % 15;
  return DateTime(now.year, now.month, now.day, now.hour, now.minute).add(Duration(minutes: add));
}
