import copy
import json
import os
import threading
from pathlib import Path

class Storage:

    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()

    def read(self, name):
        with self.lock:
            try:
                with (self.root / name).open(encoding='utf-8') as stream:
                    value = json.load(stream)
            except FileNotFoundError:
                return {}
            if not isinstance(value, dict):
                raise ValueError(f'{name} はJSONオブジェクトで保存してください。')
            return value

    def save(self, name, data):
        with self.lock:
            target = self.root / name
            temporary = target.with_suffix('.tmp')
            with temporary.open('w', encoding='utf-8') as stream:
                json.dump(data, stream, ensure_ascii=False, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, target)

    def update(self, name, callback):
        with self.lock:
            value = self.read(name)
            result = callback(value)
            self.save(name, value)
            return copy.deepcopy(result)

    def order(self, order_id, **changes):

        def change(data):
            data[order_id].update(changes)
            return data[order_id]
        return self.update('orders.json', change)
