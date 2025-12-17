import os
import time
import random
import shutil
import traceback
import json
from playwright.sync_api import sync_playwright, TimeoutError
from debug.error.gemini_solver import GeminiSolver

PROXY_FILE = "proxy.txt"
PHOTO_DIR = "photo"
RESULTS_DIR = "results"
BASE_URL = "https://pimeyes.com/en"

def load_proxy():
    try:
        with open(PROXY_FILE, "r") as f:
            lines = f.readlines()
            proxy_data = {}
            for line in lines:
                if ":" in line:
                    key, value = line.split(":", 1)
                    proxy_data[key.strip()] = value.strip().strip('"')
            
            server = proxy_data.get("server", "")
            username = proxy_data.get("username", "")
            password = proxy_data.get("password", "")
            
            if not server:
                raise ValueError("Server not found in proxy.txt")
                
            return {
                "server": server,
                "username": username,
                "password": password
            }
    except Exception as e:
        print(f"Error loading proxy: {e}")
        return None

def human_behavior(page):
    for _ in range(random.randint(3, 7)):
        x = random.randint(100, 1000)
        y = random.randint(100, 800)
        page.mouse.move(x, y)
        time.sleep(random.uniform(0.1, 0.5))
    
    page.mouse.wheel(0, random.randint(100, 500))
    time.sleep(random.uniform(0.5, 1.5))
    page.mouse.wheel(0, -random.randint(50, 200))
    time.sleep(random.uniform(0.5, 1.0))

def validate_location(page):
    print("Validating location...")
    try:
        page.goto("https://www.iplocation.net/", timeout=60000)
        page.wait_for_load_state("networkidle")
        
        content = page.content().lower()
        if "united states" in content or "usa" in content:
            print("Location validated: USA")
            return True
        else:
            print("Location validation failed: USA not detected.")
            return False
            
    except Exception as e:
        print(f"Location validation error: {e}")
        return False

GEMINI = GeminiSolver()

def detect_image_captcha(page):
    print("Checking if image captcha appeared...")
    
    try:
        has_challenge = page.evaluate("""
            () => {
                const prosopo = document.querySelector('prosopo-procaptcha');
                if (!prosopo || !prosopo.shadowRoot) return {found: false, type: 'no-shadow'};
                
                const shadow = prosopo.shadowRoot;
                
                const imageGrid = shadow.querySelector('[class*="grid"], [class*="images"], [class*="challenge"]');
                if (imageGrid) {
                    const images = imageGrid.querySelectorAll('img');
                    if (images.length >= 4) {
                        return {found: true, type: 'image-grid', imageCount: images.length};
                    }
                }
                
                const largeImg = shadow.querySelector('img[width], img[class*="challenge"]');
                if (largeImg) {
                    return {found: true, type: 'challenge-image'};
                }
                
                const canvas = shadow.querySelector('canvas');
                if (canvas) {
                    return {found: true, type: 'canvas-captcha'};
                }
                
                const textEls = shadow.querySelectorAll('p, span, div');
                for (let el of textEls) {
                    const text = el.innerText.toLowerCase();
                    if (text.includes('select') || text.includes('click') || text.includes('find')) {
                        return {found: true, type: 'instruction-detected', text: text.substring(0, 100)};
                    }
                }
                
                return {found: false, type: 'no-challenge'};
            }
        """)
        print(f"Shadow DOM check result: {has_challenge}")
        
        if has_challenge.get('found'):
            return True, has_challenge
            
    except Exception as e:
        print(f"Shadow DOM check failed: {e}")
    
    try:
        iframes = page.locator("iframe").all()
        for iframe in iframes:
            src = iframe.get_attribute("src") or ""
            if "captcha" in src.lower() or "challenge" in src.lower() or "prosopo" in src.lower():
                print(f"Found captcha iframe: {src}")
                return True, {"type": "iframe", "src": src}
    except Exception as e:
        print(f"Iframe check failed: {e}")
    
    try:
        img_containers = page.locator("div:has(> img):visible").all()
        if len(img_containers) > 3:
            print(f"Found {len(img_containers)} image containers")
            return True, {"type": "image-containers", "count": len(img_containers)}
    except:
        pass
    
    return False, None

