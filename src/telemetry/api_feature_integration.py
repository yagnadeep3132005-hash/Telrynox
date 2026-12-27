
import os
import requests
import pandas as pd

from dotenv import load_dotenv
from pathlib import Path

from src.telemetry.feature_engineering import (
    create_telemetry_features,
    check_telemetry_quality
)

# 1. Load project environment variables
PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

API_URL = "http://127.0.0.1:8001"

CUSTOMER_ID = "dev-customer-001"
EMAIL = os.getenv("TELRYNOX_TEST_A_EMAIL")
PASSWORD = os.getenv("TELRYNOX_TEST_A_PASSWORD")

if not EMAIL or not PASSWORD:
    raise ValueError("Customer A test credentials are missing.")

# 2. Authenticate with Telrynox API
login_response = requests.post(
    f"{API_URL}/auth/login",
    json={
        "customer_id": CUSTOMER_ID,
        "email": EMAIL,
        "password": PASSWORD
    },
    timeout=15
)

login_response.raise_for_status()

access_token = login_response.json()["access_token"]

print("Customer authentication successful.")

# 3. Retrieve telemetry from the authenticated API
telemetry_response = requests.get(
    f"{API_URL}/telemetry",
    params={
        "entity_id": "Yagnadeepsinh",
        "limit": 1000
    },
    headers={
        "Authorization": f"Bearer {access_token}"
    },
    timeout=30
)

telemetry_response.raise_for_status()

response_data = telemetry_response.json()

print("Telemetry API retrieval successful.")
print("Records retrieved:", response_data["total_records"])

# 4. Convert API telemetry into a DataFrame
df = pd.DataFrame(response_data["telemetry"])

if df.empty:
    raise ValueError("No telemetry records returned by the API.")

print("\nRaw API DataFrame shape:", df.shape)

# 5. Inspect telemetry quality
check_telemetry_quality(df)

# 6. Generate engineered features
features = create_telemetry_features(df)

print("\nFeature engineering successful.")
print("Engineered DataFrame shape:", features.shape)

print("\nEngineered columns:")
print(features.columns.tolist())

print("\nLatest engineered observations:")
print(features.tail())

print("\nIntegration pipeline completed successfully.")
