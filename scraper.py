"""Scrape Hacker News story titles and links into an atomic CSV export."""

import argparse
import csv
import errno
import math
import os
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://news.ycombinator.com/"
HEADERS = {
    "User-Agent": "VantaCore-HNScraper/1.1 (+https://github.com/vantacorehq/hn-scraper)"
}
REQUEST_TIMEOUT = (5, 15)
MAX_PAGE_BYTES = 2 * 1024 * 1024
CHUNK_SIZE = 64 * 1024


def _is_hn_page_url(url: str) -> bool:
    """Only pagination requests may target the Hacker News origin."""
    try:
        parsed = urlsplit(url)
        return (
            parsed.scheme == "https"
            and parsed.hostname == "news.ycombinator.com"
            and parsed.port in (None, 443)
            and parsed.username is None
            and parsed.password is None
        )
    except (TypeError, ValueError):
        return False


def fetch_page(url: str, session=None) -> str:
    """Fetch one Hacker News page with bounded connect/read timeouts."""
    if not isinstance(url, str) or not _is_hn_page_url(url):
        raise ValueError(f"Refusing to fetch a non-Hacker-News page: {url!r}")
    client = session if session is not None else requests
    response = client.get(
        url,
        headers=HEADERS,
        timeout=REQUEST_TIMEOUT,
        allow_redirects=False,
        stream=True,
    )
    try:
        if 300 <= response.status_code < 400:
            raise requests.HTTPError(
                f"Refusing unexpected redirect from Hacker News (HTTP {response.status_code})",
                response=response,
            )
        response.raise_for_status()
        body = bytearray()
        for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
            if not chunk:
                continue
            if len(body) + len(chunk) > MAX_PAGE_BYTES:
                raise ValueError(f"Hacker News page exceeds {MAX_PAGE_BYTES} bytes")
            body.extend(chunk)
        encoding = response.encoding or response.apparent_encoding or "utf-8"
        return bytes(body).decode(encoding, errors="replace")
    finally:
        close = getattr(response, "close", None)
        if callable(close):
            close()


def parse_stories(html: str) -> list[dict]:
    """Extract story title, absolute HTTP(S) URL and UTC scrape timestamp."""
    soup = BeautifulSoup(html, "html.parser")
    scraped_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    stories = []

    for row in soup.select("tr.athing"):
        title_tag = row.select_one("span.titleline > a")
        if not title_tag:
            continue

        title = title_tag.get_text(strip=True)
        href = title_tag.get("href")
        if not title or not href:
            continue

        try:
            link = urljoin(BASE_URL, href)
            parsed = urlsplit(link)
            hostname = parsed.hostname
            parsed.port
        except ValueError:
            continue
        if parsed.scheme not in ("http", "https") or not hostname:
            continue
        if parsed.username is not None or parsed.password is not None:
            continue

        stories.append({"title": title, "link": link, "scraped_at": scraped_at})

    return stories


def get_next_page_url(html: str) -> str | None:
    """Return a validated HN pagination URL, never an arbitrary external URL."""
    soup = BeautifulSoup(html, "html.parser")
    more_link = soup.select_one("a.morelink")
    href = more_link.get("href") if more_link else None
    if not href:
        return None
    try:
        url = urljoin(BASE_URL, href)
    except ValueError:
        return None
    return url if _is_hn_page_url(url) else None


def _fsync_directory(directory: Path) -> None:
    if os.name != "posix":
        return
    try:
        fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError as error:
        if error.errno not in (errno.EINVAL, errno.ENOTSUP, errno.EBADF):
            raise


def _spreadsheet_safe(value):
    """Prevent untrusted text from being interpreted as a spreadsheet formula."""
    if not isinstance(value, str):
        return value
    probe = value.lstrip(" \t\r\n")
    if probe.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def save_to_csv(stories: list[dict], output_path: str | Path) -> None:
    """Atomically replace the output CSV; a failed export leaves the old file intact."""
    output = Path(output_path).expanduser()
    parent = output.parent.resolve(strict=True)
    if not parent.is_dir():
        raise NotADirectoryError(parent)

    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{output.name}.", suffix=".tmp", dir=parent
    )
    try:
        with os.fdopen(fd, "w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(
                stream, fieldnames=["title", "link", "scraped_at"], extrasaction="ignore"
            )
            writer.writeheader()
            writer.writerows(
                {key: _spreadsheet_safe(value) for key, value in story.items()}
                for story in stories
            )
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, output)
        _fsync_directory(parent)
    except BaseException:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def scrape_pages(num_pages: int, delay: float, session=None) -> list[dict]:
    """Collect the requested number of pages; network failures abort the export.

    A single requests.Session is reused for connection pooling. Callers may
    inject a compatible session for tests or custom transport configuration.
    """
    if not isinstance(num_pages, int) or isinstance(num_pages, bool) or num_pages < 1:
        raise ValueError("num_pages must be a positive integer")
    if (
        not isinstance(delay, (int, float))
        or isinstance(delay, bool)
        or not math.isfinite(delay)
        or delay < 0
    ):
        raise ValueError("delay must be a finite, non-negative number")

    all_stories: list[dict] = []
    seen_links: set[str] = set()
    url = BASE_URL
    client = session if session is not None else requests.Session()
    close_client = session is None

    try:
        for page_num in range(1, num_pages + 1):
            print(f"Скачиваю страницу {page_num}: {url}")
            html = fetch_page(url, session=client)
            stories = parse_stories(html)
            unique_stories = []
            for story in stories:
                if story["link"] not in seen_links:
                    seen_links.add(story["link"])
                    unique_stories.append(story)
            print(f"  Найдено постов: {len(stories)} ({len(unique_stories)} новых)")
            all_stories.extend(unique_stories)

            if page_num == num_pages:
                break

            next_url = get_next_page_url(html)
            if not next_url:
                print("Больше страниц нет, останавливаюсь.")
                break

            url = next_url
            if delay:
                time.sleep(delay)
    finally:
        if close_client:
            client.close()

    return all_stories


def _positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be an integer") from error
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return parsed


def _nonnegative_float(value: str) -> float:
    try:
        parsed = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be a number") from error
    if not math.isfinite(parsed) or parsed < 0:
        raise argparse.ArgumentTypeError("must be finite and non-negative")
    return parsed


def main() -> int:
    parser = argparse.ArgumentParser(description="Scrape Hacker News into a CSV file.")
    parser.add_argument("--pages", type=_positive_int, default=1, help="Pages to collect (default: 1)")
    parser.add_argument("--output", type=str, default="hn_data.csv", help="CSV output path")
    parser.add_argument("--delay", type=_nonnegative_float, default=1.0, help="Delay between pages in seconds")
    args = parser.parse_args()

    try:
        stories = scrape_pages(args.pages, args.delay)
        if not stories:
            print("No stories were collected; no output file was written.", file=sys.stderr)
            return 1
        save_to_csv(stories, args.output)
    except (requests.RequestException, OSError, ValueError) as error:
        print(f"Scrape failed: {error}", file=sys.stderr)
        return 1

    print(f"\nDone. Saved {len(stories)} stories to: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
