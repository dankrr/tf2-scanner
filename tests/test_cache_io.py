import json

import pytest

from utils.cache_io import write_json_atomic


def test_atomic_write_preserves_previous_value_on_serialization_failure(tmp_path):
    path = tmp_path / "cache.json"
    write_json_atomic(path, {"old": True})
    with pytest.raises(TypeError):
        write_json_atomic(path, {"bad": object()})
    assert json.loads(path.read_text()) == {"old": True}
    assert list(tmp_path.iterdir()) == [path]
