"""
Download and decrypt question/answer/analysis content for all scraped questions.
Usage: python download_content.py [year|all]
"""

import json
import os
import sys
import time
import urllib.request
import base64
import hashlib
import zlib

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

WWW_URL = "https://www.408os.cn"
INPUT_DIR = "408_questions_by_year"
OUTPUT_DIR = "408_questions_full"


def derive_key(year, num):
    byte1 = (31 * year ^ 90) & 0xFF
    byte2 = (17 * num ^ 165) & 0xFF
    key_str = f"X{byte1}K{byte2}Z"
    return hashlib.sha256(key_str.encode()).digest()


def decrypt_content(encrypted_text, year, num):
    """Decrypt version 1/2 encrypted content."""
    data = json.loads(encrypted_text)
    version = data["v"]
    d = data["d"]
    decoded = base64.b64decode(d)

    if version == 1:
        return base64.b64decode(decoded).decode("utf-8")

    if version == 2:
        iv = decoded[:12]
        ciphertext = decoded[12:]
        key = derive_key(year, num)
        aesgcm = AESGCM(key)
        plaintext = aesgcm.decrypt(iv, ciphertext, None)
        decompressed = zlib.decompress(plaintext)
        result = decompressed.decode("utf-8")
        # Recursively decrypt if needed
        if result.strip().startswith('{"v":'):
            return decrypt_content(result, year, num)
        return result

    raise ValueError(f"Unsupported version: {version}")


def fetch_and_decrypt(path, year, num):
    """Fetch encrypted content and decrypt it."""
    if not path or not path.startswith("/static/"):
        return None
    try:
        req = urllib.request.Request(f"{WWW_URL}{path}")
        resp = urllib.request.urlopen(req)
        encrypted = resp.read().decode("utf-8")
        return decrypt_content(encrypted, year, num)
    except Exception as e:
        return None


def extract_question_num(question_item):
    """Extract question number from question data."""
    q = question_item.get("question", question_item)
    # Use mdContent path to extract num: /static/questions/2009/1.html
    path = q.get("mdContent", "")
    if path:
        match = __import__('re').search(r'/(\d+)\.html$', path)
        if match:
            return int(match.group(1))
    # Fallback: use questionIndex
    return q.get("questionIndex", 0)


def process_year(year):
    input_file = os.path.join(INPUT_DIR, f"{year}.json")
    if not os.path.exists(input_file):
        print(f"  {year}.json not found, skip.")
        return

    with open(input_file, encoding="utf-8") as f:
        questions = json.load(f)

    output_file = os.path.join(OUTPUT_DIR, f"{year}.json")

    # Check if already complete
    if os.path.exists(output_file):
        with open(output_file, encoding="utf-8") as f:
            existing = json.load(f)
        # Check how many have content
        done = sum(1 for q in existing if "mdContent_html" in q.get("question", q))
        if done == len(existing):
            print(f"  Year {year}: already done ({done}/{len(questions)}), skip.")
            return
        print(f"  Year {year}: resuming ({done}/{len(existing)} done)...")
        questions = existing

    total = len(questions)
    for i, q in enumerate(questions):
        qdata = q.get("question", q)
        num = extract_question_num(q)

        for field in ["mdContent", "answerText", "analysisText"]:
            html_field = f"{field}_html"
            if html_field in qdata:
                continue
            path = qdata.get(field)
            if path:
                html = fetch_and_decrypt(path, year, num)
                qdata[html_field] = html
                time.sleep(0.05)

        if (i + 1) % 10 == 0:
            done_count = sum(1 for qq in questions
                             if all(f"{f}_html" in qq.get("question", qq)
                                    for f in ["mdContent", "answerText", "analysisText"]))
            print(f"  Year {year}: {done_count}/{total} with full content")

        # Save progress every 10 questions
        if (i + 1) % 10 == 0:
            with open(output_file, "w", encoding="utf-8") as f:
                json.dump(questions, f, ensure_ascii=False, indent=2)

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(questions, f, ensure_ascii=False, indent=2)

    done_count = sum(1 for qq in questions
                     if all(f"{f}_html" in qq.get("question", qq)
                            for f in ["mdContent", "answerText", "analysisText"]))
    print(f"  Year {year}: done! {done_count}/{total} with full content -> {output_file}")


def main():
    if len(sys.argv) > 1 and sys.argv[1] != "all":
        years = [int(sys.argv[1])]
    else:
        years = sorted(
            int(f.replace(".json", ""))
            for f in os.listdir(INPUT_DIR)
            if f.endswith(".json")
        )

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    for year in years:
        print(f"\n[Year {year}]")
        process_year(year)

    # Count total
    total = 0
    for f in os.listdir(OUTPUT_DIR):
        with open(os.path.join(OUTPUT_DIR, f), encoding="utf-8") as fh:
            total += len(json.load(fh))
    print(f"\nDone! Total: {total} questions with content -> {OUTPUT_DIR}/")


if __name__ == "__main__":
    main()
