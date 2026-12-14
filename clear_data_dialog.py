"""
clear_data_dialog.py - Exclusão de credenciais e dados em várias etapas, numa única janela.

Substitui as caixas QMessageBox (que tocavam o som de alerta do Windows) por um diálogo sem
moldura no mesmo estilo do diálogo de conexão: a barra do topo tem a mesma cor do corpo.

Etapas:
    1. Confirmação: mostra o que será apagado (token mascarado, Client ID, aparelho...)
    2. Exclusão animada: "Multi Step Loader" (Aceternity UI) reconstruído em PySide6. Cada linha
       é uma etapa real da exclusão; a lista sobe 40 px por etapa e as linhas se apagam 20%
       por posição de distância da etapa atual.
    3. Resumo: o que foi removido de fato, com um botão OK para fechar.
"""

import os
import sys
from typing import Callable, List, Optional, Tuple

from PySide6 import QtCore, QtGui, QtWidgets

import credentials_backend
from common import FONT_STACK, animations_enabled, init_app_fonts, svg_to_pixmap
from theme import resolve_theme_palette

THINQ_PAT_PORTAL = "https://connect-pat.lgthinq.com/login"

# Ícones do componente original (Heroicons): contorno para etapas futuras, preenchido para as feitas
SVG_CHECK_OUTLINE = """<svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="1.5" stroke="{color}"><path d="M9 12.75 11.25 15 15 9.75M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z"/></svg>"""
SVG_CHECK_FILLED = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="{color}"><path fill-rule="evenodd" d="M2.25 12c0-5.385 4.365-9.75 9.75-9.75s9.75 4.365 9.75 9.75-4.365 9.75-9.75 9.75S2.25 17.385 2.25 12Zm13.36-1.814a.75.75 0 1 0-1.22-.872l-3.236 4.53L9.53 12.22a.75.75 0 0 0-1.06 1.06l2.25 2.25a.75.75 0 0 0 1.14-.094l3.75-5.25Z" clip-rule="evenodd"/></svg>"""
SVG_TRASH = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/></svg>"""
SVG_CLOSE = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>"""

STEP_MS = 900          # tempo de cada etapa (o demo usa 2000 ms, longo demais para 5 etapas reais)
ROW_STEP_PX = 40       # translateY de -(value * 40)
MOVE_MS = 500          # transition duration 0.5

TEXTS = {
    "pt": {
        "title": "Excluir credenciais e dados",
        "subtitle": "Apaga o que o app guardou neste PC",
        "confirm": "Isto desconecta sua conta LG ThinQ e apaga permanentemente o que está listado abaixo. Não dá para desfazer.",
        "cancel": "Cancelar",
        "delete": "Excluir tudo",
        "ok": "OK",
        "pat": "Token PAT",
        "client_id": "Client ID",
        "device": "ID do aparelho",
        "vault": "Cofre DPAPI",
        "prefs": "Preferências do app",
        "prefs_detail": "Tema e idioma",
        "autostart": "Iniciar com o Windows",
        "none_saved": "Nenhuma credencial salva no cofre",
        "step_find": "Localizando credenciais salvas",
        "step_vault": "Apagando token PAT e cofre DPAPI",
        "step_prefs": "Removendo preferências do Registro",
        "step_autostart": "Removendo início com o Windows",
        "step_disconnect": "Encerrando conexão com a LG ThinQ",
        "step_done": "Tudo limpo",
        "done_title": "Dados excluídos deste computador",
        "done_desc": "Isto foi removido:",
        "removed": "Removido",
        "not_found": "Não havia nada salvo",
        "autostart_on": "Entrada removida",
        "autostart_off": "Não estava ativo",
        "note": "O token continua válido no portal da LG até você revogá-lo lá.",
        "portal": "Revogar no portal ↗",
    },
    "en": {
        "title": "Delete credentials and data",
        "subtitle": "Removes what the app saved on this PC",
        "confirm": "This disconnects your LG ThinQ account and permanently deletes everything listed below. It can't be undone.",
        "cancel": "Cancel",
        "delete": "Delete everything",
        "ok": "OK",
        "pat": "PAT token",
        "client_id": "Client ID",
        "device": "Device ID",
        "vault": "DPAPI vault",
        "prefs": "App preferences",
        "prefs_detail": "Theme and language",
        "autostart": "Start with Windows",
        "none_saved": "No credentials saved in the vault",
        "step_find": "Finding saved credentials",
        "step_vault": "Deleting PAT token and DPAPI vault",
        "step_prefs": "Removing registry preferences",
        "step_autostart": "Removing start with Windows",
        "step_disconnect": "Closing the LG ThinQ connection",
        "step_done": "All clean",
        "done_title": "Data deleted from this computer",
        "done_desc": "This was removed:",
        "removed": "Removed",
        "not_found": "Nothing was saved",
        "autostart_on": "Entry removed",
        "autostart_off": "Was not enabled",
        "note": "The token stays valid on LG's portal until you revoke it there.",
        "portal": "Revoke on portal ↗",
    },
    "es": {
        "title": "Eliminar credenciales y datos",
        "subtitle": "Quita lo que la app guardó en este PC",
        "confirm": "Esto desconecta tu cuenta LG ThinQ y elimina para siempre lo que aparece abajo. No se puede deshacer.",
        "cancel": "Cancelar",
        "delete": "Eliminar todo",
        "ok": "OK",
        "pat": "Token PAT",
        "client_id": "Client ID",
        "device": "ID del equipo",
        "vault": "Bóveda DPAPI",
        "prefs": "Preferencias de la app",
        "prefs_detail": "Tema y idioma",
        "autostart": "Iniciar con Windows",
        "none_saved": "No hay credenciales guardadas",
        "step_find": "Buscando credenciales guardadas",
        "step_vault": "Eliminando token PAT y bóveda DPAPI",
        "step_prefs": "Quitando preferencias del Registro",
        "step_autostart": "Quitando inicio con Windows",
        "step_disconnect": "Cerrando la conexión con LG ThinQ",
        "step_done": "Todo limpio",
        "done_title": "Datos eliminados de esta computadora",
        "done_desc": "Se quitó esto:",
        "removed": "Eliminado",
        "not_found": "No había nada guardado",
        "autostart_on": "Entrada eliminada",
        "autostart_off": "No estaba activo",
        "note": "El token sigue válido en el portal de LG hasta que lo revoques allí.",
        "portal": "Revocar en el portal ↗",
    },
}


# ---------------------------------------------------------------------
# Multi Step Loader (LoaderCore)
# ---------------------------------------------------------------------
class MultiStepLoader(QtWidgets.QWidget):
    """Lista de etapas que sobe a cada avanço; a etapa atual fica em destaque."""

    def __init__(self, palette: dict, parent=None):
        super().__init__(parent)
        self._states: List[str] = []
        self._current = 0
        self._pos = 0.0            # posição animada (equivale ao y e à opacidade de cada linha)
        self._entry = 0.0          # fade de entrada do overlay (opacity 0 -> 1)
        self._animate = animations_enabled()
        self._pix_cache = {}
        self.set_palette(palette)

        self._move = QtCore.QVariantAnimation(self)
        self._move.setDuration(MOVE_MS)
        self._move.setEasingCurve(QtCore.QEasingCurve.Type.InOutCubic)
        self._move.valueChanged.connect(self._on_move)

        self._fade = QtCore.QVariantAnimation(self)
        self._fade.setDuration(MOVE_MS)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.valueChanged.connect(self._on_fade)

    def set_palette(self, p: dict) -> None:
        self._bg = QtGui.QColor(p["bg_color"])
        self._text = QtGui.QColor(p["text_primary"])
        # Original: etapa atual em lime-500 no escuro e preta no claro. Aqui: o verde do app no escuro.
        self._active = QtGui.QColor(p["text_primary"] if p["is_light"] else p["accent_green"])
        self._pix_cache.clear()
        self.update()

    def set_states(self, states: List[str]) -> None:
        self._states = list(states)
        self._current = 0
        self._pos = 0.0
        self.update()

    def start(self) -> None:
        if self._animate:
            self._entry = 0.0
            self._fade.start()
        else:
            self._entry = 1.0
        self.update()

    def set_current(self, index: int) -> None:
        index = max(0, min(index, len(self._states) - 1))
        if index == self._current:
            return
        self._current = index
        if self._animate:
            self._move.stop()
            self._move.setStartValue(self._pos)
            self._move.setEndValue(float(index))
            self._move.start()
        else:
            self._pos = float(index)
            self.update()

    def _on_move(self, v):
        self._pos = float(v)
        self.update()

    def _on_fade(self, v):
        self._entry = float(v)
        self.update()

    def _icon(self, filled: bool, color: QtGui.QColor) -> QtGui.QPixmap:
        dpr = self.devicePixelRatioF()
        key = (filled, color.name(), dpr)
        if key not in self._pix_cache:
            size = round(24 * dpr)
            pix = svg_to_pixmap(SVG_CHECK_FILLED if filled else SVG_CHECK_OUTLINE, size, size, color.name())
            pix.setDevicePixelRatio(dpr)
            self._pix_cache[key] = pix
        return self._pix_cache[key]

    def paintEvent(self, event):
        if not self._states:
            return
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QtGui.QPainter.RenderHint.TextAntialiasing)
        font = QtGui.QFont("Inter")
        font.setPixelSize(16)
        p.setFont(font)
        fm = QtGui.QFontMetricsF(font)

        block_w = 24 + 8 + max(fm.horizontalAdvance(s) for s in self._states)
        x0 = (self.width() - block_w) / 2
        cy = self.height() / 2

        for i, label in enumerate(self._states):
            # opacity = max(1 - distance * 0.2, 0); y = -(value * 40)
            distance = abs(i - self._pos)
            opacity = max(1 - distance * 0.2, 0) * self._entry
            if opacity <= 0.003:
                continue
            y = cy + (i - self._pos) * ROW_STEP_PX - 12
            is_current = i == self._current
            color = self._active if is_current else self._text
            p.setOpacity(opacity)
            p.drawPixmap(QtCore.QPointF(x0, y), self._icon(i <= self._current, color))
            p.setPen(color)
            p.drawText(QtCore.QRectF(x0 + 32, y, block_w, 24),
                       QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft, label)

        # Máscara do original: radial-gradient(900px at center, transparent 30%, fundo)
        p.setOpacity(self._entry)
        grad = QtGui.QRadialGradient(QtCore.QPointF(self.width() / 2, cy), 900)
        clear = QtGui.QColor(self._bg)
        clear.setAlpha(0)
        grad.setColorAt(0.0, clear)
        grad.setColorAt(0.3, clear)
        grad.setColorAt(1.0, self._bg)
        p.fillRect(self.rect(), grad)
        p.end()


# ---------------------------------------------------------------------
# Diálogo
# ---------------------------------------------------------------------
class ClearDataDialog(QtWidgets.QDialog):
    """Confirmação -> exclusão animada -> resumo, sem caixas do Windows nem som de alerta."""

    def __init__(self, parent=None, theme_mode: Optional[str] = None, language: str = "pt",
                 on_disconnect: Optional[Callable[[], None]] = None):
        super().__init__(parent)
        init_app_fonts()
        self.t = TEXTS.get(language, TEXTS["en"])
        self._on_disconnect = on_disconnect
        self._resolved_theme, self.palette = resolve_theme_palette(theme_mode)
        self._drag_pos = None
        self._busy = False
        self._results = {}
        self._steps: List[Tuple[str, Callable[[], None]]] = []
        self._step_index = 0

        self.setWindowTitle(self.t["title"])
        self.setFixedSize(500, 600)
        self.setWindowFlags(QtCore.Qt.WindowType.FramelessWindowHint | QtCore.Qt.WindowType.Dialog
                            | QtCore.Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground)
        font = QtGui.QFont("Inter", 10)
        font.setStyleHint(QtGui.QFont.StyleHint.SansSerif)
        self.setFont(font)

        self._before = credentials_backend.describe_saved_credentials()
        self._build_ui()

    # ------------------------------------------------------------------
    # Interface
    # ------------------------------------------------------------------
    def _label(self, text: str, size: float, color: str, weight: int = 400, wrap: bool = False) -> QtWidgets.QLabel:
        lbl = QtWidgets.QLabel(text)
        lbl.setWordWrap(wrap)
        lbl.setStyleSheet(f"color: {color}; font-size: {size}px; font-weight: {weight}; "
                          f"font-family: {FONT_STACK}; background: transparent; border: none;")
        return lbl

    def _button(self, text: str, kind: str) -> QtWidgets.QPushButton:
        p = self.palette
        btn = QtWidgets.QPushButton(text)
        btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        btn.setFixedHeight(44)
        if kind == "danger":
            bg, fg, hover, border = p["accent_red"], "#FFFFFF" if p["is_light"] else "#000000", p["accent_red"], "none"
        elif kind == "primary":
            bg, fg, hover, border = p["accent_primary"], p["accent_primary_text"], p["accent_hover"], "none"
        else:
            bg, fg, hover, border = p["btn_sec_bg"], p["btn_sec_text"], p["btn_sec_hover"], f"1px solid {p['border_color']}"
        btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {bg}; color: {fg}; border: {border}; border-radius: 10px;
                font-size: 14px; font-weight: 600; font-family: {FONT_STACK};
            }}
            QPushButton:hover {{ background-color: {hover}; }}
        """)
        return btn

    def _build_ui(self):
        p = self.palette
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)

        self.container = QtWidgets.QFrame(self)
        self.container.setObjectName("ClearContainer")
        self.container.setStyleSheet(f"""
            QFrame#ClearContainer {{
                background-color: {p["bg_color"]};
                border: 1px solid {p["panel_border"]};
                border-radius: 22px;
            }}
        """)
        shadow = QtWidgets.QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(32)
        shadow.setOffset(0, 10)
        shadow.setColor(QtGui.QColor(0, 0, 0, 50 if p["is_light"] else 120))
        self.container.setGraphicsEffect(shadow)
        root.addWidget(self.container)

        lay = QtWidgets.QVBoxLayout(self.container)
        lay.setContentsMargins(28, 26, 28, 28)
        lay.setSpacing(18)

        # Barra do topo na mesma cor do corpo (arrastável)
        header = QtWidgets.QHBoxLayout()
        header.setSpacing(16)
        badge = QtWidgets.QLabel()
        badge.setFixedSize(42, 42)
        badge.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        red = QtGui.QColor(p["accent_red"])
        badge.setStyleSheet(f"background-color: rgba({red.red()}, {red.green()}, {red.blue()}, 0.14); border-radius: 12px;")
        badge.setPixmap(svg_to_pixmap(SVG_TRASH, 22, 22, p["accent_red"]))
        header.addWidget(badge)
        titles = QtWidgets.QVBoxLayout()
        titles.setSpacing(4)
        title = self._label(self.t["title"], 20, p["text_primary"], 700)
        titles.addWidget(title)
        titles.addWidget(self._label(self.t["subtitle"], 13.5, p["text_secondary"]))
        header.addLayout(titles)
        header.addStretch()
        self.btn_close = QtWidgets.QPushButton()
        self.btn_close.setFixedSize(32, 32)
        self.btn_close.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.btn_close.setIcon(QtGui.QIcon(svg_to_pixmap(SVG_CLOSE, 16, 16, p["text_secondary"])))
        self.btn_close.setStyleSheet(f"""
            QPushButton {{ background: transparent; border: none; border-radius: 16px; }}
            QPushButton:hover {{ background-color: {p["card_hover"]}; }}
        """)
        self.btn_close.clicked.connect(self._close_clicked)
        header.addWidget(self.btn_close)
        lay.addLayout(header)

        sep = QtWidgets.QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background-color: {p['border_color']}; border: none;")
        lay.addWidget(sep)

        self.stack = QtWidgets.QStackedWidget()
        self.stack.setStyleSheet("background: transparent; border: none;")
        lay.addWidget(self.stack, 1)

        self.stack.addWidget(self._build_confirm_page())
        self.loader = MultiStepLoader(p)
        self.stack.addWidget(self.loader)
        self.page_done = QtWidgets.QWidget()
        self.stack.addWidget(self.page_done)

        self._page_fade = QtWidgets.QGraphicsOpacityEffect(self.stack)
        self._page_fade.setEnabled(False)
        self.stack.setGraphicsEffect(self._page_fade)

    def _list_card(self, rows: List[Tuple[str, str, bool]]) -> QtWidgets.QFrame:
        """Cartão com linhas (rótulo, detalhe, marcado). Marcado = check verde preenchido."""
        p = self.palette
        card = QtWidgets.QFrame()
        card.setObjectName("ListCard")
        card.setStyleSheet(f"""
            QFrame#ListCard {{
                background-color: {p["card_bg"]};
                border: 1px solid {p["border_color"]};
                border-radius: 14px;
            }}
        """)
        grid = QtWidgets.QGridLayout(card)
        grid.setContentsMargins(16, 14, 16, 14)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        for r, (label, detail, checked) in enumerate(rows):
            icon = QtWidgets.QLabel()
            icon.setFixedSize(20, 20)
            icon.setStyleSheet("background: transparent; border: none;")
            color = p["accent_green"] if checked else p["text_muted"]
            icon.setPixmap(svg_to_pixmap(SVG_CHECK_FILLED if checked else SVG_CHECK_OUTLINE, 20, 20, color))
            grid.addWidget(icon, r, 0)
            grid.addWidget(self._label(label, 13.5, p["text_primary"], 600), r, 1)
            det = self._label(detail, 12.5, p["text_secondary"])
            det.setAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
            det.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
            grid.addWidget(det, r, 2)
        grid.setColumnStretch(2, 1)
        return card

    def _build_confirm_page(self) -> QtWidgets.QWidget:
        p, t = self.palette, self.t
        page = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(page)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(16)
        lay.addWidget(self._label(t["confirm"], 14, p["text_secondary"], wrap=True))

        b = self._before
        rows = []
        if b:
            rows += [(t["pat"], b["pat"], False), (t["client_id"], b["client_id"], False),
                     (t["device"], b["device_id"], False)]
        else:
            rows.append((t["pat"], t["none_saved"], False))
        rows += [(t["vault"], "%APPDATA%\\WTC LG", False),
                 (t["prefs"], t["prefs_detail"], False),
                 (t["autostart"], "HKCU\\…\\Run", False)]
        lay.addWidget(self._list_card(rows))
        lay.addStretch()

        btns = QtWidgets.QHBoxLayout()
        btns.setSpacing(12)
        self.btn_cancel = self._button(t["cancel"], "secondary")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_delete = self._button(t["delete"], "danger")
        self.btn_delete.clicked.connect(self._start_delete)
        btns.addWidget(self.btn_cancel, 1)
        btns.addWidget(self.btn_delete, 2)
        lay.addLayout(btns)
        self.btn_cancel.setDefault(True)
        return page

    def _build_done_page(self):
        p, t, res = self.palette, self.t, self._results
        lay = QtWidgets.QVBoxLayout(self.page_done)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(14)
        lay.addWidget(self._label(t["done_title"], 18, p["text_primary"], 700))
        lay.addWidget(self._label(t["done_desc"], 13.5, p["text_secondary"]))

        b = self._before
        rows = []
        if b:
            rows += [(t["pat"], b["pat"], True), (t["client_id"], b["client_id"], True),
                     (t["device"], b["device_id"], True)]
        vault = res.get("vault", [])
        rows.append((t["vault"], self._short_path(vault[0]) if vault else t["not_found"], bool(vault)))
        prefs = res.get("prefs", [])
        rows.append((t["prefs"], prefs[0] if prefs else t["not_found"], bool(prefs)))
        auto = res.get("autostart", [])
        rows.append((t["autostart"], t["autostart_on"] if auto else t["autostart_off"], bool(auto)))
        lay.addWidget(self._list_card(rows))

        if b:
            note_row = QtWidgets.QHBoxLayout()
            note = self._label(t["note"], 12.5, p["text_muted"], wrap=True)
            note_row.addWidget(note, 1)
            link = QtWidgets.QPushButton(t["portal"])
            link.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            link.setStyleSheet(f"""
                QPushButton {{ color: {p['accent_primary']}; background: transparent; border: none;
                              font-size: 12.5px; font-weight: 600; font-family: {FONT_STACK}; }}
                QPushButton:hover {{ text-decoration: underline; color: {p['accent_hover']}; }}
            """)
            link.clicked.connect(lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl(THINQ_PAT_PORTAL)))
            note_row.addWidget(link)
            lay.addLayout(note_row)

        lay.addStretch()
        self.btn_ok = self._button(t["ok"], "primary")
        self.btn_ok.clicked.connect(self.accept)
        lay.addWidget(self.btn_ok)

    @staticmethod
    def _short_path(path: str) -> str:
        appdata = os.getenv("APPDATA")
        if appdata and path.lower().startswith(appdata.lower()):
            return "%APPDATA%" + path[len(appdata):]
        return path

    # ------------------------------------------------------------------
    # Exclusão em etapas
    # ------------------------------------------------------------------
    def _start_delete(self):
        if self._busy:
            return
        self._busy = True
        t = self.t
        self.btn_close.hide()
        self._steps = [
            (t["step_find"], lambda: None),
            (t["step_vault"], lambda: self._run("vault", credentials_backend.delete_vault_files)),
            (t["step_prefs"], lambda: self._run("prefs", credentials_backend.delete_preferences)),
            (t["step_autostart"], lambda: self._run("autostart", credentials_backend.delete_autostart)),
            (t["step_disconnect"], self._disconnect),
            (t["step_done"], lambda: None),
        ]
        self.loader.set_states([label for label, _ in self._steps])
        self.stack.setCurrentWidget(self.loader)
        self.loader.start()
        self._step_index = 0
        self._steps[0][1]()
        QtCore.QTimer.singleShot(STEP_MS, self._next_step)

    def _run(self, key: str, fn: Callable[[], list]):
        try:
            self._results[key] = fn()
        except Exception as e:  # nunca trava a sequência; o resumo mostra o que saiu
            print(f"[ClearData] Falha em {key}: {e!r}", flush=True)
            self._results[key] = []

    def _disconnect(self):
        if self._on_disconnect is not None:
            try:
                self._on_disconnect()
            except Exception as e:
                print(f"[ClearData] Falha ao encerrar conexão: {e!r}", flush=True)

    def _next_step(self):
        self._step_index += 1
        if self._step_index >= len(self._steps):
            self._show_done()
            return
        self.loader.set_current(self._step_index)
        self._steps[self._step_index][1]()
        delay = STEP_MS if self._step_index < len(self._steps) - 1 else 700
        QtCore.QTimer.singleShot(delay, self._next_step)

    def _show_done(self):
        self._build_done_page()
        if not animations_enabled():
            self.stack.setCurrentWidget(self.page_done)
            self.btn_ok.setFocus()
            return
        # Saída do loader (exit opacity 0) e entrada do resumo
        self._page_fade.setEnabled(True)
        out = QtCore.QVariantAnimation(self)
        out.setDuration(250)
        out.setStartValue(1.0)
        out.setEndValue(0.0)
        out.valueChanged.connect(lambda v: self._page_fade.setOpacity(float(v)))

        def swap():
            self.stack.setCurrentWidget(self.page_done)
            self.btn_ok.setFocus()
            inn = QtCore.QVariantAnimation(self)
            inn.setDuration(300)
            inn.setStartValue(0.0)
            inn.setEndValue(1.0)
            inn.valueChanged.connect(lambda v: self._page_fade.setOpacity(float(v)))
            inn.finished.connect(lambda: self._page_fade.setEnabled(False))
            inn.start(QtCore.QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)
        out.finished.connect(swap)
        out.start(QtCore.QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)

    @property
    def data_deleted(self) -> bool:
        return self._busy

    # ------------------------------------------------------------------
    # Janela
    # ------------------------------------------------------------------
    def _close_clicked(self):
        if self.stack.currentWidget() is self.page_done:
            self.accept()
        elif not self._busy:
            self.reject()

    def keyPressEvent(self, event: QtGui.QKeyEvent):
        if event.key() == QtCore.Qt.Key.Key_Escape:
            self._close_clicked()
            return
        super().keyPressEvent(event)

    def reject(self):
        if self._busy and self.stack.currentWidget() is not self.page_done:
            return  # não interrompe a exclusão no meio
        if self.stack.currentWidget() is self.page_done:
            self.accept()
            return
        super().reject()

    def mousePressEvent(self, event: QtGui.QMouseEvent):
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event: QtGui.QMouseEvent):
        if self._drag_pos is not None and event.buttons() == QtCore.Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent):
        self._drag_pos = None


if __name__ == "__main__":
    app = QtWidgets.QApplication(sys.argv)
    dlg = ClearDataDialog()
    dlg.show()
    sys.exit(app.exec())
