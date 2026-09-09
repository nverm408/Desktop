# NOAA Live Oil Spill Interactive Dashboard
# Webscraper 

**General Information (TLDR):**
- Webscraper portion is written in python and utilizes libraries such as BeautifulSoup to scrape the NOAA IncidentNews list of incidents
- Scrapes the following fields:
    - Incident Number
    - Date
    - Title
    - Latitude
    - Longitude
    - State
    - Address
    - Body of Water
    - Primary Threat
    - Description
 - Code then reformats data into a pandas dataframe and saves the scraped information to a csv file
    - This csv will be used to build the interactive dashboard portion of the project.

  
**Project Overview**

This project scrapes NOAA oil spill incident records, cleans the extracted values, and stores them in a CSV for analysis and dashboarding. The scraper is built to be incremental, meaning it only requests incident pages that have not already been saved to the local dataset.
This makes it well-suited for daily automated runs where the dataset is updated over time without re-downloading historical records. 

There are two pieces of code: the main scraper and the incident list. The decoupling ensures that if there's an error in finding an incident number, it doesn't halt the main scraper.


**Files**

- oil_spill_scraper.py: main scraper logic
- checking_stuff.py: running list of incident report numbers
- inc_reg_sample_output.csv: sample incident list output from checking_stuff.py
- sample_scraper_data.csv: sample scraped data output from oil_spill_scraper.py
- data/noaa_incidents.csv: saved incident dataset (not uploaded here)

**How the Scraper Works**

The scraper uses NOAA incident page URLs built from a numeric incident ID. For each incident, it sends a request to the NOAA incident page and parses the HTML using BeautifulSoup.

The scraper extracts the key fields from the page:

- Incident Number
- Date
- Title
- Latitude
- Longitude
- State
- Address
- Body of Water
- Primary Threat
- Description

It then stores the extracted values in a dictionary, converts the data into a pandas DataFrame, and writes the rows to the CSV.

**Scraping**
- The scraper utilizes incremental scraping to make sure the NOAA webpage is not overwhelmed with scraping requests
- It also only runs a scrape on records that are not already stored in the csv file. This keeps the dataset clean and ensures only one row exists per incident number.

**Running the scraper**

Basic usage:
- python oil_spill_scraper.py

Manual range:
- python oil_spill_scraper.py --start 6200 --end 11212

Silent mode:
- python oil_spill_scraper.py --silent

The script can be run on a schedule, such as once per day, to keep the NOAA incident dataset current with minimal manual intervention.

**Project Notes**

This is intentionally a lightweight, practical data collection project rather than a complicated scraping framework. The goal is to collect a clean dataset from NOAA, preserve the historical archive, and make future dashboarding easy.

The location fields of this scraper are the most important for this project, as they will form the backbone of the interactive dashboard. As a result, a great deal of code is devoted to ensuring the accuracy of data fields like "state" and "address."

This has been an independent passion project of mine. I've been passionate about marine conservation from a young age, and continue to be heavily invested in protecting the environment. While my career ambitions center more around analysis and business intelligence, as well as data fundamentals, I've built this project as a way to mesh together my intellectual and personal interests. I've learned to use a variety of tools throughout this process, and I've thoroughly enjoyed every minute of building this scraper.

  