def solve_prosopo_image_challenge(page, prosopo_frame_or_locator):
    print("Attempting to solve Prosopo image challenge...")
    
    time.sleep(2)
    page.screenshot(path="debug_before_captcha_solve.png")
    
    try:
        prosopo = page.locator("prosopo-procaptcha")
        if prosopo.count() == 0:
            print("No Prosopo element found")
            return False
        
        print("Extracting DOM structure from Prosopo shadow root...")
        dom_info = page.evaluate("""
            () => {
                const prosopo = document.querySelector('prosopo-procaptcha');
                if (!prosopo || !prosopo.shadowRoot) {
                    return {error: 'No shadow root found'};
                }
                
                const shadow = prosopo.shadowRoot;
                
                let instructionText = '';
                const textElements = shadow.querySelectorAll('p, span, h1, h2, h3, div');
                for (let el of textElements) {
                    const text = el.innerText.trim();
                    if (text.includes('Select') || text.includes('Click') || text.includes('Find') || text.includes('choose')) {
                        instructionText = text;
                        break;
                    }
                }
                
                const images = shadow.querySelectorAll('img');
                const imageInfo = [];
                for (let i = 0; i < images.length; i++) {
                    const img = images[i];
                    const rect = img.getBoundingClientRect();
                    imageInfo.push({
                        index: i + 1,
                        src: img.src ? img.src.substring(0, 100) : '',
                        x: rect.x,
                        y: rect.y,
                        width: rect.width,
                        height: rect.height,
                        alt: img.alt || ''
                    });
                }
                
                const clickables = shadow.querySelectorAll('button, [role="button"], div[class*="cell"], div[class*="image"]');
                const clickableInfo = [];
                for (let i = 0; i < clickables.length; i++) {
                    const el = clickables[i];
                    const rect = el.getBoundingClientRect();
                    if (rect.width > 40 && rect.height > 40) {
                        clickableInfo.push({
                            index: i + 1,
                            tag: el.tagName,
                            className: el.className,
                            x: rect.x,
                            y: rect.y,
                            width: rect.width,
                            height: rect.height
                        });
                    }
                }
                
                const prosopoRect = prosopo.getBoundingClientRect();
                
                return {
                    instruction: instructionText,
                    imageCount: images.length,
                    images: imageInfo,
                    clickableCount: clickableInfo.length,
                    clickables: clickableInfo,
                    prosopoBox: {
                        x: prosopoRect.x,
                        y: prosopoRect.y,
                        width: prosopoRect.width,
                        height: prosopoRect.height
                    }
                };
            }
        """)
        
        print(f"DOM Info: instruction='{dom_info.get('instruction', 'none')}', images={dom_info.get('imageCount', 0)}, clickables={dom_info.get('clickableCount', 0)}")
        
        with open("debug_captcha_dom.json", "w") as f:
            json.dump(dom_info, f, indent=2)
        
        box = prosopo.bounding_box()
        print(f"Prosopo element size: {box['width']:.0f}x{box['height']:.0f}" if box else "No box")
        
        captcha_screenshot_path = "captcha_challenge.jpg"
        page.screenshot(path=captcha_screenshot_path)
        print(f"Captured full page screenshot for captcha analysis")
        
        prompt = f"""
        This is a CAPTCHA challenge. Analyze the image carefully.
        
        The instruction format is: "Select all containing the following: [TARGET]"
        
        Your task:
        1. Read the instruction text at the top (blue header area)
        2. Extract the TARGET from "Select all containing the following: [TARGET]"
        3. Look at the 3x3 grid of 9 images below
        4. Identify which images contain the TARGET
        
        Grid numbering (1-9, left-to-right, top-to-bottom):
        [1] [2] [3]
        [4] [5] [6]
        [7] [8] [9]
        
        Return ONLY a JSON object with:
        - "target": the exact target word (e.g., "Superman", "bicycle", "fire hydrant")
        - "indices": list of image numbers (1-9) that contain the target
        
        IMPORTANT: 
        - Look carefully at EACH of the 9 images
        - An image contains the target if the target object/character appears ANYWHERE in it
        - Be thorough - don't miss any images with the target
        
        Examples:
        {{"target": "Superman", "indices": [1, 4, 8]}}
        {{"target": "bicycle", "indices": [2, 5, 9]}}
        {{"target": "none found", "indices": []}}
        
        Return ONLY the JSON, no explanation.
        """
        
        print("Sending captcha + DOM info to Gemini for analysis...")
        response_text = GEMINI.solve(captcha_screenshot_path, prompt)
        print(f"Gemini response: {response_text}")
        
        if not response_text:
            print("No response from Gemini")
            return False
            
        try:
            json_str = response_text.strip()
            if "```json" in json_str:
                json_str = json_str.split("```json")[1].split("```")[0].strip()
            elif "```" in json_str:
                json_str = json_str.split("```")[1].split("```")[0].strip()
            
            data = json.loads(json_str)
            
            if data.get("error"):
                print(f"Gemini couldn't detect grid: {data['error']}")
                return False
                
            indices = data.get("indices", [])
            target = data.get("target", "unknown")
            
            print(f"Target: {target}, Indices to click: {indices}")
            
            if not indices:
                print("No indices to click - clicking NEXT anyway (might be 'none' case)")
            
            captcha_box = page.evaluate("""
                () => {
                    const prosopo = document.querySelector('prosopo-procaptcha');
                    if (prosopo && prosopo.shadowRoot) {
                        const shadow = prosopo.shadowRoot;
                        
                        const containers = shadow.querySelectorAll('div');
                        for (let container of containers) {
                            const rect = container.getBoundingClientRect();
                            if (rect.height > 300 && rect.width > 300) {
                                return {
                                    x: rect.x,
                                    y: rect.y,
                                    width: rect.width,
                                    height: rect.height,
                                    found: true,
                                    source: 'shadow-container'
                                };
                            }
                        }
                        
                        const prosopoRect = prosopo.getBoundingClientRect();
                        return {
                            x: prosopoRect.x,
                            y: prosopoRect.y,
                            width: prosopoRect.width,
                            height: prosopoRect.height,
                            found: prosopoRect.height > 300,
                            source: 'prosopo'
                        };
                    }
                    return {found: false};
                }
            """)
            
            print(f"Captcha box info: {captcha_box}")
            
            if not captcha_box.get('found'):
                box = prosopo.bounding_box()
                if not box or box["height"] < 300:
                    print(f"No valid captcha container found. Prosopo box: {box}")
                    return False
                captcha_box = box
                captcha_box['found'] = True
            
            box = captcha_box
            
            grid_top = box["y"] + 70
            grid_left = box["x"] + 10
            grid_width = box["width"] - 20
            grid_height = box["height"] - 130
            
            cell_w = grid_width / 3
            cell_h = grid_height / 3
            
            print(f"Captcha box: {box['width']:.0f}x{box['height']:.0f}")
            print(f"Grid area: {grid_width:.0f}x{grid_height:.0f}, Cell: {cell_w:.0f}x{cell_h:.0f}")
            
            for idx in indices:
                if idx < 1 or idx > 9:
                    print(f"Invalid index {idx}")
                    continue
                    
                row = (idx - 1) // 3
                col = (idx - 1) % 3
                
                click_x = grid_left + (col * cell_w) + (cell_w / 2)
                click_y = grid_top + (row * cell_h) + (cell_h / 2)
                
                print(f"Clicking image {idx} (row {row}, col {col}) at ({click_x:.0f}, {click_y:.0f})")
                page.mouse.move(click_x, click_y, steps=5)
                time.sleep(0.2)
                page.mouse.click(click_x, click_y)
                time.sleep(random.uniform(0.4, 0.7))
            
            print("Looking for NEXT button...")
            time.sleep(1)
            
            next_btn_x = box["x"] + box["width"] - 80
            next_btn_y = box["y"] + box["height"] - 30
            
            print(f"Clicking NEXT button at ({next_btn_x:.0f}, {next_btn_y:.0f})")
            page.mouse.move(next_btn_x, next_btn_y, steps=5)
            time.sleep(0.3)
            page.mouse.click(next_btn_x, next_btn_y)
            
            try:
                next_clicked = page.evaluate("""
                    () => {
                        const prosopo = document.querySelector('prosopo-procaptcha');
                        if (!prosopo || !prosopo.shadowRoot) return 'no-shadow';
                        
                        const shadow = prosopo.shadowRoot;
                        
                        const buttons = shadow.querySelectorAll('button');
                        for (let btn of buttons) {
                            const text = btn.innerText.toLowerCase();
                            if (text.includes('next')) {
                                btn.click();
                                return 'clicked: ' + btn.innerText;
                            }
                        }
                        
                        const nextBtn = shadow.querySelector('[class*="next"], button:last-child');
                        if (nextBtn) {
                            nextBtn.click();
                            return 'clicked fallback button';
                        }
                        
                        return 'no-next-button';
                    }
                """)
                print(f"NEXT button JS result: {next_clicked}")
            except Exception as e:
                print(f"JS NEXT click error: {e}")
            
            time.sleep(3)
            return True
            
        except json.JSONDecodeError as e:
            print(f"Failed to parse Gemini JSON response: {e}")
            return False
            
    except Exception as e:
        print(f"Error solving image challenge: {e}")
        import traceback
        traceback.print_exc()
        return False

