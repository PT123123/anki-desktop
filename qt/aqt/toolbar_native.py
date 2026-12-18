# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Anki Plus fork
#
# fork feature: native (QWidget) replacements for the HTML top toolbar and the
# shared bottom bar. Interaction semantics mirror the HTML versions exactly:
# the top bar drives the same Toolbar.link_handlers, the bottom bar feeds the
# same pycmd strings ("ans"/"ease1.." /"edit"/"more"/overview & deck-browser
# commands) into the existing _linkHandler of whichever state owns it.
#
# The webview-specific hacks (background-image alignment, adjustHeightToFit,
# flatten/elevate body classes) have no native counterpart - those methods
# exist as no-ops so the rest of the codebase can keep calling them.

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from aqt.qt import *
from aqt.theme import theme_manager

if TYPE_CHECKING:
    from aqt.AnkiQt import AnkiQt
    from aqt.toolbar import Toolbar

TOP_BAR_HEIGHT = 44

# ease button palette lifted from the fork's reviewer-bottom.scss
_EASE_GRADIENTS = {
    1: ("#e7635a", "#c23a2e"),
    2: ("#f4b13f", "#d97e12"),
    3: ("#5f9ff4", "#2e66cf"),
    4: ("#52c982", "#1f9f5b"),
    0: ("#2c5a86", "#0a2442"),  # show-answer (navy)
}
_EASE_GLOW = {
    1: QColor(194, 58, 46, 115),
    2: QColor(217, 126, 18, 115),
    3: QColor(46, 102, 207, 115),
    4: QColor(31, 159, 91, 115),
    0: QColor(10, 36, 66, 102),
}


def _gradient_qss(ease: int) -> str:
    top, bottom = _EASE_GRADIENTS[ease]
    return (
        f"QPushButton[ease='{ease}'] {{ "
        f"background: qlineargradient(x1:0, y1:0, x2:0, y2:1, "
        f"stop:0 {top}, stop:1 {bottom}); }} "
        f"QPushButton[ease='{ease}']:hover {{ "
        f"background: qlineargradient(x1:0, y1:0, x2:0, y2:1, "
        f"stop:0 {top}, stop:1 {top}); }} "
        f"QPushButton[ease='{ease}']:pressed {{ "
        f"background: qlineargradient(x1:0, y1:0, x2:0, y2:1, "
        f"stop:0 {bottom}, stop:1 {bottom}); }}"
    )


class NativeToolbarMixin:
    """No-op implementations of the webview-specific methods that other code
    keeps calling on mw.toolbarWeb / mw.bottomWeb after the swap."""

    def adjustHeightToFit(self) -> None:  # noqa: N802
        pass

    def flatten(self) -> None:
        pass

    def elevate(self) -> None:
        pass

    def update_background_image(self) -> None:  # noqa: N802
        pass

    def reset_timer(self) -> None:  # noqa: N802
        pass

    def set_bridge_command(self, handler: Callable, context: object) -> None:  # noqa: N802
        pass


