// Одна тема из токенов сайта (web/src/theme-palette.css): ни один экран не задаёт цвета сам.
import 'package:flutter/material.dart';

class Tokens {
  static const accent = Color(0xFF855820);
  static const paper = Color(0xFFFBFAF7);
  static const background = Color(0xFFF5F3EE);
  static const text = Color(0xFF302B23);
  static const muted = Color(0xFF62594D);
  static const border = Color(0xFFDFD9CF);
  static const overdue = Color(0xFF9C2C24);
  static const ok = Color(0xFF2F6B4F);
  static const nightBackground = Color(0xFF1F1C17);
  static const nightPaper = Color(0xFF2A2620);
  static const nightText = Color(0xFFF2EBE0);
  static const nightAccent = Color(0xFFE0B46C);
}

ThemeData buildTheme(Brightness brightness) {
  final dark = brightness == Brightness.dark;
  final scheme = ColorScheme.fromSeed(
    seedColor: Tokens.accent,
    brightness: brightness,
    primary: dark ? Tokens.nightAccent : Tokens.accent,
    surface: dark ? Tokens.nightPaper : Tokens.paper,
    error: Tokens.overdue,
  );
  return ThemeData(
    useMaterial3: true,
    colorScheme: scheme,
    scaffoldBackgroundColor: dark ? Tokens.nightBackground : Tokens.background,
    // цели нажатия не меньше 48 pt
    materialTapTargetSize: MaterialTapTargetSize.padded,
    filledButtonTheme: FilledButtonThemeData(style: FilledButton.styleFrom(minimumSize: const Size(64, 52))),
    outlinedButtonTheme: OutlinedButtonThemeData(style: OutlinedButton.styleFrom(minimumSize: const Size(64, 52))),
    textButtonTheme: TextButtonThemeData(style: TextButton.styleFrom(minimumSize: const Size(48, 48))),
    inputDecorationTheme: const InputDecorationTheme(border: OutlineInputBorder()),
  );
}

/// Цвет серьёзности: 5 — авария, 4 — угроза людям, 3 — серьёзно, ниже — спокойный.
Color severityColor(int level) {
  if (level >= 5) return Tokens.overdue;
  if (level == 4) return const Color(0xFFB5611E);
  if (level == 3) return const Color(0xFF8A6D1B);
  return Tokens.ok;
}
