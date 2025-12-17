import os
import json
import time
import base64
import random
import urllib.request
import urllib.error

KEY_FILE = "gemini_keys.txt"
MODEL_NAME = "gemini-2.5-flash-lite"

class GeminiSolver:
    def __init__(self):
        self.api_keys = self.load_keys()
        self.current_key_index = 0

    def load_keys(self):
        if not os.path.exists(KEY_FILE):
            print(f"Warning: {KEY_FILE} not found.")
            return []
        with open(KEY_FILE, "r") as f:
            keys = [line.strip() for line in f if line.strip()]
        if not keys:
            print(f"Warning: No keys found in {KEY_FILE}.")
        return keys

    def get_next_key(self):
        if not self.api_keys:
            return None
        key = self.api_keys[self.current_key_index]
        self.current_key_index = (self.current_key_index + 1) % len(self.api_keys)
        return key

    def encode_image(self, image_path):
        with open(image_path, "rb") as image_file:
            return base64.b64encode(image_file.read()).decode('utf-8')

    def solve(self, image_path, prompt="Please analyze this CAPTCHA image and provide the solution."):
        if not self.api_keys:
            print("No Gemini API keys available.")
            return None

        attempts = len(self.api_keys)
        
        for _ in range(attempts):
            api_key = self.get_next_key()
            if not api_key:
                return None

            url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL_NAME}:generateContent?key={api_key}"
            
            headers = {
                "Content-Type": "application/json"
            }

            encoded_image = self.encode_image(image_path)
            
            data = {
                "contents": [{
                    "parts": [
                        {"text": prompt},
                        {
                            "inline_data": {
                                "mime_type": "image/jpeg", 
                                "data": encoded_image
                            }
                        }
                    ]
                }]
            }

            try:
                req = urllib.request.Request(url, data=json.dumps(data).encode('utf-8'), headers=headers, method='POST')
                with urllib.request.urlopen(req) as response:
                    result = json.loads(response.read().decode('utf-8'))
                    
                    try:
                        text = result['candidates'][0]['content']['parts'][0]['text']
                        return text
                    except (KeyError, IndexError):
                        print("Unexpected response format from Gemini.")
                        return None

            except urllib.error.HTTPError as e:
                print(f"Gemini API Error with key ...{api_key[-4:]}: {e.code} {e.reason}")
                if e.code == 429: 
                    print("Rate limit reached, rotating key...")
                    continue 
                else:
                    try:
                         err_body = e.read().decode()
                         print(f"Details: {err_body}")
                    except:
                        pass
                    continue
            except Exception as e:
                print(f"Error calling Gemini: {e}")
                continue
        
        print("All API keys failed or exhausted attempts.")
        return None

if __name__ == "__main__":
    if os.path.exists("test_captcha.jpg"):
        solver = GeminiSolver()
        print("Solving test_captcha.jpg...")
        res = solver.solve("test_captcha.jpg", "What is in this image?")
        print("Result:", res)
    else:
        print("No test_captcha.jpg found for testing.")