class NativeTopBar(QWidget, NativeToolbarMixin):
    """The decks/add/browse/stats/sync bar, plus add-on tray labels."""

    def __init__(self, mw: AnkiQt) -> None:
        super().__init__()
        self.mw = mw
        self._toolbar: Toolbar | None = None
        self._spin_timer = QTimer(self)
        self._spin_timer.setInterval(120)
        self._spin_timer.timeout.connect(self._spin_tick)
        self._spin_angle = 0
        self._sync_active = False

        self.setFixedHeight(TOP_BAR_HEIGHT)
        self.setObjectName("nativeTopBar")
        self.setStyleSheet(
            "#nativeTopBar { background: palette(window); "
            "border-bottom: 1px solid palette(midlight); }"
            "#nativeTopBar QToolButton { padding: 4px 14px; border: none; "
            "background: transparent; font-weight: 600; }"
            "#nativeTopBar QToolButton:hover { background: palette(midlight); "
            "border-radius: 6px; }"
        )

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 2, 8, 2)
        layout.setSpacing(4)
        self.left_tray = QLabel(self)
        self.left_tray.setOpenExternalLinks(False)
        self.left_tray.linkActivated.connect(self._tray_link)
        layout.addWidget(self.left_tray)
        layout.addStretch(1)

        self.center_layout = QHBoxLayout()
        self.center_layout.setSpacing(2)
        layout.addLayout(self.center_layout)

        layout.addStretch(1)
        self.right_tray = QLabel(self)
        self.right_tray.setOpenExternalLinks(False)
        self.right_tray.linkActivated.connect(self._tray_link)
        layout.addWidget(self.right_tray)

        # parity with TopWebView's auto-hide timer
        self.hide_timer = QTimer(self)
        self.hide_timer.setSingleShot(True)
        self.hide_timer.setInterval(2000)
        self.hide_timer.timeout.connect(self.hide_if_allowed)

    # rendering ############################################################

    def render(self, toolbar: Toolbar) -> None:
        self._toolbar = toolbar
        while (item := self.center_layout.takeAt(0)) is not None:
            if widget := item.widget():
                widget.deleteLater()
        for cmd, label, tip in toolbar.native_links():
            button = QToolButton(self)
            button.setText(label)
            button.setToolTip(tip)
            button.clicked.connect(lambda _, c=cmd: toolbar._linkHandler(c))
            if cmd == "sync":
                self.sync_button = button
                self._apply_sync_icon()
            self.center_layout.addWidget(button)
        self.left_tray.setText(toolbar.left_tray_html())
        self.right_tray.setText(toolbar.right_tray_html())

    def redraw(self) -> None:
        self.set_sync_active(self.mw.media_syncer.is_syncing())
        self.update_sync_status()

    # the three sync entry points Toolbar calls ############################

    def set_sync_active(self, active: bool) -> None:
        self._sync_active = active
        if active:
            self._spin_timer.start()
        else:
            self._spin_timer.stop()
            self._spin_angle = 0
            self._apply_sync_icon()

    def set_sync_status(self, status: object) -> None:
        required = getattr(status, "required", 0)
        full_sync = required in (3, 4, 5)  # FULL_SYNC / FULL_DOWNLOAD / FULL_UPLOAD
        if full_sync:
            self.sync_button.setStyleSheet("color: #f4b13f; font-weight: 700;")
        else:
            self.sync_button.setStyleSheet("color: palette(text);")

    def update_sync_status(self) -> None:
        from aqt.sync import get_sync_status

        get_sync_status(self.mw, self.mw.toolbar.set_sync_status)

    # sync spinner #########################################################

    def _base_sync_icon(self) -> QPixmap:
        pixmap = QPixmap(18, 18)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor("#43a047"), 2.4)
        painter.setPen(pen)
        rect = QRectF(3, 3, 12, 12)
        painter.drawArc(rect, 40 * 16, 280 * 16)
        painter.end()
        return pixmap

    def _apply_sync_icon(self) -> None:
        pixmap = self._base_sync_icon()
        if self._spin_angle:
            painter = QPainter(pixmap)
            painter.translate(9, 9)
            painter.rotate(self._spin_angle)
            painter.translate(-9, -9)
            painter.drawPixmap(0, 0, self._base_sync_icon())
            painter.end()
        self.sync_button.setIcon(QIcon(pixmap))
        self.sync_button.setIconSize(QSize(18, 18))

    def _spin_tick(self) -> None:
        self._spin_angle = (self._spin_angle + 30) % 360
        self._apply_sync_icon()

    # hide/show parity #####################################################

    def hide_if_allowed(self) -> None:  # noqa: N802
        if self.mw.state != "review":
            return
        if self.mw.pm.hide_top_bar():
            from aqt.toolbar import HideMode

            if (
                self.mw.pm.top_bar_hide_mode() == HideMode.FULLSCREEN
                and not self.mw.windowState() & Qt.WindowState.WindowFullScreen
            ):
                self.show()
                return
            self.hide()

    def _tray_link(self, link: str) -> None:
        if self._toolbar is not None:
            self._toolbar._linkHandler(link)


class _ChipButton(QWidget):
    """Interval pill floating above a gradient answer button."""

    def __init__(self, button_text: str, chip_text: str, ease: int, on_click: Callable) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 14, 6, 4)
        layout.setSpacing(2)
        self.button = QPushButton(button_text)
        self.button.setProperty("ease", ease)
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.clicked.connect(lambda: on_click(ease))
        layout.addWidget(self.button, 0, Qt.AlignmentFlag.AlignHCenter)
        if chip_text:
            chip = QLabel(chip_text)
            chip.setObjectName("intervalChip")
            chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(chip, 0, Qt.AlignmentFlag.AlignHCenter)
        glow = QGraphicsDropShadowEffect(self)
        glow.setOffset(0, 3)
        glow.setBlurRadius(10)
        glow.setColor(_EASE_GLOW[ease])
        self.button.setGraphicsEffect(glow)