def solve_captcha_and_consent(page):
    print("Waiting for processing and modal...")
    
    try:
        start_btn = page.locator("button", has_text="Start Search")
        if not start_btn.count():
            start_btn = page.locator("button:has-text('Search')").filter(has_not_text="Search Engine").first
        
        try:
            start_btn.wait_for(state="visible", timeout=30000)
            print("'Start Search' button visible. Modal loaded.")
        except:
            print("Timeout waiting for 'Start Search' button.")
            page.screenshot(path="debug_timeout_button.png")
            with open("debug_timeout_dump.html", "w", encoding="utf-8") as f:
                f.write(page.evaluate("document.body.outerHTML"))
            return False

        page.screenshot(path="debug_pre_interaction.png")

        def is_visible(loc):
            try: return loc.is_visible()
            except: return False

        print("Looking for consent checkboxes...")
        
        consent_clicked = 0
        
        try:
            modal_selectors = [
                "div[class*='modal']",
                "div[class*='dialog']",
                "div[class*='popup']",
                "div[role='dialog']",
                ".modal",
                ".dialog"
            ]
            
            for selector in modal_selectors:
                modal = page.locator(selector).first
                if modal.count() > 0 and is_visible(modal):
                    checkboxes = modal.locator("input[type='checkbox']")
                    count = checkboxes.count()
                    if count > 0:
                        print(f"Found {count} checkboxes in modal ({selector})")
                        for i in range(count):
                            cb = checkboxes.nth(i)
                            if is_visible(cb) and not cb.is_checked():
                                try:
                                    cb.click(force=True)
                                    consent_clicked += 1
                                    print(f"Clicked consent checkbox {i+1}")
                                    time.sleep(random.uniform(0.3, 0.6))
                                except Exception as cb_err:
                                    print(f"Failed to click checkbox {i}: {cb_err}")
                        break
        except Exception as e:
            print(f"Modal checkbox strategy failed: {e}")
        
        if consent_clicked == 0:
            try:
                labels = page.locator("label:has(input[type='checkbox'])")
                count = labels.count()
                print(f"Found {count} label-wrapped checkboxes")
                for i in range(count):
                    label = labels.nth(i)
                    if is_visible(label):
                        text = label.inner_text().lower()
                        if "human" in text or "robot" in text:
                            continue
                        try:
                            cb = label.locator("input[type='checkbox']")
                            if cb.count() > 0 and not cb.is_checked():
                                cb.click(force=True)
                                consent_clicked += 1
                                print(f"Clicked checkbox in label: {text[:50]}...")
                                time.sleep(random.uniform(0.3, 0.6))
                        except:
                            pass
            except Exception as e:
                print(f"Label checkbox strategy failed: {e}")
        
        if consent_clicked == 0:
            try:
                all_checkboxes = page.locator("input[type='checkbox']:visible")
                count = all_checkboxes.count()
                print(f"Found {count} visible checkboxes on page")
                for i in range(count):
                    cb = all_checkboxes.nth(i)
                    try:
                        parent_html = cb.evaluate("el => el.closest('prosopo-procaptcha') ? 'prosopo' : 'other'")
                        if parent_html == 'prosopo':
                            continue
                        if not cb.is_checked():
                            cb.click(force=True)
                            consent_clicked += 1
                            print(f"Clicked visible checkbox {i+1}")
                            time.sleep(random.uniform(0.3, 0.6))
                    except:
                        pass
            except Exception as e:
                print(f"All checkboxes strategy failed: {e}")
        
        print(f"Total consent checkboxes clicked: {consent_clicked}")

        print("Waiting 30 seconds for Prosopo CAPTCHA to load...")
        prosopo = page.locator("prosopo-procaptcha")
        
        for i in range(8):
            human_behavior(page)
            time.sleep(2)
            elapsed = (i + 1) * 2
            print(f"Waiting... ({elapsed}s / 16s)")
        
        print("Checking if Prosopo CAPTCHA checkbox is visible...")
        
        checkbox_visible = False
        checkbox_position = None
        
        if prosopo.count() > 0:
            checkbox_status = page.evaluate("""
                () => {
                    const prosopo = document.querySelector('prosopo-procaptcha');
                    if (!prosopo) return {visible: false, reason: 'no-element'};
                    
                    const shadow = prosopo.shadowRoot;
                    if (!shadow) return {visible: false, reason: 'no-shadow'};
                    
                    const checkbox = shadow.querySelector('[data-cy="captcha-checkbox"], input[type="checkbox"], [class*="checkbox"], label');
                    if (!checkbox) return {visible: false, reason: 'no-checkbox'};
                    
                    const rect = checkbox.getBoundingClientRect();
                    if (rect.width === 0 || rect.height === 0) {
                        return {visible: false, reason: 'checkbox-no-size'};
                    }
                    
                    return {
                        visible: true, 
                        reason: 'checkbox-found',
                        position: {x: rect.x + rect.width/2, y: rect.y + rect.height/2}
                    };
                }
            """)
            
            print(f"Checkbox status: {checkbox_status}")
            
            if checkbox_status.get('visible'):
                checkbox_visible = True
                checkbox_position = checkbox_status.get('position')
                print("Prosopo checkbox IS visible!")
            else:
                print(f"Prosopo checkbox NOT visible yet: {checkbox_status.get('reason')}")
                page.screenshot(path="debug_prosopo_not_visible.png")
        else:
            print("Prosopo element not found directly. Searching for 'I am human' text...")
            try:
                human_text = page.get_by_text("I am human", exact=False).first
                if human_text.is_visible():
                    print("Found 'I am human' text. Locating nearby checkbox...")
                    box = human_text.bounding_box()
                    if box:
                        click_x = box["x"] - 30
                        click_y = box["y"] + (box["height"] / 2)
                        print(f"Clicking estimated checkbox position at ({click_x}, {click_y})")
                        page.mouse.click(click_x, click_y)
                        time.sleep(1)
                        human_text.click()
                        print("Clicked 'I am human' text")
                        
                        prosopo = page.locator("prosopo-procaptcha")
            except Exception as e:
                print(f"Fallback search failed: {e}")
            
            page.screenshot(path="debug_no_prosopo.png")
        
        if prosopo.count() > 0:
            print("Clicking Prosopo CAPTCHA checkbox...")
            time.sleep(random.uniform(1, 2))
            
            try:
                box = prosopo.bounding_box()
                if checkbox_position:
                    print(f"Using calculated checkbox position: {checkbox_position}")
                    x = checkbox_position['x']
                    y = checkbox_position['y']
                elif box:
                    x = box["x"] + 25
                    y = box["y"] + (box["height"] / 2)
                    
                    print(f"Physical click at ({x}, {y})")
                    page.mouse.move(x, y, steps=10)
                    time.sleep(0.3)
                    page.mouse.down()
                    time.sleep(0.2)
                    page.mouse.up()
                    time.sleep(1)
                    
                    human_text = page.get_by_text("I am human", exact=False).first
                    if human_text.is_visible():
                        print("Also clicking 'I am human' text...")
                        human_text.click()
            except Exception as click_err:
                print(f"Physical click failed: {click_err}")

            try:
                clicked = page.evaluate("""
                    () => {
                        const el = document.querySelector('prosopo-procaptcha');
                        if (!el) return 'no-element';
                        const shadow = el.shadowRoot;
                        if (!shadow) return 'no-shadow';
                        
                        const cyCheckbox = shadow.querySelector('[data-cy="captcha-checkbox"]');
                        if (cyCheckbox) {
                            const rect = cyCheckbox.getBoundingClientRect();
                            const mousedown = new MouseEvent('mousedown', {bubbles: true, cancelable: true, view: window, clientX: rect.x + 10, clientY: rect.y + 10});
                            const mouseup = new MouseEvent('mouseup', {bubbles: true, cancelable: true, view: window, clientX: rect.x + 10, clientY: rect.y + 10});
                            const click = new MouseEvent('click', {bubbles: true, cancelable: true, view: window, clientX: rect.x + 10, clientY: rect.y + 10});
                            cyCheckbox.dispatchEvent(mousedown);
                            cyCheckbox.dispatchEvent(mouseup);
                            cyCheckbox.dispatchEvent(click);
                            return 'data-cy-checkbox-dispatched';
                        }
                        
                        const input = shadow.querySelector('input[type="checkbox"]');
                        if (input) {
                            input.checked = true;
                            input.dispatchEvent(new Event('change', {bubbles: true}));
                            input.click();
                            return 'checkbox-toggled';
                        }
                        
                        const container = shadow.querySelector('[class*="checkbox"], [class*="Checkbox"], label');
                        if (container) {
                            container.click();
                            return 'container-clicked';
                        }
                        return 'nothing-found';
                    }
                """)
                print(f"JS Click result: {clicked}")
            except Exception as js_e:
                print(f"JS fallback error: {js_e}")

            print("Waiting 5 seconds for image captcha to fully appear...")
            time.sleep(5)
            
            page.screenshot(path="debug_after_prosopo_click.png")
            print("Took debug screenshot: debug_after_prosopo_click.png")
            
            max_captcha_attempts = 10
            captcha_num = 0
            
            while captcha_num < max_captcha_attempts:
                captcha_num += 1
                print(f"\n--- Checking for captcha #{captcha_num} ---")
                
                try:
                    prosopo_box = prosopo.bounding_box()
                    if not prosopo_box:
                        print("Prosopo element no longer visible - captcha might be complete")
                        break
                        
                    print(f"Prosopo element size: {prosopo_box['width']:.0f}x{prosopo_box['height']:.0f}")
                    
                    if start_btn.is_enabled():
                        print("Search button is enabled - captcha is complete!")
                        break
                    
                    if prosopo_box["height"] > 150:  
                        print(f"Prosopo element expanded (height={prosopo_box['height']:.0f}) - attempting captcha solve!")
                        
                        page.screenshot(path="captcha_challenge.jpg")
                        print("Captured full page screenshot for captcha")
                        
                        challenge_info = page.evaluate("""
                            () => {
                                const selectors = [
                                    'div[class*="captcha-challenge"]',
                                    'div[class*="image-grid"]', 
                                    'div[class*="challenge"]',
                                    '.prosopo-challenge',
                                    'div[role="dialog"]'
                                ];
                                
                                for (let sel of selectors) {
                                    const el = document.querySelector(sel);
                                    if (el) {
                                        const rect = el.getBoundingClientRect();
                                        if (rect.height > 100) {
                                            return {found: true, selector: sel, box: rect};
                                        }
                                    }
                                }
                                
                                const prosopo = document.querySelector('prosopo-procaptcha');
                                if (prosopo && prosopo.shadowRoot) {
                                    const shadow = prosopo.shadowRoot;
                                    const imgs = shadow.querySelectorAll('img');
                                    if (imgs.length > 3) {
                                        return {found: true, type: 'shadow-images', count: imgs.length};
                                    }
                                }
                                
                                return {found: false};
                            }
                        """)
                        print(f"Challenge info: {challenge_info}")
                        
                        print(f"Sending captcha #{captcha_num} to Gemini for solving...")
                        solved = solve_prosopo_image_challenge(page, prosopo)
                        
                        if solved:
                            print(f"Captcha #{captcha_num} solved! Waiting for next captcha or completion...")
                            time.sleep(3)
                            
                            if start_btn.is_enabled():
                                print("Search button enabled after solving!")
                                break
                        else:
                            print(f"Failed to solve captcha #{captcha_num}")
                            time.sleep(2)
                    else:
                        print(f"Prosopo not expanded (height={prosopo_box['height']:.0f}px) - Button not enabled yet.")
                        if captcha_num % 2 == 0:
                             print("Widget still small/unchecked. Retrying with KEYBOARD...")
                             try:
                                 page.locator("prosopo-procaptcha input[type='checkbox']").first.focus()
                                 time.sleep(0.1)
                                 page.keyboard.press("Space")
                                 print("Pressed Space on input")
                             except Exception as k_err:
                                 print(f"Keyboard focus failed: {k_err}")
                                 try:
                                     page.keyboard.press("Tab")
                                     time.sleep(0.1)
                                     page.keyboard.press("Space")
                                 except:
                                     pass
                        
                        if start_btn.is_enabled():
                            print("Search button is enabled!")
                            break
                        time.sleep(2)
                        
                except Exception as box_err:
                    print(f"Error checking Prosopo: {box_err}")
                    break
            
            print(f"Finished captcha loop after {captcha_num} attempts")
            time.sleep(2)
        
        if page.locator("iframe[title*='challenge']").count() > 0:
            print("Cloudflare/Iframe CAPTCHA detected.")
            try:
                page.frame_locator("iframe[title*='challenge']").first.locator("input[type='checkbox']").click()
                time.sleep(2)
            except:
                pass

        print("Waiting for search button to enable...")
        for i in range(30):
            if start_btn.is_enabled():
                print("Button enabled!")
                break
            time.sleep(1)
            if i % 5 == 0:
                print(f"Still waiting... ({i}s)")
            
        if start_btn.is_enabled():
            human_behavior(page)
            start_btn.click()
            print("Clicked Start Search")
            return True
        else:
            print("Start Search button still disabled. Attempting FORCE BYPASS...")
            
            try:
                page.evaluate("""
                    () => {
                        const buttons = Array.from(document.querySelectorAll('button'));
                        const btn = buttons.find(b => b.innerText.includes('Start Search') || b.innerText.includes('Search'));
                        
                        if (btn) {
                            btn.removeAttribute('disabled');
                            btn.classList.remove('disabled');
                            btn.style.pointerEvents = 'auto';
                            btn.style.opacity = '1';
                            return true;
                        }
                        return false;
                    }
                """)
                
                print("Force-enabled button via JS. Clicking...")
                time.sleep(1)
                start_btn.click(force=True)
                
                time.sleep(3)
                if page.locator(".results-grid").is_visible() or "search" in page.url:
                    print("Bypass POTENTIALLY successful (results or nav detected).")
                    return True
                else:
                    print("Bypass failed: Server likely rejected the request (no results loaded).")
                    page.screenshot(path="debug_force_bypass_fail.png")
                    return False
                     
            except Exception as e:
                print(f"Force bypass error: {e}")
                return False
            
    except Exception as e:
        print(f"Error in consent/captcha: {e}")
        traceback.print_exc()
        page.screenshot(path="debug_error_consent.png")
        return False

