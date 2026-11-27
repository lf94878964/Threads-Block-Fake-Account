"""
Threads 假粉絲自動封鎖腳本

用法與完整說明請看 README.md。設定寫在 config.json，處理紀錄寫在 records.csv。

    python block.py
    python block.py --config 其他設定檔.json
"""
import argparse
import csv
import json
import random
import re
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

BASE = "https://www.threads.com"
SCRIPT_DIR = Path(__file__).resolve().parent

DEFAULT_CONFIG = {
    "my_username": "",
    "debug_port": 9222,
    "threshold": 10,
    "check_top_n": 10,
    "refresh_min": 4,
    "refresh_max": 10,
    "max_blocks_per_hour": 60,
    "dry_run": True,
    "records_file": "records.csv",
}
PLACEHOLDER_NAMES = {"", "your_username", "你的帳號"}

MULT = {"": 1, "K": 1_000, "M": 1_000_000, "萬": 10_000, "万": 10_000}
COUNT_LOOSE = re.compile(r"([\d.,]+)\s*([萬万KkMm]?)\s*(?:位粉絲|粉絲|followers?)", re.I)
COUNT_STRICT = re.compile(
    r"^\s*[\d.,]+\s*[萬万KkMm]?\s*(?:位粉絲|followers?)\s*$", re.I
)
BLOCK_TEXT = re.compile(r"^(封鎖|Block)$")

# 取出名單中所有帳號名稱（依顯示順序、去重）
JS_USERNAMES = """
(root) => {
  const names = [];
  root.querySelectorAll('a[href*="/@"]').forEach(a => {
    const m = (a.getAttribute('href') || '').match(/\\/@([^\\/?#]+)/);
    if (m && !names.includes(m[1])) names.push(m[1]);
  });
  return names;
}
"""

# 找出「粉絲數那一列」右側的所有圖示（Instagram、鈴鐺、⋯），依 x 由左到右排序
JS_ROW_SVGS = """
({cy, minX}) => {
  const out = [];
  document.querySelectorAll('svg').forEach(s => {
    const r = s.getBoundingClientRect();
    if (r.width < 10 || r.height < 10 || r.width > 60 || r.height > 60) return;
    const x = r.left + r.width / 2, y = r.top + r.height / 2;
    if (Math.abs(y - cy) > 30 || x < minX) return;
    out.push({x: x, y: y, w: Math.round(r.width), label: s.getAttribute('aria-label') || ''});
  });
  return out.sort((a, b) => a.x - b.x);
}
"""