class NativeBottomBar(QWidget, NativeToolbarMixin):
    """The shared bottom bar: generic button rows (overview / deck browser)
    and the review flow (edit | counts/answer/eases | more + timer)."""

    def __init__(self, mw: AnkiQt) -> None:
        super().__init__()
        self.mw = mw
        self._handler: Callable | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._seconds = 0
        self._max_time = 0

        self.setObjectName("nativeBottomBar")
        self.setStyleSheet(
            "#nativeBottomBar { background: palette(window); "
            "border-top: 1px solid palette(midlight); }"
            + "".join(_gradient_qss(e) for e in _EASE_GRADIENTS)
            + "QPushButton { color: white; font-weight: 600; font-size: 14px; "
            "border: none; border-radius: 14px; min-width: 92px; "
            "padding: 9px 24px; }"
            "QPushButton:hover { }"
            "#intervalChip { font-size: 11px; font-weight: 600; "
            "border-radius: 9px; padding: 1px 8px; "
            "background: palette(midlight); color: palette(placeholder-text); }"
            "#countsLabel { font-size: 13px; }"
            "#timeLabel { font-size: 12px; color: palette(placeholder-text); }"
        )
        self.setFixedHeight(84)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 2, 12, 4)
        self.left_slot = QHBoxLayout()
        self.left_slot.setSpacing(6)
        layout.addLayout(self.left_slot)
        layout.addStretch(1)
        self.center_slot = QHBoxLayout()
        self.center_slot.setSpacing(14)
        layout.addLayout(self.center_slot)
        layout.addStretch(1)
        self.right_slot = QHBoxLayout()
        self.right_slot.setSpacing(6)
        layout.addLayout(self.right_slot)
        self.time_label = QLabel("")
        self.time_label.setObjectName("timeLabel")

    # plumbing #############################################################

    def _clear(self, slot: QHBoxLayout | QVBoxLayout) -> None:
        while (item := slot.takeAt(0)) is not None:
            if widget := item.widget():
                widget.deleteLater()

    def _emit(self, cmd: str) -> None:
        if self._handler is not None:
            self._handler(cmd)

    def set_link_handler(self, handler: Callable, context: object = None) -> None:  # noqa: N802
        self._handler = handler

    # generic button row (overview / deck browser) #########################

    def show_buttons(self, buttons: list[tuple[str, str]]) -> None:
        self._clear(self.left_slot)
        self._clear(self.center_slot)
        self._clear(self.right_slot)
        self._timer.stop()
        self.time_label.setParent(None)
        for cmd, label in buttons:
            button = QPushButton(label)
            button.setStyleSheet(
                "background: palette(button); color: palette(button-text); "
                "border-radius: 8px; min-width: 60px; padding: 6px 18px; "
                "font-weight: 600;"
            )
            button.clicked.connect(lambda _, c=cmd: self._emit(c))
            self.center_slot.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)

    # review flow ##########################################################

    def review_static(
        self,
        edit_label: str,
        edit_tip: str,
        more_label: str,
        more_tip: str,
        initial_seconds: int,
    ) -> None:
        self._clear(self.left_slot)
        self._clear(self.right_slot)
        edit = QPushButton(edit_label)
        edit.setToolTip(edit_tip)
        edit.setStyleSheet(
            "background: palette(button); color: palette(button-text); "
            "border-radius: 8px; padding: 6px 18px; font-weight: 600;"
        )
        edit.clicked.connect(lambda: self._emit("edit"))
        self.left_slot.addWidget(edit)

        more = QPushButton(f"{more_label} ▾")
        more.setToolTip(more_tip)
        more.setStyleSheet(
            "background: palette(button); color: palette(button-text); "
            "border-radius: 8px; padding: 6px 18px; font-weight: 600;"
        )
        more.clicked.connect(lambda: self._emit("more"))
        self.right_slot.addWidget(more)
        self.right_slot.addWidget(self.time_label)
        self._seconds = initial_seconds
        self._max_time = 0
        self._render_time()

    def _render_time(self) -> None:
        if self._max_time and self._seconds >= self._max_time:
            self.time_label.setStyleSheet(
                "#timeLabel { font-size: 12px; color: #e7635a; }"
            )
        minutes, seconds = divmod(max(self._seconds, 0), 60)
        self.time_label.setText(f"{minutes}:{seconds:02d}")

    def _tick(self) -> None:
        self._seconds += 1
        self._render_time()

    def review_show_answer_button(
        self,
        label: str,
        tip: str,
        counts_html: str,
        max_time: float,
    ) -> None:
        self._clear(self.center_slot)
        wrapper = _ChipButton(label, counts_html, 0, lambda _: self._emit("ans"))
        self.center_slot.addStretch(1)
        self.center_slot.addWidget(wrapper)
        self.center_slot.addStretch(1)
        if max_time and self.mw.col.conf.get("stopTimerOnAnswer", False) is False:
            self._max_time = int(max_time)
        else:
            self._max_time = int(max_time) if max_time else 0
        self._seconds = 0
        self._timer.start()
        self._render_time()

    def review_show_counts(self, counts_html: str) -> None:
        self._clear(self.center_slot)
        label = QLabel(counts_html)
        label.setObjectName("countsLabel")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.center_slot.addStretch(1)
        self.center_slot.addWidget(label)
        self.center_slot.addStretch(1)

    def review_show_eases(self, buttons: list[tuple[int, str, str, bool]]) -> None:
        """buttons: (ease, label, interval text, is_default)."""
        self._clear(self.center_slot)
        self.center_slot.addStretch(1)
        for ease, label, interval, is_default in buttons:
            text = f"{label}\n{interval}" if interval else label
            widget = _ChipButton(
                text,
                "",
                ease,
                lambda e: self._emit(f"ease{e}"),
            )
            if is_default:
                font = widget.button.font()
                font.setBold(True)
                widget.button.setFont(font)
            self.center_slot.addWidget(widget)
        self.center_slot.addStretch(1)

    def stop_timer(self) -> None:
        self._timer.stop()

    def focused_ease(self) -> int | None:
        widget = QApplication.focusWidget()
        while widget is not None and not isinstance(widget, _ChipButton):
            widget = widget.parentWidget()
        if isinstance(widget, _ChipButton):
            return widget.button.property("ease")
        return None
