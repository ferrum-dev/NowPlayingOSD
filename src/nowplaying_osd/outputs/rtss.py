# -*- coding: utf-8 -*-
"""Output through RivaTuner Statistics Server shared memory (RTSSSharedMemoryV2).

Structures checked against SDK\\Include\\RTSSSharedMemory.h and
SDK\\Samples\\SharedMemory\\RTSSSharedMemorySample (UpdateOSD / ReleaseOSD):

  RTSS_SHARED_MEMORY (v2.x)
    +0  dwSignature 'RTSS'   +4  dwVersion (major<<16 | minor)
    +8  dwAppEntrySize      +12 dwAppArrOffset   +16 dwAppArrSize
    +20 dwOSDEntrySize      +24 dwOSDArrOffset   +28 dwOSDArrSize
    +32 dwOSDFrame          +36 dwBusy (v2.14+, bit 0: memory is busy)
  RTSS_SHARED_MEMORY_OSD_ENTRY (stride: dwOSDEntrySize)
    +0   szOSD[256]
    +256 szOSDOwner[256]
    +512 szOSDEx[4096]   (v2.7+)
    then buffer[262144] (v2.12+), szOSDEx2[32768] (v2.20+), not used.

Slot 0 is reserved for the main client (MSI Afterburner), so we start from 1.
The global RTSS profile stays unchanged: position is set by tags in the string itself.
"""
import logging
import re
import struct
import time
from dataclasses import dataclass

from .. import win32
from .base import Output, OutputStatus

log = logging.getLogger(__name__)

SHARED_MEMORY_NAME = "RTSSSharedMemoryV2"
SIGNATURE = 0x52545353  # 'RTSS'
DEAD_SIGNATURE = 0xDEAD

V2_0 = 0x00020000
V2_OSDEX = 0x00020007     # szOSDEx[4096]
V2_TAGS = 0x0002000B      # formatting tags <P> <C> <S> <A>
V2_BUSY = 0x0002000E      # dwBusy
V2_OSDEX2 = 0x00020014    # szOSDEx2[32768] (used by OverlayEditor)

HEADER_FMT = "<9I"
HEADER_SIZE = struct.calcsize(HEADER_FMT)  # 36
OFF_FRAME = 32
OFF_BUSY = 36

OSD_TEXT = 0
OSD_OWNER = 256
OSD_OWNER_SIZE = 256
OSD_EX = 512
OSD_TEXT_SIZE = 256
OSD_EX_SIZE = 4096
OSD_EX2 = 512 + 4096 + 262144
OSD_EX2_SIZE = 32768

DEFAULT_OWNER = b"NowPlayingOSD"


@dataclass(frozen=True)
class Header:
    signature: int
    version: int
    osd_entry_size: int
    osd_arr_offset: int
    osd_arr_size: int
    frame: int

    @classmethod
    def parse(cls, data):
        (sig, ver, _app_size, _app_off, _app_cnt,
         entry_size, arr_off, arr_cnt, frame) = struct.unpack_from(HEADER_FMT, data, 0)
        return cls(sig, ver, entry_size, arr_off, arr_cnt, frame)

    @property
    def valid(self):
        return self.signature == SIGNATURE and self.version >= V2_0

    @property
    def extended(self):
        return self.version >= V2_OSDEX

    @property
    def supports_tags(self):
        return self.version >= V2_TAGS

    @property
    def supports_busy(self):
        return self.version >= V2_BUSY

    @property
    def max_text(self):
        return (OSD_EX_SIZE if self.extended else OSD_TEXT_SIZE) - 1

    def entry_offset(self, index):
        return self.osd_arr_offset + index * self.osd_entry_size

    def version_str(self):
        return "%d.%d" % (self.version >> 16, self.version & 0xFFFF)

    def invalid_status(self):
        """Why the memory can't be used: RTSS gone (zeroed or dead signature) or an old RTSS."""
        if self.signature in (0, DEAD_SIGNATURE):
            return OutputStatus.NOT_RUNNING
        return OutputStatus.BAD_VERSION


