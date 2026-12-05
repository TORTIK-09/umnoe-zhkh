// Мобильное приложение «Домовой» (спека 6): порт сайта для инспектора. Своей базы и своей логики нет:
// всё, что видно на экране, пришло с сервера, каждое действие — запрос к нему.
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'notifier.dart';
import 'screens/admin_screen.dart';
import 'screens/calendar_screen.dart';
import 'screens/house_screen.dart';
import 'screens/login_screen.dart';
import 'screens/profile_screen.dart';
import 'screens/server_screen.dart';
import 'screens/task_screen.dart';
import 'screens/tasks_screen.dart';
import 'session.dart';
import 'theme.dart';

void main() {
  runApp(const ProviderScope(child: DomovoyApp()));
}

class DomovoyApp extends ConsumerStatefulWidget {
  const DomovoyApp({super.key});

  @override
  ConsumerState<DomovoyApp> createState() => _DomovoyAppState();
}

class _DomovoyAppState extends ConsumerState<DomovoyApp> {
  late final GoRouter _router;
  final _messenger = GlobalKey<ScaffoldMessengerState>();

  @override
  void initState() {
    super.initState();
    final session = ref.read(sessionProvider);
    session.load();
    _router = GoRouter(
      initialLocation: '/tasks',
      refreshListenable: session,
      redirect: (context, state) {
        if (!session.ready) return null;
        final at = state.matchedLocation;
        if (!session.hasServer) return at == '/server' ? null : '/server';
        if (!session.signedIn) return (at == '/login' || at == '/server') ? null : '/login';
        if (at == '/login') return session.home;
        // у каждой роли свои экраны: чужие закрыты и здесь, и на сервере
        if (session.isInspector && at.startsWith('/admin')) return '/tasks';
        if (!session.isInspector && (at == '/tasks' || at == '/calendar')) return '/admin';
        return null;
      },
      routes: [
        GoRoute(path: '/server', builder: (_, __) => const ServerScreen()),
        GoRoute(path: '/login', builder: (_, __) => const LoginScreen()),
        GoRoute(path: '/tasks', builder: (_, __) => const TasksScreen()),
        GoRoute(path: '/tasks/:id', builder: (_, s) => TaskScreen(taskId: int.parse(s.pathParameters['id']!))),
        GoRoute(path: '/calendar', builder: (_, __) => const CalendarScreen()),
        GoRoute(path: '/admin', builder: (_, __) => const ReviewScreen()),
        GoRoute(path: '/admin/load', builder: (_, __) => const LoadScreen()),
        GoRoute(path: '/house/:id', builder: (_, s) => HouseScreen(houseId: int.parse(s.pathParameters['id']!))),
        GoRoute(path: '/profile', builder: (_, __) => const ProfileScreen()),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final session = ref.watch(sessionProvider);
    if (!session.ready) {
      return MaterialApp(theme: buildTheme(Brightness.light), home: const Scaffold(body: Center(child: CircularProgressIndicator())));
    }
    return MaterialApp.router(
      title: 'Домовой',
      theme: buildTheme(Brightness.light),
      darkTheme: buildTheme(Brightness.dark),
      routerConfig: _router,
      scaffoldMessengerKey: _messenger,
      builder: (context, child) => NewTasksWatcher(messenger: _messenger, child: child ?? const SizedBox.shrink()),
      locale: const Locale('ru'),
      supportedLocales: const [Locale('ru')],
      localizationsDelegates: const [
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
    );
  }
}
