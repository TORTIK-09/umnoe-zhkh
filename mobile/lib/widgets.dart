// Общие части экранов: загрузка с повтором, знак серьёзности, нижняя панель разделов.
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'api.dart';
import 'session.dart';
import 'theme.dart';

/// Запрос к серверу с тремя состояниями: идёт, ошибка (слова сервера и «Повторить»), готово.
class Loader<T> extends ConsumerStatefulWidget {
  const Loader({super.key, required this.load, required this.builder});
  final Future<T> Function(Api api) load;
  final Widget Function(BuildContext context, T data, Future<void> Function() reload) builder;

  @override
  ConsumerState<Loader<T>> createState() => LoaderState<T>();
}

class LoaderState<T> extends ConsumerState<Loader<T>> {
  T? _data;
  String? _error;
  bool _busy = true;

  @override
  void initState() {
    super.initState();
    reload();
  }

  Future<void> reload() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    final session = ref.read(sessionProvider);
    try {
      final data = await widget.load(session.api);
      if (!mounted) return;
      setState(() {
        _data = data;
        _busy = false;
      });
    } on ApiError catch (e) {
      if (e.status == 401) {
        await session.expired();
        return;
      }
      if (!mounted) return;
      setState(() {
        _error = e.message;
        _busy = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final data = _data;
    if (data != null) {
      return RefreshIndicator(onRefresh: reload, child: widget.builder(context, data, reload));
    }
    if (_busy) return const Center(child: CircularProgressIndicator());
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          Text(_error ?? 'Не получилось загрузить', textAlign: TextAlign.center, style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 16),
          FilledButton(onPressed: reload, child: const Text('Повторить')),
        ]),
      ),
    );
  }
}

class SeverityBadge extends StatelessWidget {
  const SeverityBadge({super.key, required this.level, required this.name});
  final int level;
  final String name;

  @override
  Widget build(BuildContext context) {
    final color = severityColor(level);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(color: color.withOpacity(0.14), borderRadius: BorderRadius.circular(6), border: Border.all(color: color)),
      child: Text('$level · $name', style: TextStyle(color: color, fontWeight: FontWeight.w700, fontSize: 13)),
    );
  }
}

/// Планшет: список слева, карточка справа. Телефон: один экран за раз.
bool isWide(BuildContext context) => MediaQuery.sizeOf(context).width >= 840;

/// Разделы внизу экрана. Инспектору — заявки, календарь, профиль; администратору — рассмотрение, нагрузка, профиль.
class SectionsBar extends ConsumerWidget {
  const SectionsBar({super.key, required this.index});
  final int index;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final inspector = ref.watch(sessionProvider).isInspector;
    final paths = inspector ? const ['/tasks', '/calendar', '/profile'] : const ['/admin', '/admin/load', '/profile'];
    return NavigationBar(
      selectedIndex: index,
      onDestinationSelected: (i) => context.go(paths[i]),
      destinations: inspector
          ? const [
              NavigationDestination(icon: Icon(Icons.assignment_outlined), label: 'Мои заявки'),
              NavigationDestination(icon: Icon(Icons.calendar_month_outlined), label: 'Календарь'),
              NavigationDestination(icon: Icon(Icons.person_outline), label: 'Профиль'),
            ]
          : const [
              NavigationDestination(icon: Icon(Icons.inbox_outlined), label: 'На рассмотрении'),
              NavigationDestination(icon: Icon(Icons.groups_outlined), label: 'Нагрузка'),
              NavigationDestination(icon: Icon(Icons.person_outline), label: 'Профиль'),
            ],
    );
  }
}

/// Показать слова сервера (ошибку или подтверждение) внизу экрана.
void say(BuildContext context, String text) {
  ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));
}
