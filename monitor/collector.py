
import json
import hashlib
import re
import urllib.request
import urllib.parse
from html.parser import HTMLParser
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SOURCES_FILE = ROOT / "monitor" / "sources.json"
DATABASE_FILE = ROOT / "database" / "notifications.json"
STATUS_FILE = ROOT / "monitor" / "source_status.json"


def current_time():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class PDFLinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.current_link = None

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "a":
            attrs = dict(attrs)
            href = attrs.get("href")

            if href:
                self.current_link = {
                    "href": href,
                    "text": ""
                }

    def handle_data(self, data):
        if self.current_link is not None:
            self.current_link["text"] += data.strip() + " "

    def handle_endtag(self, tag):
        if tag.lower() == "a" and self.current_link is not None:
            self.links.append(self.current_link)
            self.current_link = None


def download_page(url):
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "RailwayTrackerIndia/1.0 (public notification monitor)",
            "Accept": "text/html,application/xhtml+xml"
        }
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8", errors="replace")


def is_pdf_url(url):
    path = urllib.parse.urlparse(url).path.lower()
    return path.endswith(".pdf")


def make_title(text, url):
    title = re.sub(r"\s+", " ", text).strip()

    if title and title.lower() not in ("view", "download", "pdf"):
        return title

    filename = urllib.parse.unquote(
        urllib.parse.urlparse(url).path.split("/")[-1]
    )

    return filename or "Railway notification PDF"


def load_json(path, default):
    if not path.exists():
        return default

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)
        file.write("\n")


def main():

    sources_data = load_json(
        SOURCES_FILE,
        {"sources": []}
    )

    database = load_json(
        DATABASE_FILE,
        {
            "project": "Railway Tracker India",
            "version": 1,
            "last_updated": None,
            "notifications": []
        }
    )

    notifications = database.get("notifications", [])

    known_urls = {
        item.get("pdf_url")
        for item in notifications
        if item.get("pdf_url")
    }

    status_records = []
    new_count = 0

    for source in sources_data.get("sources", []):

        source_url = source.get("url", "")
        source_name = source.get("name", "Unknown source")

        status = {
            "name": source_name,
            "url": source_url,
            "checked_at": current_time(),
            "result": "Failed",
            "new_pdfs": 0,
            "message": ""
        }

        try:
            html = download_page(source_url)

            parser = PDFLinkParser()
            parser.feed(html)

            for link in parser.links:

                pdf_url = urllib.parse.urljoin(
                    source_url,
                    link["href"]
                )

                if not is_pdf_url(pdf_url):
                    continue

                if pdf_url in known_urls:
                    continue

                title = make_title(
                    link["text"],
                    pdf_url
                )

                record = {
                    "title": title,
                    "zone": source.get("zone"),
                    "division": None,
                    "category": source.get("category"),
                    "document_date": None,
                    "publication_date": None,
                    "upload_time": "Unavailable",
                    "first_detected": current_time(),
                    "pdf_url": pdf_url,
                    "source_url": source_url,
                    "url_sha256": hashlib.sha256(
                        pdf_url.encode("utf-8")
                    ).hexdigest()
                }

                notifications.append(record)
                known_urls.add(pdf_url)

                new_count += 1
                status["new_pdfs"] += 1

            status["result"] = "Success"
            status["message"] = "Source checked successfully."

        except Exception as error:
            status["message"] = str(error)[:300]

        status_records.append(status)

        print(
            source_name,
            "-",
            status["result"],
            "- New PDFs:",
            status["new_pdfs"]
        )

    database["notifications"] = notifications
    database["last_updated"] = current_time()

    save_json(DATABASE_FILE, database)

    save_json(
        STATUS_FILE,
        {
            "last_run": current_time(),
            "total_sources": len(status_records),
            "new_notifications": new_count,
            "sources": status_records
        }
    )

    print("Monitoring completed.")
    print("New PDFs found:", new_count)
    print("Total notifications:", len(notifications))


if __name__ == "__main__":
    main()
