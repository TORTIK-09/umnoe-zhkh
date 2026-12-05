# «Домовой» — мобильное приложение инспектора (Flutter)

Порт сайта по спеке `docs/specs/06-mobilnoe-prilozhenie-flutter.md`: **своей базы и своей логики нет**.
Экраны показывают то, что прислал сервер, действия — запросы к тем же маршрутам `/api/real/tasks/*`,
что и у сайта. Что можно сделать с заявкой, решает сервер (`next_step`, `can_reschedule`, занятые дни).

> **Состояние.** Код написан без сборки: на машине, где он писался, нет Flutter и Android SDK.
> Перед показом его нужно собрать и пройти сценарий ниже — возможны мелкие ошибки компиляции.
> Серверная сторона сценария проверена тестом `tests/real/test_spec6_mobile.py`.

## Что есть

| Экран | Файл | Маршруты сервера |
|---|---|---|
| Адрес сервера и проверка связи | `lib/screens/server_screen.dart` | `GET /api/integrations/schema` |
| Вход | `lib/screens/login_screen.dart` | `POST /api/auth/login` c `client: "mobile"` (ключ на 30 дней) |
| Мои заявки | `lib/screens/tasks_screen.dart` | `GET /api/real/tasks/my` |
| Карточка и действия | `lib/screens/task_screen.dart` | `GET /api/real/tasks/{id}`, `…/start`, `…/reschedule`, `…/resolve`, `…/no-visit`, `…/cant`, `GET …/my/busy-days`, `POST /api/real/files` |
| Календарь по месяцам | `lib/screens/calendar_screen.dart` | `GET /api/real/tasks/my/calendar?month=` |
| История дома | `lib/screens/house_screen.dart` | `GET /api/real/houses/{id}/tasks` |
| Профиль, выход | `lib/screens/profile_screen.dart` | `GET /api/profile`, `POST /api/auth/logout` |

Ключ входа и адрес сервера лежат в защищённом хранилище телефона (`flutter_secure_storage`).
Локальной базы (`sqflite`, `hive`) в зависимостях нет — это условие приёмки.

## Как собрать

Нужны Flutter 3.22+ и Android SDK (для iPhone — Mac с Xcode).

```bash
cd mobile
flutter create --platforms=android,ios --project-name domovoy_mobile .   # создаст папки android/ и ios/, код не тронет
flutter pub get
flutter analyze
flutter run                      # на подключённом телефоне или эмуляторе
flutter build apk --release      # файл build/app/outputs/flutter-apk/app-release.apk
```

После `flutter create` добавьте разрешение на камеру:
- Android — в `android/app/src/main/AndroidManifest.xml`: `<uses-permission android:name="android.permission.CAMERA"/>`;
- iPhone — в `ios/Runner/Info.plist`: ключи `NSCameraUsageDescription` и `NSPhotoLibraryUsageDescription`.

## Как показать

1. На компьютере: `python scripts/phone.py` — сервер по HTTPS в локальной сети, адрес будет напечатан.
2. В приложении на экране «Сервер» введите этот адрес, оставьте включённым «Сервер со своим сертификатом».
3. Войдите инспектором (`inspektor1@anisim-site.ru` в учебных данных).

Сценарий приёмки: войти → взять заявку в работу → отметить «Не решена» с фото → увидеть повторный выезд в календаре.

## Чего нет

- Работы без сети и отложенной отправки (в спеке — отдельное решение).
- Ролей администратора и жителя: им — сайт.
- Уведомлений о новых заявках: список обновляется при открытии и жестом «потянуть вниз».
- Планшетной раскладки «список слева, карточка справа»: пока колонка шириной до 720 pt по центру.
- Выбора города: приложение работает с городом, который сервер отдаёт по умолчанию.
