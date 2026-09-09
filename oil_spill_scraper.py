
# %%

## Packages imported for use in the scraper. Not all of them are used, but have been imported just in case :)
import argparse
import os
import re
import time
import random
import requests
import pandas as pd
from bs4 import BeautifulSoup
from geopy.exc import GeocoderServiceError, GeocoderTimedOut
from geopy.geocoders import ArcGIS

# Importing code which creates a running list of incident numbers
import checking_stuff

## -------------- General Configurations -------------- ##

## File information
Data_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
OUTPUT_FILE = os.path.join(Data_dir, "noaa_incidents.csv")
os.makedirs(Data_dir, exist_ok=True)

## Webscraper general set up
NOAA_INCIDENT_URL = "https://incidentnews.noaa.gov/incident/{}"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (research project; contact: hi.navi101@gmail.com)"
}
 
REQUEST_DELAY_SECONDS = (1.0, 2.0) 
REQUEST_TIMEOUT_SECONDS = 15

OUTPUT_COLUMNS = [
    "incident_number",
    "date",
    "title",
    "latitude",
    "longitude",
    "state",
    "country",
    "body_of_water",
    "primary_threat",
    "spill_amount",
    "description",
]

## Location/Geocoding general set up
GEOCODER = ArcGIS(timeout=REQUEST_TIMEOUT_SECONDS)
NOT_APPLICABLE = "Not applicable"
UNKNOWN = "Unknown"
WATER_FEATURE_TYPES = {
    "Bay", "Canal", "Channel", "Estuary", "Gulf", "Harbor", "Lake",
    "Lagoon", "Ocean", "Reservoir", "River", "Sea", "Sound", "Strait",
}

## -------------- Helper Functions -------------- ##

## Text cleaning and parsing functions
def clean_text(value):
    ## Return stripped text, or None when the value is blank.
    if value is None:
        return None
    cleaned_value = str(value).strip()
    return cleaned_value or None


def parse_coordinate(value):
    """Convert decimal or NOAA degree/minute coordinates to signed floats. Helps geolocation go smoother"""
    value = clean_text(value)
    if value is None:
        return None

    coordinate_match = re.search(
        r"(?P<degrees>[-+]?\d+(?:\.\d+)?)\s*°?"
        r"(?:\s*(?P<minutes>\d+(?:\.\d+)?)\s*[′']?)?"
        r"\s*(?P<direction>[NSEW])?",
        value,
        flags=re.IGNORECASE,
    )
    if not coordinate_match:
        return None

    degrees = float(coordinate_match.group("degrees"))
    minutes = float(coordinate_match.group("minutes") or 0)
    if minutes > 60:
        return None

    coordinate = abs(degrees) + (minutes / 60)
    direction = (coordinate_match.group("direction") or "").upper()
    if degrees < 0 or direction in {"S", "W"}:
        coordinate *= -1

    if coordinate > 180:
        coordinate -= 360
    elif coordinate < -180:
        coordinate += 360

    return coordinate


def extract_primary_threat(description):
    ## Use a description Keyword section when NOAA's field is unavailable. Sometimes the primary threat is listed there, that should be the default. But if it isn't then Keywords are scraped.
    if not description:
        return None

    keyword_match = re.search(
        r"\bKeyword:\s*(.*?)(?:\.\s*$|$)",
        str(description),
        flags=re.IGNORECASE | re.DOTALL,
    )
    return clean_text(keyword_match.group(1)) if keyword_match else None


def reverse_geocode_coordinates(latitude, longitude):
    ## Derive state, country, and body of water from incident coordinates. Tends to be one or other (body of water isn't assigned a state/country field, and vice versa)
    if pd.isna(latitude) or pd.isna(longitude):
        return {"state": UNKNOWN, "country": UNKNOWN, "body_of_water": UNKNOWN}

    try:
        location = GEOCODER.reverse(
            (float(latitude), float(longitude)),
            exactly_one=True,
        )
    except (GeocoderServiceError, GeocoderTimedOut, ValueError) as error:
        raise RuntimeError(
            f"Reverse geocoding failed for coordinates ({latitude}, {longitude})"
        ) from error

    if location is None:
        return {"state": UNKNOWN, "country": UNKNOWN, "body_of_water": UNKNOWN}

    raw = location.raw
    if raw.get("Type") in WATER_FEATURE_TYPES:
        return {
            "state": NOT_APPLICABLE,
            "country": NOT_APPLICABLE,
            "body_of_water": clean_text(
                raw.get("PlaceName") or raw.get("LongLabel") or location.address
            ) or UNKNOWN,
        }

    state = clean_text(raw.get("Region"))
    country = clean_text(raw.get("CntryName"))
    return {
        "state": state or NOT_APPLICABLE,
        "country": country or UNKNOWN,
        "body_of_water": NOT_APPLICABLE,
    }


def load_existing_data():
    ## Load and validate the existing incident dataset. Part of the decoupling structure; errors with incident numbers will not stop/delay scraper from running.
    if not os.path.exists(OUTPUT_FILE):
        return pd.DataFrame(columns=OUTPUT_COLUMNS)

    existing_df = pd.read_csv(OUTPUT_FILE)
    if "incident_number" not in existing_df.columns:
        raise ValueError("Existing CSV is missing the required 'incident_number' column.")

    incident_numbers = pd.to_numeric(
        existing_df["incident_number"], errors="coerce"
    )
    if incident_numbers.isna().any():
        raise ValueError(
            "Existing CSV contains missing or non-numeric incident_number values."
        )

    existing_df["incident_number"] = incident_numbers.astype(int)
    for column in OUTPUT_COLUMNS:
        if column not in existing_df.columns:
            existing_df[column] = None

    # Convert historical coordinate strings into the same numeric format used
    # for newly scraped records.
    for column in ["latitude", "longitude"]:
        existing_df[column] = existing_df[column].apply(parse_coordinate)

    existing_df = existing_df[OUTPUT_COLUMNS]
    existing_df.drop_duplicates(
        subset=["incident_number"], keep="last", inplace=True
    )
    existing_df.sort_values(by="incident_number", inplace=True)
    existing_df.reset_index(drop=True, inplace=True)
    return existing_df


