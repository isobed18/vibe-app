import argparse
import json
import os
import sys

# Add project root to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pipeline.labeler.vlm_labeler import VLMLabeler

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--images_dir", required=True)
    parser.add_argument("--output", default="results.json")
    args = parser.parse_args()
    
    labeler = VLMLabeler()
    
    image_paths = []
    for f in os.listdir(args.images_dir):
        if f.lower().endswith(('.jpg', '.png', '.jpeg')):
            image_paths.append(os.path.join(args.images_dir, f))
            
    # Test on max 10
    image_paths = image_paths[:10]
    
    results = labeler.label_batch(image_paths)
    
    with open(args.output, "w") as f:
        json.dump(results, f, indent=2)
        
    print(f"Labeled {len(results)} images. Saved to {args.output}")

if __name__ == "__main__":
    main()
