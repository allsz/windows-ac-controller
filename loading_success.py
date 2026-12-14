"""
loading_success.py - Botao animado "Carregando -> Sucesso / Erro" do dialogo de conexao LG ThinQ.

Reconstrucao em PySide6 do componente "Loading to success" (designbookmark.com/motion/loading-success),
com o mesmo motor de molas (Motion.S / step): aceleracao = -k * (x - alvo) - c * v, quatro
sub-passos por quadro e dt limitado a 1/30 s. As constantes de rigidez/amortecimento sao as
mesmas do original, para que se mova do mesmo jeito.

O widget cobre o container do dialogo (transparente ao mouse) e desenha o botao por cima,
o que permite que ele saia do lugar do botao original e viaje ate o meio da tela.

Fases:
    idle    -> botao normal, rotulo visivel
    loading -> rotulo cai, a pilula fecha num circulo com spinner
    travel  -> o circulo desliza ate o centro da tela
    done    -> o circulo abre numa pilula verde (check desenhado) ou vermelha (X + tremida)
"""

import math
from typing import Callable, List, Optional

from PySide6 import QtCore, QtGui, QtWidgets


# ---------------------------------------------------------------------
# Motor de molas (equivalente ao shared/motion.js)
# ---------------------------------------------------------------------
class Spring:
    __slots__ = ("x", "v", "t", "k", "c")

    def __init__(self, x: float, k: float = 400, c: float = 30):
        self.x = x
        self.v = 0.0
        self.t = x
        self.k = k
        self.c = c

    def step(self, dt: float) -> None:
        a = -self.k * (self.x - self.t) - self.c * self.v
        self.v += a * dt
        self.x += self.v * dt

    def snap(self, value: float) -> None:
        self.x = self.t = value
        self.v = 0.0

    def settled(self, eps: float = 0.002) -> bool:
        return abs(self.x - self.t) < eps and abs(self.v) < eps * 10


def clamp(v: float, a: float, b: float) -> float:
    return max(a, min(b, v))


def mix(c1: QtGui.QColor, c2: QtGui.QColor, t: float) -> QtGui.QColor:
    t = clamp(t, 0.0, 1.0)
    return QtGui.QColor(
        round(c1.red() + (c2.red() - c1.red()) * t),
        round(c1.green() + (c2.green() - c1.green()) * t),
        round(c1.blue() + (c2.blue() - c1.blue()) * t),
        round(c1.alpha() + (c2.alpha() - c1.alpha()) * t),
    )


class MotionClock(QtCore.QObject):
    """Um laco de quadros (~60 fps) com temporizadores em tempo de simulacao, como Motion.after."""

    def __init__(self, frame: Callable[[float], None], render: Callable[[], None], parent=None):
        super().__init__(parent)
        self._frame = frame
        self._render = render
        self._timers: List[list] = []
        self._elapsed = QtCore.QElapsedTimer()
        self._timer = QtCore.QTimer(self)
        self._timer.setTimerType(QtCore.Qt.TimerType.PreciseTimer)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self.idle_check: Optional[Callable[[], bool]] = None

    def wake(self) -> None:
        if not self._timer.isActive():
            self._elapsed.restart()
            self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        self._timers.clear()

    def after(self, sec: float, fn: Callable[[], None]) -> list:
        t = [sec, fn]
        self._timers.append(t)
        self.wake()
        return t

    def cancel_all(self) -> None:
        self._timers.clear()

    def _tick(self) -> None:
        dt = min(self._elapsed.restart() / 1000.0, 1 / 30)
        for i in range(len(self._timers) - 1, -1, -1):
            if i >= len(self._timers):
                continue
            t = self._timers[i]
            t[0] -= dt
            if t[0] <= 0:
                self._timers.remove(t)
                t[1]()
        sub = 4
        for _ in range(sub):
            self._frame(dt / sub)
        self._render()
        if not self._timers and self.idle_check is not None and self.idle_check():
            self._timer.stop()


