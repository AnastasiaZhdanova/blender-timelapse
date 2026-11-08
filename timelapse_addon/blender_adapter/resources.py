"""Resource registry and error isolation for callbacks (blender-addon-dev, runtime-audit-hardening)."""
import traceback


class Registry:
    """Everything acquired is added here with its release function; drain() releases in reverse
    order and keeps going on errors."""

    def __init__(self):
        self.items = []

    def add(self, kind, obj, release):
        self.items.append((kind, obj, release))
        return obj

    def drain(self, log=None):
        errors = []
        while self.items:
            kind, obj, release = self.items.pop()
            try:
                release(obj)
            except Exception as e:
                errors.append((kind, repr(e)))
                if log:
                    log("registry.release_error", kind=kind, error=repr(e))
        return errors


class Guard:
    """Wraps callbacks so an exception never reaches Blender. After `limit` consecutive failures
    of one feature, it is disabled and `on_disable(feature)` is called."""

    def __init__(self, log, on_disable, limit=3):
        self.log = log
        self.on_disable = on_disable
        self.limit = limit
        self.fails = {}
        self.disabled = set()

    def wrap(self, feature, fn, default=None):
        def wrapped(*args, **kw):
            if feature in self.disabled:
                return default
            try:
                out = fn(*args, **kw)
                self.fails[feature] = 0
                return out
            except Exception:
                n = self.fails.get(feature, 0) + 1
                self.fails[feature] = n
                self.log("callback.error", feature=feature, n=n, trace=traceback.format_exc()[-1500:])
                if n >= self.limit:
                    self.disabled.add(feature)
                    try:
                        self.on_disable(feature)
                    except Exception:
                        pass
                return default
        wrapped.__name__ = f"timelapse_{feature}"
        return wrapped
