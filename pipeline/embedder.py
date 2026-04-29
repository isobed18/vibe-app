import os
import torch
import numpy as np
import faiss
from PIL import Image
from transformers import CLIPProcessor, CLIPModel
from typing import List, Dict, Tuple

class FashionEmbedder:
    def __init__(self, model_name="patrickjohncyh/fashion-clip"):
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        print(f"Loading FashionCLIP ({model_name}) on {self.device}...")
        self.model = CLIPModel.from_pretrained(model_name).to(self.device)
        self.processor = CLIPProcessor.from_pretrained(model_name)
        
        # FAISS index for L2 / Cosine Similarity
        # We normalize vectors for cosine similarity
        self.dim = self.model.config.projection_dim
        self.index = faiss.IndexFlatIP(self.dim)
        
        # Mapping faiss IDs to filenames/metadata
        self.id_to_metadata: Dict[int, str] = {}
        self.current_id = 0
        print("FashionCLIP initialized.")

    def get_image_embedding(self, image_path: str) -> np.ndarray:
        try:
            image = Image.open(image_path).convert("RGB")
            inputs = self.processor(images=image, return_tensors="pt").to(self.device)
            
            with torch.no_grad():
                image_features = self.model.get_image_features(pixel_values=inputs.pixel_values)
                if not isinstance(image_features, torch.Tensor):
                    if hasattr(image_features, 'image_embeds'):
                        image_features = image_features.image_embeds
                    elif hasattr(image_features, 'pooler_output'):
                        image_features = image_features.pooler_output
            
            # Normalize embedding for Cosine Similarity inside FAISS
            image_features = torch.nn.functional.normalize(image_features, p=2, dim=-1)
            return image_features.cpu().numpy().astype('float32')
        except Exception as e:
            print(f"Error embedding {image_path}: {e}")
            return None

    def add_image_to_index(self, image_path: str, metadata: str):
        embedding = self.get_image_embedding(image_path)
        if embedding is not None:
            self.index.add(embedding)
            self.id_to_metadata[self.current_id] = metadata
            self.current_id += 1
            return True
        return False

    def search_similar(self, image_path: str, top_k: int = 5) -> List[Tuple[str, float]]:
        query_emb = self.get_image_embedding(image_path)
        if query_emb is None:
            return []
            
        distances, indices = self.index.search(query_emb, top_k)
        
        results = []
        for i, idx in enumerate(indices[0]):
            if idx != -1 and idx in self.id_to_metadata:
                results.append((self.id_to_metadata[idx], float(distances[0][i])))
                
        return results

if __name__ == "__main__":
    # Test script directly
    embedder = FashionEmbedder()
    
    # We will grab the images in data/brand_scrapes/zara/images/
    img_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "brand_scrapes", "zara", "images")
    if not os.path.exists(img_dir):
        print(f"Directory {img_dir} does not exist.")
        exit(1)
        
    print("Generating embeddings...")
    images = [f for f in os.listdir(img_dir) if f.endswith('.jpg') or f.endswith('.png')]
    for img in images:
        path = os.path.join(img_dir, img)
        embedder.add_image_to_index(path, img)
        
    print(f"Indexed {embedder.index.ntotal} images.")
    
    if images:
        test_img = os.path.join(img_dir, images[0])
        print(f"Testing similarity for {images[0]}...")
        results = embedder.search_similar(test_img, top_k=3)
        for meta, score in results:
            print(f" - {meta} (Similarity: {score:.3f})")
    
