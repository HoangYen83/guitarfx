"""Real (or mock) GPIO -> controller events. Not tested on real pins yet.

Wiring (BCM numbers, change PINS to match your wiring):
  footswitch / button : one leg to the GPIO pin, other leg to GND (internal pull-up used)
  rotary encoder      : A, B, push-button pins + GND (KY-040: CLK=A, DT=B, SW=button)
"""
PINS = {
    "prev": 5, "next": 6, "bypass": 13,
    "enc1": (17, 27, 22),        # (A, B, button) -> parameter encoder
    "enc2": (23, 24, 25),        # (A, B, button) -> volume encoder
}
BOUNCE = 0.03                    # seconds; raise it if one press registers twice


def start_gpio(controller, mock=False, pins=PINS):
    from gpiozero import Button, Device, RotaryEncoder
    if mock:
        import time
        from gpiozero.pins.mock import MockFactory, MockPin

        class DebouncedMockPin(MockPin):
            # gpiozero MockPin stores bounce_time but does not filter edges.
            def _call_when_changed(self):
                now = time.monotonic()
                if self.bounce and now - getattr(self, '_forwarded_at', -1e9) < self.bounce:
                    return
                self._forwarded_at = now
                super()._call_when_changed()

        Device.pin_factory = MockFactory(pin_class=DebouncedMockPin)
    h = controller.handle
    keep = []                    # gpiozero stops listening if the objects are garbage collected
    for key, event in (("prev", "preset_prev"), ("next", "preset_next"), ("bypass", "bypass_toggle")):
        b = Button(pins[key], bounce_time=BOUNCE)
        b.when_pressed = lambda ev=event: h(ev)
        keep.append(b)
    for i, key in ((1, "enc1"), (2, "enc2")):
        a, bb, sw = pins[key]
        enc = RotaryEncoder(a, bb, max_steps=0)
        enc.when_rotated_clockwise = lambda i=i: h("encoder_rotate", id=i, delta=1)
        enc.when_rotated_counter_clockwise = lambda i=i: h("encoder_rotate", id=i, delta=-1)
        btn = Button(sw, bounce_time=BOUNCE)
        btn.when_pressed = lambda i=i: h("encoder_press", id=i)
        keep += [enc, btn]
    return keep


class MockPedal:
    """Drive actual MockFactory pin edges, sharing the real GPIO callbacks."""
    def __init__(self, controller):
        import threading
        from gpiozero import Device
        self.controller = controller
        self.devices = start_gpio(controller, mock=True)
        self.factory = Device.pin_factory
        self.lock = threading.Lock()
        self.events = 0

    def handle(self, event, **kw):
        import time
        buttons = {"preset_prev": PINS['prev'], "preset_next": PINS['next'],
                   "bypass_toggle": PINS['bypass']}
        if event not in (*buttons, 'encoder_press', 'encoder_rotate'):
            self.controller.handle(event, **kw)
            return
        with self.lock:
            if event in buttons:
                pin = buttons[event]
            else:
                ident = kw.get('id')
                if ident not in (1, 2):
                    raise ValueError("Encoder id phải là 1 hoặc 2.")
                a, b, pin = PINS[f'enc{ident}']
            if event == 'encoder_rotate':
                delta = kw.get('delta')
                if delta not in (-1, 1):
                    raise ValueError("delta phải là -1 hoặc 1.")
                # Both inputs idle high; one full Gray-code quadrature cycle.
                first, second = (a, b) if delta == 1 else (b, a)
                self.factory.pin(first).drive_low()
                self.factory.pin(second).drive_low()
                self.factory.pin(first).drive_high()
                self.factory.pin(second).drive_high()
            else:
                time.sleep(BOUNCE + .005)
                self.factory.pin(pin).drive_low()
                time.sleep(BOUNCE + .005)
                self.factory.pin(pin).drive_high()
            self.events += 1

    def close(self):
        for device in self.devices:
            device.close()
