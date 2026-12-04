"""Background opacity migration, debounced saves and failure rollback offline."""

from tests._isolate import isolate
isolate()

from unittest.mock import patch
from PySide6.QtCore import QCoreApplication
from app.core import board_store
from app.qml_board import _BoardSettings

app = QCoreApplication([])
board_store.set_opacity(0.61)
assert board_store.get_background_opacity() == 0.61
for value, expected in ((0.0, 0.0), (1.0, 1.0), (-3, 0.0), (2, 1.0), (0.437, 0.44)):
    board_store.set_background_opacity(value)
    assert board_store.get_background_opacity() == expected
    assert board_store.get_opacity() == 0.61
for invalid in (float('nan'), float('inf'), 'invalid', None):
    board_store.set_background_opacity(invalid)
    assert board_store.get_background_opacity() == 0.92

bridge = _BoardSettings()
with patch.object(board_store, 'set_background_opacity', wraps=board_store.set_background_opacity) as save:
    for index in range(50):
        bridge.set_background_opacity(index / 100)
    assert save.call_count == 0
    assert bridge.backgroundOpacity == 0.49
    bridge.flush_preferences()
    assert save.call_count == 1 and board_store.get_background_opacity() == 0.49
    bridge.flush_preferences()
    assert save.call_count == 1
for invalid in (float('nan'), float('inf')):
    bridge.set_background_opacity(invalid)
    assert bridge.backgroundOpacity == 0.49

failures = []
bridge.saveFailed.connect(failures.append)
with patch.object(board_store, 'set_background_opacity', side_effect=OSError('test save failed')):
    bridge.set_background_opacity(0.25)
    bridge.flush_preferences()
assert bridge.backgroundOpacity == 0.49 and failures == ['test save failed']
bridge.schedule_geometry_save(20, 30, 400, 200)
with patch.object(board_store, 'set_geometry', wraps=board_store.set_geometry) as save:
    bridge.flush_geometry()
    bridge.schedule_geometry_save(20, 30, 400, 200)
    bridge.flush_geometry()
    assert save.call_count == 1, 'Unchanged geometry caused another disk write'
print('BOARD APPEARANCE PASS: background-only alpha, migration, invalid inputs, debounce and rollback')