def get_session():
    ## Create one reusable HTTP session for connection reuse across requests. Standard webscraper stuff, condensed into a method so calling it is easier/less clutter
    session = requests.Session()
    session.headers.update(HEADERS)
    return session


def scrape_incident(incident_number, session=None):
    ## Actual scraping mechanism. Involves scraping the incident page and extracting relevant information. Repeated on a loop for each incident number/page
    session = session or get_session()
    url = NOAA_INCIDENT_URL.format(incident_number)
    response = session.get(url, timeout=REQUEST_TIMEOUT_SECONDS)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    
    # Read optional table fields defensively because NOAA pages may be incomplete
    # or have missing rows.
    primary_threat = None
    latitude = None
    longitude = None

    table = soup.find("table", class_="table")
    if table:
        rows = table.find_all("tr")
        for row in rows:
            cells = row.find_all("td")
            if len(cells) >= 2:
                label = cells[0].get_text(strip=True)
                value = cells[1].get_text(strip=True)

                if label == "Primary threat:":
                    primary_threat = clean_text(value)
                elif label == 'Products of concern:':
                    primary_threat = clean_text(value)
                elif label == 'Total amount at risk of spill:':
                    spill_amount = clean_text(value)
                elif label == "Latitude (approximate):":
                    latitude = parse_coordinate(value)
                elif label == "Longitude (approximate):":
                    longitude = parse_coordinate(value)

    date_element = soup.find("span", class_="incident-date")
    incident_date = (
        clean_text(date_element.get_text(" ", strip=True))
        if date_element
        else None
    )

    title_element = soup.find("h1")
    incident_title = (
        clean_text(title_element.get_text(" ", strip=True))
        if title_element
        else None
    )

    description_element = soup.find("p", class_="sub")
    incident_description = (
        clean_text(description_element.get_text(" ", strip=True))
        if description_element
        else None
    )
## If primary threat not found from in-website table, then it will be scraped from description (some contain 'keywords:' at the end which can be used to infer threat)
    if not primary_threat:
        primary_threat = extract_primary_threat(incident_description)

    location = reverse_geocode_coordinates(latitude, longitude)

    return {
        "incident_number": int(incident_number),
        "date": incident_date,
        "title": incident_title,
        "latitude": latitude,
        "longitude": longitude,
        "state": location["state"],
        "country": location["country"],
        "body_of_water": location["body_of_water"], ## Edit 09/01: Added to account for offshore incidents
        "primary_threat": primary_threat,
        "description": incident_description
    }


def run_through(incident_ids, silent=False, session=None):
    """Loops through scrape_incident for each incident ID within the list generated by checking_py"""
    existing_df = load_existing_data()
    existing_ids = set(existing_df["incident_number"])
    incidents = []
    session = session or get_session()

    for incident_number in incident_ids:
        if incident_number in existing_ids:
            if not silent:
                print(f"Incident {incident_number} already exists in local database, skipping...")
            continue

        try:
            incident = scrape_incident(incident_number, session=session)
            incidents.append(incident)
            if not silent:
                print(f"Scraped incident {incident_number}")
        except (requests.RequestException, RuntimeError) as e:
            if not silent:
                print(f"Failed to scrape incident {incident_number}: {e}")
        time.sleep(random.uniform(*REQUEST_DELAY_SECONDS))

    if incidents:
        new_df = pd.DataFrame(incidents)
        df = pd.concat([existing_df, new_df], ignore_index=True)
    else:
        df = existing_df

    df = df[OUTPUT_COLUMNS]
    df.drop_duplicates(subset=["incident_number"], keep="last", inplace=True)
    df.sort_values(by="incident_number", inplace=True)
    df.reset_index(drop=True, inplace=True)
    df.to_csv(OUTPUT_FILE, index=False)

    if not silent:
        print(f"Scraped {len(incidents)} new incidents")
        print(f"Saved scraped data to {OUTPUT_FILE}")

    return df

def main():
    parser = argparse.ArgumentParser(description="NOAA Oil Spill Scraper")
    parser.add_argument("--start", type=int, help="Manual start incident ID")
    parser.add_argument("--end", type=int, help="Manual end incident ID")
    parser.add_argument("--silent", action="store_true", help="Run with minimal output")
    args = parser.parse_args([])
    

    existing_ids = set(load_existing_data()["incident_number"])
    incident_ids = [
        incident_id
        for incident_id in sorted(checking_stuff.incident_list)
        if incident_id not in existing_ids
    ]
    if args.start is not None:
        incident_ids = [incident_id for incident_id in incident_ids if incident_id >= args.start]
    if args.end is not None:
        incident_ids = [incident_id for incident_id in incident_ids if incident_id <= args.end]

    if not incident_ids:
        if not args.silent:
            print("No new incidents in the registry need to be scraped.")
        return

    if not args.silent:
        print(f"Starting scrape for {len(incident_ids)} new incidents")

    with get_session() as session:
        run_through(incident_ids, silent=args.silent, session=session)

if __name__ == "__main__":
    main()

# %%
