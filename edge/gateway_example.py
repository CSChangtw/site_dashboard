"""門禁 / IoT 閘道範例程式：每 30 秒彙整各系統數據，寫成 metrics.json，
由邊緣主機（METRICS_FILE）轉傳到儀表板。請依工地實際設備修改標示「TODO」的函式。

執行：python gateway_example.py --out /data/metrics.json
選用套件：pip install pymodbus pyserial（讀取 RS-485 風速計時才需要）
"""
import argparse
import csv
import json
import logging
import os
import time
from datetime import date

logging.basicConfig(level=logging.INFO, format="%(asctime)s gateway: %(message)s")
log = logging.getLogger("gateway")


def read_gate() -> tuple[int | None, dict]:
    """門禁：回傳（在場人數, 各工種人數）。
    TODO：改成呼叫門禁廠商 API 或讀取其資料庫。常見做法：今日進場人次 − 出場人次。"""
    path = os.getenv("GATE_CSV", "gate_today.csv")  # 範例：欄位 工號,姓名,工種,進場時間,出場時間
    if not os.path.exists(path):
        return None, {}
    inside, trades = 0, {}
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if row.get("進場時間") and not row.get("出場時間"):
                inside += 1
                t = row.get("工種") or "其他"
                trades[t] = trades.get(t, 0) + 1
    return inside, trades


def read_wind() -> float | None:
    """RS-485（Modbus RTU）風速計。常見型號的風速暫存器為 0x0000，單位 0.1 m/s；請依說明書調整。"""
    port = os.getenv("WIND_PORT")  # 例：/dev/ttyUSB0
    if not port:
        return None
    try:
        from pymodbus.client import ModbusSerialClient
        c = ModbusSerialClient(port=port, baudrate=int(os.getenv("WIND_BAUD", "9600")), timeout=2)
        if not c.connect():
            return None
        r = c.read_holding_registers(int(os.getenv("WIND_REG", "0")), count=1, slave=int(os.getenv("WIND_ID", "1")))
        c.close()
        return None if r.isError() else r.registers[0] / 10
    except Exception as e:  # noqa: BLE001
        log.warning("風速計讀取失敗：%s", e)
        return None


def read_materials() -> list[dict]:
    """材料庫存。範例：物料組維護的 materials.csv（欄位 名稱,庫存,單位,每日用量）。
    TODO：可改成讀取 ERP / 採購系統。"""
    path = os.getenv("MATERIALS_CSV", "materials.csv")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig") as f:
        return [{"name": r["名稱"], "stock": float(r["庫存"]), "unit": r["單位"], "daily_use": float(r["每日用量"])}
                for r in csv.DictReader(f) if r.get("名稱")]


def read_concrete() -> dict | None:
    """當日混凝土澆置量。範例：concrete.csv（欄位 日期,車次,方量,計畫方量），由預拌廠送貨單或地磅輸入。"""
    path = os.getenv("CONCRETE_CSV", "concrete.csv")
    if not os.path.exists(path):
        return None
    done, plan, today = 0.0, 0.0, date.today().isoformat()
    with open(path, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r.get("日期") == today:
                done += float(r.get("方量") or 0)
                plan = max(plan, float(r.get("計畫方量") or 0))
    return {"done": round(done, 1), "plan": plan}


def read_equipment() -> list[dict]:
    """機具稼動。TODO：串接機具 GPS / 車聯網平台，或塔吊監控系統。"""
    return []


def collect() -> dict:
    data: dict = {}
    n, trades = read_gate()
    if n is not None:
        data["workers_gate"] = n
        data["trades"] = trades
    w = read_wind()
    if w is not None:
        data["weather"] = {"wind": w}
    if m := read_materials():
        data["materials"] = m
    if c := read_concrete():
        data["concrete"] = c
    if e := read_equipment():
        data["equipment"] = e
    return data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="metrics.json")
    ap.add_argument("--every", type=int, default=30)
    a = ap.parse_args()
    while True:
        data = collect()
        tmp = a.out + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, a.out)  # 原子寫入，避免邊緣主機讀到寫一半的檔案
        log.info("已更新 %s：%s", a.out, ", ".join(data) or "無資料")
        time.sleep(a.every)


if __name__ == "__main__":
    main()
