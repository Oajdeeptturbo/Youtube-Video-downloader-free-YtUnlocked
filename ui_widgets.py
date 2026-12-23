"""Custom animated digital UI widgets built with PySide6."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import (
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRectF,
    Qt,
    Property,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from downloader import VideoResult


def _lerp_color(c1: QColor, c2: QColor, t: float) -> QColor:
    clamped = max(0.0, min(1.0, t))
    return QColor(
        round(c1.red() + (c2.red() - c1.red()) * clamped),
        round(c1.green() + (c2.green() - c1.green()) * clamped),
        round(c1.blue() + (c2.blue() - c1.blue()) * clamped),
        round(c1.alpha() + (c2.alpha() - c1.alpha()) * clamped),
    )


class BubbleChip(QWidget):
    """Animated pill selector that smoothly bubbles up and glows on hover/select."""

    clicked = Signal()

    def __init__(
        self,
        text: str,
        subtitle: str = "",
        accent_start: str = "#06B6D4",
        accent_end: str = "#3B82F6",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._text = text
        self._subtitle = subtitle
        self._accent_start = QColor(accent_start)
        self._accent_end = QColor(accent_end)
        self._selected = False
        self._hovered = False
        self._is_enabled = True

        self._bubble = 0.0
        self._hover = 0.0

        self._bubble_anim = QPropertyAnimation(self, b"bubbleLevel", self)
        self._bubble_anim.setDuration(280)
        self._bubble_anim.setEasingCurve(QEasingCurve.Type.OutBack)

        self._hover_anim = QPropertyAnimation(self, b"hoverLevel", self)
        self._hover_anim.setDuration(160)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(46 if not subtitle else 56)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def get_bubble_level(self) -> float:
        return self._bubble

    def set_bubble_level(self, val: float) -> None:
        self._bubble = val
        self.update()

    bubbleLevel = Property(float, get_bubble_level, set_bubble_level)

    def get_hover_level(self) -> float:
        return self._hover

    def set_hover_level(self, val: float) -> None:
        self._hover = val
        self.update()

    hoverLevel = Property(float, get_hover_level, set_hover_level)

    def is_selected(self) -> bool:
        return self._selected

    def set_selected(self, selected: bool, animate: bool = True) -> None:
        if self._selected == selected:
            return
        self._selected = selected
        target = 1.0 if selected else 0.0
        self._bubble_anim.stop()
        if animate:
            self._bubble_anim.setStartValue(self._bubble)
            self._bubble_anim.setEndValue(target)
            self._bubble_anim.start()
        else:
            self._bubble = target
            self.update()

    def set_enabled_state(self, enabled: bool) -> None:
        self._is_enabled = enabled
        self.setEnabled(enabled)
        self.setCursor(Qt.CursorShape.PointingHandCursor if enabled else Qt.CursorShape.ArrowCursor)
        if not enabled:
            self._hovered = False
            self._hover = 0.0
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        if not self._is_enabled:
            return
        self._hovered = True
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(1.0)
        self._hover_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(0.0)
        self._hover_anim.start()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if not self._is_enabled:
            return
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Leave breathing room so the OutBack overshoot visibly bubbles outward/upward.
        bubble_factor = self._bubble if self._is_enabled else 0.0
        hover_factor = self._hover if self._is_enabled else 0.0
        base_inset_x = 5.0
        base_inset_y = 6.0
        expand = 3.2 * bubble_factor + 1.2 * hover_factor
        lift = 2.4 * bubble_factor + 0.8 * hover_factor

        rect = QRectF(
            base_inset_x - expand,
            base_inset_y - expand - lift,
            self.width() - 2 * (base_inset_x - expand),
            self.height() - 2 * (base_inset_y - expand),
        )
        radius = min(14.0, rect.height() / 2.0)

        # Outer neon aura when active/hovered.
        glow_strength = max(bubble_factor, hover_factor * 0.45)
        if glow_strength > 0.02:
            for layer, alpha_mult in ((4.5, 0.12), (2.2, 0.22)):
                glow_rect = rect.adjusted(-layer, -layer, layer, layer)
                glow_color = QColor(self._accent_start)
                glow_color.setAlphaF(min(1.0, glow_strength * alpha_mult))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(glow_color)
                painter.drawRoundedRect(glow_rect, radius + layer, radius + layer)

        # Fill gradient interpolation from dark gunmetal surface to vibrant gradient.
        idle_top = QColor("#181F2C") if self._is_enabled else QColor("#10151F")
        idle_bot = QColor("#111722") if self._is_enabled else QColor("#0B0F17")
        t_fill = max(0.0, min(1.0, bubble_factor))

        top_col = _lerp_color(idle_top, self._accent_start, t_fill)
        bot_col = _lerp_color(idle_bot, self._accent_end, t_fill)
        if hover_factor > 0.0 and t_fill < 1.0:
            hover_tint = QColor("#283142")
            top_col = _lerp_color(top_col, hover_tint, hover_factor * 0.55 * (1.0 - t_fill))
            bot_col = _lerp_color(bot_col, hover_tint, hover_factor * 0.45 * (1.0 - t_fill))

        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0.0, top_col)
        grad.setColorAt(1.0, bot_col)

        border_idle = QColor("#283142") if self._is_enabled else QColor("#18202D")
        border_active = _lerp_color(self._accent_start, QColor("#FFFFFF"), 0.45)
        border_col = _lerp_color(border_idle, border_active, max(t_fill, hover_factor * 0.45))

        painter.setBrush(QBrush(grad))
        painter.setPen(QPen(border_col, 1.4 if (self._selected and self._is_enabled) else 1.1))
        painter.drawRoundedRect(rect, radius, radius)

        # Label typography with subtle scale boost on selection.
        base_text = QColor("#B9C7E0") if self._is_enabled else QColor("#475569")
        text_col = _lerp_color(base_text, QColor("#FFFFFF"), max(t_fill, hover_factor * 0.7))
        painter.setPen(text_col)

        title_font = QFont("Segoe UI", 10)
        title_font.setBold(True)
        title_font.setPointSizeF(9.8 + 0.9 * max(0.0, bubble_factor))
        painter.setFont(title_font)

        if self._subtitle:
            title_rect = QRectF(rect.x(), rect.y() + 4, rect.width(), rect.height() * 0.52)
            sub_rect = QRectF(rect.x(), rect.y() + rect.height() * 0.50, rect.width(), rect.height() * 0.42)
            painter.drawText(title_rect, Qt.AlignmentFlag.AlignCenter, self._text)

            sub_font = QFont("Segoe UI", 8)
            painter.setFont(sub_font)
            base_sub = QColor("#7D8FB3") if self._is_enabled else QColor("#334155")
            sub_col = _lerp_color(base_sub, QColor("#E0F7FF"), t_fill)
            painter.setPen(sub_col)
            painter.drawText(sub_rect, Qt.AlignmentFlag.AlignCenter, self._subtitle)
        else:
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._text)


class BubbleChipGroup(QWidget):
    """Horizontal row of mutually exclusive BubbleChip buttons."""

    selectionChanged = Signal(str)

    def __init__(
        self,
        options: list[tuple[str, str]],
        default_key: str,
        accent_start: str = "#06B6D4",
        accent_end: str = "#3B82F6",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._chips: dict[str, BubbleChip] = {}
        self._current_key = default_key

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        for key, subtitle in options:
            chip = BubbleChip(
                text=key,
                subtitle=subtitle,
                accent_start=accent_start,
                accent_end=accent_end,
                parent=self,
            )
            chip.clicked.connect(lambda k=key: self.select(k))
            if key == default_key:
                chip.set_selected(True, animate=False)
            self._chips[key] = chip
            layout.addWidget(chip)

    def current(self) -> str:
        return self._current_key

    def set_enabled_state(self, enabled: bool) -> None:
        for chip in self._chips.values():
            chip.set_enabled_state(enabled)

    def select(self, key: str, emit_signal: bool = True) -> None:
        if key not in self._chips:
            return
        self._current_key = key
        for chip_key, chip in self._chips.items():
            chip.set_selected(chip_key == key, animate=True)
        if emit_signal:
            self.selectionChanged.emit(key)


class TrimRangeSlider(QWidget):
    """Vector-painted dual-thumb range slider for selecting a video clip window."""

    rangeChanged = Signal(float, float)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._duration = 100.0
        self._start = 0.0
        self._end = 100.0
        self._dragging: Optional[str] = None
        self._hovered: Optional[str] = None
        self._enabled_trim = False

        self.setMinimumHeight(44)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_trim_enabled(self, enabled: bool) -> None:
        self._enabled_trim = enabled
        self.update()

    def set_duration(self, duration_seconds: float, reset_handles: bool = True) -> None:
        self._duration = max(1.0, float(duration_seconds))
        if reset_handles:
            self._start = 0.0
            self._end = self._duration
        else:
            self._start = max(0.0, min(self._start, self._duration - 1.0))
            self._end = max(self._start + 1.0, min(self._end, self._duration))
        self.update()

    def set_range(self, start_sec: float, end_sec: float) -> None:
        s = max(0.0, min(float(start_sec), self._duration - 0.5))
        e = max(s + 0.5, min(float(end_sec), self._duration))
        self._start = s
        self._end = e
        self.update()

    def range_values(self) -> tuple[float, float]:
        return self._start, self._end

    def _track_rect(self) -> QRectF:
        pad_x = 14.0
        return QRectF(pad_x, self.height() / 2.0 - 4.0, max(10.0, self.width() - 2 * pad_x), 8.0)

    def _value_to_x(self, val: float) -> float:
        tr = self._track_rect()
        ratio = max(0.0, min(1.0, val / self._duration))
        return tr.left() + ratio * tr.width()

    def _x_to_value(self, x: float) -> float:
        tr = self._track_rect()
        ratio = max(0.0, min(1.0, (x - tr.left()) / tr.width()))
        return ratio * self._duration

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if not self._enabled_trim or event.button() != Qt.MouseButton.LeftButton:
            return
        pos_x = event.position().x()
        sx = self._value_to_x(self._start)
        ex = self._value_to_x(self._end)
        self._dragging = "start" if abs(pos_x - sx) <= abs(pos_x - ex) else "end"
        self._update_from_x(pos_x)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos_x = event.position().x()
        if self._dragging and self._enabled_trim:
            self._update_from_x(pos_x)
        else:
            sx = self._value_to_x(self._start)
            ex = self._value_to_x(self._end)
            if abs(pos_x - sx) < 14:
                self._hovered = "start"
            elif abs(pos_x - ex) < 14:
                self._hovered = "end"
            else:
                self._hovered = None
            self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._dragging = None
        self.update()
        super().mouseReleaseEvent(event)

    def _update_from_x(self, pos_x: float) -> None:
        val = self._x_to_value(pos_x)
        min_gap = min(1.0, self._duration * 0.05)
        if self._dragging == "start":
            self._start = max(0.0, min(val, self._end - min_gap))
        elif self._dragging == "end":
            self._end = min(self._duration, max(val, self._start + min_gap))
        self.update()
        self.rangeChanged.emit(self._start, self._end)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        tr = self._track_rect()
        # Base track
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#1E293B" if self._enabled_trim else "#141C2E"))
        painter.drawRoundedRect(tr, 4.0, 4.0)

        # Active selection bar
        sx = self._value_to_x(self._start)
        ex = self._value_to_x(self._end)
        active_rect = QRectF(sx, tr.top(), max(2.0, ex - sx), tr.height())

        if self._enabled_trim:
            grad = QLinearGradient(active_rect.topLeft(), active_rect.topRight())
            grad.setColorAt(0.0, QColor("#EF4444"))
            grad.setColorAt(0.55, QColor("#F59E0B"))
            grad.setColorAt(1.0, QColor("#22D3EE"))
            painter.setBrush(QBrush(grad))
        else:
            painter.setBrush(QColor("#2D3545"))
        painter.drawRoundedRect(active_rect, 4.0, 4.0)

        # Handles
        cy = tr.center().y()
        for name, hx in (("start", sx), ("end", ex)):
            is_hot = self._enabled_trim and (self._dragging == name or self._hovered == name)
            r = 10.5 if is_hot else 8.5
            if is_hot:
                glow = QColor("#F59E0B" if name == "start" else "#22D3EE")
                glow.setAlpha(95)
                painter.setBrush(glow)
                painter.drawEllipse(QPointF(hx, cy), r + 4.5, r + 4.5)

            painter.setBrush(QColor("#F8FAFC" if self._enabled_trim else "#64748B"))
            painter.setPen(QPen(QColor("#F59E0B" if self._enabled_trim else "#475569"), 2.4))
            painter.drawEllipse(QPointF(hx, cy), r, r)


class DigitalProgressBar(QWidget):
    """Smooth animated neon gradient progress bar."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._value = 0.0
        self._anim = QPropertyAnimation(self, b"progressValue", self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.setFixedHeight(14)

    def get_progress_value(self) -> float:
        return self._value

    def set_progress_value(self, val: float) -> None:
        self._value = max(0.0, min(1.0, val))
        self.update()

    progressValue = Property(float, get_progress_value, set_progress_value)

    def set_progress(self, fraction: float, animate: bool = True) -> None:
        clamped = max(0.0, min(1.0, fraction))
        self._anim.stop()
        if animate:
            self._anim.setStartValue(self._value)
            self._anim.setEndValue(clamped)
            self._anim.start()
        else:
            self._value = clamped
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(0, 1, self.width(), self.height() - 2)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#161D2B"))
        painter.drawRoundedRect(rect, 6.0, 6.0)

        if self._value > 0.005:
            fill_w = max(12.0, rect.width() * self._value)
            fill_rect = QRectF(rect.x(), rect.y(), fill_w, rect.height())
            grad = QLinearGradient(fill_rect.topLeft(), fill_rect.topRight())
            grad.setColorAt(0.0, QColor("#EF4444"))
            grad.setColorAt(0.55, QColor("#F59E0B"))
            grad.setColorAt(1.0, QColor("#22D3EE"))
            painter.setBrush(QBrush(grad))
            painter.drawRoundedRect(fill_rect, 6.0, 6.0)


class VideoResultCard(QFrame):
    """Clickable search result card that highlights and bubbles slightly when selected."""

    selected = Signal(object)

    def __init__(self, video: VideoResult, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.video = video
        self._is_selected = False
        self._is_hovered = False

        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setObjectName("VideoCard")

        root = QHBoxLayout(self)
        root.setContentsMargins(10, 10, 12, 10)
        root.setSpacing(12)

        self.thumb_label = QLabel("Loading...")
        self.thumb_label.setFixedSize(148, 84)
        self.thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb_label.setStyleSheet(
            "background-color: #0D1322; color: #64748B; border-radius: 10px; font-size: 11px;"
        )
        root.addWidget(self.thumb_label)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 2, 0, 2)
        text_col.setSpacing(6)

        title_lbl = QLabel(video.title)
        title_lbl.setWordWrap(True)
        title_lbl.setMaximumHeight(44)
        title_lbl.setStyleSheet("color: #F1F5F9; font-size: 13.5px; font-weight: 600; background: transparent;")
        text_col.addWidget(title_lbl)

        meta_row = QHBoxLayout()
        meta_row.setContentsMargins(0, 0, 0, 0)
        meta_row.setSpacing(8)

        channel_lbl = QLabel(video.channel)
        channel_lbl.setStyleSheet("color: #94A3B8; font-size: 12px; background: transparent;")
        meta_row.addWidget(channel_lbl)

        dur_badge = QLabel(video.duration_text)
        dur_badge.setStyleSheet(
            "background-color: #26161C; color: #FBBF24; border: 1px solid #4A2525; "
            "border-radius: 6px; padding: 2px 7px; font-size: 11px; font-weight: 600;"
        )
        meta_row.addWidget(dur_badge)

        if video.view_count_text:
            views_lbl = QLabel(video.view_count_text)
            views_lbl.setStyleSheet("color: #64748B; font-size: 11.5px; background: transparent;")
            meta_row.addWidget(views_lbl)

        meta_row.addStretch()
        text_col.addLayout(meta_row)
        root.addLayout(text_col, stretch=1)

        self._apply_style()

    def set_thumbnail_pixmap(self, pixmap: QPixmap) -> None:
        scaled = pixmap.scaled(
            148,
            84,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        rounded = QPixmap(148, 84)
        rounded.fill(Qt.GlobalColor.transparent)
        painter = QPainter(rounded)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(0, 0, 148, 84, 10, 10)
        painter.setClipPath(path)
        x_off = (148 - scaled.width()) // 2
        y_off = (84 - scaled.height()) // 2
        painter.drawPixmap(x_off, y_off, scaled)
        painter.end()

        self.thumb_label.setText("")
        self.thumb_label.setPixmap(rounded)

    def set_selected(self, selected: bool) -> None:
        self._is_selected = selected
        self._apply_style()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._is_hovered = True
        self._apply_style()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._is_hovered = False
        self._apply_style()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.selected.emit(self.video)
        super().mouseReleaseEvent(event)

    def _apply_style(self) -> None:
        if self._is_selected:
            self.setStyleSheet(
                "#VideoCard { background-color: #22161B; border: 1.6px solid #EF4444; border-radius: 14px; }"
            )
        elif self._is_hovered:
            self.setStyleSheet(
                "#VideoCard { background-color: #191E2A; border: 1.2px solid #F59E0B; border-radius: 14px; }"
            )
        else:
            self.setStyleSheet(
                "#VideoCard { background-color: #10151F; border: 1px solid #222B3B; border-radius: 14px; }"
            )