# ---------------------------------------------------------------------
# Botao animado
# ---------------------------------------------------------------------
TICK_PATH = [(5.0, 12.5), (9.5, 17.0), (19.0, 7.5)]          # mesmo traco do original
CROSS_PATHS = [[(7.5, 7.5), (16.5, 16.5)], [(16.5, 7.5), (7.5, 16.5)]]


def _poly_len(pts) -> float:
    return sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


class LoadingSuccessButton(QtWidgets.QWidget):
    """Desenha e anima o botao "Testar Conexao e Salvar" por cima do container do dialogo."""

    travel_arrived = QtCore.Signal()   # chegou ao centro da tela
    result_shown = QtCore.Signal()     # o simbolo terminou de aparecer
    returned = QtCore.Signal()         # voltou ao lugar e ao estado do botao original

    HEIGHT = 44

    def __init__(self, parent: QtWidgets.QWidget, palette: dict, label: str):
        super().__init__(parent)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_NoSystemBackground)
        self.hide()

        self._label = label
        self._done_label = ""
        self._success = True
        self.state = "idle"
        self._rot = 0.0
        self._loading_started = 0.0
        self._clock_s = 0.0
        self._radius_idle = 10.0

        w0 = 300.0
        # Mesmas molas do submit.js: W(300,22) T(400,30) P(300,28) D(220,20) G(200,30) K(120,20)
        self.W = Spring(w0, 300, 22)    # largura da pilula
        self.T = Spring(1, 400, 30)     # rotulo original
        self.P = Spring(0, 300, 28)     # spinner
        self.D = Spring(0, 220, 20)     # conteudo final (simbolo + texto)
        self.G = Spring(0, 200, 30)     # mistura de cor (accent -> verde/vermelho)
        self.K = Spring(0, 120, 20)     # desenho do simbolo
        # Deslocamento ate o centro: --spring-settle (280 22) do tokens.css
        self.X = Spring(0, 280, 22)
        self.Y = Spring(0, 280, 22)
        # Tremida do erro: --spring-pop (520 16) do tokens.css
        self.S = Spring(0, 520, 16)
        self._springs = [self.W, self.T, self.P, self.D, self.G, self.K, self.X, self.Y, self.S]

        self._clock = MotionClock(self._frame, self.update, self)
        self._clock.idle_check = self._is_idle
        self.set_palette(palette)

    # ------------------------------------------------------------------
    # Configuracao
    # ------------------------------------------------------------------
    def set_palette(self, p: dict) -> None:
        self._c_base = QtGui.QColor(p["accent_primary"])
        self._c_ok = QtGui.QColor(p["accent_green"])
        self._c_err = QtGui.QColor(p["accent_red"])
        self._c_text = QtGui.QColor(p["accent_primary_text"])
        self.update()

    def _font(self) -> QtGui.QFont:
        f = QtGui.QFont("Inter")
        f.setPixelSize(14)
        f.setWeight(QtGui.QFont.Weight.DemiBold)
        f.setLetterSpacing(QtGui.QFont.SpacingType.PercentageSpacing, 99)
        return f

    def _done_width(self) -> float:
        fm = QtGui.QFontMetricsF(self._font())
        return 22 + 8 + fm.horizontalAdvance(self._done_label) + 2 * 26

    # ------------------------------------------------------------------
    # API publica
    # ------------------------------------------------------------------
    def start_loading(self, button_rect: QtCore.QRect) -> None:
        """Coloca o botao sobre o original e fecha a pilula num circulo com spinner."""
        self._clock.cancel_all()
        self.setGeometry(self.parentWidget().rect())
        self._home = QtCore.QPointF(button_rect.center()) + QtCore.QPointF(0.5, 0.5)
        self._home_w = float(button_rect.width())
        for s in self._springs:
            s.snap(0)
        self.W.snap(self._home_w)
        self.T.snap(1)
        self.X.snap(self._home.x())
        self.Y.snap(self._home.y())
        self._rot = 0.0
        self.state = "loading"
        self._loading_started = self._clock_s
        self.show()
        self.raise_()
        # go(): T.t = 0; W.t = altura; P.t = 1
        self.T.t = 0
        self.W.t = self.HEIGHT
        self.P.t = 1
        self._clock.wake()

    def loading_elapsed(self) -> float:
        return self._clock_s - self._loading_started

    def travel_to(self, center: QtCore.QPointF) -> None:
        """O circulo (ainda girando) desliza ate o ponto indicado."""
        self.state = "travel"
        self.X.t = center.x()
        self.Y.t = center.y()
        self._clock.wake()

        def check():
            if self.state != "travel":
                return
            if math.hypot(self.X.x - self.X.t, self.Y.x - self.Y.t) < 3:
                self.travel_arrived.emit()
            else:
                self._clock.after(0.03, check)
        self._clock.after(0.12, check)

    def finish(self, success: bool, label: str) -> None:
        """Abre o circulo na pilula final e desenha o simbolo."""
        self._success = success
        self._done_label = label
        self.state = "done"
        # done: P.t = 0; W.t = largura final; G.t = 1; D.t = 1; depois de .15 s, K.t = 1
        self.P.t = 0
        self.W.t = self._done_width()
        self.G.t = 1
        self.D.t = 1
        self._clock.after(0.15, self._draw_symbol)
        self._clock.after(0.9, self.result_shown.emit)
        self._clock.wake()

    def _draw_symbol(self) -> None:
        self.K.t = 1
        if not self._success:
            # "nao" com a cabeca: impulso lateral que a mola pop amortece
            self.S.v = -420.0

    def move_to(self, center: QtCore.QPointF) -> None:
        self.X.t = center.x()
        self.Y.t = center.y()
        self._clock.wake()

    def go_back(self) -> None:
        """Desfaz tudo: volta ao lugar do botao original como estava (idle do submit.js)."""
        self.state = "return"
        self.D.t = 0
        self.G.t = 0
        self.K.t = 0
        self.X.t = self._home.x()
        self.Y.t = self._home.y()
        self.W.t = self._home_w
        self._clock.after(0.12, lambda: setattr(self.T, "t", 1))

        def check():
            if self.state != "return":
                return
            near = math.hypot(self.X.x - self.X.t, self.Y.x - self.Y.t) < 1 and abs(self.W.x - self.W.t) < 1
            if near and self.T.x > 0.97:
                self.state = "idle"
                self.hide()
                self.returned.emit()
            else:
                self._clock.after(0.03, check)
        self._clock.after(0.3, check)
        self._clock.wake()

    def stop(self) -> None:
        self._clock.stop()
        self.state = "idle"
        self.hide()

    # ------------------------------------------------------------------
    # Laco de animacao
    # ------------------------------------------------------------------
    def _is_idle(self) -> bool:
        if self.state in ("loading", "travel"):
            return False
        return all(s.settled() for s in self._springs)

    def _frame(self, dt: float) -> None:
        self._clock_s += dt
        self._rot += dt * 360 * 1.4
        for s in self._springs:
            s.step(dt)

    # ------------------------------------------------------------------
    # Desenho
    # ------------------------------------------------------------------
    def paintEvent(self, event):
        if not self.isVisible():
            return
        h = float(self.HEIGHT)
        w = max(h, self.W.x)
        cx = self.X.x + self.S.x
        cy = self.Y.x
        rect = QtCore.QRectF(cx - w / 2, cy - h / 2, w, h)

        # Raio: o do app (10 px) no botao normal, h/2 quando vira circulo/pilula
        home_w = getattr(self, "_home_w", w)
        closing = clamp((home_w - w) / max(1.0, home_w - h), 0, 1)
        g = clamp(self.G.x, 0, 1)
        radius = self._radius_idle + (h / 2 - self._radius_idle) * max(closing, g)

        target = self._c_ok if self._success else self._c_err
        bg = mix(self._c_base, target, g)

        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QtGui.QPainter.RenderHint.TextAntialiasing)
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(rect, radius, radius)

        p.setClipPath(self._rounded(rect, radius))
        font = self._font()
        p.setFont(font)

        # Rotulo original: cai e some (translateY (1 - T) * 14)
        t = clamp(self.T.x, 0, 1)
        if t > 0.005:
            p.setOpacity(t)
            p.setPen(self._c_text)
            r = rect.translated(0, (1 - self.T.x) * 14)
            p.drawText(r, QtCore.Qt.AlignmentFlag.AlignCenter, self._label)

        # Spinner: anel de 24 px com cauda em gradiente conico, gira 1.4 voltas/s
        pv = clamp(self.P.x, 0, 1)
        if pv > 0.005:
            p.setOpacity(pv)
            scale = 0.6 + 0.4 * clamp(self.P.x, 0, 1.2)
            p.save()
            p.translate(cx, cy)
            p.rotate(self._rot % 360)
            p.scale(scale, scale)
            grad = QtGui.QConicalGradient(0, 0, 90)
            col = QtGui.QColor(self._c_text)
            clear = QtGui.QColor(col)
            clear.setAlpha(0)
            # Mesmo gradiente do CSS (horario) espelhado para o conico anti-horario do Qt
            grad.setColorAt(0.0, clear)
            grad.setColorAt(0.15, clear)
            grad.setColorAt(0.1501, col)
            grad.setColorAt(0.90, clear)
            grad.setColorAt(1.0, clear)
            ring = QtGui.QPainterPath()
            ring.addEllipse(QtCore.QPointF(0, 0), 12, 12)
            inner = QtGui.QPainterPath()
            inner.addEllipse(QtCore.QPointF(0, 0), 8.4, 8.4)
            p.setPen(QtCore.Qt.PenStyle.NoPen)
            p.setBrush(QtGui.QBrush(grad))
            p.drawPath(ring.subtracted(inner))
            p.restore()

        # Conteudo final: simbolo + texto sobem (translateY (1 - D) * 12)
        dv = clamp(self.D.x, 0, 1)
        if dv > 0.005:
            p.setOpacity(dv)
            dy = (1 - self.D.x) * 12
            fm = QtGui.QFontMetricsF(font)
            tw = fm.horizontalAdvance(self._done_label)
            total = 22 + 8 + tw
            x0 = cx - total / 2
            icon_rect = QtCore.QRectF(x0, cy - 11 + dy, 22, 22)
            pen = QtGui.QPen(self._c_text, 2.6)
            pen.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(QtCore.Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            k = clamp(self.K.x, 0, 1)
            if self._success:
                self._draw_partial(p, icon_rect, [TICK_PATH], k)
            else:
                self._draw_partial(p, icon_rect, CROSS_PATHS, k)
            p.setPen(self._c_text)
            text_rect = QtCore.QRectF(x0 + 30, cy - h / 2 + dy, tw + 4, h)
            p.drawText(text_rect, QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft,
                       self._done_label)
        p.end()

    @staticmethod
    def _rounded(rect: QtCore.QRectF, r: float) -> QtGui.QPainterPath:
        path = QtGui.QPainterPath()
        path.addRoundedRect(rect, r, r)
        return path

    @staticmethod
    def _draw_partial(p: QtGui.QPainter, box: QtCore.QRectF, paths, k: float) -> None:
        """Desenha os tracos (coordenadas 0..24) ate a fracao k do comprimento total (stroke-dashoffset)."""
        if k <= 0:
            return
        sx = box.width() / 24.0
        lengths = [_poly_len(pts) for pts in paths]
        remaining = k * sum(lengths)

        def pt(x, y):
            return QtCore.QPointF(box.x() + x * sx, box.y() + y * sx)

        for pts in paths:
            if remaining <= 0:
                break
            path = QtGui.QPainterPath(pt(*pts[0]))
            for i in range(len(pts) - 1):
                seg = math.dist(pts[i], pts[i + 1])
                if remaining >= seg:
                    path.lineTo(pt(*pts[i + 1]))
                    remaining -= seg
                else:
                    f = remaining / seg
                    x = pts[i][0] + (pts[i + 1][0] - pts[i][0]) * f
                    y = pts[i][1] + (pts[i + 1][1] - pts[i][1]) * f
                    path.lineTo(pt(x, y))
                    remaining = 0
                    break
            p.drawPath(path)
