import asyncio
from playwright.async_api import async_playwright

PROXY_FILE = "proxy.txt"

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

async def main():
    proxy_conf = load_proxy()
    if not proxy_conf:
        print("No proxy config found")
        return

    print(f"Using proxy: {proxy_conf['server']}")

    playwright_proxy = {
        "server": proxy_conf["server"],
        "username": proxy_conf["username"],
        "password": proxy_conf["password"]
    }

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False, proxy=playwright_proxy)
        page = await browser.new_page()
        
        print("Navigating to location check...")
        try:
            await page.goto("https://ipv4.icanhazip.com", timeout=30000)
            ip = await page.content()
            print(f"IP Check content: {ip.strip()}")
            
            await page.goto("https://pimeyes.com/en", timeout=30000)
            print("Successfully loaded PimEyes")
            
        except Exception as e:
            print(f"Browser test failed: {e}")
        finally:
            await browser.close()

if __name__ == "__main__":
    asyncio.run(main())
