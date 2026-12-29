"""Adaptadores de Windows: capturar UNA ventana y enviarle ratón y teclado."""
import ctypes
import threading
import time
from ctypes import wintypes

from PIL import Image

from src.agent import Aborted, Stopped

VK_CONTROL, VK_ESCAPE, VK_A, VK_V = 0x11, 0x1B, 0x41, 0x56
CARET_TOLERANCE = 30  # px; las casillas de la demo distan unos 70
KEYUP, LEFTDOWN, LEFTUP, CF_UNICODETEXT, GMEM_MOVEABLE = 0x2, 0x2, 0x4, 13, 0x2
MOVE, ABSOLUTE, VIRTUALDESK = 0x1, 0x8000, 0x4000


class _MouseInput(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _Input(ctypes.Structure):  # INPUT de ratón: el miembro mayor de la unión
    _fields_ = [("type", wintypes.DWORD), ("mi", _MouseInput)]


class _BitmapHeader(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


def _load():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    H = wintypes.HANDLE
    signatures = [
        (user32.FindWindowW, H, [wintypes.LPCWSTR, wintypes.LPCWSTR]),
        (user32.GetForegroundWindow, H, []),
        (user32.SetForegroundWindow, wintypes.BOOL, [H]),
        (user32.WindowFromPoint, H, [wintypes.POINT]),
        (user32.GetAncestor, H, [H, wintypes.UINT]),
        (user32.GetClientRect, wintypes.BOOL, [H, ctypes.POINTER(wintypes.RECT)]),
        (user32.ClientToScreen, wintypes.BOOL, [H, ctypes.POINTER(wintypes.POINT)]),
        (user32.GetDC, H, [H]),
        (user32.ReleaseDC, ctypes.c_int, [H, H]),
        (user32.PrintWindow, wintypes.BOOL, [H, H, wintypes.UINT]),
        (user32.GetAsyncKeyState, ctypes.c_short, [ctypes.c_int]),
        (user32.GetCursorPos, wintypes.BOOL, [ctypes.POINTER(wintypes.POINT)]),
        (user32.SetCursorPos, wintypes.BOOL, [ctypes.c_int, ctypes.c_int]),
        (user32.GetSystemMetrics, ctypes.c_int, [ctypes.c_int]),
        (user32.SendInput, wintypes.UINT, [wintypes.UINT, ctypes.c_void_p, ctypes.c_int]),
        (user32.GetWindowThreadProcessId, wintypes.DWORD, [H, ctypes.POINTER(wintypes.DWORD)]),
        (kernel32.OpenProcess, H, [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]),
        (kernel32.QueryFullProcessImageNameW, wintypes.BOOL,
         [H, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]),
        (kernel32.CloseHandle, wintypes.BOOL, [H]),
        (user32.GetGUIThreadInfo, wintypes.BOOL, [wintypes.DWORD, ctypes.POINTER(_ThreadInfo)]),
        (user32.FlashWindow, wintypes.BOOL, [H, wintypes.BOOL]),
        (user32.OpenClipboard, wintypes.BOOL, [H]),
        (user32.CloseClipboard, wintypes.BOOL, []),
        (user32.EmptyClipboard, wintypes.BOOL, []),
        (user32.GetClipboardData, H, [wintypes.UINT]),
        (user32.SetClipboardData, H, [wintypes.UINT, H]),
        (gdi32.CreateCompatibleDC, H, [H]),
        (gdi32.CreateCompatibleBitmap, H, [H, ctypes.c_int, ctypes.c_int]),
        (gdi32.SelectObject, H, [H, H]),
        (gdi32.DeleteObject, wintypes.BOOL, [H]),
        (gdi32.DeleteDC, wintypes.BOOL, [H]),
        (gdi32.GetDIBits, ctypes.c_int, [H, H, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
                                         ctypes.c_void_p, wintypes.UINT]),
        (kernel32.GlobalAlloc, H, [wintypes.UINT, ctypes.c_size_t]),
        (kernel32.GlobalLock, ctypes.c_void_p, [H]),
        (kernel32.GlobalUnlock, wintypes.BOOL, [H]),
    ]
    for function, restype, argtypes in signatures:
        function.restype, function.argtypes = restype, argtypes
    return user32, gdi32, kernel32


class _ThreadInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD), ("hwndActive", wintypes.HWND),
                ("hwndFocus", wintypes.HWND), ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND), ("rcCaret", wintypes.RECT)]