def process_image(context, image_path):
    page = context.new_page()
    image_name = os.path.splitext(os.path.basename(image_path))[0]
    result_dir = os.path.join(RESULTS_DIR, image_name)
    
    try:
        print(f"Processing {image_name}...")
        
        page.goto(BASE_URL, timeout=60000)
        human_behavior(page)
        
        file_input = page.locator("input[type='file']").first
        if not file_input:
             print("File input not found.")
             return
             
        file_input.set_input_files(image_path)
        print("Image uploaded.")
        
        human_behavior(page)
        time.sleep(5) 
        
        if solve_captcha_and_consent(page):
            print("Waiting for results...")
            
            try:
                page.wait_for_selector(".results-grid, .results, img[src*='api/image']", timeout=60000)
                print("Results page loaded.")
                
                if os.path.exists(result_dir):
                    shutil.rmtree(result_dir)
                os.makedirs(result_dir)
                
                time.sleep(5) 
                
                images = page.locator("img[src*='proxy.pimeyes.com'], img[src*='pimeyes.com/api/get_image']")
                count = images.count()
                print(f"Found {count} result images.")
                
                for i in range(count):
                    try:
                        src = images.nth(i).get_attribute("src")
                        if src:
                            response = page.request.get(src)
                            if response.status == 200:
                                with open(os.path.join(result_dir, f"result_{i}.jpg"), "wb") as f:
                                    f.write(response.body())
                    except Exception as img_err:
                        print(f"Failed to download image {i}: {img_err}")
                        
            except TimeoutError:
                print("Timed out waiting for results.")
        else:
            print("Failed to pass consent/captcha stage.")

    except Exception as e:
        print(f"Error processing {image_name}: {e}")
        page.screenshot(path=f"error_{image_name}.png")
    finally:
        page.close()

