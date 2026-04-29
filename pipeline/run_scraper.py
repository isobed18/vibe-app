import argparse
import asyncio
import logging
import os
import sys

# Add project root to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pipeline.scraper.zara_scraper import ZaraScraper

logging.basicConfig(level=logging.INFO)

async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--brand", required=True, choices=["zara", "hm", "uniqlo"])
    parser.add_argument("--max-products", type=int, default=50)
    parser.add_argument("--headed", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    
    if args.brand == "zara":
        config_path = os.path.join(
            os.path.dirname(__file__), "scraper", "configs", "zara.yaml"
        )
        scraper = ZaraScraper("zara", config_path)
    elif args.brand == "hm":
        from pipeline.scraper.hm_scraper import HmScraper
        config_path = os.path.join(
            os.path.dirname(__file__), "scraper", "configs", "hm.yaml"
        )
        scraper = HmScraper("hm", config_path)
    else:
        print(f"Brand {args.brand} scraper not implemented yet")
        return
        
    await scraper.run(
        max_products=args.max_products, 
        dry_run=args.dry_run, 
        headless=not args.headed
    )

if __name__ == "__main__":
    asyncio.run(main())
