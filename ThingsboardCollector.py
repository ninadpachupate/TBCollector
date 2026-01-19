# ThingsboardCollector.py (improved)
import time, json, struct, logging, os, sys
from datetime import datetime, timezone
import paho.mqtt.client as mqtt

# --- pymodbus import with fallback ---
try:
    # older examples
    from pymodbus.client.sync import ModbusTcpClient
except Exception:
    try:
        # newer pymodbus organizes client here
        from pymodbus.client import ModbusTcpClient
    except Exception:
        logging.error("pymodbus is not installed or import failed. Install with: pip install pymodbus==2.5.3")
        raise

# logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")

# load config
cfg_path = "config.json"
if not os.path.exists(cfg_path):
    logging.error("config.json not found in %s", os.getcwd())
    sys.exit(1)

with open(cfg_path, "r") as f:
    cfg = json.load(f)

# ThingsBoard MQTT config
TH_HOST = cfg.get("thingsboard_host", "ThingsBoardHost_url")
TH_PORT = int(cfg.get("thingsboard_port", ####))
USE_TLS = cfg.get("use_tls", False)
DEVICE_TOKEN = cfg.get("device_token", "YourDevieToken")

# PLC config
PLC_IP = cfg.get("plc_ip", "###.###.#.##")
PLC_PORT = int(cfg.get("plc_port", 502))
POLL_INTERVAL = float(cfg.get("poll_interval", 5))
TBUFFER_FILE = cfg.get("buffer_file", "tb_buffer.json")
UNIT_ID = int(cfg.get("unit_id", 1))

TAGS = cfg.get("tags", [])

# --- helpers ---
def normalize_address(addr):
    """Allow input either as 0-based address or 40001-style register number."""
    try:
        a = int(addr)
    except Exception:
        return int(addr)  # will raise later
    if a >= 40001:
        return a - 40001
    return a

def read_float_from_registers(regs):
    try:
        b = struct.pack(">HH", regs[0], regs[1])
        return struct.unpack(">f", b)[0]
    except Exception:
        return None

def read_plc_tags(client, tags_cfg):
    readings = {}
    for t in tags_cfg:
        name = t["name"]
        raw_addr = int(t["address"])
        addr = normalize_address(raw_addr)
        datatype = t.get("datatype", "float").lower()
        count = int(t.get("count", 2 if datatype == "float" else 1))
        try:
            rr = client.read_holding_registers(addr, count=count, unit=UNIT_ID)
            if rr is None:
                logging.warning("Modbus returned None for %s (addr %s)", name, addr)
                readings[name] = None
                continue
            if hasattr(rr, "isError") and rr.isError():
                logging.warning("Modbus error for %s addr=%s: %s", name, addr, rr)
                readings[name] = None
                continue
            regs = getattr(rr, "registers", None)
            if not regs:
                logging.warning("No registers returned for %s addr=%s", name, addr)
                readings[name] = None
                continue
            if datatype == "float" and len(regs) >= 2:
                readings[name] = read_float_from_registers(regs[:2])
            elif datatype == "int" and len(regs) >= 1:
                readings[name] = regs[0]
            else:
                readings[name] = regs[0] if regs else None
        except Exception:
            logging.exception("Exception reading tag %s at %s", name, addr)
            readings[name] = None
    return readings

# buffer helpers
def buffer_push(entry):
    arr = []
    if os.path.exists(TBUFFER_FILE):
        try:
            with open(TBUFFER_FILE, "r") as f:
                arr = json.load(f)
        except Exception:
            arr = []
    arr.append(entry)
    with open(TBUFFER_FILE, "w") as f:
        json.dump(arr, f)

def buffer_pop_all():
    if not os.path.exists(TBUFFER_FILE):
        return []
    try:
        with open(TBUFFER_FILE, "r") as f:
            arr = json.load(f)
    except Exception:
        arr = []
    try:
        os.remove(TBUFFER_FILE)
    except:
        pass
    return arr

# MQTT helpers
mqtt_client = None
mqtt_connected = False

def on_connect(client, userdata, flags, rc):
    global mqtt_connected
    if rc == 0:
        mqtt_connected = True
        logging.info("MQTT connected to %s:%s", TH_HOST, TH_PORT)
    else:
        logging.warning("MQTT connect returned rc=%s", rc)

def on_disconnect(client, userdata, rc):
    global mqtt_connected
    mqtt_connected = False
    logging.warning("MQTT disconnected (rc=%s)", rc)

def mqtt_connect():
    global mqtt_client, mqtt_connected
    mqtt_client = mqtt.Client()
    mqtt_client.username_pw_set(DEVICE_TOKEN, password=None)
    mqtt_client.on_connect = on_connect
    mqtt_client.on_disconnect = on_disconnect
    if USE_TLS:
        mqtt_client.tls_set()
    try:
        mqtt_client.connect(TH_HOST, TH_PORT, keepalive=60)
        mqtt_client.loop_start()
        timeout = 5
        t0 = time.time()
        while not mqtt_connected and (time.time() - t0) < timeout:
            time.sleep(0.1)
        if not mqtt_connected:
            logging.warning("MQTT did not connect within timeout. Check host, port, token.")
        return mqtt_connected
    except Exception:
        logging.exception("MQTT connect exception (host=%s port=%s)", TH_HOST, TH_PORT)
        return False

def mqtt_publish_telemetry(payload_dict):
    topic = "v1/devices/me/telemetry"
    try:
        if mqtt_connected:
            payload_json = json.dumps(payload_dict)
            rc = mqtt_client.publish(topic, payload_json, qos=0)
            rc.wait_for_publish()
            logging.info("Published telemetry: %s", payload_json)
            return True
        else:
            logging.warning("Not connected to MQTT; buffering payload")
            buffer_push({"ts": datetime.now(timezone.utc).isoformat(), "payload": payload_dict})
            return False
    except Exception:
        logging.exception("Publish exception; buffering payload")
        buffer_push({"ts": datetime.now(timezone.utc).isoformat(), "payload": payload_dict})
        return False

def flush_buffer():
    buffered = buffer_pop_all()
    if not buffered:
        return
    logging.info("Flushing %d buffered entries", len(buffered))
    for entry in buffered:
        if "payload" in entry:
            ok = mqtt_publish_telemetry(entry["payload"])
            if not ok:
                buffer_push(entry)
                break

# main loop
def main():
    logging.info("Starting ThingsBoard Collector")
    if not DEVICE_TOKEN:
        logging.error("device_token is empty in config.json")
        return

    # MQTT
    connected = mqtt_connect()
    if not connected:
        logging.warning("Initial MQTT connect failed; will retry in loop")

    # Modbus client
    client = ModbusTcpClient(PLC_IP, port=PLC_PORT)
    if not client.connect():
        logging.warning("Could not connect to Modbus at %s:%s (will retry)", PLC_IP, PLC_PORT)

    try:
        while True:
            if not mqtt_connected:
                mqtt_connect()
            if mqtt_connected:
                flush_buffer()

            # Ensure modbus connected (client.connect() returns True/False)
            if not client.connect():
                client = ModbusTcpClient(PLC_IP, port=PLC_PORT)
                if not client.connect():
                    logging.error("Modbus reconnect failed; sleeping %s seconds", POLL_INTERVAL)
                    time.sleep(POLL_INTERVAL)
                    continue

            readings = read_plc_tags(client, TAGS)
            logging.info("Readings: %s", readings)

            telemetry = {}
            for k, v in readings.items():
                if v is None:
                    continue
                key = str(k).strip().replace("/", ".")
                telemetry[key] = v

            if telemetry:
                mqtt_publish_telemetry(telemetry)
            else:
                logging.debug("No telemetry to send")

            time.sleep(POLL_INTERVAL)
    except KeyboardInterrupt:
        logging.info("Stopping collector")
    finally:
        try:
            if mqtt_client:
                mqtt_client.loop_stop()
                mqtt_client.disconnect()
        except:
            pass
        client.close()

if __name__ == "__main__":
    main()