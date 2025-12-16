import asyncio
import aiohttp
from bs4 import BeautifulSoup
import pandas as pd
import time
from urllib.parse import urljoin

REQUEST_TIMEOUT_SECONDS = 40
MAX_CONCURRENCY = 10
MAX_RETRIES = 2
DETAIL_TIMEOUT_SECONDS = 45

# Base URL for scraping
baseurl = 'https://www.cqc.org.uk/'

# Headers to mimic a real browser
headers = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
}


async def fetch_text(session: aiohttp.ClientSession, url: str, semaphore: asyncio.Semaphore) -> str | None:
    for attempt in range(MAX_RETRIES + 1):
        try:
            async with semaphore:
                async with session.get(url) as response:
                    if response.status >= 400:
                        # Don't fail the whole run on occasional 404/429/500.
                        return None
                    return await response.text()
        except (asyncio.TimeoutError, aiohttp.ClientError) as exc:
            if attempt >= MAX_RETRIES:
                print(f"Request failed for {url}: {type(exc).__name__}: {exc}")
                return None
            await asyncio.sleep(0.5 * (attempt + 1))
        except Exception as exc:
            print(f"Unexpected error fetching {url}: {type(exc).__name__}: {exc}")
            return None

# Function to fetch service details
async def fetch_service_details(link, session, semaphore):
    html = await fetch_text(session, link, semaphore)
    if not html:
        return {
            'Services': 'Provider not available',
            'Provided_and_run_by': 'Provided info not available',
            'Archived_address': 'Address not available',
            'Archived_ratings': 'Ratings not available',
            'Inspection_report_link': 'Report link not available',
            'New_profile': '-',
        }

    soup = BeautifulSoup(html, 'lxml')

    try:
        # Initialize default new profile status
        new_profile_status = "-"  # Default status if no "See new profile" link is found

        # Follow "See new profile" links until the final profile
        while True:
            new_profile_tag = soup.find('a', string=lambda s: s and "see new profile" in s.lower())
            if not new_profile_tag or not new_profile_tag.has_attr('href'):
                break

            new_profile_status = "(new profile)"
            new_profile_link = urljoin(baseurl, new_profile_tag['href'])
            new_html = await fetch_text(session, new_profile_link, semaphore)
            if not new_html:
                break
            soup = BeautifulSoup(new_html, 'lxml')

        # Extract data from the final profile (whether original or new)
        archived_provider_tag = soup.find('h1', class_='service-header__title')
        archived_provider = (
            archived_provider_tag.text.replace('Archived:', '').strip()
            if archived_provider_tag else 'Provider not available'
        )

        archived_address_tag = soup.find('span', class_='service-header__contact-info--address')
        archived_address = (
            archived_address_tag.text.strip() if archived_address_tag else 'Address not available'
        )

        rating_tag = soup.find('span', class_='overall-rating__value--value')
        archived_ratings = (
            rating_tag.text.strip()
            if rating_tag else "Ratings not available. Check for an inspection report link if ratings aren't available."
        )

        # Extract "Provided and run by" name only
        provided_by_tag = soup.find('p', class_='service-header__provided-by')
        provided_and_run_by = (
            provided_by_tag.find('a').text.strip()
            if provided_by_tag and provided_by_tag.find('a') else 'Provided info not available'
        )

        # Extract inspection report link
        report_link_tag = soup.find('a', class_='download-report__link')
        inspection_report_link = (
            urljoin(baseurl, report_link_tag['href'].strip())
            if report_link_tag and report_link_tag.has_attr('href') else 'Report link not available'
        )

        return {
            'Services': archived_provider,
            'Provided_and_run_by': provided_and_run_by,
            'Archived_address': archived_address,
            'Archived_ratings': archived_ratings,
            'Inspection_report_link': inspection_report_link,
            'New_profile': new_profile_status,
        }
    except Exception as exc:
        print(f"Parse failed for {link}: {type(exc).__name__}: {exc}")
        return {
            'Services': 'Provider not available',
            'Provided_and_run_by': 'Provided info not available',
            'Archived_address': 'Address not available',
            'Archived_ratings': 'Ratings not available',
            'Inspection_report_link': 'Report link not available',
            'New_profile': '-',
        }

