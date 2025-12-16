import asyncio
import aiohttp
from bs4 import BeautifulSoup
from urllib.parse import urljoin
import pandas as pd
from datetime import datetime
import os  # For file handling

# Base URL for constructing absolute links
baseurl = 'https://www.cqc.org.uk/'

# Headers to mimic browser behavior
headers = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
}

# File to store the last scrape time
last_scrape_file = "last_scrape_time.txt"


def get_last_scrape_time():
    """Reads the last scrape time from the file."""
    if os.path.exists(last_scrape_file):
        with open(last_scrape_file, 'r') as file:
            return file.read().strip()
    return "No previous scrape"


def save_current_scrape_time(current_time):
    """Saves the current scrape time to the file."""
    with open(last_scrape_file, 'w') as file:
        file.write(current_time)


# Function to fetch HTML content of a URL asynchronously
async def fetch(session, url):
    try:
        async with session.get(url) as response:
            return await response.text()
    except Exception as e:
        print(f"Error fetching {url}: {e}")
        return None


# Function to scrape data for a single page
async def scrape_service_data(session, page_url):
    page_data = []
    html = await fetch(session, page_url)
    if not html:
        return page_data

    soup = BeautifulSoup(html, 'lxml')
    services = soup.find_all('header', class_='service-header service-header--provider-services')

    for service in services:
        # Extract provider name
        provider_name_tag = service.find('h2', class_='service-header__title').find('a')
        provider_name = provider_name_tag.text.strip() if provider_name_tag else 'No name available'

        # Extract address
        address_tag = service.find('span', class_='service-header__contact-info--address')
        address = address_tag.text.strip() if address_tag else 'Address not available'

        # Extract ratings
        rating_tag = service.find('span', class_='overall-rating__value--value')
        rating = rating_tag.text.strip() if rating_tag else 'Not inspected, ratings not available'

        # Extract "Provided and run by"
        provided_by_tag = service.find('p', class_='service-header__provided-by')
        provided_and_run_by = (
            provided_by_tag.find('a').text.strip() if provided_by_tag and provided_by_tag.find('a') else 'Not available'
        )

        # Extract provider page link
        provider_page_link_tag = service.find('h2', class_='service-header__title').find('a')
        provider_page_link = urljoin(baseurl, provider_page_link_tag['href']) if provider_page_link_tag else None

        page_data.append({
            'provider_name': provider_name,
            'address': address,
            'ratings': rating,
            'provided_and_run_by': provided_and_run_by,
            'provider_page_link': provider_page_link,
        })

    return page_data


# Function to fetch inspection report link asynchronously
async def fetch_inspection_report(session, provider_page_link):
    if not provider_page_link:
        return 'Report link not available'

    try:
        html = await fetch(session, provider_page_link)
        if not html:
            return 'Report link not available'

        soup = BeautifulSoup(html, 'lxml')
        report_link_tag = soup.find('a', class_='download-report__link')
        return (
            urljoin(baseurl, report_link_tag['href'].strip())
            if report_link_tag and report_link_tag.has_attr('href')
            else 'Report link not available'
        )
    except Exception as e:
        print(f"Error fetching report link for {provider_page_link}: {e}")
        return 'Error fetching report link'


# Main asynchronous function
async def main():
    # Get last scrape time
    last_scrape_time = get_last_scrape_time()

    # Get current scrape time
    current_scrape_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    # Step 1: Find total number of pages
    initial_url = (
            'https://www.cqc.org.uk/search/all?query=&location-query=north%20east%20london&radius=25&display=list'
            '&sort=distance&last-published=&filters[]=archived:active&filters[]=lastPublished:all'
            '&filters[]=more_services:all&filters[]=services:all&filters[]=specialisms:all'
    )

    async with aiohttp.ClientSession(headers=headers) as session:
        html = await fetch(session, initial_url)
        if not html:
            print("Failed to fetch initial page.")
            return

        soup = BeautifulSoup(html, 'lxml')
        no_of_pages_tag = soup.find('span', class_='pager__page-summary-item--total')
        pages = int(no_of_pages_tag.text.strip()) if no_of_pages_tag else 1

        # Step 2: Generate URLs for all pages
        page_urls = [
            f'https://www.cqc.org.uk/search/all?query=&location-query=north%20east%20london&radius=25&display=list'
            f'&sort=distance&last-published=&filters[]=archived:active&filters[]=lastPublished:all'
            f'&filters[]=more_services:all&filters[]=services:all&filters[]=specialisms:all&ajax=0&page={x}'
            for x in range(1, pages + 1)
        ]

        # Step 3: Scrape data from all pages concurrently
        all_services = []
        tasks = [scrape_service_data(session, url) for url in page_urls]
        results = await asyncio.gather(*tasks)

        for page_data in results:
            all_services.extend(page_data)

        # Step 4: Fetch inspection report links concurrently
        report_tasks = [
            fetch_inspection_report(session, service['provider_page_link'])
            for service in all_services if service['provider_page_link']
        ]
        report_links = await asyncio.gather(*report_tasks)

        # Step 5: Add report links to services data
        for i, service in enumerate(all_services):
            if i < len(report_links):
                service['inspection_report_link'] = report_links[i]
            else:
                service['inspection_report_link'] = 'Report link not available'

            del service['provider_page_link']

        # Step 6: Add timestamps and save to CSV
        df = pd.DataFrame(all_services)
        timestamp_row = pd.DataFrame([{
            'provider_name': 'Previous Scrape:',
            'address': last_scrape_time,
            'ratings': 'Current Scrape:',
            'provided_and_run_by': current_scrape_time,
            'inspection_report_link': ''
        }])
        df = pd.concat([timestamp_row, df], ignore_index=True)
        df.to_csv("services_dataset.csv", index=False)

        # Save current scrape time for the next run
        save_current_scrape_time(current_scrape_time)

        print("Data scraping completed. File saved as 'services_dataset.csv'")


# Run the script
if __name__ == '__main__':
    asyncio.run(main())
