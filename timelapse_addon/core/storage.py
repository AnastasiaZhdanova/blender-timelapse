"""Storage root selection and the single write guard (storage-and-disk-policy).

Every file the add-on creates goes through SafeFS, which only allows paths under the
configured roots and never on the system drive (unless a root was explicitly allowed there,
e.g. an export the user chose on C:).
"""
import os
import sys
import shutil


class StorageError(OSError):
    pass


def system_drive():
    if sys.platform == "win32":
        return (os.environ.get("SystemDrive") or "C:").upper().rstrip("\\") + "\\"
    return "/"


def _norm(p):
    return os.path.normcase(os.path.realpath(os.path.abspath(p)))


def drive_of(path):
    d = os.path.splitdrive(_norm(path))[0]
    return (d.upper() + "\\") if d else "/"


def is_system_drive(path):
    if sys.platform != "win32":
        return False        # POSIX: policy is configured by the user's chosen folder
    return drive_of(path) == system_drive()


def is_unc(path):
    return os.path.abspath(path).startswith("\\\\")


def fixed_drives():
    """Windows fixed drives other than the system drive, with free bytes, most free first."""
    if sys.platform != "win32":
        return []
    import ctypes
    out = []
    k32 = ctypes.windll.kernel32
    mask = k32.GetLogicalDrives()
    for i in range(26):
        if not mask & (1 << i):
            continue
        root = f"{chr(65 + i)}:\\"
        if root == system_drive():
            continue
        if k32.GetDriveTypeW(ctypes.c_wchar_p(root)) != 3:      # DRIVE_FIXED
            continue
        free = ctypes.c_ulonglong(0)
        if k32.GetDiskFreeSpaceExW(ctypes.c_wchar_p(root), None, None, ctypes.byref(free)):
            out.append((root, free.value))
    return sorted(out, key=lambda x: -x[1])


def default_root(folder="Timelapse"):
    """D:\\Timelapse if D: is a fixed non-system drive, else the fixed non-system drive with the
    most free space. None when only the system drive exists (memory-only mode; ask owner)."""
    drives = fixed_drives()
    for root, _ in drives:
        if root.upper().startswith("D:"):
            return os.path.join(root, folder)
    if drives:
        return os.path.join(drives[0][0], folder)
    return None


def suggested_folder(folder="Timelapse"):
    """What the folder picker suggests (D29): D:\\Timelapse or the largest non-system fixed drive;
    only if none exists, a folder in the user's home on the system drive."""
    return default_root(folder) or os.path.join(os.path.expanduser("~"), folder)


def picker_start(suggestion):
    """The folder the picker opens in: the suggestion if it exists, else its nearest existing parent."""
    p = os.path.abspath(suggestion)
    while p and not os.path.isdir(p):
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    return p


def resolve_choice(path, folder="Timelapse"):
    """A bare drive root (e.g. D:\\) becomes D:\\Timelapse so data never lands loose in a root."""
    p = os.path.abspath(path)
    drive, rest = os.path.splitdrive(p)
    if rest in ("", "\\", "/"):
        return os.path.join(drive + os.sep, folder)
    return p


def validate_root(path, allow_system=False):
    """Returns a normalized root or raises StorageError with a user-facing message."""
    if not path:
        raise StorageError("No storage folder set")
    if is_unc(path):
        raise StorageError("Network folders are not supported for session data")
    if not allow_system and is_system_drive(path):
        raise StorageError("Storage folder is on the system drive; choose another drive")
    return os.path.abspath(path)


def free_bytes(path):
    p = path
    while p and not os.path.exists(p):
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    return shutil.disk_usage(p).free


class SafeFS:
    """Write guard. All writes of the add-on go through an instance of this class."""

    def __init__(self, roots, log=None):
        self.roots = [_norm(r) for r in roots]
        self.log = log

    def allow(self, root):
        n = _norm(root)
        if n not in self.roots:
            self.roots.append(n)

    def check(self, path):
        if is_unc(path):
            raise StorageError(f"refusing UNC path {path!r}")
        n = _norm(path)
        for r in self.roots:
            if n == r or n.startswith(r.rstrip("\\/") + os.sep):
                return n
        raise StorageError(f"write outside allowed folders refused: {path!r}")

    def makedirs(self, path):
        self.check(path)
        os.makedirs(path, exist_ok=True)
        return path

    def open(self, path, mode="wb", **kw):
        if any(c in mode for c in "wax+"):
            self.check(path)
            os.makedirs(os.path.dirname(path), exist_ok=True)
        if self.log:
            self.log("fs.open", path=path, mode=mode)
        return open(path, mode, **kw)

    def replace(self, src, dst):
        self.check(src)
        self.check(dst)
        os.replace(src, dst)

    def remove(self, path):
        self.check(path)
        if os.path.exists(path):
            os.remove(path)

    def rmtree(self, path):
        self.check(path)
        if os.path.isdir(path):
            shutil.rmtree(path)
