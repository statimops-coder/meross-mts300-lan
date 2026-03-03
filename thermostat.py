#!/usr/bin/env python3
"""
meross-mts300-lan — Standalone LAN interface for the Meross MTS300 Thermostat
No Home Assistant. No cloud MQTT. No meross-iot library.

PROTOCOL (reverse-engineered):
  - Local HTTP POST to http://<DEVICE_IP>/config
  - Namespace: Appliance.Control.Thermostat.ModeC
  - GET payload MUST be {"control": [{"channel": 0}]}  ← {} does NOT work
  - Response key is "control" (not "modeC")
  - Temperatures are ×100 (e.g. 2200 = 22.0 °C)  ← MTS300-specific; most Meross devices use ×10
  - Signing: MD5(messageId + KEY + timestamp) — device doesn't validate the key on LAN

FINDING YOUR CREDENTIALS:
  Option A — Meross App + mitmproxy: intercept the initial MQTT connect packet
  Option B — https://github.com/krahabb/meross_lan (see Diagnostics → System Info)
  Option C — Wireshark on your LAN during pairing

FIELD REFERENCE (from https://github.com/krahabb/meross_lan/issues/557):
  mode:      0=off  1=heat  2=cool  3=auto
  work:      1=manual  2=schedule
  fMode:     0=auto-fan  1=on(hold)
  speed:     0=auto  1=low  2=mid  3=high
  hTime:     hold time in minutes (99999 = permanent)
  fStatus:   current fan state  (0=idle 1=on 2=mid 3=high)
  hStatus:   heat output level  (0=idle 1-3=active)
  cStatus:   cool output level  (0=idle 1-2=active)
  aStatus:   aux heat level     (0=idle 1-3=active)
  hdStatus:  0=idle  1=dehumidifying  2=humidifying
  humi:      humidity ×10 (755 = 75.5 %)

USAGE:
  python3 thermostat.py                   # same as status
  python3 thermostat.py status            # full readable status
  python3 thermostat.py raw               # raw JSON
  python3 thermostat.py set-heat <°F>     # set heat target
  python3 thermostat.py set-cool <°F>     # set cool target
  python3 thermostat.py mode <off|heat|cool|auto>
  python3 thermostat.py on / off
"""

import hashlib, json, sys, time, uuid as uuidlib
import requests

# ── CONFIG ──────────────────────────────────────────────────────────────────
DEVICE_IP   = "192.168.1.XXX"          # LAN IP of your MTS300
DEVICE_UUID = "YOUR_DEVICE_UUID"       # 32-char hex UUID from Meross app / meross_lan
DEVICE_KEY  = "YOUR_DEVICE_KEY"        # 32-char hex local key
# ────────────────────────────────────────────────────────────────────────────

MODE_MAP  = {0: "off", 1: "heat", 2: "cool", 3: "auto"}
MODE_RMAP = {v: k for k, v in MODE_MAP.items()}


def c_x100_to_f(c_x100: int) -> float:
    return round(c_x100 / 100 * 9 / 5 + 32, 1)


def f_to_c_x100(f: float) -> int:
    return round((f - 32) * 5 / 9 * 100)


def _post(namespace: str, payload: dict, method: str = "GET") -> dict:
    ts  = int(time.time())
    mid = uuidlib.uuid4().hex
    sign = hashlib.md5((mid + DEVICE_KEY + str(ts)).encode()).hexdigest()
    body = {
        "header": {
            "from":           "/app/0-0/subscribe",
            "messageId":      mid,
            "method":         method,
            "namespace":      namespace,
            "payloadVersion": 1,
            "sign":           sign,
            "timestamp":      ts,
            "triggerSrc":     "Android",
            "uuid":           DEVICE_UUID,
        },
        "payload": payload,
    }
    r = requests.post(f"http://{DEVICE_IP}/config", json=body, timeout=5)
    r.raise_for_status()
    return r.json().get("payload", {})


def get_state() -> dict | None:
    """Return thermostat state for channel 0."""
    p = _post("Appliance.Control.Thermostat.ModeC", {"control": [{"channel": 0}]})
    controls = p.get("control", [])
    return controls[0] if controls else None


