<p align="center">
  <img src="assets/banner.svg" alt="hn-scraper: collects Hacker News posts into a CSV file" width="100%">
</p>

# hn-scraper

A small Python script that collects post titles and links from the [Hacker News](https://news.ycombinator.com/) front page and saves them to a CSV file. It follows the "More" link, so you can collect several pages in one run.

## What it does

- Downloads Hacker News pages through one reusable `requests.Session` (5-second connect and 15-second read timeouts); streams 64 KiB chunks and caps each decoded page at 2 MiB
- Parses posts with `BeautifulSoup`: title and link for each one
- Resolves relative links (for example Ask HN posts) to full URLs and ignores non-HTTP(S) story links
- Accepts pagination only on the official Hacker News HTTPS host
- Follows the "More" link to the next page, with a pause between requests
- Atomically replaces the CSV output with the columns `title`, `link`, `scraped_at` (UTC timestamp)
- Neutralizes spreadsheet-formula prefixes in untrusted text fields before CSV export, so story titles or URLs beginning with formula characters are treated as text when opened in spreadsheet software

## How it works

![How it works](assets/workflow.svg)

If a request fails, the run exits with an error and leaves the previous CSV untouched. It does not silently publish a partial export. Page count and delay are validated before any requests are made.

## Install

    git clone https://github.com/vantacorehq/hn-scraper.git
    cd hn-scraper
    pip install -r requirements.txt

## Usage

    python scraper.py
    python scraper.py --pages 3 --output hn_data.csv

| Option | Default | Description |
| --- | --- | --- |
| `--pages` | `1` | How many pages to collect |
| `--output` | `hn_data.csv` | Output CSV file name |
| `--delay` | `1.0` | Pause between page requests, in seconds |

## Example output

![Example output](assets/output-example.svg)

The picture and the sample file show made-up example data. A real run saves the actual posts: [sample_output.csv](sample_output.csv).

## Project files

| File | Purpose |
| --- | --- |
| `scraper.py` | The scraper |
| `requirements.txt` | Dependencies: `requests`, `beautifulsoup4` |
| `sample_output.csv` | Sample of the output format (example data) |
| `assets/` | Images used in this README |

## Tests

Run the offline parser and transport tests with:

    python -m unittest -v test_scraper

The suite uses a checked-in HTML fixture and an injected fake HTTP session; it does not contact Hacker News.

## Limitations

- Works only with the Hacker News front page layout.
- No automatic retries: a failed request ends the run without replacing the output file.
- Output format is CSV only. Formula-like text values are prefixed safely in the exported CSV; ordinary values are preserved.

## Need a custom scraper?

Open for freelance work: scraping and automation projects. DM me on X: [@vantacorehq](https://x.com/vantacorehq)

  



