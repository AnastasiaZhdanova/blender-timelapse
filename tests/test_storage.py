import os
import sys

from _compat import raises
from timelapse_addon.core.storage import SafeFS, StorageError, validate_root, default_root, is_system_drive


def test_guard_allows_inside_and_refuses_outside(tmp_path):
    fs = SafeFS([str(tmp_path / "root")])
    with fs.open(str(tmp_path / "root" / "a" / "x.bin"), "wb") as f:
        f.write(b"1")
    for bad in (str(tmp_path / "other.bin"),
                str(tmp_path / "root" / ".." / "escape.bin"),
                str(tmp_path / "rootsibling" / "x.bin"),
                "\\\\server\\share\\x.bin"):
        with raises(StorageError):
            fs.open(bad, "wb")
    assert not os.path.exists(tmp_path / "escape.bin")


def test_guard_refuses_system_drive_paths(tmp_path):
    fs = SafeFS([str(tmp_path)])
    with raises(StorageError):
        fs.open("C:\\Users\\Public\\timelapse_test.bin", "wb")


def test_validate_root_rejects_system_drive_and_unc():
    if sys.platform == "win32":
        with raises(StorageError):
            validate_root("C:\\Timelapse")
        assert validate_root("C:\\Timelapse", allow_system=True)
    with raises(StorageError):
        validate_root("\\\\nas\\share")
    with raises(StorageError):
        validate_root("")


def test_default_root_not_on_system_drive():
    r = default_root()
    if sys.platform == "win32" and r is not None:
        assert not is_system_drive(r)


def test_suggested_folder_prefers_a_non_system_drive():
    from timelapse_addon.core.storage import suggested_folder
    s = suggested_folder()
    if sys.platform == "win32" and default_root() is not None:
        assert not is_system_drive(s) and s.endswith("Timelapse")


def test_picker_start_is_an_existing_folder(tmp_path):
    from timelapse_addon.core.storage import picker_start
    assert picker_start(str(tmp_path / "not" / "yet" / "there")) == os.path.abspath(str(tmp_path))
    assert picker_start(str(tmp_path)) == os.path.abspath(str(tmp_path))


def test_drive_root_choice_gets_a_subfolder():
    from timelapse_addon.core.storage import resolve_choice
    assert resolve_choice("D:\\") == os.path.join("D:\\", "Timelapse")
    assert resolve_choice(r"D:\Art\TL") == os.path.abspath(r"D:\Art\TL")


def test_explicit_system_drive_folder_is_allowed_only_when_asked():
    if sys.platform != "win32":
        return
    with raises(StorageError):
        validate_root(r"C:\Users\Someone\Timelapse")
    assert validate_root(r"C:\Users\Someone\Timelapse", allow_system=True).upper().startswith("C:")