def _owner_at(view, hdr, index):
    raw = view.read(hdr.entry_offset(index) + OSD_OWNER, OSD_OWNER_SIZE)
    return raw.split(b"\0", 1)[0]


def find_slot(view, hdr, owner):
    """Index of our own slot or None."""
    for i in range(1, hdr.osd_arr_size):
        if _owner_at(view, hdr, i) == owner:
            return i
    return None


def find_free_slot(view, hdr):
    for i in range(1, hdr.osd_arr_size):
        if not _owner_at(view, hdr, i):
            return i
    return None


_LAYER_RE = re.compile(rb"<L(\d+)>")


@dataclass(frozen=True)
class ForeignInfo:
    """What other apps write to RTSS."""
    max_layer: int = -1  # highest <Ln> layer number


def foreign_info(view, hdr, owner):
    """Parses the text of other clients' slots.

    RTSS joins the text of all slots into one hypertext. If we take a layer number
    already in use (for example, by an OverlayEditor preset), our text lands in that
    layer with its size and background and disappears. So we take the next free one.
    """
    top = -1
    for i in range(hdr.osd_arr_size):
        name = _owner_at(view, hdr, i)
        if not name or name == owner:
            continue
        base = hdr.entry_offset(i)
        parts = [view.read(base + OSD_TEXT, OSD_TEXT_SIZE)]
        if hdr.extended:
            parts.append(view.read(base + OSD_EX, OSD_EX_SIZE))
        if hdr.version >= V2_OSDEX2 and hdr.osd_entry_size >= OSD_EX2 + OSD_EX2_SIZE:
            parts.append(view.read(base + OSD_EX2, OSD_EX2_SIZE))
        for raw in parts:
            text = raw.split(b"\0", 1)[0]
            for m in _LAYER_RE.finditer(text):
                top = max(top, int(m.group(1)))
    return ForeignInfo(top)


APP_PID = 0
APP_FLAGS = 4 + 260  # dwProcessID, szName[MAX_PATH], dwFlags
APPFLAG_API_MASK = 0x0000FFFF  # OpenGL, D3D9 … D3D12, Vulkan


def app_3d_pids(view):
    """PIDs of processes RTSS attached to and found a 3D API in (read only)."""
    sig, ver, entry_size, arr_off, arr_size = struct.unpack("<5I", view.read(0, 20))
    if sig != SIGNATURE or ver < V2_0 or entry_size < APP_FLAGS + 4:
        return frozenset()
    pids = set()
    for i in range(arr_size):
        base = arr_off + i * entry_size
        pid, = struct.unpack("<I", view.read(base + APP_PID, 4))
        if pid:
            flags, = struct.unpack("<I", view.read(base + APP_FLAGS, 4))
            if flags & APPFLAG_API_MASK:
                pids.add(pid)
    return frozenset(pids)


def read_3d_pids():
    try:
        with win32.Mapping(SHARED_MEMORY_NAME, win32.FILE_MAP_READ) as view:
            return app_3d_pids(view)
    except win32.MappingError:
        return frozenset()


def _bump_frame(view):
    frame = struct.unpack("<I", view.read(OFF_FRAME, 4))[0]
    view.write(OFF_FRAME, struct.pack("<I", (frame + 1) & 0xFFFFFFFF))


class _BusyLock:
    """Bit 0 of dwBusy: "writing to memory". The SDK sample uses _interlockedbittestandset;
    Python has no atomic operation, so: if the bit is already set, don't write (BUSY),
    otherwise set it, write and always reset to 0 (like pMem->dwBusy = 0 in the sample)."""

    def __init__(self, view, hdr):
        self.view = view
        self.enabled = hdr.supports_busy
        self.acquired = False

    def __enter__(self):
        if not self.enabled:
            self.acquired = True
            return True
        busy = struct.unpack("<i", self.view.read(OFF_BUSY, 4))[0]
        if busy & 1:
            return False
        self.view.write(OFF_BUSY, struct.pack("<i", busy | 1))
        self.acquired = True
        return True

    def __exit__(self, *exc):
        if self.enabled and self.acquired:
            self.view.write(OFF_BUSY, struct.pack("<i", 0))


