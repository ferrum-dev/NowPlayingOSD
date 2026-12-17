# -*- coding: utf-8 -*-
"""Overlay position calculation for both output modes.

RTSS: the global OSD position in RTSS profiles stays untouched (or MSI Afterburner breaks),
our own string is positioned with RTSS hypertext tags:
  <Pn><Lk>   : "sticky" layer k at position n of a 3×3 grid, independent of the OSD origin
               (0 top-left, 1 top-center, 2 top-right, 3/5 center left/right,
                6 bottom-left, 7 bottom-center, 8 bottom-right);
  <E=-w,-h>  : layer size in characters; without it margins clip the text;
  <M=l,t,r,b> : layer margins in zoomed pixels, used for the offset from the edge;
  <P=x,y><Lk> : absolute position in zoomed pixels from the top-left corner (custom).
Syntax taken from the SDK (RTSSSharedMemorySample) and OverlayEditor format strings.
Window: normal screen coordinates.
"""
import math
from dataclasses import replace

from .config import Layout, Offset

STICKY_INDEX = {
    "top-left": 0, "top-center": 1, "top-right": 2,
    "center-left": 3, "center-right": 5,
    "bottom-left": 6, "bottom-center": 7, "bottom-right": 8,
}
CORNER_CYCLE = ("top-right", "bottom-right", "bottom-left", "top-left")
PERCENT_STEP = 0.5


def anchors(position):
    """('left'|'center'|'right', 'top'|'center'|'bottom') for a preset."""
    if position == "custom":
        return "left", "top"
    vert, _, horiz = position.partition("-")
    return horiz, vert


# ---------- safe window ----------

def window_origin(layout, area, size):
    """Top-left corner of a window of size=(w, h) in area=(l, t, r, b).

    The window always stays fully on the monitor, even if the offset pushes it out."""
    x, y = _window_origin(layout, area, size)
    left, top, right, bottom = area
    w, h = size
    return (max(left, min(x, right - w)), max(top, min(y, bottom - h)))


def _window_origin(layout, area, size):
    left, top, right, bottom = area
    aw, ah = right - left, bottom - top
    w, h = size
    if layout.position == "custom":
        return left + layout.x, top + layout.y
    horiz, vert = anchors(layout.position)
    ox, oy = layout.offset_x.to_px(aw), layout.offset_y.to_px(ah)
    if horiz == "left":
        x = left + ox
    elif horiz == "right":
        x = right - w - ox
    else:
        x = left + (aw - w) // 2 + ox
    if vert == "top":
        y = top + oy
    elif vert == "bottom":
        y = bottom - h - oy
    else:
        y = top + (ah - h) // 2 + oy
    return x, y


def layout_from_window(layout, area, origin, size):
    """The reverse for drag mode: where the window ended up → new offsets.

    The preset is kept (only offsets change, in pixels); custom changes coordinates."""
    left, top, right, bottom = area
    x, y = origin
    w, h = size
    if layout.position == "custom":
        return replace(layout, x=x - left, y=y - top)
    horiz, vert = anchors(layout.position)
    if horiz == "left":
        ox = x - left
    elif horiz == "right":
        ox = right - w - x
    else:
        ox = x - (left + (right - left - w) // 2)
    if vert == "top":
        oy = y - top
    elif vert == "bottom":
        oy = bottom - h - y
    else:
        oy = y - (top + (bottom - top - h) // 2)
    return replace(layout, offset_x=Offset(ox), offset_y=Offset(oy))


# ---------- RTSS ----------

def rtss_extent(text, ox, oy):
    """<E=-w,-h> : layer size in characters/lines (negative numbers mean characters).

    Without an explicit size, <M> margins don't grow the layer and clip the text (tested in a game),
    so the size includes room for the offset. Pixels convert to characters with a low estimate
    (5 px per character, 10 px per line): extra space is empty and harms nothing."""
    lines = text.split("\n") if text else [""]
    w = max(len(ln) for ln in lines) + math.ceil(ox / 5) + 1
    h = len(lines) + math.ceil(oy / 10) + 1
    return "<E=-%d,-%d>" % (w, h)


def rtss_position_tags(layout, client_size=(0, 0), layer=0, text=""):
    """Position tags for RTSS. client_size is the game's client area (for percentages)."""
    cw, ch = client_size
    if layout.position == "custom":
        # own layer, as for the presets: without it the text joins whatever layer another
        # client left open and takes its size and background
        return "<P=%d,%d><L%d>" % (max(0, layout.x), max(0, layout.y), layer)
    horiz, vert = anchors(layout.position)
    tags = "<P%d><L%d>" % (STICKY_INDEX[layout.position], layer)
    ox = layout.offset_x.to_px(cw) if (cw or not layout.offset_x.percent) else 0
    oy = layout.offset_y.to_px(ch) if (ch or not layout.offset_y.percent) else 0
    ox, oy = max(0, ox), max(0, oy)
    if ox or oy:
        ml = ox if horiz == "left" else 0
        mr = ox if horiz == "right" else 0
        mt = oy if vert == "top" else 0
        mb = oy if vert == "bottom" else 0
        if horiz == "center":
            ml = ox
        if vert == "center":
            mt = oy
        tags += rtss_extent(text, ox, oy) + "<M=%d,%d,%d,%d>" % (ml, mt, mr, mb)
    return tags


def rtss_style_tags(color="", size=0):
    tags = ""
    if color:
        tags += "<C=%s>" % color
    if size:
        tags += "<S=%d>" % size
    return tags


# ---------- hotkeys ----------

def _shift(offset, delta_px, step_px):
    if offset.percent:
        return Offset(round(offset.value + PERCENT_STEP * (delta_px / step_px), 2), True)
    return Offset(offset.value + delta_px)


def move(layout, dx, dy, step=10):
    """On-screen nudge: dx > 0 is right, dy > 0 is down (in pixels, multiples of step)."""
    if layout.position == "custom":
        return replace(layout, x=layout.x + dx, y=layout.y + dy)
    horiz, vert = anchors(layout.position)
    # for the right/bottom edge the offset grows the opposite way
    sx = -dx if horiz == "right" else dx
    sy = -dy if vert == "bottom" else dy
    return replace(layout, offset_x=_shift(layout.offset_x, sx, step) if dx else layout.offset_x,
                   offset_y=_shift(layout.offset_y, sy, step) if dy else layout.offset_y)


def next_corner(layout):
    pos = layout.position
    if pos in CORNER_CYCLE:
        pos = CORNER_CYCLE[(CORNER_CYCLE.index(pos) + 1) % len(CORNER_CYCLE)]
    else:
        pos = CORNER_CYCLE[0]
    return replace(layout, position=pos)


def with_position(layout, position):
    return replace(layout, position=position)


__all__ = ["Layout", "window_origin", "layout_from_window", "rtss_position_tags",
           "rtss_style_tags", "move", "next_corner", "with_position", "anchors"]
