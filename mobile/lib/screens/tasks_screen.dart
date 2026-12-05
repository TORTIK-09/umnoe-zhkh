// «Мои заявки»: блоки приходят с сервера готовыми (GET /api/real/tasks/my) — приложение их только показывает.
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../widgets.dart';
import '../words.dart';
import 'task_screen.dart';

const _sections = [
  ['unknown', 'Нет отметки о выезде'],
  ['visits_first', 'Выезды сегодня'],
  ['visits_repeat', 'Повторные выезды сегодня'],
  ['new', 'Новые'],
  ['scheduled', 'Назначенные'],
];

class TasksScreen extends StatefulWidget {
  const TasksScreen({super.key});

  @override
  State<TasksScreen> createState() => _TasksScreenState();
}

class _TasksScreenState extends State<TasksScreen> {
  final _list = GlobalKey<LoaderState<Map<String, dynamic>>>();
  int? _selected; // планшет: какая заявка открыта справа

  @override
  Widget build(BuildContext context) {
    final wide = isWide(context);
    final list = Loader<Map<String, dynamic>>(
        key: _list,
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
              children.add(_TaskTile(
                task: t,
                onBack: reload,
                selected: wide && _selected == t['task_id'],
                onOpen: wide ? () => setState(() => _selected = (t['task_id'] as num).toInt()) : null,
              ));
            }
          }
          if (children.length == 1) {
            children.add(const Padding(padding: EdgeInsets.all(24), child: Text('Открытых заявок у вас нет.')));
          }
          return Center(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 720), child: ListView(children: children)));
        },
      );
    final selected = _selected;
    return Scaffold(
      appBar: AppBar(title: const Text('Мои заявки')),
      bottomNavigationBar: const SectionsBar(index: 0),
      body: !wide
          ? list
          : Row(children: [
              SizedBox(width: 400, child: list),
              const VerticalDivider(width: 1),
              Expanded(
                child: selected == null
                    ? const Center(child: Text('Выберите заявку слева'))
                    : TaskScreen(
                        key: ValueKey(selected),
                        taskId: selected,
                        embedded: true,
                        onChanged: () => _list.currentState?.reload(),
                      ),
              ),
            ]),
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
  const _TaskTile({required this.task, required this.onBack, this.selected = false, this.onOpen});
  final Map<String, dynamic> task;
  final Future<void> Function() onBack;
  final bool selected;

  /// Планшет: открыть справа. Телефон (null): перейти на экран карточки.
  final VoidCallback? onOpen;

  @override
  Widget build(BuildContext context) {
    final visit = task['visit_planned'];
    final due = task['due_at'];
    return Card(
      margin: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
      color: selected ? Theme.of(context).colorScheme.primaryContainer : null,
      child: InkWell(
        onTap: () async {
          if (onOpen != null) {
            onOpen!();
            return;
          }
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
