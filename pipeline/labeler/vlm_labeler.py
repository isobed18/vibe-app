import os
import json
import ollama
import jsonschema
from tqdm import tqdm

class VLMLabeler:
    def __init__(self, model_name="qwen2.5:14b"):
        self.model_name = model_name
        self.prompt = self._load_prompt("label_item.txt")
        self.schema = self._load_schema("label_schema.json")
        
    def _load_prompt(self, filename: str) -> str:
        path = os.path.join(os.path.dirname(__file__), "prompts", filename)
        with open(path, "r") as f:
            return f.read()
            
    def _load_schema(self, filename: str) -> dict:
        path = os.path.join(os.path.dirname(__file__), "schemas", filename)
        with open(path, "r") as f:
            return json.load(f)
            
    def _parse_json(self, text: str) -> dict:
        if "```json" in text:
            text = text.split("```json")[1].split("```")[0].strip()
        elif "```" in text:
            text = text.split("```")[1].strip()
            
        return json.loads(text)

    def label_item(self, image_path: str, retries=2) -> dict:
        for _ in range(retries):
            try:
                response = ollama.chat(
                    model=self.model_name,
                    messages=[{
                        'role': 'user',
                        'content': self.prompt,
                        'images': [image_path]
                    }],
                    options={"temperature": 0.1}
                )
                
                label_data = self._parse_json(response['message']['content'])
                jsonschema.validate(instance=label_data, schema=self.schema)
                return label_data
            except Exception as e:
                # Log error and retry
                continue
        return None

    def label_batch(self, image_paths: list[str]) -> list[dict]:
        results = []
        for path in tqdm(image_paths, desc="Labeling images"):
            label = self.label_item(path)
            results.append({
                "image": path,
                "label": label,
                "status": "success" if label else "failed"
            })
        return results
