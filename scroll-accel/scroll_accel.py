#!/usr/bin/env python3
"""macOS-style non-linear scroll acceleration for Wayland touchpads.

How it works
------------
On Wayland the compositor (via libinput) turns two-finger touch movement into
scroll events, and libinput has no scroll acceleration. So we sit one level
below: grab the real touchpad, re-emit all its events through a uinput clone,
and while exactly two fingers are down, amplify their movement by a
speed-dependent gain. libinput then computes scroll from the amplified
coordinates. Tap, click, palm handling, natural scroll, kinetic scroll, etc.
all keep working because the virtual device is still a normal touchpad.

Optionally (--inertia) it also adds macOS-style inertial scrolling for every app:
when two fingers lift while moving, a second virtual device keeps emitting
decaying wheel events until the speed dies out or a finger touches the pad.
Apps with their own kinetic scrolling (GTK4, Firefox) will then coast twice.

Trade-off: the virtual pad's coordinate range is widened (see --margin) so the
amplified coordinates fit, which disables libinput's edge-zone palm rejection.
"""
import argparse, math, select, signal, sys, time

EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
SYN_REPORT, SYN_DROPPED = 0, 3
ABS_X, ABS_Y = 0x00, 0x01
ABS_MT_SLOT, ABS_MT_POSITION_X, ABS_MT_POSITION_Y, ABS_MT_TRACKING_ID = 0x2F, 0x35, 0x36, 0x39
# BTN_TOUCH and the BTN_TOOL_* finger counters (released after SYN_DROPPED)
# a scroll that paused longer than this before the fingers lifted gets no inertia
RELEASE_STALE = 0.06
REL_X, REL_Y, REL_HWHEEL, REL_WHEEL = 0x00, 0x01, 0x06, 0x08
REL_WHEEL_HI_RES, REL_HWHEEL_HI_RES = 0x0B, 0x0C
BTN_LEFT, BTN_RIGHT, BTN_MIDDLE = 0x110, 0x111, 0x112
TOUCH_KEYS = (0x14A, 0x145, 0x14D, 0x14E, 0x14F, 0x148)


class Curve:
    """gain(speed mm/s): base below v0, rises as x^power to gmax at v1."""

    def __init__(self, base=1.0, gmax=4.0, v0=30.0, v1=400.0, power=1.5):
        self.base, self.gmax, self.v0, self.v1, self.power = base, gmax, v0, v1, power

    def __call__(self, v):
        x = (v - self.v0) / (self.v1 - self.v0)
        x = min(max(x, 0.0), 1.0)
        return self.base + (self.gmax - self.base) * (x ** self.power)


