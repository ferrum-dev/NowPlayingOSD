# -*- coding: utf-8 -*-
from nowplaying_osd import scalers

XML = r"""<?xml version="1.0" encoding="utf-8"?>
<Settings>
  <GameProfiles>
    <Profile>
      <Title>Default</Title>
      <CaptureApi>DXGI</CaptureApi>
    </Profile>
    <Profile>
      <Title>gta</Title>
      <Path>C:\Games\GTA SA\gta-sa.exe;C:\Games\GTA4\GTAIV.exe</Path>
      <CaptureApi>WGC</CaptureApi>
    </Profile>
  </GameProfiles>
</Settings>
"""


def test_capture_api_by_profile_path():
    assert scalers.capture_api(XML, r"c:\games\gta4\gtaiv.exe") == "WGC"


def test_capture_api_falls_back_to_default():
    assert scalers.capture_api(XML, r"C:\Games\Suffering\Suffering.exe") == "DXGI"
    assert scalers.capture_api(XML, "") == "DXGI"


def test_capture_api_broken_settings():
    assert scalers.capture_api("", "x.exe") == ""
    assert scalers.capture_api("<Settings>", "x.exe") == ""


def test_settings_cache(tmp_path):
    path = tmp_path / "Settings.xml"
    cache = scalers.SettingsCache(str(path))
    assert cache.text() == ""
    path.write_text(XML, encoding="utf-8")
    assert "Default" in cache.text()


def test_intersects():
    assert scalers._intersects((0, 0, 1280, 800), (0, 0, 1280, 800))
    assert not scalers._intersects((1280, 0, 2560, 800), (0, 0, 1280, 800))
