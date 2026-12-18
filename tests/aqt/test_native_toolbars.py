# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Anki Plus fork
#
# 桌面端 native 化改造（desktop-rewrite）的离屏测试模板。
#
# 覆盖范围（对应 docs/desktop-rewrite/TASKS.md）：
#   T4  NativeTopBar（顶栏）
#   T5  NativeBottomBar（底栏）
#   T6  NativeDeckBrowser（牌组树）—— 需要 Anki 测试 collection/后端，
#        在没有后端的纯离屏环境下自动跳过，在 `just test-py` 下真实跑。
#
# 运行方式（与仓库其余 aqt 测试一致）：
#   先构建生成物（buildinfo / _aqt / forms 等），再跑 pytest：
#       just build
#       just test-py -k native_toolbars
#   或单文件：
#       QT_QPA_PLATFORM=offscreen python -m pytest tests/aqt/test_native_toolbars.py
#
# 设计要点：native 组件只替换"外壳"，交互语义必须与原 HTML 版一致
# （复用同样的 link_handler / pycmd 字符串）。本测试重点验证：
#   - 构造、render 不崩；
#   - 点击正确分派到原 handler（deck/add/browse/stats/sync、edit/more/ans/easeN）；
#   - 顶/底栏四种状态（static / show-answer / counts / eases）视觉结构正确；
#   - 计时器、默认按钮加粗、间隔药丸、隐藏逻辑行为等价。

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt6")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from aqt.toolbar_native import (  # noqa: E402
    NativeBottomBar,
    NativeTopBar,
    _ChipButton,
)


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


# --------------------------------------------------------------------------
# Fakes
# --------------------------------------------------------------------------


class _FakeToolbar:
    """Stand-in for aqt.toolbar.Toolbar, returns the link/tray data the
    NativeTopBar.render() expects, and records link_handler calls."""

    def __init__(self) -> None:
        self.links = [
            ("decks", "牌组", "Decks"),
            ("add", "添加", "Add"),
            ("browse", "浏览", "Browse"),
            ("stats", "统计", "Stats"),
            ("sync", "同步", "Sync"),
        ]
        self.calls: list[str] = []

    def native_links(self):
        return list(self.links)

    def left_tray_html(self) -> str:
        return "<left-tray>"

    def right_tray_html(self) -> str:
        return "<right-tray>"

    def _linkHandler(self, cmd: str) -> None:  # noqa: N802
        self.calls.append(cmd)


class _FakeMwTop:
    """Minimal mw for NativeTopBar: no real collection needed."""

    def __init__(self) -> None:
        self.state = "deckBrowser"
        self.media_syncer = SimpleNamespace(is_syncing=lambda: False)
        self.pm = SimpleNamespace(
            hide_top_bar=lambda: True,
            top_bar_hide_mode=lambda: None,
        )
        self.windowState = lambda: Qt.WindowState.WindowNoState
        self.toolbar = SimpleNamespace(set_sync_status=lambda *a, **k: None)


class _FakeMwBottom:
    """Minimal mw for NativeBottomBar: only needs col.conf for the
    stopTimerOnAnswer branch inside review_show_answer_button."""

    def __init__(self) -> None:
        self.col = SimpleNamespace(conf={})


# --------------------------------------------------------------------------
# T4 · NativeTopBar
# --------------------------------------------------------------------------


def test_top_bar_renders_all_links(qapp: QApplication) -> None:
    mw = _FakeMwTop()
    tb = _FakeToolbar()
    bar = NativeTopBar(mw)
    bar.render(tb)

    # one button per link, in order
    assert bar.center_layout.count() == len(tb.links)
    labels = [
        bar.center_layout.itemAt(i).widget().text() for i in range(len(tb.links))
    ]
    assert labels == [lbl for _cmd, lbl, _tip in tb.links]

    # sync button is captured for the spinner
    assert bar.sync_button is not None
    assert bar.sync_button.text() == "同步"

    # tray labels carry the html from the toolbar
    assert bar.left_tray.text() == "<left-tray>"
    assert bar.right_tray.text() == "<right-tray>"
    bar.close()


def test_top_bar_click_dispatches_to_link_handler(qapp: QApplication) -> None:
    mw = _FakeMwTop()
    tb = _FakeToolbar()
    bar = NativeTopBar(mw)
    bar.render(tb)

    # click "decks" (first button) -> _linkHandler("decks")
    bar.center_layout.itemAt(0).widget().click()
    # click "sync" (last) -> _linkHandler("sync")
    bar.center_layout.itemAt(len(tb.links) - 1).widget().click()

    assert tb.calls == ["decks", "sync"]
    bar.close()


