# -*- coding: utf-8 -*-
import pytest

from nowplaying_osd import hotkeys, layout as L
from nowplaying_osd.config import Layout, Offset

AREA = (0, 0, 1920, 1080)
SIZE = (300, 60)


@pytest.mark.parametrize("pos,expected", [
    ("top-right", (1920 - 300 - 20, 10)),
    ("top-left", (20, 10)),
    ("top-center", ((1920 - 300) // 2 + 20, 10)),
    ("bottom-right", (1920 - 300 - 20, 1080 - 60 - 10)),
    ("bottom-left", (20, 1080 - 60 - 10)),
    ("center-left", (20, (1080 - 60) // 2 + 10)),
    ("center-right", (1920 - 300 - 20, (1080 - 60) // 2 + 10)),
])
def test_window_origin_presets(pos, expected):
    lay = Layout(position=pos, offset_x=Offset(20), offset_y=Offset(10))
    assert L.window_origin(lay, AREA, SIZE) == expected


def test_window_origin_percent_and_second_monitor():
    lay = Layout(position="top-right", offset_x=Offset(5, True), offset_y=Offset(10, True))
    area = (1920, -200, 1920 + 2560, -200 + 1440)
    assert L.window_origin(lay, area, SIZE) == (1920 + 2560 - 300 - 128, -200 + 144)


def test_window_origin_custom():
    assert L.window_origin(Layout(position="custom", x=100, y=50), (10, 20, 500, 500),
                           SIZE) == (110, 70)


@pytest.mark.parametrize("pos", ["top-right", "bottom-left", "bottom-center", "center-right",
                                 "custom"])
def test_layout_from_window_roundtrip(pos):
    lay = Layout(position=pos, offset_x=Offset(37), offset_y=Offset(12), x=5, y=6)
    origin = L.window_origin(lay, AREA, SIZE)
    back = L.layout_from_window(lay, AREA, origin, SIZE)
    assert L.window_origin(back, AREA, SIZE) == origin
    assert back.position == pos


def test_rtss_tags_sticky():
    assert L.rtss_position_tags(Layout(position="top-right")) == "<P2><L0>"
    assert L.rtss_position_tags(Layout(position="bottom-left")) == "<P6><L0>"
    assert L.rtss_position_tags(Layout(position="bottom-center")) == "<P7><L0>"
    tags = L.rtss_position_tags(Layout(position="top-right", offset_x=Offset(20),
                                       offset_y=Offset(10)))
    assert tags == "<P2><L0><E=-5,-3><M=0,10,20,0>"
    tags = L.rtss_position_tags(Layout(position="bottom-left", offset_x=Offset(5, True),
                                       offset_y=Offset(2)), client_size=(1000, 800),
                                layer=44, text="Song title\nAlbum")
    assert tags == "<P6><L44><E=-21,-4><M=50,0,0,2>"


def test_rtss_extent_matches_tested_variant():
    # variant F from the in-game test: <E=-40,-3><M=0,40,80,0> worked
    w, h = (int(v) for v in L.rtss_extent("x" * 20, 80, 40)[4:-1].replace("-", "").split(","))
    assert w >= 20 + 80 // 8 and h >= 1 + 40 // 16


def test_rtss_tags_percent_without_size_ignored():
    assert L.rtss_position_tags(Layout(offset_x=Offset(5, True))) == "<P2><L0>"


def test_rtss_tags_custom():
    assert L.rtss_position_tags(Layout(position="custom", x=40, y=-3)) == "<P=40,0><L0>"
    assert L.rtss_position_tags(Layout(position="custom", x=5, y=6), layer=44) == "<P=5,6><L44>"


def test_style_tags():
    assert L.rtss_style_tags("FFA0A0", 0) == "<C=FFA0A0>"
    assert L.rtss_style_tags("", 0) == ""


def test_move_respects_anchor():
    tr = Layout(position="top-right", offset_x=Offset(20), offset_y=Offset(10))
    moved = L.move(tr, dx=10, dy=10)  # right and down
    assert (moved.offset_x.value, moved.offset_y.value) == (10, 20)
    bl = Layout(position="bottom-left", offset_x=Offset(20), offset_y=Offset(10))
    moved = L.move(bl, dx=10, dy=10)
    assert (moved.offset_x.value, moved.offset_y.value) == (30, 0)
    pct = L.move(Layout(offset_y=Offset(5, True)), dx=0, dy=10, step=10)
    assert pct.offset_y == Offset(5.5, True)
    c = L.move(Layout(position="custom", x=5, y=5), dx=-10, dy=0)
    assert (c.x, c.y) == (-5, 5)


def test_next_corner_cycle():
    lay = Layout(position="top-right")
    seen = []
    for _ in range(4):
        lay = L.next_corner(lay)
        seen.append(lay.position)
    assert seen == ["bottom-right", "bottom-left", "top-left", "top-right"]
    assert L.next_corner(Layout(position="custom")).position == "top-right"


def test_hotkey_parse():
    assert hotkeys.parse("Ctrl+Alt+Up") == (hotkeys.MOD_CONTROL | hotkeys.MOD_ALT, 0x26)
    assert hotkeys.parse("ctrl + shift + h") == (hotkeys.MOD_CONTROL | hotkeys.MOD_SHIFT,
                                                 ord("H"))
    assert hotkeys.parse("Alt+F10") == (hotkeys.MOD_ALT, 0x79)
    assert hotkeys.parse("Ctrl+Alt+PageDown")[1] == 0x22
    assert hotkeys.parse("") is None
    for bad in ("Up", "Ctrl+", "Hyper+X", "Ctrl+Alt+Foo"):
        with pytest.raises(hotkeys.HotkeyError):
            hotkeys.parse(bad)


def test_default_hotkeys_parse():
    from nowplaying_osd.config import parse
    for text in parse("").hotkeys.values():
        assert hotkeys.parse(text)


def test_window_origin_stays_on_screen():
    off = Layout(position="top-right", offset_x=Offset(-10), offset_y=Offset(-5))
    assert L.window_origin(off, AREA, SIZE) == (1920 - 300, 0)
    far = Layout(position="custom", x=5000, y=-50)
    assert L.window_origin(far, AREA, SIZE) == (1920 - 300, 0)


def test_game_detection_rules():
    from nowplaying_osd.game_detect import covers, looks_like_game
    mon = (0, 0, 2560, 1600)
    assert covers((0, 0, 2560, 1600), mon)
    assert not covers((0, 45, 2560, 1550), mon)  # maximized window: title bar and taskbar
    assert not covers((100, 100, 1500, 900), mon)
    assert looks_like_game("game.exe", fullscreen=True, rtss_3d=False)
    assert looks_like_game("game.exe", fullscreen=False, rtss_3d=True)
    assert not looks_like_game("game.exe", fullscreen=False, rtss_3d=False)
    assert not looks_like_game("chrome.exe", fullscreen=True, rtss_3d=True)
    assert not looks_like_game("anki.exe", fullscreen=True, rtss_3d=False)
    assert not looks_like_game("", fullscreen=True, rtss_3d=True)
    assert looks_like_game("tool.exe", fullscreen=False, rtss_3d=False, known={"tool.exe"})


def test_hotkey_bindings_report_unknown_actions_and_bad_keys():
    bindings, errors = hotkeys.prepare({"move_up": "Ctrl+Alt+Up", "move_upp": "Ctrl+Alt+U",
                                        "toggle": "H", "drag_mode": ""})
    assert [b[0] for b in bindings] == ["move_up"]
    assert len(errors) == 2
    assert any("move_upp: unknown action" in e for e in errors)
    assert any(e.startswith("[hotkeys] toggle:") for e in errors)


def test_hotkey_bindings_norepeat_only_for_one_shot_actions():
    bindings, errors = hotkeys.prepare({"move_left": "Ctrl+Alt+Left", "toggle": "Ctrl+Alt+H"})
    mods = {action: m for action, m, _vk, _text in bindings}
    assert not errors
    assert not mods["move_left"] & hotkeys.MOD_NOREPEAT
    assert mods["toggle"] & hotkeys.MOD_NOREPEAT


def test_default_hotkeys_name_known_actions():
    from nowplaying_osd.config import parse
    _bindings, errors = hotkeys.prepare(parse("").hotkeys)
    assert errors == []
