import requests
import time
import secrets
import string
import os
from pathlib import Path
from datetime import datetime, timedelta
from mcp.server.fastmcp import FastMCP

# Inisialisasi FastMCP
mcp = FastMCP("CortexXDR-Manager")

def load_dotenv(dotenv_path: str = ".env") -> None:
    # Cari .env relatif ke file ini agar tetap ketemu meski cwd berubah
    base_dir = Path(__file__).resolve().parent
    env_file = Path(dotenv_path)
    if not env_file.is_absolute():
        env_file = base_dir / env_file

    if not env_file.exists():
        return

    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()

        if (value.startswith('"') and value.endswith('"')) or (
            value.startswith("'") and value.endswith("'")
        ):
            value = value[1:-1]

        if key and key not in os.environ:
            os.environ[key] = value


def get_required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


load_dotenv()

def get_bool_env(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


# Konfigurasi env
CORTEX_URL = get_required_env("CORTEX_URL")
API_KEY = get_required_env("API_KEY")
API_KEY_ID = get_required_env("API_KEY_ID")
USE_ENV_PROXY = get_bool_env("USE_ENV_PROXY", default=False)
REQUEST_TIMEOUT_SECONDS = float(os.getenv("REQUEST_TIMEOUT_SECONDS", "30"))

SESSION = requests.Session()
SESSION.trust_env = USE_ENV_PROXY

def get_headers():
    nonce = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(64))
    timestamp = str(int(time.time() * 1000))
    return {
        "x-xdr-auth-id": str(API_KEY_ID),
        "Authorization": API_KEY,
        "Content-Type": "application/json"
    }


def post_json(endpoint: str, payload: dict) -> dict:
    response = SESSION.post(
        endpoint,
        headers=get_headers(),
        json=payload,
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return response.json()

@mcp.tool()
def get_active_agents():
    """Mengambil daftar host/agent yang aktif dan statusnya protected."""
    endpoint = f"{CORTEX_URL}/public_api/v1/endpoints/get_endpoints"
    payload = {"request_data": {"filters": [{"field": "endpoint_status", "operator": "in", "value": ["connected"]}]}}

    try:
        return post_json(endpoint, payload)
    except requests.exceptions.RequestException as e:
        return {"error": f"Request failed: {e}"}

@mcp.tool()
def get_recent_alerts(hours: int = 24):
    """Mendapatkan daftar alert dalam kurun waktu tertentu (default 24 jam)."""
    endpoint = f"{CORTEX_URL}/public_api/v1/alerts/get_alerts"
    # Logika filter waktu Unix timestamp bisa ditambahkan di sini
    payload = {"request_data": {}} 

    try:
        return post_json(endpoint, payload)
    except requests.exceptions.RequestException as e:
        return {"error": f"Request failed: {e}"}

@mcp.tool()
def get_executive_summary(days_ago: int = 1):
    """
    Menghasilkan ringkasan eksekutif untuk periode tertentu (default 1 hari terakhir).
    Mengembalikan statistik jumlah alert, insiden, klasifikasi, dan status tindakan.
    """
    # 1. Hitung Range Waktu (Epoch Milliseconds)
    end_time = int(time.time() * 1000)
    start_time = int((datetime.now() - timedelta(days=days_ago)).timestamp() * 1000)

    # 2. Query Alerts
    alert_endpoint = f"{CORTEX_URL}/public_api/v1/alerts/get_alerts"
    alert_payload = {
        "request_data": {
            "filters": [
                {"field": "creation_time", "operator": "gte", "value": start_time},
                {"field": "creation_time", "operator": "lte", "value": end_time}
            ]
        }
    }
    
    # Query Incidents
    incident_endpoint = f"{CORTEX_URL}/public_api/v1/incidents/get_incidents"
    incident_payload = {
        "request_data": {
            "filters": [
                {"field": "creation_time", "operator": "gte", "value": start_time}
            ]
        }
    }

    try:
        alert_res = post_json(alert_endpoint, alert_payload)
        incid_res = post_json(incident_endpoint, incident_payload)

        alerts = alert_res.get("reply", {}).get("alerts", [])
        incidents = incid_res.get("reply", {}).get("incidents", [])

        # Pengolahan Data
        summary = {
            "periode": {
                "mulai": datetime.fromtimestamp(start_time/1000).strftime('%Y-%m-%d %H:%M WIB'),
                "selesai": datetime.fromtimestamp(end_time/1000).strftime('%Y-%m-%d %H:%M WIB')
            },
            "total_alerts": len(alerts),
            "total_incidents": len(incidents),
            "incidents_details": [
                {
                    "id": inc.get("incident_id"),
                    "description": inc.get("description"),
                    "status": inc.get("status"),
                    "category": inc.get("incident_sources")
                } for inc in incidents[:5] # Ambil 5 teratas saja agar tidak kepanjangan
            ]
        }
        
        return summary

    except requests.exceptions.RequestException as e:
        return {"error": f"Request failed: {e}"}
    except Exception as e:
        return {"error": f"Unexpected error: {e}"}

if __name__ == "__main__":
    mcp.run()