# Function to fetch links from all pages
async def fetch_links(page_url, session, semaphore):
    html = await fetch_text(session, page_url, semaphore)
    if not html:
        return []

    soup = BeautifulSoup(html, 'lxml')
    archived_services = soup.find_all('header', class_='service-header service-header--provider-services')

    links = []
    for span in archived_services:
        link_tag = span.find('a', href=True)
        if link_tag and link_tag.has_attr('href'):
            links.append(urljoin(baseurl, link_tag['href'].strip()))
    return links

# Main function to handle scraping
async def main():
    # Step 1: Get total number of pages
    timeout = aiohttp.ClientTimeout(
        total=REQUEST_TIMEOUT_SECONDS,
        connect=REQUEST_TIMEOUT_SECONDS,
        sock_connect=REQUEST_TIMEOUT_SECONDS,
        sock_read=REQUEST_TIMEOUT_SECONDS,
    )
    connector = aiohttp.TCPConnector(limit=MAX_CONCURRENCY)
    semaphore = asyncio.Semaphore(MAX_CONCURRENCY)

    async with aiohttp.ClientSession(timeout=timeout, connector=connector, headers=headers) as session:
        first_page_url = (
'https://www.cqc.org.uk/search/all?query=&location-query=north%20east%20london&radius=25&display=list&sort=distance&last-published=&filters[]=archived:active&filters[]=lastPublished:all&filters[]=more_services:all&filters[]=services:all&filters[]=specialisms:all')
        first_html = await fetch_text(session, first_page_url, semaphore)
        if not first_html:
            raise RuntimeError('Failed to fetch the first page (timeout/network issue).')

        soup = BeautifulSoup(first_html, 'lxml')
        no_of_pages = soup.find('span', class_='pager__page-summary-item--total')
        pages = int(no_of_pages.text.strip()) if no_of_pages else 1
        print(f"Found {pages} pages to scrape.", flush=True)

        # Step 2: Fetch all links across pages asynchronously
        tasks = []
        for x in range(1, pages + 1):
            page_url = (
                f'https://www.cqc.org.uk/search/all?query=&location-query=north%20east%20london&radius=25&display=list&sort=distance&last-published=&filters[]=archived:active&filters[]=lastPublished:all&filters[]=more_services:all&filters[]=services:all&filters[]=specialisms:all&ajax=0&page={x}'
            )
            tasks.append(fetch_links(page_url, session, semaphore))

        all_links = await asyncio.gather(*tasks)
        links = [link for sublist in all_links for link in sublist]  # Flatten the list
        print(f"Collected {len(links)} service links.", flush=True)

        # Step 3: Fetch details for each link asynchronously
        detail_tasks = [asyncio.create_task(fetch_service_details(link, session, semaphore)) for link in links]

        archived_service_list = []
        total = len(detail_tasks)
        last_progress_print = time.monotonic()
        for i, task in enumerate(asyncio.as_completed(detail_tasks), start=1):
            try:
                result = await asyncio.wait_for(task, timeout=DETAIL_TIMEOUT_SECONDS)
                archived_service_list.append(result)
            except Exception as exc:
                print(f"Task failed: {type(exc).__name__}: {exc}")
                archived_service_list.append({
                    'Services': 'Provider not available',
                    'Provided_and_run_by': 'Provided info not available',
                    'Archived_address': 'Address not available',
                    'Archived_ratings': 'Ratings not available',
                    'Inspection_report_link': 'Report link not available',
                    'New_profile': '-',
                })
            now = time.monotonic()
            remaining = total - i
            if i == total or i % 500 == 0 or (now - last_progress_print) >= 10:
                print(f"Processed {i}/{total} services... (remaining: {remaining})", flush=True)
                last_progress_print = now

        # Step 4: Save results to a CSV file
        df = pd.DataFrame(archived_service_list)

        # Remove duplicates based on specific columns
        df_cleaned = df.drop_duplicates(subset=['Services', 'Archived_address', 'Archived_ratings'], keep='last')

        # Save the cleaned data to a CSV file
        df_cleaned.to_csv("archived_services_dataset.csv", index=False)

        print("Data scraping completed. Duplicate rows removed and file saved as 'archived_services_dataset.csv'")

# Run the main function
if __name__ == '__main__':
    asyncio.run(main())
