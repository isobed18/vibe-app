from .base_scraper import BaseScraper
from playwright.async_api import Page
import asyncio
from datetime import datetime
from bs4 import BeautifulSoup
import json
import os

class ZaraScraper(BaseScraper):
    async def _dismiss_cookies(self, page: Page):
        try:
            selector = self.config['selectors']['cookie_accept']
            accept_btn = page.locator(selector)
            if await accept_btn.count() > 0:
                await accept_btn.first.click()
                await asyncio.sleep(1)
        except Exception:
            pass

    async def scrape_listing(self, page: Page, url: str, max_items: int) -> list[str]:
        await self._navigate_with_delay(page, url)
        await self._dismiss_cookies(page)
        
        # Infinite scroll
        if self.config['infinite_scroll']['enabled']:
            max_scrolls = self.config['infinite_scroll']['max_scrolls']
            for _ in range(max_scrolls):
                await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                await asyncio.sleep(self.config['infinite_scroll']['scroll_pause'])
                
        # Extract product URLs
        selector = self.config['selectors']['product_link']
        elements = await page.locator(selector).all()
        urls = []
        for el in elements:
            href = await el.get_attribute('href')
            # Zara products usually end with -p[some_numbers].html or have -p in them
            if href and "-p" in href and ".html" in href:
                urls.append(href)
                if len(set(urls)) >= max_items:
                    break
                    
        urls = list(set(urls))
        self.logger.info(f"Scraped listing. Retrieved {len(urls)} urls.")
        return urls

    async def scrape_product_detail(self, page: Page, url: str) -> dict:
        await self._navigate_with_delay(page, url)
        await self._dismiss_cookies(page)
        
        try:
            name_el = page.locator(self.config['selectors']['product_name']).first
            name = await name_el.inner_text() if await name_el.count() > 0 else ""
            
            price_el = page.locator(self.config['selectors']['product_price']).first
            price_text = await price_el.inner_text() if await price_el.count() > 0 else "0"
            price = float(price_text.replace('$', '').replace(' USD', '').replace(',', '').strip() or 0)
            
            # Extract images (simplification, real scraper will be more robust)
            img_els = await page.locator(self.config['selectors']['product_images']).all()
            img_urls = []
            for el in img_els:
                src = await el.get_attribute('src')
                # Many images on zara are generic, we want high-res, but we'll take any valid jpg/png
                if src and ("jpg" in src or "png" in src):
                    img_urls.append(src)
            
            downloaded = []
            for img_url in img_urls[:3]: # Limit to first 3 to speed up
                local_path = await self._download_image(img_url)
                if local_path:
                    downloaded.append(local_path)
            
            # Complete the look (mocking extraction since it varies wildly)
            # In a real scenario, this would query styling-components
            
            product_id = f"zara_{url.split('-p')[-1].split('.')[0]}" if "-p" in url else url.split('/')[-1]
            
            return {
                "id": product_id,
                "brand": "zara",
                "name": name,
                "url": url,
                "price": price,
                "currency": "USD", # assumption
                "images": {
                    "product": downloaded,
                    "outfit": []
                },
                "scraped_at": datetime.utcnow().isoformat() + "Z"
            }
            
        except Exception as e:
            self.logger.error(f"Failed to parse Zara product {url}: {str(e)}")
            return {}

    def parse_local_botfather_data(self, file_path: str, output_path: str):
        """Offline parser using BeautifulSoup against intercepted DOM."""
        with open(file_path, 'r', encoding='utf-8') as f:
            html = f.read()

        soup = BeautifulSoup(html, 'html.parser')
        
        # 1. Main Product Images
        main_images = []
        for source in soup.select('picture.media-image source[media="(min-width: 768px)"]'):
            srcset = source.get('srcset')
            if srcset:
                # The first URL in the srcset is usually enough
                first_url = srcset.split(' ')[0]
                main_images.append(first_url)
        
        # 2. Bundle/Cross-Sell Connected Items
        connected_items = []
        for li in soup.select('li.product-grid-product'):
            item_data = {}
            # Link
            a_tag = li.select_one('a.product-grid-product__link')
            if a_tag and a_tag.get('href'):
                item_data['url'] = a_tag.get('href')
                
            # Price
            price_tag = li.select_one('span.money-amount__main')
            if price_tag:
                price_text = price_tag.get_text(strip=True)
                item_data['price'] = price_text
                
            # Image
            img_tag = li.select_one('img.media-image__image')
            if img_tag and img_tag.get('src'):
                # Handle base64 / lazy load transparent images
                if "transparent-background" not in img_tag.get('src'):
                    item_data['image_url'] = img_tag.get('src')
                    
            if item_data.get('url') and item_data.get('image_url'):
                item_data['id'] = item_data['url'].split('-p')[-1].split('.')[0] if '-p' in item_data['url'] else item_data['url'].split('/')[-1]
                connected_items.append(item_data)
                
        # Format the output into our pipelining schema format
        mock_brand_data = {
            "metadata": {
                "brand": "zara",
                "source": "botfather_intercept",
                "scrape_date": datetime.utcnow().strftime("%Y-%m-%d"),
                "total_items": len(connected_items)
            },
            "items": []
        }
        
        # We model the cross-sells as items
        for item in connected_items:
            product_dict = {
                "id": item['id'],
                "brand": "zara",
                "name": item.get('url', '').split('/')[-1].split('-p')[0],
                "url": item.get('url'),
                "price": item.get('price'),
                "currency": "TRY", # Zara Turkey observed in text
                "images": {
                    "product": [item.get('image_url')],
                    "outfit": main_images # Storing the parent bundle images as outfit reference
                },
                "scraped_at": datetime.utcnow().isoformat() + "Z"
            }
            mock_brand_data["items"].append(product_dict)
            
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(mock_brand_data, f, indent=2)
            
        self.logger.info(f"Processed botfather data! Extracted {len(connected_items)} solid items.")
        return mock_brand_data
