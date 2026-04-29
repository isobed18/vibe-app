import asyncio
import os
import random
import yaml
import json
import logging
from datetime import datetime
from abc import ABC, abstractmethod
from playwright.async_api import async_playwright, Page
import aiohttp
import hashlib
from tqdm.asyncio import tqdm

class BaseScraper(ABC):
    def __init__(self, brand_name: str, config_path: str):
        self.brand_name = brand_name
        self.config = self._load_config(config_path)
        self.logger = logging.getLogger(f"{brand_name}_scraper")
        self.session = None
        self.date_str = datetime.utcnow().strftime("%Y-%m-%d")
        self.output_dir = os.path.join(
            "data", "brand_scrapes", self.brand_name, self.date_str
        )
        self.images_dir = os.path.join(self.output_dir, "images")
        
        os.makedirs(self.images_dir, exist_ok=True)
        
        self.scraped_items = []
        self.compatibility_pairs = []

    def _load_config(self, path: str) -> dict:
        with open(path, "r") as f:
            return yaml.safe_load(f)

    async def _navigate_with_delay(self, page: Page, url: str):
        delay = random.uniform(2.0, 5.0)
        self.logger.debug(f"Waiting {delay:.2f}s before navigating to {url}")
        await asyncio.sleep(delay)
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)

    async def _download_image(self, url: str) -> str:
        if not url:
            return ""
        
        # Generate hash for filename
        url_hash = hashlib.md5(url.encode()).hexdigest()
        ext = url.split("?")[0].split(".")[-1]
        if len(ext) > 5:
            ext = "jpg"
            
        filename = f"{self.brand_name}_{url_hash}.{ext}"
        filepath = os.path.join(self.images_dir, filename)
        
        if os.path.exists(filepath):
            return filename
            
        try:
            if self.session is None:
                self.session = aiohttp.ClientSession()
            async with self.session.get(url) as response:
                if response.status == 200:
                    content = await response.read()
                    with open(filepath, "wb") as f:
                        f.write(content)
                    return filename
        except Exception as e:
            self.logger.error(f"Failed to download image {url}: {e}")
            
        return ""

    @abstractmethod
    async def scrape_listing(self, page: Page, url: str, max_items: int) -> list[str]:
        """Scrape listing page and return list of product URLs."""
        pass

    @abstractmethod
    async def scrape_product_detail(self, page: Page, url: str) -> dict:
        """Scrape individual product details."""
        pass
        
    def save_results(self):
        # Save raw products
        products_out = {
            "items": self.scraped_items,
            "metadata": {
                "brand": self.brand_name,
                "scrape_date": self.date_str,
                "total_items": len(self.scraped_items)
            }
        }
        with open(os.path.join(self.output_dir, "raw_products.json"), "w") as f:
            json.dump(products_out, f, indent=2)
            
        # Save compatibility pairs
        pairs_out = {
            "pairs": self.compatibility_pairs,
            "metadata": {
                "total_pairs": len(self.compatibility_pairs)
            }
        }
        with open(os.path.join(self.output_dir, "compatibility_pairs.json"), "w") as f:
            json.dump(pairs_out, f, indent=2)
            
        # Save log
        log_out = {
            "type": "scraping_run",
            "brand": self.brand_name,
            "run_date": self.date_str,
            "products_found": len(self.scraped_items),
            "compatibility_sources": len(self.compatibility_pairs),
            "output_path": self.output_dir
        }
        with open(os.path.join(self.output_dir, "scrape_log.yaml"), "w") as f:
            yaml.dump(log_out, f)

    async def run(self, max_products: int = 50, dry_run: bool = False, headless: bool = True):
        self.logger.info(f"Starting {self.brand_name} scrape run (max {max_products} items)")
        
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=headless)
            context = await browser.new_context(
                viewport={'width': 1920, 'height': 1080},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )
            page = await context.new_page()
            
            product_urls = []
            for category_url in self.config['urls'].values():
                urls = await self.scrape_listing(page, category_url, max_products)
                product_urls.extend(urls)
                if len(product_urls) >= max_products:
                    break
                    
            product_urls = list(set(product_urls))[:max_products]
            self.logger.info(f"Found {len(product_urls)} products to scrape")
            
            for url in tqdm(product_urls, desc="Scraping products"):
                try:
                    product_data = await self.scrape_product_detail(page, url)
                    if product_data:
                        self.scraped_items.append(product_data)
                except Exception as e:
                    self.logger.error(f"Error scraping {url}: {e}")
                    
            if self.session:
                await self.session.close()
                
            await browser.close()
            
        self.save_results()
        self.logger.info(f"Scrape completed. Saved to {self.output_dir}")
