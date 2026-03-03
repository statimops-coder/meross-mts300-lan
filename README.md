# meross-mts300-lan

Standalone Python script to read and control a **Meross MTS300 Thermostat** over LAN — no Home Assistant, no cloud MQTT, no `meross-iot` library.

Reverse-engineered from device traces and field documentation found in [krahabb/meross_lan#557](https://github.com/krahabb/meross_lan/issues/557).

---

## Why this exists

Every existing Python approach failed on the MTS300:

| Approach | What happens |
|---|---|
| `meross-iot` GET with `{}` payload | Device ignores it (push-only via cloud MQTT) |
| Local HTTP POST with `{}` | Connection aborted |
| AES-encrypted payloads | No response |
| Cloud MQTT GET | Silence |

**The fix:** the payload must be `{"control": [{"channel": 0}]}`. An empty object does nothing.

A second non-obvious quirk specific to the MTS300: temperatures are encoded **×100** (e.g. `2200` = 22.0 °C). Every other Meross device uses ×10.

---

## Requirements

```
pip install requests
```

Python 3.10+ (uses `X | Y` type union syntax in one hint; trivially removable for older Python).

---

## Setup

Edit the three constants at the top of `thermostat.py`:

```python
DEVICE_IP   = "192.168.1.XXX"     # LAN IP of your MTS300
DEVICE_UUID = "YOUR_DEVICE_UUID"  # 32-char hex UUID
DEVICE_KEY  = "YOUR_DEVICE_KEY"   # 32-char hex local key
```

### Finding your credentials

**Option A — meross_lan (easiest):**  
Install the Home Assistant integration once, go to *Diagnostics → System Info*, copy the UUID and key, then uninstall it.

**Option B — mitmproxy:**  
Proxy your phone, open the Meross app, watch the initial MQTT `CONNECT` packet — UUID and key are in the username/password fields.

**Option C — Wireshark:**  
Capture your LAN during device pairing. The key is sent in plaintext in the MQTT handshake.

---

## Usage

```bash
python3 thermostat.py              # full status (default)
python3 thermostat.py status       # full status
python3 thermostat.py raw          # raw JSON from device
python3 thermostat.py set-heat 70  # set heat target to 70°F
python3 thermostat.py set-cool 76  # set cool target to 76°F
python3 thermostat.py mode auto    # off | heat | cool | auto
python3 thermostat.py on
python3 thermostat.py off
```

**Example output:**
```
=== MTS300 Status ===
  Current temp:   71.6°F  (22.0°C)
  Sensor temp:    71.6°F  (22.0°C)
  Humidity:       75.5%
  Mode:           AUTO
  Work:           manual
  Heat target:    68.9°F  (20.5°C)
  Cool target:    73.4°F  (23.0°C)

  Active outputs:
    Fan:          active (L1)
    Heating:      idle
    Cooling:      idle
    Aux heat:     idle
    Humid ctrl:   idle
  Fan setting:    on-hold, speed=auto, hold=permanent
```

---

## Protocol reference

```
Namespace:  Appliance.Control.Thermostat.ModeC
Endpoint:   http://<DEVICE_IP>/config  (POST)
Signing:    MD5(messageId + KEY + timestamp)
            Device does NOT validate the key over LAN

GET payload:  {"control": [{"channel": 0}]}
SET payload:  {"control": [{"channel": 0, <fields to change>}]}

Field reference (from meross_lan R&D docs):
  mode:      0=off  1=heat  2=cool  3=auto
  work:      1=manual  2=schedule
  fMode:     0=auto-fan  1=on(hold)
  speed:     0=auto  1=low  2=mid  3=high
  hTime:     hold time in minutes (99999=permanent)
  fStatus:   current fan state  (0=idle 1-3=active levels)
  hStatus:   heat output level  (0=idle 1-3=active)
  cStatus:   cool output level  (0=idle 1-2=active)
  aStatus:   aux heat level     (0=idle 1-3=active)
  hdStatus:  0=idle  1=dehumidifying  2=humidifying
  humi:      humidity ×10  (755 = 75.5%)
  temps:     ×100  (2200 = 22.0°C)  ← MTS300 ONLY, others use ×10
```

---

## Credits

Protocol traced from community analysis at  
[github.com/krahabb/meross_lan/issues/557](https://github.com/krahabb/meross_lan/issues/557)
