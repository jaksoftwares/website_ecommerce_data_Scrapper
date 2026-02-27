import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
from slugify import slugify
import json
import re
import time
import uuid
import os
from datetime import datetime, timezone


class VehicleScraper:
    def __init__(self, base_url):
        # Automatically use www if targeting carstore.co.ke to avoid 500 errors
        parsed = urlparse(base_url)
        if "carstore.co.ke" in parsed.netloc and not parsed.netloc.startswith("www."):
            base_url = f"{parsed.scheme}://www.{parsed.netloc}{parsed.path}"
            
        self.base_url = base_url.rstrip("/")
        
        # Derive file prefix from domain (e.g., carstore.co.ke -> carstore)
        domain = parsed.netloc.replace("www.", "").split(".")[0]
        self.prefix = domain if domain else "scraped"
        self.vehicles_file = f"{self.prefix}_vehicles.json"
        self.images_file = f"{self.prefix}_vehicle_images.json"
        
        self.visited = set()
        self.vehicles = []
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": "https://www.google.com/",
        })

    def get_soup(self, url):
        try:
            # Normalize URL to avoid double slashes or missing ones
            response = self.session.get(url, timeout=20, allow_redirects=True)
            if response.status_code != 200:
                print(f"  [!] {url} returned status {response.status_code}")
                return None
            return BeautifulSoup(response.text, "html.parser")
        except Exception as e:
            print(f"  [!] Error fetching {url}: {e}")
            return None

    def is_internal(self, url):
        parsed_url = urlparse(url)
        parsed_base = urlparse(self.base_url)
        # Check if domains match (ignoring www)
        netloc1 = parsed_url.netloc.replace("www.", "")
        netloc2 = parsed_base.netloc.replace("www.", "")
        return netloc1 == netloc2

    def extract_number(self, text):
        if not text: return None
        # Remove non-numeric chars except commas handled below
        clean_text = "".join(filter(lambda x: x.isdigit() or x == ",", text))
        clean_text = clean_text.replace(",", "")
        return int(clean_text) if clean_text else None

    def extract_price(self, text):
        if not text: return None
        # Standardize text for extraction
        text = text.replace(",", "").replace(" ", "").lower()
        # Prices are usually 6-9 digits (e.g. 500,000 to 50,000,000)
        # Years are 4 digits. Let's look for numbers with 5+ digits.
        match = re.search(r"\d{5,}", text)
        if match:
            return float(match.group())
        return None

    def extract_vehicle(self, url, soup):
        # Specific extraction for carstore.co.ke
        title_tag = soup.find("h1")
        if not title_tag: return None

        # Clean title
        full_title = title_tag.get_text(strip=True).split("|")[0].split(" - ")[0].strip()
        slug = slugify(full_title)
        
        # Price
        price = 0.0
        price_tags = soup.find_all(["h4", "div", "span"], string=re.compile(r"Ksh|KES", re.I))
        for tag in price_tags:
            p = self.extract_price(tag.get_text())
            if p:
                price = p
                break
        
        # Specs
        specifications = {}
        for li in soup.find_all("li"):
            text = li.get_text(" ", strip=True)
            if any(k in text.lower() for k in ["color", "transmission", "mileage", "year", "fuel", "engine", "condition", "doors"]):
                parts = text.split(maxsplit=1)
                if len(parts) == 2:
                    key = parts[0].strip(":-").strip()
                    value = parts[1].strip()
                    specifications[key] = value

        # Mapping specs to database fields
        mileage = self.extract_number(specifications.get("Mileage", ""))
        year = self.extract_number(specifications.get("Year", ""))
        if not year:
            year_match = re.search(r"(19|20)\d{2}", full_title)
            year = int(year_match.group()) if year_match else 0

        # Mapping condition
        raw_condition = specifications.get("Condition", "").lower()
        condition = "foreign_used"
        if "local" in raw_condition:
            condition = "locally_used"
        elif "brand new" in raw_condition or "new" in raw_condition:
            condition = "new"

        # Images
        images = []
        for img in soup.find_all("img"):
            src = img.get("src") or img.get("data-src") or img.get("data-lazy-src")
            if src:
                if any(x in src.lower() for x in ["logo", "icon", "banner", "loader", "avatar"]):
                    continue
                full_img_url = urljoin(url, src)
                if any(ext in full_img_url.lower() for ext in [".jpg", ".jpeg", ".png", ".webp"]):
                    images.append(full_img_url)

        images = list(dict.fromkeys(images))
        if not images: return None

        vehicle_id = str(uuid.uuid4())
        
        # Description
        description = ""
        desc_box = soup.find(["div", "section"], class_=re.compile(r"description", re.I))
        if desc_box:
            description = desc_box.get_text("\n", strip=True)
        else:
            main = soup.find("main") or soup.find("body")
            description = main.get_text(" ", strip=True)[:1500]

        # DATA BASE READY STRUCTURE
        vehicle_data = {
            "id": vehicle_id,
            "title": full_title,
            "slug": slug,
            "year": year,
            "condition": condition,
            "status": "draft",
            "price": price,
            "price_negotiable": True,
            "mileage": mileage,
            "mileage_unit": "km",
            "engine_size": specifications.get("Engine"),
            "fuel_type_name": specifications.get("Fuel"), # String name for later UUID mapping
            "transmission_name": specifications.get("Transmission"), # String name for later UUID mapping
            "exterior_color_name": specifications.get("Color"), # String name for later UUID mapping
            "door_count": self.extract_number(specifications.get("Doors")) or 4,
            "seat_count": 5, # Default
            "description": description,
            "short_description": description[:300].rsplit(' ', 1)[0] + "..." if len(description) > 300 else description,
            "specifications": specifications,
            "location": None,
            "city": "Nairobi", # Common default for this site
            "is_featured": False,
            "is_premium": False,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "source_url": url,
            # Placeholders for UUIDs that need database lookup
            "make_name": full_title.split()[1] if len(full_title.split()) > 1 else "Unknown",
            "model_name": " ".join(full_title.split()[2:]) if len(full_title.split()) > 2 else "Unknown"
        }

        image_records = []
        for i, img_url in enumerate(images):
            image_records.append({
                "id": str(uuid.uuid4()),
                "vehicle_id": vehicle_id,
                "url": img_url,
                "is_primary": i == 0,
                "display_order": i,
                "caption": f"{full_title} - Image {i+1}",
                "created_at": datetime.now(timezone.utc).isoformat()
            })

        self.save_progressive(vehicle_data, image_records)
        return vehicle_data

    def _append_to_json(self, filename, data):
        items = []
        if os.path.exists(filename) and os.path.getsize(filename) > 0:
            with open(filename, "r", encoding="utf-8") as f:
                try: items = json.load(f)
                except: items = []
        items.append(data)
        with open(filename, "w", encoding="utf-8") as f:
            json.dump(items, f, indent=4, ensure_ascii=False)

    def save_progressive(self, vehicle, images):
        self._append_to_json(self.vehicles_file, vehicle)
        for img in images:
            self._append_to_json(self.images_file, img)

    def crawl(self, url, max_depth=2, current_depth=0):
        # Normalize: no trailing slash for internal consistency, but keep for root if needed
        norm_url = url.split("?")[0].split("#")[0].rstrip("/")
        if not norm_url.startswith("http"): return # Safety
        
        if norm_url in self.visited or current_depth > max_depth:
            return

        print(f"[{current_depth}] Crawling: {norm_url}")
        self.visited.add(norm_url)

        soup = self.get_soup(url)
        if not soup: return

        if "/listing/" in url:
            vehicle = self.extract_vehicle(url, soup)
            if vehicle:
                print(f"  [+] Found Vehicle: {vehicle['title']}")
                self.vehicles.append(vehicle)
                return # Don't crawl deeper from a vehicle page

        # Find links
        links = []
        for a in soup.find_all("a", href=True):
            href = a["href"]
            full_url = urljoin(url, href)
            
            if self.is_internal(full_url):
                # Prioritize listing and stock pages
                if "/listing/" in full_url or "/stock" in full_url:
                    links.insert(0, full_url)
                else:
                    links.append(full_url)

        for l in links:
            # Small delay to be nice
            time.sleep(0.2)
            self.crawl(l, max_depth, current_depth + 1)

    def save(self):
        print(f"\nScraping complete. Total vehicles: {len(self.vehicles)}")
        print(f"Data saved to {self.vehicles_file} and {self.images_file}")


if __name__ == "__main__":
    default_url = "https://www.carstore.co.ke/"
    print(f"Starting Scraper for {default_url}")
    target = input(f"Target URL [{default_url}]: ").strip() or default_url
    
    scraper = VehicleScraper(target)
    
    # Clear existing files for this specific site if starting a new run
    for f in [scraper.vehicles_file, scraper.images_file]:
        if os.path.exists(f): os.remove(f)
        
    scraper.crawl(target)
    scraper.save()
