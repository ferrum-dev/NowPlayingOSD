# -*- coding: utf-8 -*-
"""Parsing and writing RTSSSharedMemoryV2 on fake memory."""
import struct

import pytest

from nowplaying_osd.encoding import AnsiEncoder
from nowplaying_osd.outputs import rtss as R
from nowplaying_osd.outputs.base import OutputStatus
from nowplaying_osd.win32 import BytesView

# Real sizes from RTSSSharedMemory.h: 256+256+4096+262144+32768
ENTRY_SIZE = 256 + 256 + 4096 + 262144 + 32768
SMALL_ENTRY = 512  # v2.0-2.6: only szOSD + szOSDOwner


def make_memory(version=0x00020014, slots=8, entry_size=ENTRY_SIZE, signature=R.SIGNATURE,
                frame=41, busy=0):
    osd_off = 256  # the v2 header is smaller; the offset comes from the field
    app_off = osd_off + slots * entry_size
    buf = bytearray(app_off + 64)
    struct.pack_into("<9I", buf, 0, signature, version, 64, app_off, 1,
                     entry_size, osd_off, slots, frame)
    struct.pack_into("<i", buf, R.OFF_BUSY, busy)
    return buf, osd_off


def owner(buf, osd_off, i, entry_size=ENTRY_SIZE):
    o = osd_off + i * entry_size + R.OSD_OWNER
    return bytes(buf[o:o + 256]).split(b"\0", 1)[0]


def frame(buf):
    return struct.unpack_from("<I", buf, R.OFF_FRAME)[0]


def test_header_offsets_match_sdk():
    assert R.HEADER_SIZE == 36
    assert R.OFF_FRAME == 32 and R.OFF_BUSY == 36
    assert (R.OSD_OWNER, R.OSD_EX) == (256, 512)
    buf, _ = make_memory()
    hdr = R.Header.parse(bytes(buf))
    assert hdr.valid and hdr.extended and hdr.supports_tags and hdr.supports_busy
    assert hdr.osd_entry_size == ENTRY_SIZE
    assert hdr.osd_arr_size == 8
    assert hdr.version_str() == "2.20"


def test_write_uses_slot_1_and_szosdex():
    buf, off = make_memory()
    view = BytesView(buf)
    assert R.write_osd(view, b"NowPlayingOSD", b"Hello\nWorld") == OutputStatus.OK
    assert owner(buf, off, 0) == b""          # slot 0 is for Afterburner
    assert owner(buf, off, 1) == b"NowPlayingOSD"
    ex = off + ENTRY_SIZE + R.OSD_EX
    assert bytes(buf[ex:ex + 12]) == b"Hello\nWorld\0"
    assert frame(buf) == 42
    assert struct.unpack_from("<i", buf, R.OFF_BUSY)[0] == 0  # lock released


def test_reuses_own_slot_and_skips_foreign():
    buf, off = make_memory()
    view = BytesView(buf)
    view.write(off + 1 * ENTRY_SIZE + R.OSD_OWNER, b"Other\0")
    R.write_osd(view, b"Me", b"a")
    assert owner(buf, off, 2) == b"Me"
    R.write_osd(view, b"Me", b"b")
    assert [owner(buf, off, i) for i in range(1, 4)] == [b"Other", b"Me", b""]


def test_old_version_writes_short_text_and_truncates():
    buf, off = make_memory(version=0x00020005, entry_size=SMALL_ENTRY)
    view = BytesView(buf)
    assert R.write_osd(view, b"Me", b"x" * 400) == OutputStatus.OK
    base = off + SMALL_ENTRY
    assert bytes(buf[base:base + 256]) == b"x" * 255 + b"\0"


def test_long_text_truncated_to_4095():
    buf, off = make_memory()
    R.write_osd(BytesView(buf), b"Me", b"y" * 5000)
    ex = off + ENTRY_SIZE + R.OSD_EX
    assert bytes(buf[ex + 4094:ex + 4096]) == b"y\0"


def test_busy_is_respected():
    buf, off = make_memory(busy=1)
    assert R.write_osd(BytesView(buf), b"Me", b"a") == OutputStatus.BUSY
    assert owner(buf, off, 1) == b""
    assert frame(buf) == 41
    assert struct.unpack_from("<i", buf, R.OFF_BUSY)[0] == 1  # someone else's lock stays untouched


def test_busy_ignored_before_v2_14():
    buf, _ = make_memory(version=0x0002000D, busy=1)
    assert R.write_osd(BytesView(buf), b"Me", b"a") == OutputStatus.OK


def test_no_free_slot():
    buf, off = make_memory(slots=3)
    view = BytesView(buf)
    for i in (1, 2):
        view.write(off + i * ENTRY_SIZE + R.OSD_OWNER, b"X%d\0" % i)
    assert R.write_osd(view, b"Me", b"a") == OutputStatus.NO_SLOT


@pytest.mark.parametrize("sig,expected", [(0, OutputStatus.NOT_RUNNING),
                                          (R.DEAD_SIGNATURE, OutputStatus.NOT_RUNNING),
                                          (0x12345678, OutputStatus.BAD_VERSION)])
def test_invalid_signature(sig, expected):
    buf, _ = make_memory(signature=sig)
    assert R.write_osd(BytesView(buf), b"Me", b"a") == expected


