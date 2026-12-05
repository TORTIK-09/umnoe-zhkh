"""Клиент службы нейросети и её настройки.

Нейросеть — отдельная служба с простым HTTP-договором (docs/ai-service.md). Она может стоять на этом же
компьютере, если он достаточно мощный, или на другом — тогда слабый компьютер только обращается к ней.
По умолчанию подключение выключено: система работает без нейросети.

Настройки живут в окружении и в файле .env:
    DOMOVOY_AI_MODE       off | local | remote
    DOMOVOY_AI_URL        адрес службы на другом компьютере (режим remote)
    DOMOVOY_AI_LOCAL_URL  адрес службы на этом компьютере (режим local); задаёт главный админ, сам не подставляется
"""
from __future__ import annotations

import ipaddress
import os
import re
import shutil
import socket
from pathlib import Path
from urllib.parse import urlsplit

import httpx

ROOT = Path(__file__).resolve().parents[3]
MODES = ("off", "local", "remote")
LOCAL_DEFAULT = "http://127.0.0.1:8100"
TIMEOUT = 4.0
KEYS = ("DOMOVOY_AI_MODE", "DOMOVOY_AI_URL", "DOMOVOY_AI_LOCAL_URL")
# для работы нейросети на этом же компьютере: память и ядра (или видеокарта)
MIN_RAM_GB, MIN_CORES = 16, 8


class AIError(Exception):
    """Нейросеть недоступна или настройка неверна; текст — для человека."""


def env_path() -> Path:
    return Path(os.environ.get("DOMOVOY_ENV_FILE") or ROOT / ".env")


def check_url(url: str) -> str:
    """Проверяет адрес службы и возвращает его в аккуратном виде. Адрес задаёт главный админ."""
    url = (url or "").strip().rstrip("/")
    if not url:
        raise AIError("Укажите адрес службы нейросети")
    if len(url) > 200 or re.search(r"[\s\"'<>\\]", url):
        raise AIError("В адресе есть недопустимые знаки")
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise AIError("Адрес должен начинаться с http:// или https:// и содержать имя или IP компьютера")
    if p.username or p.password:
        raise AIError("Не указывайте в адресе имя пользователя и пароль")
    if p.query or p.fragment:
        raise AIError("Укажите только адрес и порт, без знаков ? и #")
    try:
        port = p.port
    except ValueError:
        raise AIError("Неверный номер порта")
    if port is not None and not 1 <= port <= 65535:
        raise AIError("Неверный номер порта")
    try:                                   # адреса «для всех» и служебные диапазоны службой быть не могут
        ip = ipaddress.ip_address(p.hostname)
        if ip.is_unspecified or ip.is_multicast or ip.is_link_local:
            raise AIError("Этот адрес не подходит для службы нейросети")
    except ValueError:
        pass
    return url


def settings() -> dict:
    mode = (os.environ.get("DOMOVOY_AI_MODE") or "off").strip().lower()
    if mode not in MODES:
        mode = "off"
    remote = (os.environ.get("DOMOVOY_AI_URL") or "").strip().rstrip("/")
    local = (os.environ.get("DOMOVOY_AI_LOCAL_URL") or "").strip().rstrip("/")   # сам адрес не подставляется
    return {"mode": mode, "url": remote, "local_url": local,
            "active_url": local if mode == "local" else remote if mode == "remote" else ""}


