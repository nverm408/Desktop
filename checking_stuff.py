#%%
import argparse
from html import parser
import os
import re
import time
import random
import sys
 
import requests
import pandas as pd
from bs4 import BeautifulSoup

## -------------- General Configurations -------------- ##

Data_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
OUTPUT_FILE = os.path.join(Data_dir, "noaa_incidents.csv")
INCIDENT_REGISTRY_FILE = os.path.join(Data_dir, "incident_registry.csv")
os.makedirs(Data_dir, exist_ok=True)

NOAA_INCIDENT_URL = "https://incidentnews.noaa.gov/incident/{}"
PACIFIC_STATES = {"CA", "OR", "WA"}  # add "AK", "HI", etc. if you want to widen scope (starting w Pacific states for simplicity's sake, will expand later if needed)
HEADERS = {
    "User-Agent": "Mozilla/5.0 (research project; contact: hi.navi101@gmail.com)"
}
 
REQUEST_DELAY_SECONDS = (1.0, 2.0) 
REQUEST_TIMEOUT_SECONDS = 15
DEFAULT_START_ID = 6200


def get_session():
    """Create one reusable HTTP session for connection reuse across requests."""
    session = requests.Session()
    session.headers.update(HEADERS)
    return session

def incident_exists(incident_number, session=None):
    """
    Checks if an incident page exists on the NOAA website using a lightweight HEAD request.
    Falls back to a streamed GET request if the server rejects HEAD.
    """
    session = session or get_session()
    url = NOAA_INCIDENT_URL.format(incident_number)
    try:
        response = session.head(
            url,
            allow_redirects=True,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        if response.status_code == 405:
            response.close()
            response = session.get(
                url,
                stream=True,
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
        exists = response.status_code == 200
        response.close()
        return exists
    except requests.RequestException:
        return False

def get_incident_start(starting_number, lookahead=10, silent=False, session=None):
    """
    Finds the latest continuous incident number by walking upward 
    and checking page availability using incident_exists().
    Includes a lookahead window to handle sequential gaps in NOAA's IDs.
    """
    incident_number = int(starting_number)
    latest_found = incident_number - 1
    consecutive_failures = 0
    session = session or get_session()
    
    while consecutive_failures < lookahead:
        if incident_exists(incident_number, session=session):
            latest_found = incident_number
            consecutive_failures = 0
            if not silent:
                print(f"Incident {incident_number} exists")
        else:
            consecutive_failures += 1
            if not silent:
                print(f"Incident {incident_number} does not exist (failure {consecutive_failures}/{lookahead})")
        incident_number += 1
        # Availability checks are requests too, so they use the same delay
        # policy as full page downloads.
        time.sleep(random.uniform(*REQUEST_DELAY_SECONDS))
        
    if not silent:
        print(f"Latest incident appears to be {latest_found}")
    return latest_found



def load_incident_registry(path=INCIDENT_REGISTRY_FILE):
    """Return the saved incident IDs from the registry csv, if present."""
    if not os.path.exists(path):
        return []

    try:
        registry = pd.read_csv(path)
    except (pd.errors.EmptyDataError, ValueError):
        return []

    if "incident_id" not in registry.columns:
        return []

    ids = pd.to_numeric(registry["incident_id"], errors="coerce")
    return sorted({int(value) for value in ids.dropna().tolist()})


incident_list = load_incident_registry()


def save_incident_registry(incident_ids):
    """Save the incident list to a CSV file for reference."""
    df = pd.DataFrame({"incident_id": sorted(set(int(i) for i in incident_ids))})
    df.to_csv(INCIDENT_REGISTRY_FILE, index=False)


def main():
    parser = argparse.ArgumentParser(description="NOAA Incident Registry Builder")
    parser.add_argument("--end", type=int, help="End incident ID (if not provided, uses get_incident_start to find latest)")
    parser.add_argument("--silent", action="store_true", help="Run with minimal output")
    parser.add_argument("--lookahead", type=int, default=10, help="Number of consecutive missing IDs to check (default: 10)")
    if "ipykernel" in sys.modules:
        args = parser.parse_args([])
    else:
        args = parser.parse_args()

    with get_session() as session:
        incident_list[:] = load_incident_registry()
        if not incident_list:
            seed_id = DEFAULT_START_ID
            while incident_exists(seed_id, session=session):
                incident_list.append(seed_id)
                if not args.silent:
                    print(f"Added incident {seed_id} to registry")
                seed_id += 1
                time.sleep(random.uniform(*REQUEST_DELAY_SECONDS))

        start_for_discovery = incident_list[-1] + 1 if incident_list else DEFAULT_START_ID
        end_id = args.end if args.end is not None else get_incident_start(
            start_for_discovery,
            lookahead=args.lookahead,
            silent=args.silent,
            session=session,
        )

        if not args.silent:
            print(f"Checking for new incidents from {start_for_discovery} onwards (up to {end_id})...")

        registered_set = set(incident_list)
        for incident_number in range(start_for_discovery, end_id + 1):
            if incident_number in registered_set:
                continue
            if incident_exists(incident_number, session=session):
                incident_list.append(incident_number)
                registered_set.add(incident_number)
                if not args.silent:
                    print(f"Added incident {incident_number} to registry")
            time.sleep(random.uniform(*REQUEST_DELAY_SECONDS))

        incident_list.sort()
        save_incident_registry(incident_list)
        if not args.silent:
            print(f"Saved {len(incident_list)} incidents to {INCIDENT_REGISTRY_FILE}")


if __name__ == "__main__":
    main()