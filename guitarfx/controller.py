"""One entry point for every control source (web UI, keyboard, GPIO).

Events:
  preset_next / preset_prev / preset_select(name)
  bypass_toggle
  encoder_rotate(id, delta) / encoder_press(id)
  select(slot, param)                      (pick what encoder 1 edits)
  preset_save / preset_save_as(name) / preset_rename(name) / preset_delete

Encoder 1: rotate = change selected parameter, press = next parameter/effect.
Encoder 2: rotate = output volume,             press = toggle selected effect.
"""
import collections
import threading
import time

from . import effects as fx


class Controller:
    def __init__(self, chain):
        self.chain, self.store = chain, chain.store
        self.lock = threading.RLock()
        self.current = chain.name
        self.sel_slot, self.sel_param = 0, 0
        self.log = collections.deque(maxlen=6)
        self.history = collections.deque(maxlen=2000)

    def handle(self, event, **kw):
        with self.lock:
            fn = getattr(self, "ev_" + event, None)
            if fn is None:
                raise ValueError(f"unknown event '{event}'")
            fn(**kw)
            self.log.appendleft(event + (" " + str(kw) if kw else ""))
            self.history.append({"time": time.time(), "event": event, "args": dict(kw)})

    # ---- helpers ---------------------------------------------------------
    def _slots(self):
        return self.chain.slots

    def _load(self, name):
        self.chain.post("swap", name, self.chain.build(self.store.presets[name]))
        self.current = name
        self.sel_slot = self.sel_param = 0

    def _step_preset(self, d):
        names = self.store.names()
        i = names.index(self.current) if self.current in names else 0
        self._load(names[(i + d) % len(names)])

    @staticmethod
    def _clean_name(name):
        name = (name or "").strip()
        if not name or len(name) > 24:
            raise ValueError("preset name must be 1-24 characters")
        return name

    # ---- footswitch events -----------------------------------------------
    def ev_preset_next(self):
        self._step_preset(+1)

    def ev_preset_prev(self):
        self._step_preset(-1)

    def ev_preset_select(self, name):
        if name not in self.store.presets:
            raise ValueError("unknown preset")
        self._load(name)

    def ev_bypass_toggle(self):
        self.chain.post("bypass")

    # ---- encoder events --------------------------------------------------
    def ev_select(self, slot, param=0):
        slots = self._slots()
        if 0 <= slot < len(slots) and 0 <= param < len(slots[slot][0].PARAMS):
            self.sel_slot, self.sel_param = slot, param

    def ev_encoder_rotate(self, id, delta):
        delta = 1 if delta > 0 else -1
        if id == 1:
            slots = self._slots()
            if self.sel_slot < len(slots):
                names = list(slots[self.sel_slot][0].PARAMS)
                self.chain.post("nudge", self.sel_slot, names[self.sel_param % len(names)], delta)
        elif id == 2:
            self.chain.post("volume", delta)

    def ev_encoder_press(self, id):
        slots = self._slots()
        if id == 1 and slots:
            nparams = len(slots[min(self.sel_slot, len(slots) - 1)][0].PARAMS)
            if self.sel_param + 1 < nparams:
                self.sel_param += 1
            else:
                self.sel_slot, self.sel_param = (self.sel_slot + 1) % len(slots), 0
        elif id == 2 and self.sel_slot < len(slots):
            self.chain.post("toggle", self.sel_slot)

    # ---- preset & slot management (disk/init happens here, never in audio) -
    def ev_slot_add(self, kind):
        if kind not in fx.REGISTRY:
            raise ValueError(f"unknown effect '{kind}'")
        eff = fx.REGISTRY[kind](self.chain.sr, self.chain.block)
        self.sel_slot, self.sel_param = len(self._slots()), 0
        self.chain.post("slot_add", [eff, True])

    def ev_slot_remove(self, slot):
        slots = self._slots()
        if 0 <= slot < len(slots):
            self.chain.post("slot_remove", slot)
            self.sel_slot = max(0, min(self.sel_slot, len(slots) - 2))
            self.sel_param = 0

    def ev_slot_move(self, slot, delta):
        slots = self._slots()
        d = 1 if delta > 0 else -1
        if 0 <= slot < len(slots) and 0 <= slot + d < len(slots):
            self.chain.post("slot_move", slot, d)
            if self.sel_slot == slot:
                self.sel_slot = slot + d
            elif self.sel_slot == slot + d:
                self.sel_slot = slot

    def ev_preset_save(self):
        name, specs = self.chain.snapshot()
        if name != self.current:
            raise ValueError("Preset chưa đồng bộ; hãy thử lưu lại.")
        self.store.save(name, specs)

    def ev_preset_save_as(self, name):
        name = self._clean_name(name)
        if name in self.store.presets:
            raise ValueError("Tên preset đã tồn tại; dùng Lưu để cập nhật.")
        _, specs = self.chain.snapshot()
        self.store.save(name, specs)
        self.current = name
        self.chain.post("rename", name)

    def ev_preset_rename(self, name):
        name = self._clean_name(name)
        self.store.rename(self.current, name)
        self.current = name
        self.chain.post("rename", name)

    def ev_preset_delete(self):
        old = self.current
        names = self.store.names()
        nxt = names[(names.index(old) + 1) % len(names)]
        self.store.delete(old)
        self._load(nxt if nxt != old else self.store.names()[0])

    # ---- state for UIs ----------------------------------------------------
    def state(self):
        with self.lock:
            s = self.chain.state()
            slots = s["slots"]
            sl = min(self.sel_slot, max(len(slots) - 1, 0))
            sp = min(self.sel_param, max(len(slots[sl]["params"]) - 1, 0)) if slots else 0
            s.update(preset=self.current, presets=self.store.names(), effects=list(fx.REGISTRY),
                     sel={"slot": sl, "param": sp}, log=list(self.log))
            return s
