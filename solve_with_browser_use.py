import os
import asyncio
import time
import random
from browser_use import Agent, Browser, ChatGoogle, Controller
from browser_use.browser import BrowserProfile, ProxySettings
from playwright.async_api import Page

PROXY_FILE = "proxy.txt"
KEY_FILE = "gemini_keys.txt"
PHOTO_DIR = "photo"

def load_proxy():
    try:
        with open(PROXY_FILE, "r") as f:
            lines = f.readlines()
            proxy_data = {}
            for line in lines:
                if ":" in line:
                    key, value = line.split(":", 1)
                    proxy_data[key.strip()] = value.strip().strip('"')
            return proxy_data
    except Exception as e:
        print(f"Error loading proxy: {e}")
        return None

def load_api_keys():
    try:
        with open(KEY_FILE, "r") as f:
            keys = [line.strip() for line in f if line.strip()]
            return keys
    except Exception as e:
        print(f"Error loading API keys: {e}")
        return []

async def main():
    api_keys = load_api_keys()
    if not api_keys:
        print("No API keys found")
        return
    
    selected_key = random.choice(api_keys)
    print(f"Using API Key: ...{selected_key[-6:]}")
    os.environ["GOOGLE_API_KEY"] = selected_key
    
    proxy_conf = load_proxy()
    if not proxy_conf: return

    llm = ChatGoogle(model="gemini-2.5-flash-lite")

    proxy_settings = ProxySettings(
        server=proxy_conf["server"],
        username=proxy_conf["username"],
        password=proxy_conf["password"]
    )
    
    profile = BrowserProfile(
        proxy=proxy_settings,
        headless=False
    )
    
    browser = Browser(browser_profile=profile)
    
    controller = Controller()

    @controller.action("Upload photo to PimEyes")
    async def upload_photo(filename: str):
        page = await browser.get_current_page()
        
        filename = os.path.basename(filename)
        photo_path = os.path.abspath(os.path.join(PHOTO_DIR, filename))
        
        if not os.path.exists(photo_path):
            return f"Photo not found: {photo_path}"
            
        print(f"Uploading photo: {photo_path}")
        
        try:
            await page.wait_for_load_state('domcontentloaded')
            
            async with page.expect_file_chooser() as fc_info:
                candidates = [
                    ".index-header-search-form__upload-btn",
                    "button:has-text('Upload a photo')",
                    "button:has-text('Upload')",
                    "div[class*='upload-btn']",
                    "input[type='file']"
                ]
                
                clicked = False
                for sel in candidates:
                    msg = f"Checking selector: {sel}"
                    print(msg)
                    if await page.locator(sel).count() > 0:
                        elem = page.locator(sel).first
                        if await elem.is_visible():
                            print(f"Clicking {sel}")
                            await elem.scroll_into_view_if_needed()
                            await asyncio.sleep(0.5)
                            await elem.click(force=True)
                            clicked = True
                            break
                
                if not clicked:
                    print("Trying JS click on hidden file input")
                    await page.evaluate("document.querySelector('input[type=file]').click()")
                    clicked = True 
            
            file_chooser = await fc_info.value
            await file_chooser.set_files(photo_path)
            await asyncio.sleep(2)
            return f"Successfully uploaded {photo_path}"
        except Exception as e:
            return f"Upload failed: {e}"

    @controller.action("Handle Consent Checkboxes")
    async def handle_consents():
        page = await browser.get_current_page()
        print("Handling consent checkboxes (Strategy from script.py)")
        clicked_count = 0
        
        try:
            modals = page.locator("div[class*='modal'], div[role='dialog'], .modal, .dialog")
            if await modals.count() > 0:
                modal = modals.first
                checkboxes = modal.locator("input[type='checkbox']")
                count = await checkboxes.count()
                for i in range(count):
                    cb = checkboxes.nth(i)
                    if await cb.is_visible() and not await cb.is_checked():
                        await cb.click(force=True)
                        clicked_count += 1
                        await asyncio.sleep(0.5)

            if clicked_count == 0:
                labels = page.locator("label:has(input[type='checkbox'])")
                count = await labels.count()
                for i in range(count):
                    label = labels.nth(i)
                    if await label.is_visible():
                        text = await label.inner_text()
                        if "human" in text.lower() or "robot" in text.lower():
                            continue
                        cb = label.locator("input[type='checkbox']")
                        if await cb.count() > 0 and not await cb.is_checked():
                            await cb.click(force=True)
                            clicked_count += 1
                            await asyncio.sleep(0.5)
                            
            return f"Clicked {clicked_count} consent checkboxes."
        except Exception as e:
            return f"Error handling consents: {e}"

    @controller.action("Click Prosopo Checkbox")
    async def click_prosopo():
        page = await browser.get_current_page()
        print("Clicking Prosopo Checkbox (Robust Logic)")
        
        try:
            result = await page.evaluate("""
                () => {
                    const prosopo = document.querySelector('prosopo-procaptcha');
                    if (!prosopo) return {success: false, reason: 'no-element'};
                    const shadow = prosopo.shadowRoot;
                    if (!shadow) return {success: false, reason: 'no-shadow'};
                    
                    const checkbox = shadow.querySelector('input[type="checkbox"], [data-cy="captcha-checkbox"]');
                    if (checkbox) {
                        checkbox.click();
                        return {success: true, method: 'direct-click'};
                    }
                    
                    const container = shadow.querySelector('label, [class*="checkbox"]');
                    if (container) {
                        container.click();
                        return {success: true, method: 'container-click'};
                    }
                    return {success: false, reason: 'checkbox-not-found'};
                }
            """)
            
            if result['success']:
                return f"Successfully clicked Prosopo checkbox via JS ({result['method']})"
            else:
                return f"Failed to click Prosopo: {result['reason']}"
                
        except Exception as e:
            return f"Error clicking Prosopo: {e}"

    @controller.action("Solve Captcha Challenge")
    async def solve_captcha_challenge():
        page = await browser.get_current_page()
        print("Solving Captcha Challenge (Gemini Vision + Coordinates)")
        
        import base64
        import json
        import urllib.request
        
        try:
            prosopo = page.locator("prosopo-procaptcha").first
            if not await prosopo.is_visible():
                return "Prosopo widget not found."
                
            box = await prosopo.bounding_box()
            if not box: return "No bounding box for captcha."
            
            screenshot_bytes = await page.screenshot()
            b64_image = base64.b64encode(screenshot_bytes).decode('utf-8')
            
            prompt = """
            Analyze this CAPTCHA image. It's a 3x3 grid of images (or sometimes 4x4, but usually 3x3).
            The user instruction is at the top (e.g. "Select all images containing...").
            Identify the target object.
            Return a JSON object with a single key "target_indices" containing a list of 1-based indices (1-9) of the images that match the target.
            Example: {"target_indices": [1, 5, 9]}
            Do not include any explanation, ONLY the JSON.
            """
            
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash-exp:generateContent?key={os.environ['GOOGLE_API_KEY']}"
            headers = {"Content-Type": "application/json"}
            data = {
                "contents": [{
                    "parts": [
                        {"text": prompt},
                        {"inline_data": {"mime_type": "image/png", "data": b64_image}}
                    ]
                }]
            }
            
            req = urllib.request.Request(url, data=json.dumps(data).encode('utf-8'), headers=headers, method='POST')
            indices = []
            
            with urllib.request.urlopen(req) as response:
                result = json.loads(response.read().decode('utf-8'))
                text = result['candidates'][0]['content']['parts'][0]['text']
                if "```json" in text:
                    text = text.split("```json")[1].split("```")[0].strip()
                elif "```" in text:
                    text = text.split("```")[1].strip()
                
                indices = json.loads(text).get("target_indices", [])
                print(f"Gemini identified indices: {indices}")

            if not indices:
                return "Gemini found no matching images."

            grid_top = box["y"] + 70
            grid_left = box["x"] + 10
            grid_width = box["width"] - 20
            grid_height = box["height"] - 130
            
            cell_w = grid_width / 3
            cell_h = grid_height / 3
            
            for idx in indices:
                if idx < 1 or idx > 9: continue
                row = (idx - 1) // 3
                col = (idx - 1) % 3
                
                click_x = grid_left + (col * cell_w) + (cell_w / 2)
                click_y = grid_top + (row * cell_h) + (cell_h / 2)
                
                await page.mouse.click(click_x, click_y)
                await asyncio.sleep(random.uniform(0.3, 0.6))
            
            next_x = box["x"] + box["width"] - 60
            next_y = box["y"] + box["height"] - 30
            await page.mouse.click(next_x, next_y)
            await asyncio.sleep(2)
            
            return f"Clicked indices {indices} and Next button."

        except Exception as e:
            return f"Captcha solution process failed: {e}"

    photos = [f for f in os.listdir(PHOTO_DIR) if f.lower().endswith(('.jpg', '.webp', '.png'))]
    target_photo = photos[0] if photos else "ronaldo.webp"

    task = f"""
    1. Go to https://pimeyes.com/en
    2. Use tool 'Upload photo to PimEyes' with filename='{target_photo}'.
    3. Use tool 'Handle Consent Checkboxes'.
    4. Wait for 'Start Search' button to appear.
    5. Use tool 'Click Prosopo Checkbox'.
    6. If a captcha grid appears:
       - Use tool 'Solve Captcha Challenge'.
       - Repeat until solved (Start Search is enabled).
    7. Click 'Start Search' when it is enabled.
    """

    agent = Agent(
        task=task,
        llm=llm,
        browser=browser,
        controller=controller
    )

    history = await agent.run()
    
    with open("browser_use_result.txt", "w") as f:
        f.write(str(history))

if __name__ == "__main__":
    import sys
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except AttributeError:
        pass 
    asyncio.run(main())