def set_state(mode=None, heat_f=None, cool_f=None, onoff=None) -> dict | None:
    """Partial SET — only supplied fields are changed."""
    current = get_state()
    if current is None:
        raise RuntimeError("Could not read current thermostat state")

    update: dict = {"channel": 0}

    if mode is not None:
        update["mode"] = MODE_RMAP[mode] if isinstance(mode, str) else int(mode)

    if heat_f is not None:
        tgt = dict(current.get("targetTemp", {}))
        tgt["heat"] = f_to_c_x100(heat_f)
        update["targetTemp"] = tgt

    if cool_f is not None:
        tgt = dict(current.get("targetTemp", {}))
        tgt["cold"] = f_to_c_x100(cool_f)
        update["targetTemp"] = tgt

    if onoff is not None:
        if onoff == 0:
            update["mode"] = 0  # off
        else:
            cur_mode = current.get("mode", 3)
            update["mode"] = cur_mode if cur_mode != 0 else 3  # restore auto if was off

    _post("Appliance.Control.Thermostat.ModeC", {"control": [update]}, method="SET")
    return get_state()


# ── Commands ──────────────────────────────────────────────────────────────

def cmd_status():
    state = get_state()
    if not state:
        print("❌  Could not read thermostat state")
        return

    cur  = state.get("currentTemp", 0)
    sens = state.get("sensorTemp", cur)
    mode = MODE_MAP.get(state.get("mode", 0), "?")
    work = "manual" if state.get("work") == 1 else "schedule"
    tgt  = state.get("targetTemp", {})
    more = state.get("more", {})
    fan  = state.get("fan", {})
    humi = more.get("humi", 0)

    print("=== MTS300 Status ===")
    print(f"  Current temp:   {c_x100_to_f(cur)}°F  ({cur / 100:.1f}°C)")
    print(f"  Sensor temp:    {c_x100_to_f(sens)}°F  ({sens / 100:.1f}°C)")
    print(f"  Humidity:       {humi / 10:.1f}%")
    print(f"  Mode:           {mode.upper()}")
    print(f"  Work:           {work}")
    print(f"  Heat target:    {c_x100_to_f(tgt.get('heat', 0))}°F  ({tgt.get('heat', 0) / 100:.1f}°C)")
    print(f"  Cool target:    {c_x100_to_f(tgt.get('cold', 0))}°F  ({tgt.get('cold', 0) / 100:.1f}°C)")
    print()
    print("  Active outputs:")
    print(f"    Fan:          {'active (L' + str(more.get('fStatus')) + ')' if more.get('fStatus') else 'idle'}")
    print(f"    Heating:      {'active (L' + str(more.get('hStatus')) + ')' if more.get('hStatus') else 'idle'}")
    print(f"    Cooling:      {'active (L' + str(more.get('cStatus')) + ')' if more.get('cStatus') else 'idle'}")
    print(f"    Aux heat:     {'active (L' + str(more.get('aStatus')) + ')' if more.get('aStatus') else 'idle'}")
    print(f"    Humid ctrl:   {'active' if more.get('hdStatus') else 'idle'}")
    fmode  = fan.get("fMode", 0)
    fspeed = fan.get("speed", 0)
    hold   = fan.get("hTime", 0)
    print(f"  Fan setting:    {'on-hold' if fmode == 1 else 'auto'}, "
          f"speed={'auto' if fspeed == 0 else fspeed}, "
          f"hold={'permanent' if hold == 99999 else str(hold) + ' min'}")


def cmd_raw():
    state = get_state()
    print(json.dumps({"control": [state]}, indent=2) if state else "{}")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"

    if cmd in ("status", "s", ""):
        cmd_status()

    elif cmd == "raw":
        cmd_raw()

    elif cmd == "set-heat":
        if len(sys.argv) < 3:
            print("Usage: thermostat.py set-heat <temp_f>"); return
        f = float(sys.argv[2])
        s = set_state(heat_f=f)
        print(f"✅  Heat target → {f}°F   (current: {c_x100_to_f(s['currentTemp'])}°F)")

    elif cmd == "set-cool":
        if len(sys.argv) < 3:
            print("Usage: thermostat.py set-cool <temp_f>"); return
        f = float(sys.argv[2])
        s = set_state(cool_f=f)
        print(f"✅  Cool target → {f}°F   (current: {c_x100_to_f(s['currentTemp'])}°F)")

    elif cmd == "mode":
        if len(sys.argv) < 3 or sys.argv[2].lower() not in MODE_RMAP:
            print(f"Usage: thermostat.py mode <{'|'.join(MODE_RMAP)}>"); return
        m = sys.argv[2].lower()
        s = set_state(mode=m)
        print(f"✅  Mode → {m.upper()}   (current: {c_x100_to_f(s['currentTemp'])}°F)")

    elif cmd == "off":
        s = set_state(onoff=0)
        print(f"✅  Thermostat OFF   (current: {c_x100_to_f(s['currentTemp'])}°F)")

    elif cmd == "on":
        s = set_state(onoff=1)
        print(f"✅  Thermostat ON (auto)   (current: {c_x100_to_f(s['currentTemp'])}°F)")

    else:
        print(__doc__)


if __name__ == "__main__":
    main()