def test_top_bar_sync_spinner_starts_and_stops(qapp: QApplication) -> None:
    mw = _FakeMwTop()
    bar = NativeTopBar(mw)
    bar.render(_FakeToolbar())

    bar.set_sync_active(True)
    assert bar._spin_timer.isActive()
    bar.set_sync_active(False)
    assert not bar._spin_timer.isActive()
    assert bar._spin_angle == 0
    bar.close()


def test_top_bar_hide_if_allowed_noop_outside_review(qapp: QApplication) -> None:
    mw = _FakeMwTop()
    mw.state = "deckBrowser"
    bar = NativeTopBar(mw)
    bar.render(_FakeToolbar())

    bar.show()
    bar.hide_if_allowed()  # state != review -> must not hide
    assert not bar.isHidden()
    bar.close()


def test_top_bar_hide_if_allowed_hides_in_review(qapp: QApplication) -> None:
    mw = _FakeMwTop()
    mw.state = "review"
    # top_bar_hide_mode returns something other than FULLSCREEN -> actually hide
    mw.pm.top_bar_hide_mode = lambda: "not-fullscreen"
    bar = NativeTopBar(mw)
    bar.render(_FakeToolbar())

    bar.show()
    bar.hide_if_allowed()
    assert bar.isHidden()
    bar.close()


# --------------------------------------------------------------------------
# T5 · NativeBottomBar
# --------------------------------------------------------------------------


def test_bottom_bar_review_static(qapp: QApplication) -> None:
    mw = _FakeMwBottom()
    calls: list[str] = []
    bar = NativeBottomBar(mw)
    bar.set_link_handler(lambda c: calls.append(c))

    bar.review_static("编辑", "编辑提示", "更多", "更多提示", 5)

    edit_btn = bar.left_slot.itemAt(0).widget()
    assert edit_btn.text() == "编辑"
    more_btn = bar.right_slot.itemAt(0).widget()
    assert "更多" in more_btn.text()
    # time label formatted mm:ss, 5s -> 0:05
    assert bar.time_label.text() == "0:05"

    edit_btn.click()
    assert calls == ["edit"]
    bar.close()


def test_bottom_bar_show_buttons_row(qapp: QApplication) -> None:
    mw = _FakeMwBottom()
    calls: list[str] = []
    bar = NativeBottomBar(mw)
    bar.set_link_handler(lambda c: calls.append(c))

    bar.show_buttons([("cmdA", "A 按钮"), ("cmdB", "B 按钮")])
    assert bar.center_slot.count() == 2

    bar.center_slot.itemAt(0).widget().click()
    assert calls == ["cmdA"]
    bar.close()


def test_bottom_bar_show_answer_starts_timer(qapp: QApplication) -> None:
    mw = _FakeMwBottom()
    bar = NativeBottomBar(mw)
    bar.review_show_answer_button("显示答案", "提示", "<b>1</b> / 2", 0.0)

    chip = bar.center_slot.itemAt(1).widget()
    assert isinstance(chip, _ChipButton)
    assert chip.button.text() == "显示答案"
    assert bar._timer.isActive()

    bar.stop_timer()
    assert not bar._timer.isActive()
    bar.close()


def test_bottom_bar_show_counts(qapp: QApplication) -> None:
    mw = _FakeMwBottom()
    bar = NativeBottomBar(mw)
    bar.review_show_counts("<html>12 / 3 / 4</html>")

    label = bar.center_slot.itemAt(1).widget()
    assert label.text() == "<html>12 / 3 / 4</html>"
    bar.close()


def test_bottom_bar_show_eases_marks_default_bold(qapp: QApplication) -> None:
    mw = _FakeMwBottom()
    bar = NativeBottomBar(mw)
    eases = [
        (1, "再次", "1.0 分", False),
        (2, "良好", "2.0 分", True),
        (3, "简单", "3.0 分", False),
        (4, "生疏", "4.0 分", False),
    ]
    bar.review_show_eases(eases)

    chips = [bar.center_slot.itemAt(i).widget() for i in range(1, 5)]
    assert all(isinstance(c, _ChipButton) for c in chips)
    # ease 2 is the default -> its button is bold
    assert chips[1].button.font().bold() is True
    assert chips[0].button.font().bold() is False
    bar.close()


