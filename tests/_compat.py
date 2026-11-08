"""`raises` that works with and without pytest installed."""
try:
    from pytest import raises  # noqa: F401
except ImportError:
    import contextlib

    @contextlib.contextmanager
    def raises(exc):
        try:
            yield
        except exc:
            return
        raise AssertionError(f"{exc.__name__} not raised")
