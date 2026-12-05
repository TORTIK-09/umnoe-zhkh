// Вторая очередь спеки 6: администратор в приложении только смотрит — «На рассмотрении», «Нагрузка» и сигналы.
// Действия (передать, отклонить, отметить ответ) остаются на сайте.
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../widgets.dart';
import '../words.dart';
import 'task_screen.dart';

class ReviewScreen extends StatefulWidget {
  const ReviewScreen({super.key});

  @override
  State<ReviewScreen> createState() => _ReviewScreenState();
}

class _ReviewScreenState extends State<ReviewScreen> {
  int? _selected;

  @override
  Widget build(BuildContext context) {
    final wide = isWide(context);
    final list = Loader<Map<String, dynamic>>(
      load: (api) => api.get('/real/tasks/review', {'limit': 100}),
      builder: (context, data, reload) {
        final items = (data['items'] as List).cast<Map<String, dynamic>>();
        final counts = (data['counts'] as Map?)?.cast<String, dynamic>() ?? {};
        return ListView(children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
            child: Text('Всего — ${counts['review'] ?? items.length}, серьёзных (4 и 5) — ${counts['urgent'] ?? 0}, '
                'повторных обращений — ${counts['returned'] ?? 0}. Показаны первые ${items.length}.'),
          ),
          for (final t in items)
            Card(
              margin: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
              color: wide && _selected == t['task_id'] ? Theme.of(context).colorScheme.primaryContainer : null,
              child: ListTile(
                title: Text('${t['address'] ?? 'Адрес не указан'}'),
                subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  const SizedBox(height: 4),
                  Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
                    SeverityBadge(level: (t['severity'] as num).toInt(), name: '${t['severity_name']}'),
                    Text('${t['group_name']} · № ${t['task_id']}'),
                  ]),
                  const SizedBox(height: 4),
                  Text('Ответ муниципалитета: ${t['reply_mun_name'] ?? 'нет ответа'} · УК: ${t['reply_uk_name'] ?? 'нет ответа'}'),
                  if (t['answer_until'] != null) Text('Ответа ждём до ${dayWords(t['answer_until'])}'),
                ]),
                onTap: () {
                  if (wide) {
                    setState(() => _selected = (t['task_id'] as num).toInt());
                  } else {
                    context.push('/tasks/${t['task_id']}');
                  }
                },
              ),
            ),
        ]);
      },
    );
    final selected = _selected;
    return Scaffold(
      appBar: AppBar(title: const Text('На рассмотрении')),
      bottomNavigationBar: const SectionsBar(index: 0),
      body: !wide
          ? list
          : Row(children: [
              SizedBox(width: 420, child: list),
              const VerticalDivider(width: 1),
              Expanded(
                child: selected == null
                    ? const Center(child: Text('Выберите заявку слева'))
                    : TaskScreen(key: ValueKey(selected), taskId: selected, embedded: true),
              ),
            ]),
    );
  }
}

class LoadScreen extends StatelessWidget {
  const LoadScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Нагрузка')),
      bottomNavigationBar: const SectionsBar(index: 1),
      body: Loader<Map<String, dynamic>>(
        load: (api) => api.get('/real/tasks/load'),
        builder: (context, data, reload) {
          final people = (data['inspectors'] as List).cast<Map<String, dynamic>>();
          final sig = (data['signal_counts'] as Map?)?.cast<String, dynamic>() ?? {};
          const names = [
            ['unknown', 'Нет отметки о выезде'],
            ['cant', 'Инспектор сообщил «не успеваю»'],
            ['burning', 'Срок горит'],
            ['overdue', 'Срок прошёл'],
          ];
          return Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 900),
              child: ListView(padding: const EdgeInsets.all(16), children: [
                Text('Что требует внимания', style: Theme.of(context).textTheme.titleMedium),
                const SizedBox(height: 8),
                Wrap(spacing: 8, runSpacing: 8, children: [
                  for (final n in names)
                    Chip(
                      label: Text('${n[1]} — ${sig[n[0]] ?? 0}'),
                      backgroundColor: ((sig[n[0]] as num?) ?? 0) > 0 ? Theme.of(context).colorScheme.errorContainer : null,
                    ),
                ]),
                const SizedBox(height: 16),
                Text('Инспекторы — ${people.length}', style: Theme.of(context).textTheme.titleMedium),
                for (final p in people)
                  Card(
                    child: ListTile(
                      title: Text('${p['name']}'),
                      subtitle: Text([
                        'Заявок — ${p['tasks']}',
                        'работы на ${p['days']} дн.',
                        'в работе — ${p['in_work']}',
                        if (((p['overdue'] as num?) ?? 0) > 0) 'просрочено — ${p['overdue']}',
                        if (((p['unknown'] as num?) ?? 0) > 0) 'без отметки — ${p['unknown']}',
                        'закрыто за неделю — ${p['done_week']}',
                      ].join(' · ')),
                      trailing: p['absent'] == true
                          ? const Chip(label: Text('Отсутствует'))
                          : (p['overloaded'] == true ? const Chip(label: Text('Перегружен')) : null),
                    ),
                  ),
                const SizedBox(height: 12),
                const Text('Передать заявки, отметить отсутствие и выровнять нагрузку можно на сайте.'),
              ]),
            ),
          );
        },
      ),
    );
  }
}
