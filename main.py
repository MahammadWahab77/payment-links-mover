import os, re, unicodedata, logging, time, json
import gspread
from google.oauth2.service_account import Credentials
from flask import Flask, jsonify

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
logging.basicConfig(level=getattr(logging, LOG_LEVEL), format="%(levelname)s:%(message)s")
log = logging.getLogger("payment-links-mover")

SPREADSHEET_ID = os.environ["SPREADSHEET_ID"]
SHEET_REQ  = os.getenv("SHEET_REQ", "PaymentLinksRequestData")
SHEET_GEN  = os.getenv("SHEET_GEN", "GeneratedPaymentLinksData")
SHEET_DONE = os.getenv("SHEET_DONE", "[LINKS CREATED]")

HEADER_ROW = 1
ID_COL = 1

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

def norm_id(x):
    s = "" if x is None else str(x)
    s = unicodedata.normalize("NFKC", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Cf")
    s = s.replace("\u00A0", " ").replace("\ufeff", "")
    s = re.sub(r"\s+", " ", s).strip()
    if re.fullmatch(r"\d+\.0", s):
        s = s[:-2]
    return s

def pad_row(row, target_len):
    row = row[:target_len]
    if len(row) < target_len:
        row = row + ([""] * (target_len - len(row)))
    return row

def run_job():
    creds_json = os.environ["GOOGLE_CREDENTIALS_JSON"]
    creds_info = json.loads(creds_json)
    creds = Credentials.from_service_account_info(creds_info, scopes=SCOPES)

    gc = gspread.authorize(creds)
    sh = gc.open_by_key(SPREADSHEET_ID)

    ws_req = sh.worksheet(SHEET_REQ)
    ws_gen = sh.worksheet(SHEET_GEN)
    ws_done = sh.worksheet(SHEET_DONE)

    req = ws_req.get_all_values()
    gen = ws_gen.get_all_values()
    done = ws_done.get_all_values()

    if len(req) <= HEADER_ROW:
        return {"moved": 0, "msg": "No request rows"}

    header = req[0]
    header_len = len(header)

    if not done:
        ws_done.append_row(header, value_input_option="RAW")

    gen_ids = set()
    for row in gen[HEADER_ROW:]:
        if len(row) >= ID_COL:
            nid = norm_id(row[ID_COL - 1])
            if nid:
                gen_ids.add(nid)

    to_move = []
    to_keep = [header]

    for row in req[HEADER_ROW:]:
        rid = norm_id(row[ID_COL - 1]) if len(row) >= ID_COL else ""
        normalized = pad_row(row, header_len)
        if not rid:
            to_keep.append(normalized)
        elif rid in gen_ids:
            to_move.append(normalized)
        else:
            to_keep.append(normalized)

    if not to_move:
        return {"moved": 0, "msg": "Nothing matched"}

    ws_done.append_rows(to_move, value_input_option="RAW")
    ws_req.clear()
    time.sleep(0.3)
    ws_req.update(values=to_keep, range_name="A1", value_input_option="RAW")

    return {"moved": len(to_move), "msg": "Success"}

app = Flask(__name__)

@app.get("/")
def handler():
    return jsonify(run_job()), 200