@pytest.mark.parametrize("sig,version,expected", [
    (0, 0, OutputStatus.NOT_RUNNING),
    (R.SIGNATURE, 0x00010005, OutputStatus.BAD_VERSION),
])
def test_show_reports_old_rtss(monkeypatch, sig, version, expected):
    """show() must tell an old RTSS from a stopped one, like write_osd."""
    buf, _ = make_memory(signature=sig, version=version)

    class FakeMapping:
        def __enter__(self):
            return BytesView(buf)

        def __exit__(self, *exc):
            pass

    out = R.RtssOutput(AnsiEncoder(acp=1252))
    monkeypatch.setattr(out, "_open", FakeMapping)
    assert out.show("x", None, None) == expected


def test_release_clears_whole_entry():
    buf, off = make_memory()
    view = BytesView(buf)
    R.write_osd(view, b"Me", b"text")
    view.write(off + ENTRY_SIZE + R.OSD_EX + 10000, b"garbage")  # tail in buffer[]
    f = frame(buf)
    assert R.release_osd(view, b"Me")
    start = off + ENTRY_SIZE
    assert not any(buf[start:start + ENTRY_SIZE])
    assert frame(buf) == f + 1
    assert not R.release_osd(view, b"Me")


def test_escape_text():
    assert R.escape_text("a<b>\tc\r") == "a‹b› c"


def test_frame_wraps():
    buf, _ = make_memory(frame=0xFFFFFFFF)
    R.write_osd(BytesView(buf), b"Me", b"a")
    assert frame(buf) == 0


def test_foreign_info_reads_all_text_fields():
    buf, off = make_memory()
    view = BytesView(buf)
    assert R.foreign_info(view, R.Header.parse(bytes(buf)), b"Me").max_layer == -1
    e1 = off + 1 * ENTRY_SIZE
    view.write(e1 + R.OSD_OWNER, b"RTSSOverlayEditor\0")
    view.write(e1 + R.OSD_EX2, b"<P=-1,0><L0>a<P=-37,0><L43>b\0")
    e2 = off + 2 * ENTRY_SIZE
    view.write(e2 + R.OSD_OWNER, b"Other\0")
    view.write(e2 + R.OSD_EX, b"<L7>x\0")
    e3 = off + 3 * ENTRY_SIZE
    view.write(e3 + R.OSD_OWNER, b"Me\0")
    view.write(e3 + R.OSD_EX, b"<L99>mine\0")
    assert R.foreign_info(view, R.Header.parse(bytes(buf)), b"Me").max_layer == 43


def test_foreign_info_and_layer_in_output():
    from nowplaying_osd.config import Layout
    from nowplaying_osd.encoding import AnsiEncoder
    from nowplaying_osd.outputs.base import Target
    buf, off = make_memory()
    view = BytesView(buf)
    hdr = R.Header.parse(bytes(buf))
    assert R.foreign_info(view, hdr, b"Me") == R.ForeignInfo()
    e1 = off + ENTRY_SIZE
    view.write(e1 + R.OSD_OWNER, b"RTSSOverlayEditor\0")
    view.write(e1 + R.OSD_EX2, b"<FNT><S0=190><P=-1,0><L0>x<L43>y\0")
    info = R.foreign_info(view, hdr, b"Me")
    assert info == R.ForeignInfo(43)
    out = R.RtssOutput(AnsiEncoder(acp=1251), owner=b"Me",
                       tag_builder=lambda lay, t, h, layer, text: "<P2><L%d>" % layer)
    assert out.build("Кино <live>", Layout(), Target(), hdr, info) == \
        b"<P2><L44>Kino \x8blive\x9b"
    native = R.RtssOutput(AnsiEncoder(acp=1251, mode="native"), owner=b"Me")
    assert native.build("Кино", Layout(), Target(), hdr, info) == "Кино".encode("cp1251")


def test_layer_size_counts_transliterated_text():
    from nowplaying_osd import layout as L
    from nowplaying_osd.config import Layout, Offset
    from nowplaying_osd.outputs.base import Target
    hdr = R.Header.parse(bytes(make_memory()[0]))
    seen = []

    def tags(layout, target, h, layer, text):
        seen.append(text)
        return L.rtss_position_tags(layout, (1920, 1080), layer, text)

    out = R.RtssOutput(AnsiEncoder(acp=1251), owner=b"Me", tag_builder=tags)
    layout = Layout(position="top-right", offset_x=Offset(0), offset_y=Offset(10))
    data = out.build("Щучья жизнь", layout, Target(), hdr)
    assert seen == ["Shchuchya zhizn"]  # 15 characters on screen, not 11
    assert data == b"<P2><L0>" + L.rtss_extent(seen[0], 0, 10).encode("ascii") + \
        b"<M=0,10,0,0>Shchuchya zhizn"


def test_app_3d_pids():
    buf, _ = make_memory()
    _, _, app_size, app_off, _ = struct.unpack_from("<5I", buf, 0)
    app_size = R.APP_FLAGS + 4 + 64
    app_off = len(buf)
    buf.extend(bytes(app_size * 3))
    struct.pack_into("<5I", buf, 0, R.SIGNATURE, 0x00020014, app_size, app_off, 3)
    struct.pack_into("<I", buf, app_off, 111)                          # D3D11
    struct.pack_into("<I", buf, app_off + R.APP_FLAGS, 0x10007)
    struct.pack_into("<I", buf, app_off + app_size, 222)               # no 3D API
    struct.pack_into("<I", buf, app_off + app_size + R.APP_FLAGS, 0x10000)
    assert R.app_3d_pids(BytesView(buf)) == frozenset({111})
