import ctypes
import logging
import sys
import time
from dataclasses import dataclass

if sys.platform == "win32":
    import win32con
    import win32gui
    import win32process


class InputError(RuntimeError):
    """Raised when the Sky window cannot safely receive input."""


class WindowController:
    def is_sky_active(self) -> bool:
        raise NotImplementedError

    def send_message(self, text: str) -> None:
        raise NotImplementedError


@dataclass
class WindowsWindowController(WindowController):
    window_title: str
    backend: str = "pydirectinput"
    focus_delay: float = 0.08

    def _find_window(self) -> tuple[int, list[str]]:
        if __import__("sys").platform != "win32":
            return 0, []

        matches: list[tuple[int, str, int]] = []

        def callback(hwnd: int, _: object) -> None:
            if win32gui.IsWindowVisible(hwnd) and not win32gui.IsIconic(hwnd):
                title = win32gui.GetWindowText(hwnd).strip()
                lowered = title.casefold()
                if self.window_title.casefold() in lowered and not any(
                    excluded in lowered for excluded in ("skychat", "chrome", "edge", "firefox", "opera")
                ):
                    rect = win32gui.GetClientRect(hwnd)
                    area = max(0, rect[2]) * max(0, rect[3])
                    matches.append((hwnd, title, area))

        win32gui.EnumWindows(callback, None)
        matches.sort(key=lambda item: _window_score(item[1], item[2], self.window_title), reverse=True)
        return (
            matches[0][0] if matches else 0,
            [f"{hwnd}:{title} ({area}px)" for hwnd, title, area in matches],
        )

    def is_sky_active(self) -> bool:
        hwnd, candidates = self._find_window()
        logging.getLogger(__name__).info("Sky window candidates for input: %s", candidates)
        return bool(hwnd and win32gui.GetForegroundWindow() == hwnd)

    def send_message(self, text: str) -> None:
        hwnd, _ = self._find_window()
        if not hwnd:
            logging.getLogger(__name__).error("Cannot send message: window '%s' was not found", self.window_title)
            raise InputError(
                f"Окно с заголовком '{self.window_title}' не найдено. "
                "Укажите часть заголовка Sky в SKYCHAT_WINDOW_TITLE."
            )
        try:
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            logging.getLogger(__name__).info("Activating Sky window hwnd=%s", hwnd)
            _activate_window(hwnd)
        except Exception as exc:
            logging.getLogger(__name__).exception("Cannot activate Sky window hwnd=%s", hwnd)
            raise InputError("Не удалось активировать окно Sky.") from exc
        if not self.is_sky_active():
            logging.getLogger(__name__).error("Sky window hwnd=%s did not become foreground", hwnd)
            raise InputError("Окно Sky не удалось сделать активным.")

        time.sleep(self.focus_delay)
        _send_chat_input(text, self.backend)


class _KeyboardInputData(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_ushort),
        ("wScan", ctypes.c_ushort),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", ctypes.c_void_p),
    ]


class _InputUnion(ctypes.Union):
    _fields_ = [("ki", _KeyboardInputData)]


class _KeyboardInput(ctypes.Structure):
    _anonymous_ = ("input",)
    _fields_ = [("type", ctypes.c_ulong), ("input", _InputUnion)]


def _send_key(key: int) -> None:
    event = _KeyboardInput(type=1, ki=_KeyboardInputData(wVk=key))
    _send_input(event, f"key down {key}")
    event.ki.dwFlags = 2
    _send_input(event, f"key up {key}")


def _send_unicode_text(text: str) -> None:
    for character in text:
        event = _KeyboardInput(type=1, ki=_KeyboardInputData(wScan=ord(character), dwFlags=4))
        _send_input(event, f"unicode down U+{ord(character):04X}")
        event.ki.dwFlags = 6
        _send_input(event, f"unicode up U+{ord(character):04X}")


