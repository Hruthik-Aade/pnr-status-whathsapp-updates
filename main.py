import os
import time
import json
import re
import http.client
from twilio.rest import Client
from dotenv import load_dotenv

# ==============================
# Load environment variables
# ==============================
load_dotenv()

PNR_NUMBER = os.getenv("PNR_NUMBER")
CHECK_INTERVAL = int(os.getenv("CHECK_INTERVAL", 1800))
STATE_FILE = "state.json"

RAPIDAPI_KEY = os.getenv("RAPIDAPI_KEY")

TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
FROM_WHATSAPP = os.getenv("FROM_WHATSAPP")
TO_WHATSAPP = os.getenv("TO_WHATSAPP")

# ==============================
# Load & Save State
# ==============================
def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r") as f:
            return json.load(f)
    return {"last_status": None, "last_wl": None}

def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f)

# ==============================
# WhatsApp Alert
# ==============================
def send_whatsapp(message):
    client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
    client.messages.create(
        body=message,
        from_=FROM_WHATSAPP,
        to=TO_WHATSAPP
    )

# ==============================
# Fetch PNR from RapidAPI
# ==============================
def get_pnr_status():
    try:
        conn = http.client.HTTPSConnection(
            "irctc-indian-railway-pnr-status.p.rapidapi.com"
        )

        headers = {
            "x-rapidapi-key": RAPIDAPI_KEY,
            "x-rapidapi-host": "irctc-indian-railway-pnr-status.p.rapidapi.com"
        }

        conn.request("GET", f"/getPNRStatus/{PNR_NUMBER}", headers=headers)
        res = conn.getresponse()

        data = json.loads(res.read().decode("utf-8"))

        if not data.get("success"):
            return None, None

        pnr_data = data.get("data", {})
        passenger_list = pnr_data.get("passengerList", [])

        if not passenger_list:
            return None, None

        status = passenger_list[0].get("currentStatusDetails")
        chart_status = pnr_data.get("chartStatus")

        return status, chart_status

    except Exception as e:
        print("❌ Error fetching PNR:", e)
        return None, None

# ==============================
# WL Parser
# ==============================
def parse_wl(status):
    match = re.search(r"WL/(\d+)", status)
    return int(match.group(1)) if match else 0

# ==============================
# Main Logic
# ==============================
def check_pnr():
    state = load_state()
    old_status = state["last_status"]
    old_wl = state["last_wl"]

    status, chart_status = get_pnr_status()
    if not status:
        return False  # no status fetched, continue

    new_wl = parse_wl(status)
    print(f"Old: {old_status} | New: {status}")

    # First run: send startup message
    if old_status is None:
        send_whatsapp(f"🚆 PNR Monitor Started\nPNR: {PNR_NUMBER}\nCurrent Status: {status}\nChart Status: {chart_status}")
        state["last_status"] = status
        state["last_wl"] = new_wl
        save_state(state)
        return True  # continue monitoring

    alert = ""

    # WL reduced alert
    if status.startswith("WL") and new_wl < old_wl:
        alert = f"🚆 PNR {PNR_NUMBER} WL Reduced\nOld WL: {old_wl}\nNew WL: {new_wl}"

    # CNF / RAC / CAN status alert
    elif status.startswith(("CNF", "RAC", "CAN")) and status != old_status:
        alert = f"🚆 PNR {PNR_NUMBER} Status Updated!\nNew Status: {status}"

    if alert:
        send_whatsapp(alert)
        print("📩 WhatsApp alert sent!")

    # Save state
    state["last_status"] = status
    state["last_wl"] = new_wl
    save_state(state)

    # ✅ Stop script if CNF or CANCELLED
    if status.startswith(("CNF", "CAN")):
        print(f"🎉 Ticket {status}, stopping monitor!")
        send_whatsapp(f"🎉 PNR {PNR_NUMBER} Status: {status}. Monitoring stopped.")
        return False

    return True  # continue monitoring

# ==============================
# Run Forever
# ==============================
if __name__ == "__main__":
    print("🚀 PNR Monitor Started (RapidAPI + WhatsApp)")
    while True:
        try:
            keep_running = check_pnr()
            if not keep_running:
                break  # stop if CNF or CANCELLED
        except Exception as e:
            print("❌ Runtime Error:", e)
        time.sleep(CHECK_INTERVAL)