def write_osd(view, owner, data):
    """Writes data bytes to our slot (taking a free one if needed).

    Returns OutputStatus. data is already ANSI, without a trailing zero.
    """
    hdr = Header.parse(view.read(0, HEADER_SIZE))
    if not hdr.valid:
        return hdr.invalid_status()
    with _BusyLock(view, hdr) as ok:
        if not ok:
            return OutputStatus.BUSY
        slot = find_slot(view, hdr, owner)
        if slot is None:
            slot = find_free_slot(view, hdr)
            if slot is None:
                return OutputStatus.NO_SLOT
            view.write(hdr.entry_offset(slot) + OSD_OWNER, owner + b"\0")
        base = hdr.entry_offset(slot)
        data = data[:hdr.max_text] + b"\0"
        view.write(base + (OSD_EX if hdr.extended else OSD_TEXT), data)
        _bump_frame(view)
    return OutputStatus.OK


def release_osd(view, owner):
    """Releases our slots: zeroes the whole entry (like ReleaseOSD in the sample)."""
    hdr = Header.parse(view.read(0, HEADER_SIZE))
    if not hdr.valid:
        return False
    released = False
    for i in range(1, hdr.osd_arr_size):
        if _owner_at(view, hdr, i) == owner:
            view.fill(hdr.entry_offset(i), hdr.osd_entry_size)
            released = True
    if released:
        _bump_frame(view)
    return released


def escape_text(text):
    """Removes from user text what RTSS would take for tags/tabs."""
    return (text.replace("<", "‹").replace(">", "›")
            .replace("\t", " ").replace("\r", ""))


class RtssOutput(Output):
    name = "rtss"

    def __init__(self, encoder, owner=DEFAULT_OWNER, tag_builder=None):
        """encoder — AnsiEncoder;
        tag_builder(layout, target, header, layer, text) → str with tags."""
        self.encoder = encoder
        self.owner = owner
        self.tag_builder = tag_builder
        self.version = None
        self._last = None

    def _open(self):
        return win32.Mapping(SHARED_MEMORY_NAME, win32.FILE_MAP_ALL_ACCESS)

    def _status_from_error(self, e):
        if e.errno == win32.ERROR_ACCESS_DENIED:
            return OutputStatus.ACCESS_DENIED
        return OutputStatus.NOT_RUNNING

    def build(self, text, layout, target, hdr, info=ForeignInfo()):
        text = escape_text(text)
        data = self.encoder.encode(text)
        tags = ""
        if self.tag_builder and hdr.supports_tags:
            # the layer size (<E>) counts characters: those RTSS gets, not the original ones
            # (translit makes one Cyrillic letter up to four: щ → shch)
            tags = self.tag_builder(layout, target, hdr, info.max_layer + 1,
                                    self.encoder.decode(data))
        return tags.encode("ascii") + data

    def show(self, text, layout, target):
        try:
            with self._open() as view:
                hdr = Header.parse(view.read(0, HEADER_SIZE))
                if not hdr.valid:
                    return hdr.invalid_status()
                self.version = hdr.version_str()
                info = foreign_info(view, hdr, self.owner)
                data = self.build(text, layout, target, hdr, info)
                for _attempt in range(5):
                    status = write_osd(view, self.owner, data)
                    if status != OutputStatus.BUSY:
                        break
                    time.sleep(0.004)
                if status == OutputStatus.OK and data != self._last:
                    log.debug("RTSS %s ← %r", self.version, data)
                    self._last = data
                return status
        except win32.MappingError as e:
            self._last = None
            return self._status_from_error(e)

    def write_raw(self, data):
        """Writes ready hypertext bytes (--test-tags mode)."""
        try:
            with self._open() as view:
                return write_osd(view, self.owner, data)
        except win32.MappingError as e:
            return self._status_from_error(e)

    def hide(self):
        self._last = None
        try:
            with self._open() as view:
                release_osd(view, self.owner)
        except win32.MappingError:
            pass


__all__ = ["RtssOutput", "Header", "ForeignInfo", "write_osd", "release_osd", "find_slot",
           "foreign_info", "escape_text"]