class Transformer:
    def __init__(self, curve, res_x, res_y, margin_x, margin_y, smooth=0.4):
        self.curve, self.rx, self.ry = curve, res_x, res_y
        self.mx, self.my = margin_x * 0.9, margin_y * 0.9
        self.smooth = smooth
        self.slots = {}          # slot -> [tracking_id, x, y]
        self.cur_slot = 0
        self.release = None      # (vx, vy) mm/s when a two-finger scroll just ended
        self.touched = False     # a new finger landed in the last frame
        self.reset()

    def reset(self):
        self.offx = self.offy = 0.0
        self.prev = None         # (cx, cy, t) of previous 2-finger frame
        self.vel = 0.0
        self.vx = self.vy = 0.0  # smoothed output centroid velocity, mm/s
        self.have_v = False
        self.last_move = -1e9

    def release_all(self):
        """Events that lift every contact on the virtual pad; forgets all state.

        Used after SYN_DROPPED: the real pad's state is unknown, so the safest
        thing is to end all touches instead of letting the offset jump."""
        out = []
        for n, s in sorted(self.slots.items()):
            if s[0] != -1:
                out += [(EV_ABS, ABS_MT_SLOT, n), (EV_ABS, ABS_MT_TRACKING_ID, -1)]
        if out:
            out.append((EV_ABS, ABS_MT_SLOT, self.cur_slot))
            out += [(EV_KEY, k, 0) for k in TOUCH_KEYS]
        self.slots.clear()
        self.reset()
        return out

    def _slot(self, n):
        return self.slots.setdefault(n, [-1, None, None])

    def process(self, frame, t):
        """frame: list of (type, code, value) without the SYN_REPORT.
        Returns the rewritten list of events."""
        # pass 1: update raw state
        self.release, self.touched = None, False
        was_scrolling = self.prev is not None
        n_before = sum(1 for s in self.slots.values() if s[0] != -1)
        slot = self.cur_slot
        for typ, code, val in frame:
            if typ != EV_ABS:
                continue
            if code == ABS_MT_SLOT:
                slot = val
            elif code == ABS_MT_TRACKING_ID:
                s = self._slot(slot)
                s[0] = val
                if val == -1:
                    s[1] = s[2] = None
            elif code == ABS_MT_POSITION_X:
                self._slot(slot)[1] = val
            elif code == ABS_MT_POSITION_Y:
                self._slot(slot)[2] = val
        start_slot, self.cur_slot = self.cur_slot, slot

        active = [s for s in self.slots.values() if s[0] != -1]
        self.touched = len(active) > n_before
        if (was_scrolling and len(active) < 2 and not self.touched
                and t - self.last_move <= RELEASE_STALE):
            self.release = (self.vx, self.vy)
        if not active:
            self.reset()
        elif len(active) == 2 and all(s[1] is not None and s[2] is not None for s in active):
            cx = (active[0][1] + active[1][1]) / 2.0
            cy = (active[0][2] + active[1][2]) / 2.0
            if self.prev is not None:
                px, py, pt = self.prev
                dt = t - pt
                if 0 < dt < 0.1:
                    dx, dy = cx - px, cy - py
                    speed = math.hypot(dx / self.rx, dy / self.ry) / dt
                    self.vel += self.smooth * (speed - self.vel) if self.vel else speed - self.vel
                    k = self.curve(self.vel)
                    g = k - 1.0
                    ivx, ivy = dx / self.rx / dt * k, dy / self.ry / dt * k
                    if self.have_v:
                        self.vx += self.smooth * (ivx - self.vx)
                        self.vy += self.smooth * (ivy - self.vy)
                    else:
                        self.vx, self.vy, self.have_v = ivx, ivy, True
                    self.last_move = t
                    self.offx = max(-self.mx, min(self.mx, self.offx + dx * g))
                    self.offy = max(-self.my, min(self.my, self.offy + dy * g))
            self.prev = (cx, cy, t)
        else:
            self.prev = None     # keep offset until all fingers lift (no jumps)
            self.vel = 0.0
            self.vx = self.vy = 0.0
            self.have_v = False

        # pass 2: emit with offsets applied
        ox, oy = int(round(self.offx)), int(round(self.offy))
        out, slot, written = [], start_slot, set()
        for typ, code, val in frame:
            if typ == EV_ABS:
                if code == ABS_MT_SLOT:
                    slot = val
                elif code == ABS_MT_POSITION_X:
                    written.add((slot, 'x')); val += ox
                elif code == ABS_MT_POSITION_Y:
                    written.add((slot, 'y')); val += oy
                elif code == ABS_X:
                    val += ox
                elif code == ABS_Y:
                    val += oy
            out.append((typ, code, val))
        if ox or oy:
            cur = slot
            for n, s in self.slots.items():
                if s[0] == -1 or s[1] is None or s[2] is None:
                    continue
                extra = []
                if (n, 'x') not in written:
                    extra.append((EV_ABS, ABS_MT_POSITION_X, s[1] + ox))
                if (n, 'y') not in written:
                    extra.append((EV_ABS, ABS_MT_POSITION_Y, s[2] + oy))
                if extra:
                    if cur != n:
                        out.append((EV_ABS, ABS_MT_SLOT, n)); cur = n
                    out += extra
            if cur != slot:
                out.append((EV_ABS, ABS_MT_SLOT, slot))
        return out


class Inertia:
    """Exponentially decaying wheel events after a two-finger scroll ends.

    Speeds are in mm/s of finger travel. Output is hi-res wheel units
    (120 per notch); `scale` converts mm of finger travel to those units."""
    TICK = 1 / 125

    def __init__(self, tau=0.35, scale=100.0, start=40.0, stop=3.0, invert=False):
        self.tau, self.scale, self.start, self.stop = tau, scale, start, stop
        self.sign = -1.0 if invert else 1.0
        self.cancel()

    def cancel(self):
        self.active = False
        self.vx = self.vy = 0.0
        self.t = 0.0
        self.acc = [0.0, 0.0]    # fractional hi-res units, (horizontal, vertical)
        self.low = [0, 0]        # hi-res units not yet reported as whole notches

    def release(self, vx, vy, t):
        """Start coasting at the finger speed (mm/s) at time t, if it is fast enough."""
        if math.hypot(vx, vy) >= self.start:
            self.cancel()
            self.vx, self.vy, self.t, self.active = vx, vy, t, True

    def timeout(self):
        return self.TICK if self.active else None

    def tick(self, t):
        """Advance to time t; returns [(code, value)] REL events to write."""
        if not self.active:
            return []
        dt = max(t - self.t, 0.0)
        self.t = t
        decay = math.exp(-dt / self.tau)
        travel = self.tau * (1.0 - decay)      # integral of exp(-s/tau) over dt
        # natural scrolling: content follows the fingers (down -> wheel up, right -> wheel left)
        self.acc[0] += -self.vx * travel * self.scale * self.sign
        self.acc[1] += self.vy * travel * self.scale * self.sign
        self.vx *= decay
        self.vy *= decay
        if math.hypot(self.vx, self.vy) < self.stop:
            self.active = False
        out = []
        for i, (hi, lo) in enumerate(((REL_HWHEEL_HI_RES, REL_HWHEEL), (REL_WHEEL_HI_RES, REL_WHEEL))):
            n = int(self.acc[i])
            if n:
                self.acc[i] -= n
                self.low[i] += n
                out.append((hi, n))
                notches = int(self.low[i] / 120)     # truncates toward zero
                if notches:
                    self.low[i] -= notches * 120
                    out.append((lo, notches))
        return out


