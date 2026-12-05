// Календарь выездов по месяцам: сетка и список выбранного дня. Данные и отметки «занят / нерабочий» — с сервера
// (GET /api/real/tasks/my/calendar?month=ГГГГ-ММ).
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../widgets.dart';
import '../words.dart';

class CalendarScreen extends StatefulWidget {
  const CalendarScreen({super.key});

  @override
  State<CalendarScreen> createState() => _CalendarScreenState();
}

class _CalendarScreenState extends State<CalendarScreen> {
  String? _month; // null — месяц, в котором «сегодня» системы
  String? _picked;

  void _shift(String current, int by) {
    final d = DateTime.parse('$current-01');
    final next = DateTime(d.year, d.month + by, 1);
    setState(() {
      _month = '${next.year.toString().padLeft(4, '0')}-${next.month.toString().padLeft(2, '0')}';
      _picked = null;
    });
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Календарь выездов')),
      bottomNavigationBar: const SectionsBar(index: 1),
      body: Loader<Map<String, dynamic>>(
        key: ValueKey(_month),
        load: (api) async {
          if (_month != null) return api.get('/real/tasks/my/calendar', {'month': _month});
          // первый запрос: узнаём «сегодня» системы и показываем его месяц
          final head = await api.get('/real/tasks/my/calendar', {'days': 1});
          final today = '${head['today']}';
          return api.get('/real/tasks/my/calendar', {'month': today.substring(0, 7)});
        },
        builder: (context, data, reload) {
          final today = '${data['today']}';
          final days = (data['days'] as List).cast<Map<String, dynamic>>();
          final month = '${data['month'] ?? today.substring(0, 7)}';
          final first = DateTime.parse('$month-01');
          final picked = _picked ?? (today.startsWith(month) ? today : '${days.first['date']}');
          final day = days.firstWhere((d) => d['date'] == picked, orElse: () => days.first);
          final items = [...(day['first'] as List? ?? const []), ...(day['repeat'] as List? ?? const [])].cast<Map<String, dynamic>>();
          return Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 720),
              child: ListView(padding: const EdgeInsets.all(12), children: [
                Row(children: [
                  IconButton(onPressed: () => _shift(month, -1), icon: const Icon(Icons.chevron_left), tooltip: 'Прошлый месяц'),
                  Expanded(child: Text('${monthNames[first.month - 1]} ${first.year}', textAlign: TextAlign.center, style: Theme.of(context).textTheme.titleLarge)),
                  IconButton(onPressed: () => _shift(month, 1), icon: const Icon(Icons.chevron_right), tooltip: 'Следующий месяц'),
                ]),
                Row(children: [
                  for (final w in ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']) Expanded(child: Center(child: Text(w))),
                ]),
                const SizedBox(height: 4),
                GridView.count(
                  crossAxisCount: 7,
                  shrinkWrap: true,
                  physics: const NeverScrollableScrollPhysics(),
                  children: [
                    for (var i = 1; i < first.weekday; i++) const SizedBox.shrink(),
                    for (final d in days)
                      _Cell(
                        day: d,
                        today: d['date'] == today,
                        picked: d['date'] == picked,
                        onTap: () => setState(() => _picked = '${d['date']}'),
                      ),
                  ],
                ),
                const SizedBox(height: 12),
                Text(dayWords(picked, weekday: true), style: Theme.of(context).textTheme.titleMedium),
                if (day['holiday'] == true || day['workday'] == false) const Text('Нерабочий день — выезды не назначаются.'),
                if (items.isEmpty) const Padding(padding: EdgeInsets.symmetric(vertical: 12), child: Text('Выездов нет.')),
                for (final t in items)
                  Card(
                    child: ListTile(
                      title: Text('${t['address'] ?? 'Адрес не указан'}'),
                      subtitle: Text([
                        if ((t['visit_no'] as num? ?? 1) > 1) 'Повторный выезд',
                        if (t['visit_outcome_name'] != null) 'Итог: ${t['visit_outcome_name']}',
                        if (t['visit_note'] != null) '${t['visit_note']}',
                      ].join(' · ')),
                      trailing: const Icon(Icons.chevron_right),
                      onTap: () async {
                        await context.push('/tasks/${t['task_id']}');
                        await reload();
                      },
                    ),
                  ),
              ]),
            ),
          );
        },
      ),
    );
  }
}

class _Cell extends StatelessWidget {
  const _Cell({required this.day, required this.today, required this.picked, required this.onTap});
  final Map<String, dynamic> day;
  final bool today;
  final bool picked;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final count = (day['first'] as List? ?? const []).length + (day['repeat'] as List? ?? const []).length;
    final off = day['workday'] == false || day['holiday'] == true;
    final number = DateTime.parse('${day['date']}').day;
    return Padding(
      padding: const EdgeInsets.all(2),
      child: Material(
        color: picked ? scheme.primaryContainer : (day['full'] == true ? scheme.errorContainer : Colors.transparent),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(8),
          side: BorderSide(color: today ? scheme.primary : scheme.outlineVariant, width: today ? 2 : 1),
        ),
        child: InkWell(
          borderRadius: BorderRadius.circular(8),
          onTap: onTap,
          child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
            Text('$number', style: TextStyle(fontWeight: FontWeight.w700, color: off ? scheme.outline : null)),
            if (count > 0) Text('$count', style: TextStyle(fontSize: 12, color: scheme.primary)),
          ]),
        ),
      ),
    );
  }
}
