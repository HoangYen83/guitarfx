"""Preset storage: presets.json  {name: [ {type, enabled?, <params>}, ... ]}"""
import json
import os


class PresetStore:
    def __init__(self, path="presets.json"):
        self.path = path
        with open(path, encoding="utf-8") as f:
            self.presets = json.load(f)
        if not self.presets:
            raise ValueError("presets file is empty")

    def names(self):
        return list(self.presets)

    def save(self, name, specs):
        self.presets[name] = specs
        self._flush()

    def delete(self, name):
        if len(self.presets) <= 1:
            raise ValueError("cannot delete the last preset")
        del self.presets[name]
        self._flush()

    def rename(self, old, new):
        if new in self.presets:
            raise ValueError(f"preset '{new}' already exists")
        self.presets = {(new if k == old else k): v for k, v in self.presets.items()}
        self._flush()

    def _flush(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.presets, f, indent=2, ensure_ascii=False)
        os.replace(tmp, self.path)               # atomic: no half-written file