def _send_chat_input(text: str, backend: str) -> None:
    if backend == "pydirectinput":
        try:
            import pydirectinput
            import pyperclip
        except ImportError as exc:
            raise InputError(f"Не установлена зависимость ввода: {exc.name}") from exc
        pyperclip.copy(text)
        pydirectinput.press("enter")
        time.sleep(0.2)
        _press_combo(pydirectinput, ("ctrl", "v"))
        time.sleep(0.15)
        pydirectinput.press("enter")
        time.sleep(0.15)
        pydirectinput.press("c")
        logging.getLogger(__name__).info("Chat text sent with pydirectinput and clipboard")
        return
    _send_key(win32con.VK_RETURN)
    time.sleep(0.15)
    _send_unicode_text(text)
    _send_key(win32con.VK_RETURN)
    time.sleep(0.15)
    _send_key(ord("C"))


def _press_combo(input_module, keys: tuple[str, ...]) -> None:
    if not keys:
        return
    if not all(hasattr(input_module, method) for method in ("keyDown", "keyUp")):
        raise InputError("Библиотека pydirectinput не поддерживает keyDown/keyUp.")
    for key in keys:
        input_module.keyDown(key)
    time.sleep(0.03)
    for key in reversed(keys):
        input_module.keyUp(key)


def _send_input(event: _KeyboardInput, description: str) -> None:
    result = ctypes.windll.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(event))
    if result != 1:
        error = ctypes.get_last_error()
        logging.getLogger(__name__).error(
            "SendInput failed for %s: result=%s win32_error=%s. "
            "If Sky is running as administrator, run Start-SkyChat.bat as administrator too.",
            description,
            result,
            error,
        )
        raise InputError(
            "Windows не приняла клавиатурный ввод. "
            "Если Sky запущена от администратора, запустите SkyChat от администратора."
        )
    logging.getLogger(__name__).debug("SendInput succeeded: %s", description)


def _activate_window(hwnd: int) -> None:
    foreground = win32gui.GetForegroundWindow()
    current_thread = ctypes.windll.kernel32.GetCurrentThreadId()
    target_thread, _ = win32process.GetWindowThreadProcessId(hwnd)
    foreground_thread, _ = win32process.GetWindowThreadProcessId(foreground) if foreground else (0, 0)
    logging.getLogger(__name__).debug(
        "Window activation threads: current=%s foreground=%s target=%s",
        current_thread,
        foreground_thread,
        target_thread,
    )
    attached_foreground = False
    attached_target = False
    try:
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
        # A harmless ALT key event allows SetForegroundWindow when the request
        # originated from a different application (for example, the phone).
        ctypes.windll.user32.keybd_event(win32con.VK_MENU, 0, 0, 0)
        ctypes.windll.user32.keybd_event(win32con.VK_MENU, 0, 2, 0)
        if foreground_thread and target_thread and foreground_thread != target_thread:
            attached_foreground = bool(
                ctypes.windll.user32.AttachThreadInput(current_thread, foreground_thread, True)
            )
            attached_target = bool(
                ctypes.windll.user32.AttachThreadInput(current_thread, target_thread, True)
            )
        win32gui.BringWindowToTop(hwnd)
        win32gui.SetForegroundWindow(hwnd)
        win32gui.SetActiveWindow(hwnd)
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            if win32gui.GetForegroundWindow() == hwnd:
                return
            time.sleep(0.03)
        raise InputError("Windows не перевела окно Sky на передний план.")
    finally:
        if attached_foreground:
            ctypes.windll.user32.AttachThreadInput(current_thread, foreground_thread, False)
        if attached_target:
            ctypes.windll.user32.AttachThreadInput(current_thread, target_thread, False)


class UnavailableWindowController(WindowController):
    def is_sky_active(self) -> bool:
        return False

    def send_message(self, text: str) -> None:
        raise InputError("Управление клавиатурой доступно только на Windows.")


def _window_score(title: str, area: int, requested: str) -> int:
    score = area
    lowered = title.casefold()
    wanted = requested.casefold()
    if lowered == wanted:
        score -= area // 2
    if "children of the light" in lowered:
        score += 10_000_000
    return score


def create_window_controller(window_title: str, backend: str = "pydirectinput") -> WindowController:
    if __import__("sys").platform == "win32":
        return WindowsWindowController(window_title, backend)
    return UnavailableWindowController()