class Window:
    """Una ventana concreta, localizada por su título."""

    def __init__(self, title: str, timeout: float = 10.0):
        self.user32, self.gdi32, self.kernel32 = _load()
        deadline = time.monotonic() + timeout
        while not (hwnd := self.user32.FindWindowW(None, title)):
            if time.monotonic() > deadline:
                raise Aborted(f"no se encontró la ventana «{title}»")
            time.sleep(0.1)
        self.hwnd = hwnd
        time.sleep(0.5)  # primer dibujado

    def rect(self) -> tuple[int, int, int, int]:
        client, origin = wintypes.RECT(), wintypes.POINT(0, 0)
        if not self.user32.GetClientRect(self.hwnd, ctypes.byref(client)):
            raise Aborted("la ventana de la demo se cerró")
        if client.right <= 0:
            raise Aborted("la ventana de la demo está minimizada")
        self.user32.ClientToScreen(self.hwnd, ctypes.byref(origin))
        return origin.x, origin.y, client.right, client.bottom

    def capture(self) -> Image.Image:
        """Pide a la ventana que se dibuje en memoria: nada de lo que haya encima o al lado sale en la imagen."""
        _, _, width, height = self.rect()
        screen_dc = self.user32.GetDC(None)
        memory_dc = self.gdi32.CreateCompatibleDC(screen_dc)
        bitmap = self.gdi32.CreateCompatibleBitmap(screen_dc, width, height)
        previous = self.gdi32.SelectObject(memory_dc, bitmap)
        try:
            # 3 = PW_CLIENTONLY | PW_RENDERFULLCONTENT
            if not self.user32.PrintWindow(self.hwnd, memory_dc, 3):
                raise Aborted("no se pudo capturar la ventana")
            self.gdi32.SelectObject(memory_dc, previous)
            header = _BitmapHeader(ctypes.sizeof(_BitmapHeader), width, -height, 1, 32, 0)
            pixels = ctypes.create_string_buffer(width * height * 4)
            if not self.gdi32.GetDIBits(memory_dc, bitmap, 0, height, pixels, ctypes.byref(header), 0):
                raise Aborted("no se pudo leer la captura")
            return Image.frombuffer("RGB", (width, height), pixels.raw, "raw", "BGRX", 0, 1)
        finally:
            self.gdi32.DeleteObject(bitmap)
            self.gdi32.DeleteDC(memory_dc)
            self.user32.ReleaseDC(None, screen_dc)

    def focus(self, timeout: float = 8.0) -> None:
        self.user32.SetForegroundWindow(self.hwnd)
        deadline = time.monotonic() + timeout
        while not self.is_foreground():
            if time.monotonic() > deadline:
                raise Aborted("la ventana de la demo no está en primer plano; haz clic en ella y repite")
            time.sleep(0.1)

    def is_foreground(self) -> bool:
        return self.user32.GetForegroundWindow() == self.hwnd

    def foreground_name(self) -> str:
        """Programa que tiene el primer plano (solo el nombre del .exe), para diagnosticar."""
        pid = wintypes.DWORD()
        self.user32.GetWindowThreadProcessId(self.user32.GetForegroundWindow(), ctypes.byref(pid))
        process = self.kernel32.OpenProcess(0x1000, False, pid.value)  # solo consulta limitada
        if not process:
            return "desconocido"
        try:
            path, size = ctypes.create_unicode_buffer(520), wintypes.DWORD(520)
            if not self.kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size)):
                return "desconocido"
            return path.value.rsplit("\\", 1)[-1]
        finally:
            self.kernel32.CloseHandle(process)

    def caret_y(self) -> int | None:
        """Altura en pantalla del cursor de texto de esta ventana; None si Windows no lo conoce."""
        info = _ThreadInfo(cbSize=ctypes.sizeof(_ThreadInfo))
        thread = self.user32.GetWindowThreadProcessId(self.hwnd, None)
        if not self.user32.GetGUIThreadInfo(thread, ctypes.byref(info)) or not info.hwndCaret:
            return None
        point = wintypes.POINT(info.rcCaret.left, info.rcCaret.top)
        self.user32.ClientToScreen(info.hwndCaret, ctypes.byref(point))
        return point.y

    def flash(self):
        """Parpadeo en la barra de tareas: avisa sin quitar el foco a nadie."""
        self.user32.FlashWindow(self.hwnd, True)

    def owns_point(self, x: int, y: int) -> bool:
        hit = self.user32.WindowFromPoint(wintypes.POINT(x, y))
        return bool(hit) and self.user32.GetAncestor(hit, 2) == self.hwnd  # 2 = GA_ROOT


