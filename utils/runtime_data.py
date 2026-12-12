"""Coordinate local schema publication with concurrent inventory enrichment."""
from contextlib import contextmanager
from threading import Condition, local

_condition = Condition()
_local = local()
_readers = 0
_waiting_writers = 0
_writing = False


@contextmanager
def read_runtime_data():
    """Readers remain concurrent; nested reads in the same thread are safe."""
    global _readers
    depth = getattr(_local, "depth", 0)
    if depth:
        _local.depth = depth + 1
        try:
            yield
        finally:
            _local.depth = depth
        return
    with _condition:
        _condition.wait_for(lambda: not _writing and not _waiting_writers)
        _readers += 1
    _local.depth = 1
    try:
        yield
    finally:
        _local.depth = 0
        with _condition:
            _readers -= 1
            _condition.notify_all()


@contextmanager
def write_runtime_data():
    """Exclude readers only while publishing validated, already fetched data."""
    global _waiting_writers, _writing
    with _condition:
        _waiting_writers += 1
        try:
            _condition.wait_for(lambda: not _writing and not _readers)
            _writing = True
        finally:
            _waiting_writers -= 1
    try:
        yield
    finally:
        with _condition:
            _writing = False
            _condition.notify_all()
