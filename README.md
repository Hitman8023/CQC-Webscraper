# CQC Webscraper

Scrapes Care Quality Commission (CQC) search results for North East London and saves them to CSV files. Two scrapers are included:
- `Services.py` — main scraper for active services.
- `Archived_services.py` — scraper for archived services (more links, runs longer).

## Requirements
- Python 3.10+ (tested on 3.11)
- Packages: `aiohttp`, `beautifulsoup4`, `pandas`, `lxml`, `requests`

Install dependencies (from the project folder):
```
python -m pip install aiohttp beautifulsoup4 pandas lxml requests
```

## Running
From the project folder:

Active services (main scraper):
```
python Services.py
```

Archived services:
```
python Archived_services.py
```

Notes on `Archived_services.py`:
- It prints progress as it goes (every ~10s and every 500 services).
- Each request has timeouts and retries. Slow/bad links get placeholder rows instead of stopping the run.
- The run can take a while because it follows many provider links.

## Output files
- `services_dataset.csv` — produced by `Services.py`.
- `archived_services_dataset.csv` — produced by `Archived_services.py`.
- `last_scrape_time.txt` — timestamp tracking for the main scraper.

## How it works (high level)
- Fetch search pages, count pages, and collect provider links.
- For each provider link, fetch details (name, address, rating, provided-by, report link, new-profile flag).
- Save consolidated data to CSV (deduplicated where applicable).