def write_env(values: dict[str, str], path: Path | None = None) -> None:
    """Записывает настройки в .env: меняет только свои строки, остальное в файле не трогает."""
    path = path or env_path()
    for k, v in values.items():
        if k not in KEYS or re.search(r"[\r\n]", v):
            raise AIError("Неверное значение настройки")
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.is_file() else []
    left = dict(values)
    out = []
    for line in lines:
        key = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else None
        if key in left:
            out.append(f"{key}={left.pop(key)}")
        else:
            out.append(line)
    if left:
        if out and out[-1].strip():
            out.append("")
        out.append("# --- Нейросеть (меняется главным админом на странице «Нейросеть») ---")
        out += [f"{k}={v}" for k, v in left.items()]
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("\n".join(out) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def save(mode: str, url: str = "", local_url: str = "") -> dict:
    """Сохраняет режим и адреса: в окружение работающего сервера и в .env — чтобы пережить перезапуск.

    Оба адреса задаёт человек: адрес на этом компьютере тоже не подставляется сам. Пустой адрес при
    другом режиме значит «не менять сохранённый»."""
    mode = (mode or "").strip().lower()
    if mode not in MODES:
        raise AIError("Выберите режим: выключено, на этом компьютере или на другом компьютере")
    cur = settings()
    url, local_url = (url or "").strip(), (local_url or "").strip()
    if mode == "remote" and not url:
        raise AIError("Укажите адрес компьютера с нейросетью")
    if mode == "local" and not local_url:
        raise AIError("Укажите адрес службы нейросети на этом компьютере")
    url = check_url(url) if url else cur["url"]
    local_url = check_url(local_url) if local_url else cur["local_url"]
    values = {"DOMOVOY_AI_MODE": mode, "DOMOVOY_AI_URL": url, "DOMOVOY_AI_LOCAL_URL": local_url}
    write_env(values)
    os.environ.update(values)
    return settings()


def machine() -> dict:
    """Хватит ли этого компьютера, чтобы нейросеть работала прямо на нём. Это подсказка, а не запрет."""
    cores = os.cpu_count() or 1
    ram = None
    try:
        ram = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30
    except (AttributeError, ValueError, OSError):
        try:                                                        # Windows
            import ctypes                                           # noqa: PLC0415

            class _Mem(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + \
                           [(n, ctypes.c_ulonglong) for n in ("ullTotalPhys", "ullAvailPhys", "ullTotalPageFile",
                                                              "ullAvailPageFile", "ullTotalVirtual", "ullAvailVirtual",
                                                              "ullAvailExtendedVirtual")]
            m = _Mem()
            m.dwLength = ctypes.sizeof(_Mem)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                ram = m.ullTotalPhys / 2 ** 30
        except Exception:                                           # noqa: BLE001
            ram = None
    gpu = bool(shutil.which("nvidia-smi"))
    enough = gpu or (ram is not None and ram >= MIN_RAM_GB - 0.5 and cores >= MIN_CORES)
    if gpu:
        why = "есть видеокарта для вычислений"
    elif ram is None:
        why = "объём памяти определить не удалось"
    elif enough:
        why = "памяти и ядер достаточно"
    else:
        why = f"для нейросети нужно от {MIN_RAM_GB} ГБ памяти и {MIN_CORES} ядер или видеокарта"
    return {"cores": cores, "ram_gb": round(ram, 1) if ram is not None else None, "gpu": gpu,
            "enough": bool(enough), "why": why, "min_ram_gb": MIN_RAM_GB, "min_cores": MIN_CORES}


def _call(method: str, path: str, json: dict | None = None, timeout: float = TIMEOUT) -> dict:
    cfg = settings()
    if cfg["mode"] == "off" or not cfg["active_url"]:
        raise AIError("Подключение к нейросети выключено")
    try:
        r = httpx.request(method, cfg["active_url"] + path, json=json, timeout=timeout, follow_redirects=False)
    except httpx.TimeoutException:
        raise AIError("Служба нейросети не ответила вовремя")
    except httpx.HTTPError:
        raise AIError("Не удалось соединиться со службой нейросети: проверьте адрес и что служба запущена")
    if r.status_code != 200:
        raise AIError(f"Служба нейросети ответила ошибкой {r.status_code}")
    try:
        data = r.json()
    except ValueError:
        raise AIError("Служба нейросети ответила не в том виде, который ждёт система")
    if not isinstance(data, dict):
        raise AIError("Служба нейросети ответила не в том виде, который ждёт система")
    return data


def status() -> dict:
    """Состояние подключения — для страницы настроек. Никогда не падает."""
    cfg = settings()
    out = {**cfg, "ok": False, "model": None, "device": None, "error": None}
    if cfg["mode"] == "off":
        out["error"] = "Подключение выключено: система работает без нейросети"
        return out
    try:
        h = _call("GET", "/health")
        out.update(ok=bool(h.get("ok", True)), model=str(h.get("model") or "")[:100] or None,
                   device=str(h.get("device") or "")[:40] or None)
    except AIError as e:
        out["error"] = str(e)
    return out


def classify(texts: list[str]) -> list[dict]:
    """Темы обращений от нейросети: [{label, score}] в порядке текстов. Бросает AIError, если служба недоступна."""
    if not texts:
        return []
    data = _call("POST", "/classify", {"texts": [str(t)[:4000] for t in texts[:64]]}, timeout=30.0)
    items = data.get("items")
    if not isinstance(items, list) or len(items) != min(len(texts), 64):
        raise AIError("Служба нейросети вернула не столько ответов, сколько было текстов")
    out = []
    for it in items:
        if not isinstance(it, dict):
            raise AIError("Служба нейросети ответила не в том виде, который ждёт система")
        try:
            score = float(it.get("score"))
        except (TypeError, ValueError):
            score = None
        out.append({"label": str(it.get("label") or "")[:60], "score": score})
    return out


def match(text: str, options: list[dict], timeout: float = TIMEOUT) -> tuple[str, float | None] | None:
    """Какой из готовых вариантов ближе всего по смыслу к тексту: (key, уверенность). None — служба так не умеет.

    Необязательная возможность службы (POST /match). Бросает AIError, если служба недоступна."""
    if not text.strip() or not options:
        return None
    data = _call("POST", "/match", {"text": str(text)[:1000],
                                    "options": [{"key": str(o["key"])[:80], "text": str(o["text"])[:300]} for o in options[:80]]},
                 timeout=timeout)
    key = data.get("key")
    if not isinstance(key, str) or key not in {str(o["key"])[:80] for o in options}:
        return None
    try:
        score = float(data.get("score"))
    except (TypeError, ValueError):
        score = None
    return key, score


# --- пошаговая проверка подключения: каждый шаг — отдельный запрос, чтобы человек видел ход проверки ---

STEPS = (
    ("config", "Настройка задана"),
    ("host", "Компьютер с нейросетью найден"),
    ("port", "Служба принимает подключения"),
    ("health", "Служба отвечает и модель загружена"),
    ("classify", "Пробный разбор обращения"),
)


def _step(ok: bool, text: str, advice: str = "") -> dict:
    return {"ok": ok, "text": text, "advice": advice}


def _where(cfg: dict) -> str:
    return "на этом компьютере" if cfg["mode"] == "local" else "на другом компьютере"


def _http_problem(code: int) -> tuple[str, str]:
    if code == 404:
        return ("По этому адресу отвечает другая программа, а не служба нейросети (ошибка 404).",
                "Проверьте порт в адресе: возможно, на нём запущено что-то другое.")
    if code in (401, 403):
        return (f"Служба не пускает систему (ошибка {code}).",
                "Служба требует пароль или разрешение. Попросите того, кто её запускал, открыть доступ для этого компьютера.")
    if code in (502, 503, 504):
        return (f"Служба запущена, но сейчас не готова (ошибка {code}).",
                "Возможно, модель ещё загружается. Подождите минуту и проверьте снова.")
    if code >= 500:
        return (f"Внутри службы нейросети произошла ошибка ({code}).",
                "Посмотрите окно, в котором запущена служба: там будет написана причина. Перезапустите службу.")
    return (f"Служба ответила неожиданно (код {code}).", "Проверьте, что по адресу запущена именно служба нейросети.")


def probe(step: str, text: str = "") -> dict:
    """Один шаг проверки. Никогда не падает: возвращает, что получилось, и совет обычными словами."""
    cfg = settings()
    url = cfg["active_url"]
    if step == "config":
        if cfg["mode"] == "off":
            return _step(False, "Подключение выключено.", "Выберите, где работает нейросеть, и нажмите «Сохранить настройку».")
        if not url:
            return _step(False, f"Не указан адрес службы {_where(cfg)}.", "Впишите адрес и нажмите «Сохранить настройку».")
        try:
            check_url(url)
        except AIError as e:
            return _step(False, f"Сохранённый адрес неверен: {e}.", "Исправьте адрес и сохраните настройку заново.")
        return _step(True, f"Режим: {_where(cfg)}. Адрес: {url}")
    if cfg["mode"] == "off" or not url:
        return _step(False, "Подключение выключено.", "Сначала сохраните настройку.")
    p = urlsplit(url)
    host, port = p.hostname or "", p.port or (443 if p.scheme == "https" else 80)
    if step == "host":
        try:
            ip = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)[0][4][0]
        except socket.gaierror:
            return _step(False, f"Компьютер с именем «{host}» в сети не найден.",
                         "Проверьте, нет ли опечатки в адресе. Если имя верное — впишите вместо него IP-адрес компьютера.")
        except OSError:
            return _step(False, "Не удалось обратиться к сети.", "Проверьте, что этот компьютер подключён к сети.")
        return _step(True, f"Адрес компьютера: {ip}" if ip != host else f"Адрес компьютера: {host}")
    if step == "port":
        try:
            socket.create_connection((host, port), timeout=TIMEOUT).close()
        except ConnectionRefusedError:
            tip = ("Запустите службу нейросети на этом компьютере и проверьте порт в адресе." if cfg["mode"] == "local" else
                   "Компьютер в сети есть, но служба на нём не запущена или порт другой. Запустите службу и сверьте порт.")
            return _step(False, f"На порту {port} никто не отвечает.", tip)
        except (socket.timeout, TimeoutError):
            return _step(False, f"Компьютер не ответил за {int(TIMEOUT)} секунды.",
                         "Он выключен, находится в другой сети, или подключение закрывает сетевой экран (брандмауэр). "
                         f"Включите компьютер и разрешите на нём входящие подключения на порт {port}.")
        except OSError:
            return _step(False, "До компьютера нет дороги по сети.",
                         "Проверьте, что оба компьютера в одной сети и кабель или Wi-Fi подключены.")
        return _step(True, f"Порт {port} открыт.")
    if step == "health":
        try:
            r = httpx.get(url + "/health", timeout=TIMEOUT, follow_redirects=False)
        except httpx.TimeoutException:
            return _step(False, "Служба приняла подключение, но не ответила вовремя.",
                         "Она занята или зависла. Подождите минуту; если не поможет — перезапустите службу.")
        except httpx.HTTPError as e:
            if "ssl" in type(e).__name__.lower() or "ssl" in str(e).lower() or "certificate" in str(e).lower():
                return _step(False, "Не удалось установить защищённое соединение.",
                             "Скорее всего, служба работает по http, а в адресе указано https. Замените https:// на http://.")
            return _step(False, "Соединение оборвалось до ответа.", "Проверьте, что по адресу запущена служба нейросети, и повторите.")
        if 300 <= r.status_code < 400:
            return _step(False, "Служба пересылает на другой адрес.", "Впишите конечный адрес службы, без пересылок.")
        if r.status_code != 200:
            return _step(False, *_http_problem(r.status_code))
        try:
            data = r.json()
            assert isinstance(data, dict)
        except (ValueError, AssertionError):
            return _step(False, "По этому адресу отвечает другая программа: ответ не похож на ответ службы нейросети.",
                         "Проверьте адрес и порт. Какой ответ ждёт система, описано в docs/ai-service.md.")
        if data.get("ok") is False:
            return _step(False, "Служба запущена, но модель ещё не готова.", "Дождитесь окончания загрузки модели и проверьте снова.")
        model = str(data.get("model") or "")[:100]
        device = str(data.get("device") or "")[:40]
        return _step(True, "Служба на связи." + (f" Модель: {model}." if model else "") + (f" Работает на: {device}." if device else ""))
    if step == "classify":
        text = (text or "").strip()
        if not text:
            return _step(True, "Пробный текст не задан — шаг пропущен.")
        try:
            r = httpx.post(url + "/classify", json={"texts": [text[:4000]]}, timeout=30.0, follow_redirects=False)
        except httpx.TimeoutException:
            return _step(False, "Нейросеть не успела разобрать текст за 30 секунд.",
                         "Компьютеру с нейросетью не хватает мощности, либо он занят. Попробуйте позже или перенесите службу на более мощный компьютер.")
        except httpx.HTTPError:
            return _step(False, "Соединение оборвалось во время разбора.", "Проверьте, не остановилась ли служба, и повторите.")
        if r.status_code != 200:
            return _step(False, *_http_problem(r.status_code))
        try:
            it = r.json()["items"][0]
            label = str(it["label"])[:60]
        except Exception:                                           # noqa: BLE001
            return _step(False, "Служба ответила не в том виде, который ждёт система.",
                         "Версия службы не подходит к этой системе. Формат ответа описан в docs/ai-service.md.")
        try:
            pct = f", уверенность {round(float(it.get('score')) * 100)}%"
        except (TypeError, ValueError):
            pct = ""
        return _step(True, f"Нейросеть определила тему: «{label}»{pct}.")
    return _step(False, "Неизвестный шаг проверки.")
