// Уведомления внутри приложения: раз в минуту спрашиваем у сервера счётчик заявок и, если он вырос, показываем
// полоску «Назначена новая заявка». Это не системные уведомления: для них нужен внешний сервис отправки
// (спека 6, пункт 4) — когда его выберут, сюда добавится подписка, а сервер начнёт слать сообщения сам.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'api.dart';
import 'session.dart';

class NewTasksWatcher extends ConsumerStatefulWidget {
  const NewTasksWatcher({super.key, required this.messenger, required this.child});
  final GlobalKey<ScaffoldMessengerState> messenger;
  final Widget child;

  @override
  ConsumerState<NewTasksWatcher> createState() => _NewTasksWatcherState();
}

class _NewTasksWatcherState extends ConsumerState<NewTasksWatcher> with WidgetsBindingObserver {
  Timer? _timer;
  int? _seen;
  String? _who;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _timer = Timer.periodic(const Duration(seconds: 60), (_) => _check());
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _timer?.cancel();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _check(); // вернулись в приложение — сразу сверяемся
  }

  Future<void> _check() async {
    final session = ref.read(sessionProvider);
    if (!session.signedIn) {
      _seen = null;
      return;
    }
    final who = '${session.user?['user_id']}';
    try {
      final s = await session.api.get('/real/tasks/summary');
      final now = ((session.isInspector ? s['mine'] : s['review']) as num?)?.toInt() ?? 0;
      if (_who == who && _seen != null && now > _seen!) {
        final n = now - _seen!;
        widget.messenger.currentState?.showSnackBar(SnackBar(
          duration: const Duration(seconds: 8),
          content: Text(session.isInspector ? 'Вам назначено новых заявок: $n' : 'Новых заявок на рассмотрении: $n'),
        ));
      }
      _who = who;
      _seen = now;
    } on ApiError {
      // нет связи — молчим: об этом скажет экран, на котором человек сейчас
    }
  }

  @override
  Widget build(BuildContext context) => widget.child;
}