def main():
    proxy_conf = load_proxy()
    if not proxy_conf:
        return

    playwright_proxy = {
        "server": proxy_conf["server"],
        "username": proxy_conf["username"],
        "password": proxy_conf["password"]
    }

    with sync_playwright() as p:
        print("Launching browser...")
        browser = p.firefox.launch(
            headless=False, 
            proxy=playwright_proxy
        )
        
        context = browser.new_context(
            viewport={"width": 1280, "height": 720},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) Gecko/20100101 Firefox/115.0"
        )
        
        test_page = context.new_page()
        if not validate_location(test_page):
            print("Aborting: Location validation failed.")
            test_page.close()
            browser.close()
            return
        test_page.close()
        
        if not os.path.exists(PHOTO_DIR):
            print(f"Photo directory {PHOTO_DIR} not found.")
            return

        photos = [f for f in os.listdir(PHOTO_DIR) if f.lower().endswith(('.jpg', '.jpeg', '.png', '.webp'))]
        print(f"Found {len(photos)} photos to process.")
        
        for photo in photos:
            photo_path = os.path.join(os.getcwd(), PHOTO_DIR, photo)
            process_image(context, photo_path)
            
            time.sleep(random.uniform(10, 20))

        browser.close()

if __name__ == "__main__":
    main()
