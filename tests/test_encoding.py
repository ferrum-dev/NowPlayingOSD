# -*- coding: utf-8 -*-
import pytest

from nowplaying_osd.encoding import AnsiEncoder, codec_for_acp


def test_default_is_translit():
    enc = AnsiEncoder(acp=1251)
    assert enc.mode == "translit"
    assert not enc.native_cyrillic
    assert enc.encode("Кино - Группа крови") == b"Kino - Gruppa krovi"
    assert enc.encode("Щука Ёж") == b"Shchuka Yozh"


def test_auto_is_alias_for_translit():
    assert AnsiEncoder(acp=1251, mode="auto").mode == "translit"


def test_native_cp1251():
    enc = AnsiEncoder(acp=1251, mode="native")
    assert enc.native_cyrillic
    assert enc.encode("Кино — Группа крови") == "Кино — Группа крови".encode("cp1251")
    assert enc.decode(enc.encode("Ленинград")) == "Ленинград"


def test_native_without_cyrillic_codepage_falls_back():
    enc = AnsiEncoder(acp=1252, mode="native")
    assert not enc.native_cyrillic
    assert enc.encode("Кино") == b"Kino"
    assert "cp1252" in enc.describe()


def test_norwegian_letters():
    assert AnsiEncoder(acp=1251).encode("Blåbær øl") == b"Blaabaer ol"
    assert AnsiEncoder(acp=1251).encode("ÆØÅ") == b"AeOAa"
    assert AnsiEncoder(acp=1252).encode("Blåbær Café") == "Blåbær Café".encode("cp1252")


def test_utf8_beta_mode():
    assert codec_for_acp(65001) == "cp1252"
    assert AnsiEncoder(acp=65001, mode="native").encode("Ария") == b"Ariya"


def test_ukrainian_letters():
    assert AnsiEncoder(acp=1252).encode("Їжак Ґанок") == b"Yizhak Ganok"


def test_unencodable_becomes_question_mark_not_crash():
    enc = AnsiEncoder(acp=1252)
    assert enc.encode("日本") == b"??"
    assert enc.encode("♪ song ♪") == b" song "


def test_accent_stripping_in_cp1251():
    assert AnsiEncoder(acp=1251).encode("Beyoncé Sigur Rós") == b"Beyonce Sigur Ros"


def test_bad_mode():
    with pytest.raises(ValueError):
        AnsiEncoder(acp=1251, mode="utf8")
