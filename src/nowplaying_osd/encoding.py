# -*- coding: utf-8 -*-
"""Text → bytes for RTSS.

The RTSS overlay has no Unicode: the string is passed in the system ANSI code page (GetACP()).
Tested in a game (RTSS 7.3.5, Windows with cp1251): RTSS draws no Cyrillic at all, not in cp1251,
UTF-8 or cp866, not with its own font or an OverlayEditor preset font, not in raster
or vector mode. Latin letters, digits and "°" are drawn. Hence the modes:
  "translit" (default): Cyrillic as Latin letters: Kino - Gruppa krovi;
  "native": raw bytes in the Windows code page (in case your RTSS setup can draw them).
Characters missing from the code page are replaced (æ → ae, é → e), not turned into "???".
The old value "auto" means "translit".
"""
import sys
import unicodedata

SINGLE_BYTE_ACPS = frozenset((874, 1250, 1251, 1252, 1253, 1254, 1255, 1256, 1257, 1258))
FALLBACK_CODEC = "cp1252"
TEXT_MODES = ("translit", "native")
MODE_ALIASES = {"auto": "translit"}

_RU_LOWER = "абвгдеёжзийклмнопрстуфхцчшщъыьэюяіїєґў"
_RU_LATIN = ["a", "b", "v", "g", "d", "e", "yo", "zh", "z", "i", "y", "k", "l", "m", "n", "o",
             "p", "r", "s", "t", "u", "f", "kh", "ts", "ch", "sh", "shch", "", "y", "", "e",
             "yu", "ya", "i", "yi", "ye", "g", "u"]
_ru = dict(zip(_RU_LOWER, _RU_LATIN))

CYRILLIC_TRANSLIT = dict(_ru)
CYRILLIC_TRANSLIT.update({k.upper(): (v[:1].upper() + v[1:]) for k, v in _ru.items()})

# Replacements for characters a single-byte code page may lack.
TRANSLIT = dict(CYRILLIC_TRANSLIT)
TRANSLIT.update({"æ": "ae", "Æ": "Ae", "ø": "o", "Ø": "O", "å": "aa", "Å": "Aa"})
TRANSLIT.update({"«": '"', "»": '"', "„": '"', "“": '"', "”": '"', "‘": "'", "’": "'",
                 "—": "-", "–": "-", "…": "...", "♪": "", "♫": "", " ": " "})


def system_acp():
    """Windows ANSI code page (1252 on other OSes, for tests)."""
    if sys.platform != "win32":
        return 1252
    import ctypes
    return ctypes.windll.kernel32.GetACP()


def codec_for_acp(acp):
    return "cp%d" % acp if acp in SINGLE_BYTE_ACPS else FALLBACK_CODEC


def _strip_accents(c):
    return "".join(ch for ch in unicodedata.normalize("NFKD", c) if not unicodedata.combining(ch))


class AnsiEncoder:
    """Encodes text to bytes for RTSS, given the ACP and the Cyrillic mode."""

    def __init__(self, acp=None, mode="translit"):
        mode = MODE_ALIASES.get(mode, mode)
        if mode not in TEXT_MODES:
            raise ValueError("text_mode must be translit or native, not %r" % mode)
        self.acp = system_acp() if acp is None else acp
        self.mode = mode
        self.codec = codec_for_acp(self.acp)

    @property
    def native_cyrillic(self):
        """True if Cyrillic goes to RTSS as real letters."""
        return self.mode == "native" and self.acp == 1251

    def describe(self):
        if self.native_cyrillic:
            return ("Cyrillic in RTSS: real letters (text_mode = native). If the game shows blanks "
                    "instead, drop native: RTSS does not draw them.")
        if self.mode == "native":
            return ("Cyrillic in RTSS: transliterated, the Windows code page cp%d has no Cyrillic."
                    % self.acp)
        return "Cyrillic in RTSS: transliterated. Real Cyrillic is in safe window mode."

    def _encode_char(self, c):
        try:
            return c.encode(self.codec)
        except UnicodeEncodeError:
            pass
        sub = TRANSLIT.get(c)
        if sub is None:  # é → e, ü → u, etc.
            sub = _strip_accents(c)
        try:
            return sub.encode(self.codec)
        except UnicodeEncodeError:
            return b"?"

    def encode(self, text):
        if self.mode == "translit":
            text = "".join(CYRILLIC_TRANSLIT.get(c, c) for c in text)
        return b"".join(self._encode_char(c) for c in text)

    def decode(self, data):
        """Reverse conversion (for logs and tests)."""
        return data.decode(self.codec, "replace")