def find_touchpad(evdev, path=None):
    from evdev import ecodes as e
    if path:
        return evdev.InputDevice(path)
    found = None
    for p in evdev.list_devices():
        try:
            d = evdev.InputDevice(p)
        except OSError:
            continue
        caps = d.capabilities()
        keys, absc = caps.get(e.EV_KEY, []), [a[0] for a in caps.get(e.EV_ABS, [])]
        if (found is None and e.ABS_MT_POSITION_X in absc and e.BTN_TOOL_FINGER in keys
                and e.INPUT_PROP_DIRECT not in d.input_props()   # not a touchscreen
                and not d.name.endswith('(accel)')):
            found = d
        else:
            d.close()
    return found


def wait_for_touchpad(evdev, path, wait):
    """Find the touchpad, retrying for up to `wait` seconds (it may not exist yet at boot)."""
    deadline = time.monotonic() + wait
    while True:
        try:
            dev = find_touchpad(evdev, path)
        except OSError as err:
            dev = None
            if not wait:
                sys.exit('cannot open %s: %s' % (path, err))
        if dev:
            return dev
        if time.monotonic() >= deadline:
            sys.exit('touchpad not found (try --list / --device, or run as root)')
        time.sleep(1)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--device', help='/dev/input/eventN (default: auto-detect)')
    ap.add_argument('--list', action='store_true', help='list input devices and exit')
    ap.add_argument('--wait', type=float, default=0.0, metavar='SEC',
                    help='keep looking for the touchpad for SEC seconds (for boot)')
    ap.add_argument('--base', type=float, default=1.0, help='gain at low speed (default 1.0)')
    ap.add_argument('--gmax', type=float, default=4.0, help='max gain (default 4.0)')
    ap.add_argument('--v0', type=float, default=30.0, help='mm/s where acceleration starts')
    ap.add_argument('--v1', type=float, default=400.0, help='mm/s where max gain is reached')
    ap.add_argument('--power', type=float, default=1.5, help='curve steepness (default 1.5)')
    ap.add_argument('--smooth', type=float, default=0.4, help='speed EMA factor 0-1')
    ap.add_argument('--inertia', action='store_true',
                    help='macOS-style inertial scrolling after two fingers lift')
    ap.add_argument('--inertia-tau', type=float, default=0.35, metavar='SEC',
                    help='inertia decay time constant; larger coasts longer (default 0.35)')
    ap.add_argument('--inertia-scale', type=float, default=100.0, metavar='N',
                    help='wheel units (120 = one notch) per mm of finger travel (default 100)')
    ap.add_argument('--inertia-start', type=float, default=40.0, metavar='MM/S',
                    help='minimum finger speed when lifting to start inertia (default 40)')
    ap.add_argument('--inertia-invert', action='store_true',
                    help='reverse inertia direction (if your mouse uses natural scrolling)')
    ap.add_argument('--margin', type=float, default=20.0,
                    help='extra coordinate range, in multiples of pad size (default 20)')
    a = ap.parse_args()
    if a.v1 <= a.v0:
        ap.error('--v1 must be greater than --v0')
    if a.v0 < 0 or a.base <= 0 or a.gmax <= 0 or a.power <= 0:
        ap.error('--v0 must be >= 0; --base, --gmax and --power must be > 0')
    if not 0 < a.smooth <= 1:
        ap.error('--smooth must be in (0, 1]')
    if a.inertia_tau <= 0 or a.inertia_scale <= 0 or a.inertia_start < 0:
        ap.error('--inertia-tau and --inertia-scale must be > 0; --inertia-start must be >= 0')
    if a.margin < 2:
        ap.error('--margin must be at least 2')

    try:
        import evdev
        from evdev import ecodes as e, UInput
    except ImportError:
        sys.exit('python-evdev is required: sudo apt install python3-evdev')
    if a.list:
        for p in evdev.list_devices():
            print(p, evdev.InputDevice(p).name)
        return

    dev = wait_for_touchpad(evdev, a.device, a.wait)
    caps = dev.capabilities(absinfo=True)
    caps.pop(e.EV_SYN, None)
    info = {c: ai for c, ai in caps.get(e.EV_ABS, [])}
    if e.ABS_MT_POSITION_X not in info or e.ABS_MT_POSITION_Y not in info:
        sys.exit('%s (%s) is not a multitouch touchpad' % (dev.path, dev.name))
    mx = (info[e.ABS_MT_POSITION_X].max - info[e.ABS_MT_POSITION_X].min) * a.margin
    my = (info[e.ABS_MT_POSITION_Y].max - info[e.ABS_MT_POSITION_Y].min) * a.margin
    widen = {e.ABS_X: mx, e.ABS_MT_POSITION_X: mx, e.ABS_Y: my, e.ABS_MT_POSITION_Y: my}
    caps[e.EV_ABS] = [
        (c, ai._replace(min=ai.min - int(widen[c]), max=ai.max + int(widen[c])) if c in widen else ai)
        for c, ai in caps[e.EV_ABS]]
    res_x = info[e.ABS_MT_POSITION_X].resolution or 30
    res_y = info[e.ABS_MT_POSITION_Y].resolution or 30

    kw = {}
    try:
        kw['input_props'] = dev.input_props()
    except AttributeError:
        print('warning: python-evdev too old for input_props; upgrade to >=1.6', file=sys.stderr)
    try:
        ui = UInput(events=caps, name=dev.name + ' (accel)', vendor=dev.info.vendor,
                    product=dev.info.product, version=dev.info.version,
                    bustype=dev.info.bustype, **kw)
    except (OSError, PermissionError) as err:
        sys.exit('cannot create uinput device (run as root? modprobe uinput?): %s' % err)
    inertia = wheel = None
    if a.inertia:
        try:
            wheel = UInput(events={
                e.EV_REL: [REL_X, REL_Y, REL_WHEEL, REL_HWHEEL, REL_WHEEL_HI_RES, REL_HWHEEL_HI_RES],
                e.EV_KEY: [BTN_LEFT, BTN_RIGHT, BTN_MIDDLE]}, name='scroll-accel inertia')
        except (OSError, PermissionError) as err:
            ui.close()
            sys.exit('cannot create inertia uinput device: %s' % err)
        inertia = Inertia(a.inertia_tau, a.inertia_scale, a.inertia_start, invert=a.inertia_invert)
    tr = Transformer(Curve(a.base, a.gmax, a.v0, a.v1, a.power), res_x, res_y, mx, my, a.smooth)

    try:
        dev.grab()
    except OSError as err:
        ui.close()
        if wheel: wheel.close()
        sys.exit('cannot grab %s (another instance running?): %s' % (dev.path, err))
    # systemd stops us with SIGTERM: leave through the normal cleanup path
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    print('accelerating %s (%s) -> %s' % (dev.path, dev.name, ui.device.path), file=sys.stderr)
    frame, dropped = [], False

    def handle(ev):
        nonlocal frame, dropped
        if ev.type == EV_SYN:
            if ev.code == SYN_DROPPED:
                frame, dropped = [], True
            elif ev.code == SYN_REPORT:
                if dropped:
                    # state of the real pad is unknown: lift everything on the clone
                    dropped, frame = False, []
                    if inertia: inertia.cancel()
                    for t, c, v in tr.release_all():
                        ui.write(t, c, v)
                    ui.syn()
                    return
                for t, c, v in tr.process(frame, ev.timestamp()):
                    ui.write(t, c, v)
                ui.syn()
                frame = []
                if inertia:
                    if tr.touched:
                        inertia.cancel()
                    if tr.release:
                        inertia.release(*tr.release, time.monotonic())
        else:
            frame.append((ev.type, ev.code, ev.value))

    try:
        while True:
            if select.select([dev.fd], [], [], inertia.timeout() if inertia else None)[0]:
                for ev in dev.read():
                    handle(ev)
            if inertia:
                evs = inertia.tick(time.monotonic())
                for c, v in evs:
                    wheel.write(e.EV_REL, c, v)
                if evs:
                    wheel.syn()
    except KeyboardInterrupt:
        pass
    except OSError as err:          # e.g. the touchpad went away
        print('input error: %s' % err, file=sys.stderr)
        return 1
    finally:
        try: dev.ungrab()
        except Exception: pass
        ui.close()
        if wheel: wheel.close()


if __name__ == '__main__':
    sys.exit(main() or 0)
