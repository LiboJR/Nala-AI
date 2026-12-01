import json
import tempfile
from pathlib import Path
from unittest.mock import patch
from PyQt6.QtWidgets import QApplication
import ui_new

app = QApplication.instance() or QApplication([])

with tempfile.TemporaryDirectory() as tmpdir:
    config_dir = Path(tmpdir)
    api_file = config_dir / 'api_keys.json'
    api_file.write_text(json.dumps({'gemini_api_key': 'secret', 'os_system': 'windows'}), encoding='utf-8')
    with patch('ui_new.CONFIG_DIR', config_dir), patch('ui_new.API_FILE', api_file):
        win = ui_new.MainWindow('face.png')
        print('api_file', ui_new.API_FILE)
        print('path exists', ui_new.API_FILE.exists())
        print('contents', ui_new.API_FILE.read_text(encoding='utf-8'))
        print('check', win._check_config())
