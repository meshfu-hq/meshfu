"""What every driver must offer the server: used by MeshFu's tests and by radio plugins' own tests."""
import inspect

from .base import Driver


def check(cls):
    """The server calls a driver's methods by name with named arguments; a driver that names one differently fails
    only on a real radio. Raises AssertionError naming what is missing."""
    for name in Driver.CALLABLE:
        base = [p for p in inspect.signature(getattr(Driver, name)).parameters if p != "self"]
        mine = inspect.signature(getattr(cls, name)).parameters
        missing = [p for p in base if p not in mine]
        assert not missing, "%s.%s lacks %s" % (cls.__name__, name, missing)
