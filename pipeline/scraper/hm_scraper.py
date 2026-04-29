from .base_scraper import BaseScraper
from playwright.async_api import Page
import asyncio
from datetime import datetime

class HmScraper(BaseScraper):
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
        # Use a more stable wait for SPAs
        await self._navigate_with_delay(page, url)
        # wait a bit for react rendering
        await asyncio.sleep(5.0)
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
            try:
                href = await el.get_attribute('href')
                if href and "productpage" in href:
                    if href.startswith('//'):
                        href = "https:" + href
                    elif href.startswith('/'):
                        href = "https://www2.hm.com" + href
                    urls.append(href)
                    if len(set(urls)) >= max_items:
                        break
            except Exception:
                pass
                    
        urls = list(set(urls))
        self.logger.info(f"H&M: Scraped listing. Retrieved {len(urls)} urls.")
        return urls

    async def scrape_product_detail(self, page: Page, url: str) -> dict:
        await self._navigate_with_delay(page, url)
        await asyncio.sleep(3.0) # give JS time to render
        await self._dismiss_cookies(page)
        
        try:
            name_el = page.locator(self.config['selectors']['product_name']).first
            name = await name_el.inner_text() if await name_el.count() > 0 else ""
            
            price_el = page.locator(self.config['selectors']['product_price']).first
            price_text = await price_el.inner_text() if await price_el.count() > 0 else "0"
            price = float(price_text.replace('$', '').replace(' USD', '').replace(',', '').strip() or 0)
            
            img_els = await page.locator(self.config['selectors']['product_images']).all()
            img_urls = []
            for el in img_els:
                try:
                    src = await el.get_attribute('src')
                    if src:
                        if src.startswith('//'):
                            src = "https:" + src
                        img_urls.append(src)
                except Exception:
                    pass
            
            downloaded = []
            for img_url in img_urls[:3]: 
                local_path = await self._download_image(img_url)
                if local_path:
                    downloaded.append(local_path)
            
            product_id = f"hm_{url.split('.')[-2]}" if "." in url else url.split('/')[-1]
            
            return {
                "id": product_id,
                "brand": "hm",
                "name": name,
                "url": url,
                "price": price,
                "currency": "USD",
                "images": {
                    "product": downloaded,
                    "outfit": []
                },
                "scraped_at": datetime.utcnow().isoformat() + "Z"
            }
            
        except Exception as e:
            self.logger.error(f"Failed to parse H&M product {url}: {str(e)}")
            return {}