def test_bottom_bar_focused_ease(qapp: QApplication) -> None:
    import aqt.toolbar_native as dn

    mw = _FakeMwBottom()
    bar = NativeBottomBar(mw)
    eases = [
        (1, "再次", "1.0 分", False),
        (2, "良好", "2.0 分", False),
    ]
    bar.review_show_eases(eases)
    chip = bar.center_slot.itemAt(1).widget()  # _ChipButton, ease 1

    # offscreen QApplication doesn't register real focus, so drive the
    # focus-walk logic directly: focusWidget returns the inner QPushButton,
    # focused_ease must climb to the owning _ChipButton and read its ease.
    orig = dn.QApplication.focusWidget
    dn.QApplication.focusWidget = staticmethod(lambda: chip.button)
    try:
        assert bar.focused_ease() == 1
    finally:
        dn.QApplication.focusWidget = orig
    bar.close()


# --------------------------------------------------------------------------
# T6 · NativeDeckBrowser（需要 Anki 测试 collection / 后端）
# --------------------------------------------------------------------------


def test_deck_browser_renders_tree_and_selects(qapp: QApplication) -> None:
    # deckbrowser_native imports aqt.deckbrowser, whose module body eagerly
    # evaluates tr.* (DeckBrowser.drawLinks) and thus needs a live backend.
    # Under `just test-py` the test profile provides it; otherwise skip.
    try:
        from aqt.deckbrowser import RenderData
        from aqt.deckbrowser_native import NativeDeckBrowser
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"需要 Anki 测试 collection/后端: {exc}")

    root = SimpleNamespace(
        name="root",
        new_count=0,
        learn_count=0,
        review_count=0,
        deck_id=0,
        filtered=False,
        collapsed=False,
        children=[
            SimpleNamespace(
                name="默认",
                new_count=5,
                learn_count=2,
                review_count=10,
                deck_id=1,
                filtered=False,
                collapsed=False,
                children=[
                    SimpleNamespace(
                        name="子牌组",
                        new_count=0,
                        learn_count=0,
                        review_count=3,
                        deck_id=2,
                        filtered=False,
                        collapsed=False,
                        children=[],
                    )
                ],
            ),
            SimpleNamespace(
                name="筛选牌组",
                new_count=0,
                learn_count=0,
                review_count=0,
                deck_id=3,
                filtered=True,
                collapsed=False,
                children=[],
            ),
        ],
    )
    data = RenderData(tree=root, current_deck_id=1, deck_sizes={1: 1234, 2: 56, 3: 0})

    browser = SimpleNamespace(
        calls=[],
        _select_deck=lambda did: browser.calls.append(("select", did)),
        set_current_deck=lambda did: browser.calls.append(("current", did)),
        set_deck_collapsed=lambda did, c: browser.calls.append(("collapse", did, c)),
        _showOptions=lambda did: browser.calls.append(("options", did)),
        _handle_drag_and_drop=lambda s, t: browser.calls.append(("drop", s, t)),
    )

    widget = NativeDeckBrowser(qapp)
    widget.browser = browser
    widget.update_contents(data)

    # root has two top-level decks
    assert widget.tree.topLevelItemCount() == 2
    # current deck (did=1) is bolded
    top0 = widget.tree.topLevelItem(0)
    assert top0.font(0).bold() is True
    # filtered deck rendered italic
    top1 = widget.tree.topLevelItem(1)
    assert top1.font(0).italic() is True

    # normal click opens the deck
    widget._on_click(top0, 0)
    assert ("current", 1) in browser.calls

    # shift-click only selects
    browser.calls.clear()
    qapp.setOverrideCursor(Qt.CursorShape.ArrowCursor)
    from PyQt6.QtCore import QCoreApplication

    QCoreApplication.processEvents()
    # emulate shift held via keyboardModifiers is hard offscreen; assert the
    # branch directly by calling with a monkeypatched modifier
    import aqt.deckbrowser_native as dn

    orig = dn.QApplication.keyboardModifiers
    dn.QApplication.keyboardModifiers = staticmethod(lambda: Qt.KeyboardModifier.ShiftModifier)
    try:
        widget._on_click(top1, 0)
    finally:
        dn.QApplication.keyboardModifiers = orig
    assert ("select", 3) in browser.calls
    assert ("current", 3) not in browser.calls
    widget.close()
