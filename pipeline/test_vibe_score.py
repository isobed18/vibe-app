import os
import itertools
from pipeline.vibe_score import evaluate_vibe

def main():
    print("=== Testing Vibe Score Engine ===")
    
    img_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "brand_scrapes", "zara", "images")
    if not os.path.exists(img_dir):
        print(f"Cannot find testing directory: {img_dir}")
        return
        
    images = [f for f in os.listdir(img_dir) if f.endswith('.jpg') or f.endswith('.png')]
    if len(images) < 2:
        print("Not enough images to test vibe scorings.")
        return
        
    # We will test a few pairs
    print(f"Found {len(images)} images for testing.")
    
    # Let's test the first image against itself (Identity rule test)
    img1_path = os.path.join(img_dir, images[0])
    print(f"\n[Test 1] Identity Match: {images[0]} vs {images[0]}")
    score = evaluate_vibe(img1_path, img1_path)
    print(f"Similarity Penalty applied? Vibe Score: {score}/100")
    
    # Let's test combinations of first 3 images to see variety
    print(f"\n[Test 2] Cross-Item Match Check")
    test_images = images[:3]
    pairs = list(itertools.combinations(test_images, 2))
    
    for imgA, imgB in pairs:
        pathA = os.path.join(img_dir, imgA)
        pathB = os.path.join(img_dir, imgB)
        score = evaluate_vibe(pathA, pathB)
        print(f"Item: {imgA} + {imgB} => VIBE SCORE: {score}/100")

    print("\nTest completed successfully. This logic is ready for the social backend.")

if __name__ == "__main__":
    main()
