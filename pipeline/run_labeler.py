import argparse
import json
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pipeline.labeler.vlm_labeler import VLMLabeler

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--brand", required=True, choices=["zara", "hm", "uniqlo"])
    parser.add_argument("--date", help="Format YYYY-MM-DD. Defaults to latest.")
    parser.add_argument("--max-items", type=int, default=50)
    parser.add_argument("--file", help="Explicit path to a JSON file to label")
    args = parser.parse_args()

    brand_dir = os.path.join("data", "brand_scrapes", args.brand)
    
    if args.file:
        products_file = args.file
        scrape_dir = os.path.dirname(products_file)
    else:
        if not os.path.exists(brand_dir):
            print(f"No scrapes found for {args.brand}")
            return

        if args.date:
            scrape_dir = os.path.join(brand_dir, args.date)
        else:
            # Get latest
            dirs = sorted([d for d in os.listdir(brand_dir) if os.path.isdir(os.path.join(brand_dir, d))])
            if not dirs:
                print(f"No scrapes found for {args.brand}")
                return
            scrape_dir = os.path.join(brand_dir, dirs[-1])

        products_file = os.path.join(scrape_dir, "raw_products.json")
    
    if not os.path.exists(products_file):
        print(f"File not found: {products_file}")
        return

    with open(products_file, "r") as f:
        data = json.load(f)

    items = data.get("items", [])[:args.max_items]
    if not items:
        print("No items to label.")
        return

    labeler = VLMLabeler()
    labeled_items = []
    
    # Process items
    for item in items:
        images = item.get("images", {}).get("product", [])
        if not images:
            continue
            
        # Use first product image for labeling
        image_name = images[0]
        image_path = os.path.join(scrape_dir, "images", image_name)
        if not os.path.exists(image_path):
            continue
            
        label = labeler.label_item(image_path)
        if label:
            item["label"] = label
            item["vlm_model"] = labeler.model_name
            labeled_items.append(item)

    # Save labeled products
    output_file = os.path.join(scrape_dir, "labeled_products.json")
    with open(output_file, "w") as f:
        json.dump({"items": labeled_items}, f, indent=2)

    print(f"Labeled {len(labeled_items)} items. Saved to {output_file}")

if __name__ == "__main__":
    main()