def log(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


# ---------------------------------------------------------------- 設定檔

def load_config(path):
    path = Path(path)
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            user_cfg = json.load(f)
    except FileNotFoundError:
        sys.exit(f"找不到設定檔：{path}")
    except json.JSONDecodeError as e:
        sys.exit(f"設定檔格式錯誤（{path}）：{e}")
    if not isinstance(user_cfg, dict):
        sys.exit("設定檔最外層必須是 JSON 物件 { ... }")

    unknown = set(user_cfg) - set(DEFAULT_CONFIG)
    if unknown:
        print(f"提醒：設定檔中有無法辨識的欄位，已忽略：{', '.join(sorted(unknown))}")

    cfg = dict(DEFAULT_CONFIG)
    cfg.update({k: v for k, v in user_cfg.items() if k in DEFAULT_CONFIG})

    name = str(cfg["my_username"]).strip().lstrip("@")
    if name in PLACEHOLDER_NAMES:
        sys.exit("請先在 config.json 把 my_username 改成你的 Threads 帳號（不含 @）")
    cfg["my_username"] = name

    def need_number(key, minimum):
        v = cfg[key]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v < minimum:
            sys.exit(f"設定 {key} 必須是不小於 {minimum} 的數字")

    need_number("debug_port", 1)
    need_number("threshold", 1)
    need_number("check_top_n", 1)
    need_number("refresh_min", 0)
    need_number("refresh_max", 0)
    need_number("max_blocks_per_hour", 1)
    if cfg["refresh_min"] > cfg["refresh_max"]:
        sys.exit("設定 refresh_min 不能大於 refresh_max")
    if not isinstance(cfg["dry_run"], bool):
        sys.exit("設定 dry_run 必須是 true 或 false")
    if not isinstance(cfg["records_file"], str) or not cfg["records_file"].strip():
        sys.exit("設定 records_file 必須是檔名字串")
    return cfg


# ---------------------------------------------------------------- 紀錄

class Records:
    """把每次處理的結果追加寫入 CSV，重新啟動後會讀回，不會重複檢查同一個帳號。

    action 欄位：
      normal   粉絲數足夠，視為正常帳號
      blocked  已封鎖
      dry_run  試跑模式下判定為假帳號（沒有真的封鎖）
      skipped  多次讀不到粉絲數，已略過
      failed   判定為假帳號但封鎖流程失敗
    """

    FIELDS = ["time", "username", "followers", "action", "note"]

    def __init__(self, path):
        p = Path(path)
        self.path = p if p.is_absolute() else SCRIPT_DIR / p
        self.last_action = {}
        self._load()

    def _load(self):
        if not self.path.exists():
            return
        with open(self.path, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                user, action = row.get("username"), row.get("action")
                if user and action:
                    self.last_action[user] = action

    def done_users(self, dry_run):
        """啟動時要視為「已處理」的帳號。
        試跑紀錄只在試跑模式下算已處理；正式模式要重新處理它們。"""
        done = {"normal", "blocked", "skipped"}
        if dry_run:
            done.add("dry_run")
        return {u for u, a in self.last_action.items() if a in done}

    def add(self, username, followers, action, note=""):
        new_file = not self.path.exists() or self.path.stat().st_size == 0
        # 只有新檔案才寫入 BOM（讓 Excel 正確顯示中文），追加時不能再寫一次
        with open(self.path, "a", newline="", encoding="utf-8-sig" if new_file else "utf-8") as f:
            w = csv.writer(f)
            if new_file:
                w.writerow(self.FIELDS)
            w.writerow([
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                username,
                "" if followers is None else followers,
                action,
                note,
            ])
        self.last_action[username] = action


# ---------------------------------------------------------------- 頁面操作

def parse_followers(text):
    m = COUNT_LOOSE.search(text or "")
    if not m:
        return None
    num = float(m.group(1).replace(",", ""))
    unit = m.group(2)
    unit = unit.upper() if unit.isascii() else unit
    return int(num * MULT[unit])


def open_follower_list(page):
    """在我的個人頁點「位粉絲」，回傳名單視窗"""
    page.get_by_text(re.compile(r"位粉絲|followers?", re.I)).first.click(timeout=8000)
    dialog = page.locator('div[role="dialog"]').first
    dialog.wait_for(timeout=8000)
    dialog.locator('a[href*="/@"]').first.wait_for(timeout=8000)
    page.wait_for_timeout(500)
    return dialog


def read_follower_count(page):
    """在對方個人頁讀取粉絲數，讀不到回傳 None"""
    for pattern in (COUNT_STRICT, re.compile(r"位粉絲|followers?", re.I)):
        try:
            loc = page.get_by_text(pattern).first
            loc.wait_for(timeout=6000)
            count = parse_followers(loc.inner_text())
            if count is not None:
                return count
        except PWTimeout:
            continue
    return None


def block_current_profile(page, username):
    """目前在對方個人頁：⋯ -> 封鎖 -> 確認。成功回傳 True"""
    # 1) 點個人檔案區的「⋯」。頁面上的圖示沒有文字標籤，改用位置判斷：
    #    它是「N位粉絲」同一列最右邊的圖示（左邊依序是 Instagram、鈴鐺）。
    page.evaluate("window.scrollTo(0, 0)")
    count_loc = None
    for pattern in (COUNT_STRICT, re.compile(r"位粉絲|followers?", re.I)):
        cand = page.get_by_text(pattern).first
        try:
            cand.wait_for(timeout=3000)
            count_loc = cand
            break
        except PWTimeout:
            continue
    box = count_loc.bounding_box() if count_loc else None
    icons = []
    if box:
        icons = page.evaluate(
            JS_ROW_SVGS,
            {"cy": box["y"] + box["height"] / 2, "minX": box["x"] + box["width"]},
        )
    opened = False
    if icons:
        pt = icons[-1]  # 最右邊的圖示 = ⋯
        page.mouse.click(pt["x"], pt["y"])
        try:
            page.get_by_text(BLOCK_TEXT).first.wait_for(timeout=2500)
            opened = True
        except PWTimeout:
            page.keyboard.press("Escape")
    if not opened:
        log(f"  ! 找不到封鎖選單。粉絲數同一列的圖示：{icons}")
        try:
            shot = SCRIPT_DIR / "debug_block.png"
            page.screenshot(path=str(shot))
            log(f"  ! 已把當下畫面存成 {shot}")
        except Exception:
            pass
        return False

    # 2) 點選單裡的「封鎖」
    page.get_by_text(BLOCK_TEXT).first.click(timeout=3000)

    # 3) 確認視窗：標題是「封鎖<帳號>？」，確認帳號正確才按
    try:
        page.get_by_text(
            re.compile(rf"^(封鎖|Block)\s*{re.escape(username)}\s*[？?]$")
        ).first.wait_for(timeout=4000)
    except PWTimeout:
        log("  ! 沒看到預期的確認視窗，已取消")
        page.keyboard.press("Escape")
        return False
    page.get_by_text(BLOCK_TEXT).last.click(timeout=3000)
    time.sleep(3)  # 等封鎖完成
    return True


def close_extra_tabs(main_page, extra):
    """關掉操作過程中意外開出的分頁（例如誤點到 Instagram 連結）"""
    for pg in list(extra):
        if pg is not main_page and not pg.is_closed():
            try:
                pg.close()
            except Exception:
                pass
    extra.clear()


def print_summary(stats, records):
    log("本次執行統計："
        f"正常 {stats['normal']}、封鎖 {stats['blocked']}、試跑判定 {stats['dry_run']}、"
        f"略過 {stats['skipped']}、封鎖失敗 {stats['failed']}")
    log(f"完整紀錄：{records.path}")


# ---------------------------------------------------------------- 主流程

def main():
    ap = argparse.ArgumentParser(description="Threads 假粉絲自動封鎖")
    ap.add_argument("--config", default=str(SCRIPT_DIR / "config.json"), help="設定檔路徑")
    args = ap.parse_args()

    cfg = load_config(args.config)
    my_username = cfg["my_username"]
    threshold = cfg["threshold"]
    dry_run = cfg["dry_run"]
    profile_url = f"{BASE}/@{my_username}"

    records = Records(cfg["records_file"])
    checked = records.done_users(dry_run)  # 已處理過的帳號（含歷史紀錄）
    fail_count = {}
    block_times = []
    stats = Counter()

    log(f"模式：{'試跑（不會真的封鎖）' if dry_run else '正式（會真的封鎖）'}，"
        f"門檻：粉絲少於 {threshold} 位")
    log(f"紀錄檔：{records.path}（已載入 {len(checked)} 個處理過的帳號）")

    with sync_playwright() as p:
        try:
            browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{cfg['debug_port']}")
        except Exception:
            print("連不上 Chrome。請先照 README 用 --remote-debugging-port 開啟 Chrome。")
            return
        ctx = browser.contexts[0]
        extra = []  # 程式操作中意外開出的分頁
        ctx.on("page", lambda pg: extra.append(pg))
        page = ctx.new_page()
        page.goto(BASE + "/")
        input("確認 Chrome 裡已登入 Threads，然後按 Enter 繼續（Ctrl+C 可隨時停止）...")

        try:
            while True:
                target = None
                close_extra_tabs(page, extra)
                try:
                    # F5：回到我的個人頁並重新整理，再開啟粉絲名單
                    page.goto(profile_url, wait_until="domcontentloaded")
                    page.wait_for_timeout(1200)

                    dialog = open_follower_list(page)
                    names = dialog.evaluate(JS_USERNAMES)[:cfg["check_top_n"]]
                    for n in names:
                        if n != my_username and n not in checked:
                            target = n
                            break

                    if target:
                        page.goto(f"{BASE}/@{target}", wait_until="domcontentloaded")
                        count = read_follower_count(page)

                        if count is None:
                            fail_count[target] = fail_count.get(target, 0) + 1
                            log(f"[略過] @{target} 讀不到粉絲數（第 {fail_count[target]} 次）")
                            if fail_count[target] >= 2:
                                checked.add(target)
                                records.add(target, None, "skipped", "讀不到粉絲數")
                                stats["skipped"] += 1

                        elif count >= threshold:
                            log(f"[正常] @{target} 粉絲 {count}")
                            checked.add(target)
                            records.add(target, count, "normal")
                            stats["normal"] += 1

                        else:
                            now = time.time()
                            block_times[:] = [t for t in block_times if now - t < 3600]
                            if len(block_times) >= cfg["max_blocks_per_hour"]:
                                log("已達每小時封鎖上限，暫停 5 分鐘")
                                time.sleep(300)
                                continue

                            log(f"[假帳號] @{target} 粉絲 {count}")
                            if dry_run:
                                checked.add(target)
                                records.add(target, count, "dry_run", "試跑模式，未封鎖")
                                stats["dry_run"] += 1
                            elif block_current_profile(page, target):
                                block_times.append(time.time())
                                checked.add(target)
                                records.add(target, count, "blocked")
                                stats["blocked"] += 1
                                log(f"  已封鎖 @{target}")
                            else:
                                fail_count[target] = fail_count.get(target, 0) + 1
                                records.add(target, count, "failed",
                                            f"封鎖流程失敗（第 {fail_count[target]} 次）")
                                if fail_count[target] >= 2:
                                    checked.add(target)
                                    stats["failed"] += 1

                        # 有處理到帳號：馬上回我的頁面、重開名單，不用等
                        continue

                except Exception as e:
                    log(f"本輪發生錯誤，稍後重試：{e}")

                # 名單裡沒有新帳號：隨機等待後再 F5
                time.sleep(random.uniform(cfg["refresh_min"], cfg["refresh_max"]))

        except KeyboardInterrupt:
            print()
            log("已停止")
            print_summary(stats, records)


if __name__ == "__main__":
    main()
