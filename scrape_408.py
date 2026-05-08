"""
408os.cn Question Scraper
Usage: python scrape_408.py
Output: 408_questions.json (all), 408_questions_by_year/ (per-year files)
"""

import urllib.request
import urllib.error
import json
import base64
import time
import os
import sys

# Fix Windows console encoding for Chinese output
if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

import ddddocr

BASE_URL = "https://api.408os.cn"
WWW_URL = "https://www.408os.cn"
CLIENT_ID = "81801dbd7d3e4bf46db8f49e3ad633c7"
ACCOUNT = "996792197@qq.com"
PASSWORD = "1234567890."

OUTPUT_FILE = "408_questions.json"
OUTPUT_DIR = "408_questions_by_year"
TOKEN_FILE = "token_cache.txt"

ocr = ddddocr.DdddOcr(show_ad=False)


def api_request(path, method="GET", body=None, token=None):
    url = f"{BASE_URL}{path}"
    headers = {
        "Content-Type": "application/json",
        "clientId": CLIENT_ID,
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    data = None
    if body:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    resp = urllib.request.urlopen(req)
    return json.loads(resp.read())


def get_captcha():
    resp = urllib.request.urlopen(f"{BASE_URL}/auth/code")
    data = json.loads(resp.read())
    if not data.get("data"):
        return None, None
    uuid = data["data"]["uuid"]
    img_bytes = base64.b64decode(data["data"]["img"])
    code = ocr.classification(img_bytes)
    return uuid, code


def login(max_retries=30):
    for attempt in range(max_retries):
        uuid, code = get_captcha()
        if not uuid:
            print(f"  Attempt {attempt+1}: captcha fetch failed, retry...")
            time.sleep(1)
            continue
        if len(code) < 4:
            print(f"  Attempt {attempt+1}: OCR too short '{code}', retry...")
            time.sleep(0.3)
            continue

        try:
            result = api_request(
                "/api/zt/user/login",
                method="POST",
                body={
                    "clientId": CLIENT_ID,
                    "grantType": "password",
                    "email": ACCOUNT,
                    "password": PASSWORD,
                    "uuid": uuid,
                    "code": code,
                },
            )
        except Exception as e:
            print(f"  Attempt {attempt+1}: network error {e}")
            time.sleep(1)
            continue

        msg = result.get("msg", "")
        data = result.get("data")

        if data and data.get("access_token"):
            token = data["access_token"]
            expire = data.get("expire_in")
            print(f"  Login OK! Token expires in {expire}s")
            return token

        if "验证码" in msg:
            print(f"  Attempt {attempt+1}: bad captcha (OCR='{code}'), retry...")
        elif "密码" in msg or "用户" in msg or "账号" in msg:
            print(f"  Attempt {attempt+1}: wrong credentials - {msg}")
            time.sleep(2)
        else:
            print(f"  Attempt {attempt+1}: {msg}")

        time.sleep(0.3)

    print("Login failed after max retries.")
    return None


def fetch_questions_by_year(token, year):
    all_questions = []
    page_num = 1
    page_size = 100

    while True:
        path = f"/api/zt/question/list-with-details?year={year}&pageNum={page_num}&pageSize={page_size}"
        try:
            result = api_request(path, token=token)
        except Exception as e:
            print(f"    Year {year} page {page_num} failed: {e}")
            break

        questions = result.get("data", [])
        if not questions:
            break

        all_questions.extend(questions)
        print(f"    Year {year} p{page_num}: +{len(questions)} (total {len(all_questions)})")

        if len(questions) < page_size:
            break
        page_num += 1
        time.sleep(0.15)

    return all_questions


def fetch_question_html(token, question_item):
    """Fetch HTML content for a question (mdContent, answer, analysis)."""
    q = question_item.get("question", question_item)
    qid = q.get("id")
    details = {}

    try:
        detail = api_request(f"/api/zt/question/detail/{qid}", token=token)
        details = detail.get("data", {})
    except Exception:
        pass

    for field, path in [("mdContent", q.get("mdContent")),
                         ("answerText", q.get("answerText")),
                         ("analysisText", q.get("analysisText"))]:
        if path and path.startswith("/static/"):
            try:
                req = urllib.request.Request(f"{WWW_URL}{path}")
                resp = urllib.request.urlopen(req)
                details[f"{field}_html"] = resp.read().decode("utf-8")
            except Exception:
                details[f"{field}_html"] = None

    return details


def main():
    print("=" * 60)
    print("408os.cn Question Scraper")
    print("=" * 60)

    # Try cached token
    token = None
    if os.path.exists(TOKEN_FILE):
        with open(TOKEN_FILE) as f:
            token = f.read().strip()
        try:
            api_request("/api/zt/user/current", token=token)
            print("Using cached token...")
        except Exception:
            print("Cached token expired, re-login...")
            token = None

    if not token:
        print("Logging in...")
        token = login()
        if not token:
            print("Cannot login, exiting.")
            return
        with open(TOKEN_FILE, "w") as f:
            f.write(token)

    # Fetch questions by year (408 exams: 2009-present)
    years = list(range(2009, 2026))
    all_data = {}
    total = 0

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    for year in years:
        print(f"\n[Year {year}]")
        questions = fetch_questions_by_year(token, year)

        if not questions:
            print(f"  No data, skip.")
            continue

        # Save basic question list immediately (fast)
        year_file = os.path.join(OUTPUT_DIR, f"{year}.json")
        with open(year_file, "w", encoding="utf-8") as f:
            json.dump(questions, f, ensure_ascii=False, indent=2)

        all_data[str(year)] = questions
        total += len(questions)
        print(f"  Saved {len(questions)} questions -> {year_file}")

    # Save all data
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(all_data, f, ensure_ascii=False, indent=2)

    print(f"\n{'=' * 60}")
    print(f"Done! Total: {total} questions")
    print(f"Summary: {OUTPUT_FILE}")
    print(f"By year: {OUTPUT_DIR}/")
    print(f"{'=' * 60}")


if __name__ == "__main__":
    main()
