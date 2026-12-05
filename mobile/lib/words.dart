// Слова для дат. Сроки и правила приложение не считает — только пишет дату по-русски.
const _months = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];
const _weekdays = ['понедельник', 'вторник', 'среда', 'четверг', 'пятница', 'суббота', 'воскресенье'];
const monthNames = ['Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь', 'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь'];

DateTime? parseDay(Object? iso) {
  if (iso is! String || iso.length < 10) return null;
  return DateTime.tryParse(iso.substring(0, 10));
}

String isoDay(DateTime d) => '${d.year.toString().padLeft(4, '0')}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';

String dayWords(Object? iso, {bool weekday = false}) {
  final d = parseDay(iso);
  if (d == null) return '—';
  final base = '${d.day} ${_months[d.month - 1]}';
  return weekday ? '$base, ${_weekdays[d.weekday - 1]}' : base;
}