class Actuator:
    """Ratón y teclado reales, limitados a una ventana en primer plano."""

    def __init__(self, window: Window, stop: threading.Event, log=print, focus_wait: float = 0.0):
        self.window, self.stop = window, stop
        self.log, self.focus_wait = log, focus_wait
        self.user32, self.kernel32 = window.user32, window.kernel32

    def _guard(self):
        if self.stop.is_set():
            raise Stopped
        if not self.window.is_foreground():
            raise Aborted("la ventana de la demo perdió el foco: no se envía nada")

    def wait_ready(self):
        """Antes de empezar un paso (y antes de calcular coordenadas): si otra ventana tiene el foco, esperar a que la PERSONA lo devuelva.

        No se recupera el foco por código: podría quitarle el teclado a quien está usando el equipo.
        """
        if self.stop.is_set() or self.window.is_foreground() or self.focus_wait <= 0:
            return
        self.log(f"⏸ La demo perdió el foco (ahora lo tiene {self.window.foreground_name()}). "
                 f"Haz clic en la barra de título de la demo para continuar ({self.focus_wait:.0f} s)")
        self.window.flash()
        deadline = time.monotonic() + self.focus_wait
        while not self.window.is_foreground() and time.monotonic() < deadline:
            if self.stop.wait(0.1):
                raise Stopped
        if self.window.is_foreground():
            self.log("▶ Foco recuperado, sigo")
            self.stop.wait(0.5)  # que suelte el ratón

    def _click_at(self, x: int, y: int):
        """Mover, pulsar y soltar en UNA sola llamada: el ratón de la persona no puede colarse en medio."""
        left, top, width, height = (self.user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))
        dx = round((x - left) * 65535 / (width - 1))
        dy = round((y - top) * 65535 / (height - 1))
        events = (_Input * 3)(*(_Input(0, _MouseInput(dx, dy, 0, flags | ABSOLUTE | VIRTUALDESK, 0, 0))
                                for flags in (MOVE, LEFTDOWN, LEFTUP)))
        if self.user32.SendInput(3, events, ctypes.sizeof(_Input)) != 3:
            raise Aborted("Windows rechazó el clic")

    def click(self, x: int, y: int) -> None:
        self._guard()
        if not self.window.owns_point(x, y):
            raise Aborted(f"el punto ({x}, {y}) no pertenece a la ventana de la demo")
        self.user32.SetCursorPos(x, y)
        time.sleep(0.25)  # que se vea a dónde va
        self._guard()
        self._click_at(x, y)

    def fill(self, x: int, y: int, text: str) -> None:
        self._click_field(x, y)
        previous = self._get_clipboard()
        try:
            self._set_clipboard(text)
            self._chord(VK_A)
            self._chord(VK_V)
            time.sleep(0.2)  # la aplicación lee el portapapeles de forma asíncrona
        finally:
            if previous is not None:
                self._set_clipboard(previous)

    def _click_field(self, x: int, y: int):
        """Pulsa la casilla y no sigue hasta que el cursor de texto está en ella (si no, pegaría en otra)."""
        for _ in range(2):
            self.click(x, y)
            for _ in range(10):
                time.sleep(0.05)
                caret = self.window.caret_y()
                if caret is None or abs(caret - y) <= CARET_TOLERANCE:
                    time.sleep(0.1)
                    return
        raise Aborted("el clic no puso el cursor en la casilla: no se escribe nada")

    def _chord(self, key: int) -> None:
        self._guard()
        for code, flags in ((VK_CONTROL, 0), (key, 0), (key, KEYUP), (VK_CONTROL, KEYUP)):
            self.user32.keybd_event(code, 0, flags, 0)
        time.sleep(0.05)

    def _open_clipboard(self):
        for _ in range(20):
            if self.user32.OpenClipboard(None):
                return
            time.sleep(0.02)
        raise Aborted("el portapapeles está ocupado")

    def _get_clipboard(self) -> str | None:
        """Solo conserva texto; otro contenido (imágenes, archivos) no se restaura."""
        self._open_clipboard()
        try:
            handle = self.user32.GetClipboardData(CF_UNICODETEXT)
            if not handle:
                return None
            pointer = self.kernel32.GlobalLock(handle)
            try:
                return ctypes.wstring_at(pointer)
            finally:
                self.kernel32.GlobalUnlock(handle)
        finally:
            self.user32.CloseClipboard()

    def _set_clipboard(self, text: str) -> None:
        data = ctypes.create_unicode_buffer(text)
        self._open_clipboard()
        try:
            self.user32.EmptyClipboard()
            handle = self.kernel32.GlobalAlloc(GMEM_MOVEABLE, ctypes.sizeof(data))
            pointer = self.kernel32.GlobalLock(handle)
            ctypes.memmove(pointer, data, ctypes.sizeof(data))
            self.kernel32.GlobalUnlock(handle)
            self.user32.SetClipboardData(CF_UNICODETEXT, handle)
        finally:
            self.user32.CloseClipboard()


def watch_emergency_stop(stop: threading.Event, finished: threading.Event, log=print) -> threading.Thread:
    """Esc, o ratón en la esquina superior izquierda, activan la parada."""
    user32 = _load()[0]

    def loop():
        user32.GetAsyncKeyState(VK_ESCAPE)  # descarta pulsaciones anteriores
        point = wintypes.POINT()
        while not finished.is_set() and not stop.is_set():
            corner = user32.GetCursorPos(ctypes.byref(point)) and point.x <= 2 and point.y <= 2
            if user32.GetAsyncKeyState(VK_ESCAPE) & 0x8001 or corner:
                stop.set()
                log("🛑 Parada de emergencia")
            time.sleep(0.02)

    thread = threading.Thread(target=loop, daemon=True)
    thread.start()
    return thread
