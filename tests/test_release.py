import os
import re

from timelapse_addon import core
from timelapse_addon.core import session

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _manifest():
    with open(os.path.join(ROOT, "timelapse_addon", "blender_manifest.toml"), encoding="utf-8") as f:
        return f.read()


def test_version_matches_manifest():
    m = re.search(r'^version = "([^"]+)"', _manifest(), re.M)
    assert m and m.group(1) == core.__version__


def test_session_format_version_is_the_one_written():
    assert session.FORMAT_VERSION == core.SESSION_FORMAT


def test_manifest_has_no_network_permission_and_gpl_license():
    m = _manifest()
    assert "network" not in m
    assert 'license = ["SPDX:GPL-3.0-or-later"]' in m
    assert os.path.isfile(os.path.join(ROOT, "timelapse_addon", "LICENSE"))


def test_changelog_mentions_current_version():
    with open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8") as f:
        assert f"## {core.__version__}" in f.read()
