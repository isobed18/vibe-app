import ollama
import json
import argparse
import sys
import os

def test_qwen_vl(image_path: str):
    print(f"Testing qwen2.5-vl:7b with image: {image_path}")
    
    prompt = """
    Analyze this fashion image. Respond ONLY with a valid JSON document matching this schema:
    {
      "category": "category of the main item",
      "colors": ["color1", "color2"],
      "formality": 1-5 integer
    }
    """
    
    try:
        response = ollama.chat(
            model='qwen2.5:14b',
            messages=[
                {
                    'role': 'user',
                    'content': prompt,
                    'images': [image_path]
                }
            ],
            options={"temperature": 0.1}
        )
        
        reply = response['message']['content']
        print(f"\nRaw response:\n{reply}\n")
        
        # Try stripping markdown code blocks if the model wrapped it
        if "```json" in reply:
            reply = reply.split("```json")[1].split("```")[0].strip()
        elif "```" in reply:
            reply = reply.split("```")[1].strip()
            
        parsed = json.loads(reply)
        print("Success! JSON parsed correctly.")
        print(json.dumps(parsed, indent=2))
        return True
    except Exception as e:
        print(f"Error: {e}")
        return False

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Test Ollama Qwen VL")
    parser.add_argument("--image", required=True, help="Path to test image")
    args = parser.parse_args()
    
    if not os.path.exists(args.image):
        print(f"File not found: {args.image}")
        sys.exit(1)
        
    test_qwen_vl(args.image)
