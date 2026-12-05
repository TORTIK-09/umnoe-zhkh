// «Мои заявки»: блоки приходят с сервера готовыми (GET /api/real/tasks/my) — приложение их только показывает.
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../widgets.dart';
import '../words.dart';

const _sections = [
  ['unknown', 'Нет отметки о выезде'],
  ['visits_first', 'Выезды сегодня'],
  ['visits_repeat', 'Повторные выезды сегодня'],
  ['new', 'Новые'],
  ['scheduled', 'Назначенные'],
];

class TasksScreen extends StatelessWidget {
  const TasksScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Мои заявки')),
      bottomNavigationBar: const SectionsBar(index: 0),
      body: Loader<Map<String, dynamic>>(
        load: (api) => api.get('/real/tasks/my'),
        builder: (context, data, reload) {
          final sections = (data['sections'] as Map).cast<String, dynamic>();
          final me = (data['me'] as Map?)?.cast<String, dynamic>() ?? {};
          final children = <Widget>[
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
              child: Wrap(spacing: 8, runSpacing: 8, children: [
                _Tile('Всего', '${data['total'] ?? 0}'),
                _Tile('Выездов сегодня', '${me['visits_today'] ?? 0}'),
                _Tile('Новых', '${me['new'] ?? 0}'),
              ]),
            ),
          ];
          for (final s in _sections) {
            final items = (sections[s[0]] as List? ?? const []).cast<Map<String, dynamic>>();
            if (items.isEmpty) continue;
            children.add(Padding(
              padding: const EdgeInsets.fromLTRB(16, 16, 16, 4),
              child: Text('${s[1]} — ${items.length}', style: Theme.of(context).textTheme.titleMedium),
            ));
            for (final t in items) {
              children.add(_TaskTile(task: t, onBack: reload));
            }
          }
          if (children.length == 1) {
            children.add(const Padding(padding: EdgeInsets.all(24), child: Text('Открытых заявок у вас нет.')));
          }
          // на планшете список не растягиваем на всю ширину
          return Center(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 720), child: ListView(children: children)));
        },
      ),
    );
  }
}

class _Tile extends StatelessWidget {
  const _Tile(this.label, this.value);
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
          Text(value, style: Theme.of(context).textTheme.headlineSmall),
          Text(label),
        ]),
      ),
    );
  }
}

class _TaskTile extends StatelessWidget {
  const _TaskTile({required this.task, required this.onBack});
  final Map<String, dynamic> task;
  final Future<void> Function() onBack;

  @override
  Widget build(BuildContext context) {
    final visit = task['visit_planned'];
    final due = task['due_at'];
    return Card(
      margin: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
      child: InkWell(
        onTap: () async {
          await context.push('/tasks/${task['task_id']}');
          await onBack();
        },
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('${task['address'] ?? 'Адрес не указан'}', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 4),
            Text('${task['group_name'] ?? ''} · № ${task['task_id']}'),
            const SizedBox(height: 8),
            Wrap(spacing: 8, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
              SeverityBadge(level: (task['severity'] as num).toInt(), name: '${task['severity_name']}'),
              if (visit != null) Text('Выезд: ${dayWords(visit, weekday: true)}'),
              if (due != null) Text('Срок: до ${dayWords(due)}'),
            ]),
          ]),
        ),
      ),
    );
  }
}
