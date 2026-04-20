import json
import os
import requests
from dotenv import load_dotenv
from utils import today_midnight_ms, business_days_after_today_ms

load_dotenv()
APP_ID = os.environ["APP_ID"]
APP_SECRET = os.environ["APP_SECRET"]
KL_PERFOMANCE_TRACKER = os.environ["KL_PERFOMANCE_TRACKER"]
EXAMPLE_SHEET = os.environ["EXAMPLE_SHEET"]
BITABLE_APP = os.environ["BITABLE_APP"]
BITABLE_TABLE = os.environ["BITABLE_TABLE"]
QA_CHAT_ID = os.environ["QA_CHAT_ID"]
APPEAL_CHAT_ID = os.environ["APPEAL_CHAT_ID"]


def get_tenant_access_token():
    url = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
    res = requests.post(url, json={"app_id": APP_ID, "app_secret": APP_SECRET})
    res.raise_for_status()
    data = res.json()
    if data["code"] != 0:
        raise Exception(f"Failed to get token: {data['msg']}")
    return data["tenant_access_token"]


def get_spreadsheet_metadata(token, spreadsheet_token):
    url = f"https://open.feishu.cn/open-apis/sheets/v2/spreadsheets/{spreadsheet_token}/metainfo"
    headers = {"Authorization": f"Bearer {token}"}
    res = requests.get(url, headers=headers)
    res.raise_for_status()
    data = res.json()
    if data["code"] != 0:
        raise Exception(f"Failed to get metadata: {data['msg']}")
    return data["data"]


def get_sheet_values(token, spreadsheet_token, range_str):
    url = f"https://open.feishu.cn/open-apis/sheets/v2/spreadsheets/{spreadsheet_token}/values/{range_str}"
    headers = {"Authorization": f"Bearer {token}"}
    res = requests.get(url, headers=headers)
    res.raise_for_status()
    data = res.json()
    if data["code"] != 0:
        raise Exception(f"Failed to get values: {data['msg']}")
    return data["data"]["valueRange"]["values"]


def get_cell_text(cell):
    """Extract plain text from a cell value (handles strings, numbers, and rich text)."""
    if cell is None:
        return ""
    if isinstance(cell, str):
        return cell
    if isinstance(cell, (int, float)):
        return str(cell)
    if isinstance(cell, list):
        return "".join(item.get("text", "") for item in cell if isinstance(item, dict))
    return ""


def get_appeal_doc_tokens(token, sheet_id, row_indices):
    """Get spreadsheet tokens from hyperlinks in the Extracted/Appeal Doc column."""
    min_row = min(row_indices)
    max_row = max(row_indices)
    url = f"https://open.feishu.cn/open-apis/sheets/v2/spreadsheets/{KL_PERFOMANCE_TRACKER}/values/{sheet_id}!R{min_row}:R{max_row}"
    headers = {"Authorization": f"Bearer {token}"}
    res = requests.get(url, headers=headers)
    res.raise_for_status()
    values = res.json()["data"]["valueRange"]["values"]

    result = {}
    for idx, row in zip(range(min_row, max_row + 1), values):
        cell = row[0] if row else None
        if isinstance(cell, list):
            for item in cell:
                if isinstance(item, dict) and item.get("type") == "mention" and item.get("token"):
                    result[idx] = {"token": item["token"], "text": item.get("text", ""), "link": item.get("link", "")}
                    break
    return result


def filter_appeal_need_to_be_released(token):
    SHEET_ID = "b99216"
    TASK_STATUS_COL = 15       # Column P (0-indexed)
    APPEAL_DOC_COL = 17        # Column R (0-indexed)

    rows = get_sheet_values(token, KL_PERFOMANCE_TRACKER, f"{SHEET_ID}!A1:R")

    results = []
    for i, row in enumerate(rows[1:], start=2):
        while len(row) <= APPEAL_DOC_COL:
            row.append(None)

        task_status = get_cell_text(row[TASK_STATUS_COL])
        appeal_doc = get_cell_text(row[APPEAL_DOC_COL])

        if task_status == "Appeal Need To Be Released" and appeal_doc.strip():
            results.append({
                "row": i,
                "Task Name/Doc": get_cell_text(row[1]),
                "Market": get_cell_text(row[2]),
                "Task Status": task_status,
                "Extracted/Appeal Doc": appeal_doc,
            })

    return results


def copy_sheet(token, spreadsheet_token, source_sheet_id, new_name):
    """Duplicate a sheet within the same spreadsheet with a new name."""
    url = f"https://open.feishu.cn/open-apis/sheets/v2/spreadsheets/{spreadsheet_token}/sheets_batch_update"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    body = {
        "requests": [
            {
                "copySheet": {
                    "source": {"sheetId": source_sheet_id},
                    "destination": {"title": new_name}
                }
            }
        ]
    }
    res = requests.post(url, headers=headers, json=body)
    res.raise_for_status()
    data = res.json()
    if data["code"] != 0:
        raise Exception(f"Failed to copy sheet: {data['msg']}")
    return data


def hide_sheet(token, spreadsheet_token, sheet_id):
    """Hide a sheet by sheet ID."""
    url = f"https://open.feishu.cn/open-apis/sheets/v2/spreadsheets/{spreadsheet_token}/sheets_batch_update"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    body = {
        "requests": [
            {
                "updateSheet": {
                    "properties": {
                        "sheetId": sheet_id,
                        "hidden": True
                    }
                }
            }
        ]
    }
    res = requests.post(url, headers=headers, json=body)
    res.raise_for_status()
    data = res.json()
    if data["code"] != 0:
        raise Exception(f"Failed to hide sheet: {data['msg']}")
    return data


def write_sheet_formulas(token, spreadsheet_token, sheet_id, range_str, formula_rows):
    """Write formulas using the v3 API with proper formula cell objects so they evaluate immediately."""
    url = f"https://open.feishu.cn/open-apis/sheets/v3/spreadsheets/{spreadsheet_token}/sheets/{sheet_id}/values/batch_update"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=utf-8"}
    # v3 values is a 3D array: [rows[cols[elements]]]
    values_3d = [
        [[{"type": "formula", "formula": {"formula": cell}}] for cell in row]
        for row in formula_rows
    ]
    body = {"value_ranges": [{"range": range_str, "values": values_3d}]}
    res = requests.post(url, headers=headers, json=body)
    res.raise_for_status()
    data = res.json()
    if data["code"] != 0:
        raise Exception(f"Failed to write formulas: {data['msg']}")
    return data


def write_sheet_values(token, spreadsheet_token, range_str, values):
    """Write values (or formulas) to a sheet range."""
    url = f"https://open.feishu.cn/open-apis/sheets/v2/spreadsheets/{spreadsheet_token}/values"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    body = {"valueRange": {"range": range_str, "values": values}}
    res = requests.put(url, headers=headers, json=body)
    res.raise_for_status()
    data = res.json()
    if data["code"] != 0:
        raise Exception(f"Failed to write values: {data['msg']}")
    return data


def insert_columns(token, spreadsheet_token, sheet_id, after_col_index, count):
    """Insert `count` blank columns after the given 0-based column index."""
    url = f"https://open.feishu.cn/open-apis/sheets/v2/spreadsheets/{spreadsheet_token}/insert_dimension_range"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=utf-8"}
    start = after_col_index + 1
    body = {
        "dimension": {
            "sheetId": sheet_id,
            "majorDimension": "COLUMNS",
            "startIndex": start,
            "endIndex": start + count
        }
    }
    res = requests.post(url, headers=headers, json=body)
    res.raise_for_status()
    data = res.json()
    if data["code"] != 0:
        raise Exception(f"Failed to insert columns: {data['msg']}")
    return data


def set_cell_styles(token, spreadsheet_token, style_data):
    """Apply styles via styles_batch_update."""
    url = f"https://open.feishu.cn/open-apis/sheets/v2/spreadsheets/{spreadsheet_token}/styles_batch_update"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=utf-8"}
    body = {"data": style_data}
    res = requests.put(url, headers=headers, json=body)
    res.raise_for_status()
    data = res.json()
    if data["code"] != 0:
        raise Exception(f"Failed to set styles: {data['msg']}")
    return data


def get_data_validations(token, spreadsheet_token, range_str):
    """Query drop-down data validations for a range."""
    url = f"https://open.feishu.cn/open-apis/sheets/v2/spreadsheets/{spreadsheet_token}/dataValidation"
    headers = {"Authorization": f"Bearer {token}"}
    params = {"range": range_str, "dataValidationType": "list"}
    res = requests.get(url, headers=headers, params=params)
    res.raise_for_status()
    data = res.json()
    if data["code"] != 0:
        raise Exception(f"Failed to get data validations: {data['msg']}")
    return data["data"].get("dataValidations", [])


def set_data_validation(token, spreadsheet_token, range_str, validation):
    """Set a drop-down data validation on a range."""
    url = f"https://open.feishu.cn/open-apis/sheets/v2/spreadsheets/{spreadsheet_token}/dataValidation"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=utf-8"}

    options = dict(validation.get("options", {}))
    # The read API returns colorValueMap {option: color}, but write API needs colors [] in same order as conditionValues
    if "colorValueMap" in options:
        color_map = options.pop("colorValueMap")
        condition_values = validation["conditionValues"]
        options["colors"] = [color_map.get(v, "#FFFFFF") for v in condition_values]

    body = {
        "range": range_str,
        "dataValidationType": "list",
        "dataValidation": {
            "conditionValues": validation["conditionValues"],
            "options": options
        }
    }
    res = requests.post(url, headers=headers, json=body)
    res.raise_for_status()
    data = res.json()
    if data["code"] != 0:
        raise Exception(f"Failed to set data validation: {data['msg']}")
    return data


def get_example_sheet_id(token):
    """Get the sheet ID of 'Task Data Record' in EXAMPLE_SHEET."""
    meta = get_spreadsheet_metadata(token, EXAMPLE_SHEET)
    tdr = next((s for s in meta["sheets"] if s["title"] == "Task Data Record"), None)
    if not tdr:
        raise Exception("'Task Data Record' not found in EXAMPLE_SHEET")
    return tdr["sheetId"]


def col_index_to_letter(idx):
    """Convert 0-based column index to column letter (A, B, ..., Z, AA, ...)."""
    result = ""
    n = idx + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        result = chr(65 + rem) + result
    return result


def setup_task_data_record_columns(token, sp_token, sheet_id, example_sheet_id):
    """
    In Task Data Record sheet:
    1. Find 'Accuracy' column dynamically
    2. Insert 4 columns after it: accuracy after appeal, Task Result (formulated), RCA Tag, Appeal Status
    3. Style headers yellow + bold
    4. Copy accuracy values (as numbers) to 'accuracy after appeal'
    5. Write formula in 'Task Result (formulated)'
    6. Convert 'Accuracy' column values to numbers
    """
    NEW_HEADERS = ["accuracy after appeal", "Task Result (formulated)", "RCA Tag", "Appeal Status"]

    # Read header row
    header_data = get_sheet_values(token, sp_token, f"{sheet_id}!A1:ZZ1")
    if not header_data or not header_data[0]:
        raise Exception("Could not read header row")
    headers = [get_cell_text(c) for c in header_data[0]]

    # Find Accuracy column (case-insensitive)
    acc_col_idx = next(
        (i for i, h in enumerate(headers) if h.strip().lower() == "accuracy"),
        None
    )
    if acc_col_idx is None:
        raise Exception(f"'Accuracy' column not found in headers: {headers}")

    acc_col_letter = col_index_to_letter(acc_col_idx)
    print(f"  Found Accuracy column: {acc_col_letter} (index {acc_col_idx})")

    # Read accuracy column to get data + find last row
    acc_raw = get_sheet_values(token, sp_token, f"{sheet_id}!{acc_col_letter}2:{acc_col_letter}5000")
    last_data_row = 1
    acc_texts = []
    for i, row in enumerate(acc_raw or []):
        cell_text = get_cell_text(row[0] if row else None)
        acc_texts.append(cell_text)
        if cell_text.strip():
            last_data_row = i + 2  # row index in sheet (1-based, row 2 onwards)

    if last_data_row == 1:
        raise Exception("No data rows found in Accuracy column")

    n_rows = last_data_row - 1  # number of data rows

    # Insert 4 columns after Accuracy
    insert_columns(token, sp_token, sheet_id, after_col_index=acc_col_idx, count=4)
    print(f"  OK: Inserted 4 columns after column {acc_col_letter}.")

    # Column letters for the 4 new columns
    s_col = col_index_to_letter(acc_col_idx + 1)  # accuracy after appeal
    t_col = col_index_to_letter(acc_col_idx + 2)  # Task Result (formulated)
    u_col = col_index_to_letter(acc_col_idx + 3)  # RCA Tag
    v_col = col_index_to_letter(acc_col_idx + 4)  # Appeal Status

    # Write headers
    header_range = f"{sheet_id}!{s_col}1:{v_col}1"
    write_sheet_values(token, sp_token, header_range, [NEW_HEADERS])
    print(f"  OK: Headers written ({s_col}:{v_col}).")

    # Style headers: yellow background + bold
    set_cell_styles(token, sp_token, [{
        "ranges": [header_range],
        "style": {
            "font": {"bold": True},
            "backColor": "#FFF258"
        }
    }])
    print(f"  OK: Headers styled yellow + bold.")

    # Build numeric accuracy values for copying
    def to_number(text):
        if not text or str(text).strip() == '':
            return None
        s = str(text).strip()
        if s.endswith('%'):
            try:
                return round(float(s[:-1]) / 100, 10)
            except ValueError:
                return text
        try:
            return int(s) if s.lstrip('-').isdigit() else float(s)
        except (ValueError, TypeError):
            return text

    acc_numeric = [[to_number(t)] for t in acc_texts[:n_rows]]

    # Copy accuracy values → accuracy after appeal (as numbers)
    write_sheet_values(
        token, sp_token,
        f"{sheet_id}!{s_col}2:{s_col}{last_data_row}",
        acc_numeric
    )
    set_cell_styles(token, sp_token, [{
        "ranges": [f"{sheet_id}!{s_col}2:{s_col}{last_data_row}"],
        "style": {"formatter": "0.00%"}
    }])
    print(f"  OK: Accuracy values copied to '{s_col}' (accuracy after appeal) as numbers.")

    # Write formula in Task Result (formulated) column
    formula_rows = [
        [f"=IF({acc_col_letter}{r}=\"\",\"\",IF({acc_col_letter}{r}<1,\"Diff Case\",\"Ok\"))"]
        for r in range(2, last_data_row + 1)
    ]
    write_sheet_formulas(
        token, sp_token, sheet_id,
        f"{sheet_id}!{t_col}2:{t_col}{last_data_row}",
        formula_rows
    )
    print(f"  OK: Formula written in '{t_col}' (Task Result formulated).")

    # Convert original Accuracy column to numbers
    write_sheet_values(
        token, sp_token,
        f"{sheet_id}!{acc_col_letter}2:{acc_col_letter}{last_data_row}",
        acc_numeric
    )
    set_cell_styles(token, sp_token, [{
        "ranges": [f"{sheet_id}!{acc_col_letter}2:{acc_col_letter}{last_data_row}"],
        "style": {"formatter": "0.00%"}
    }])
    print(f"  OK: Accuracy column ({acc_col_letter}) converted to numbers and formatted as percentage.")

    # Copy data validations for RCA Tag and Appeal Status from EXAMPLE_SHEET
    for col_letter, header_name in [(u_col, "RCA Tag"), (v_col, "Appeal Status")]:
        try:
            # Find the column in EXAMPLE_SHEET's Task Data Record that matches the header
            ex_headers_raw = get_sheet_values(token, EXAMPLE_SHEET, f"{example_sheet_id}!A1:ZZ1")
            ex_headers = [get_cell_text(c) for c in (ex_headers_raw[0] if ex_headers_raw else [])]
            ex_col_idx = next(
                (i for i, h in enumerate(ex_headers) if h.strip().lower() == header_name.lower()),
                None
            )
            if ex_col_idx is None:
                print(f"  WARN: '{header_name}' not found in EXAMPLE_SHEET headers, skipping validation.")
                continue
            ex_col_letter = col_index_to_letter(ex_col_idx)
            ex_range = f"{example_sheet_id}!{ex_col_letter}1:{ex_col_letter}2"
            validations = get_data_validations(token, EXAMPLE_SHEET, ex_range)
            if not validations:
                print(f"  WARN: No data validation found for '{header_name}' in EXAMPLE_SHEET.")
                continue
            validation = validations[0]
            dest_range = f"{sheet_id}!{col_letter}2:{col_letter}{last_data_row}"
            set_data_validation(token, sp_token, dest_range, validation)
            print(f"  OK: Data validation copied to '{col_letter}' ({header_name}).")
        except Exception as e:
            print(f"  WARN: Could not copy validation for '{header_name}': {e}")


def copy_sheet1_from_example(token, sp_token):
    """Copy Sheet1 from EXAMPLE_SHEET to Sheet1 in target spreadsheet: formulas, values, validations, column widths, styles."""
    # ── locate source sheet ──────────────────────────────────────────────────
    ex_meta = get_spreadsheet_metadata(token, EXAMPLE_SHEET)
    ex_sheet = next((s for s in ex_meta["sheets"] if s["title"] == "Sheet1"), None)
    if not ex_sheet:
        print(f"  WARN: Sheet1 not found in EXAMPLE_SHEET, skipping.")
        return
    ex_id = ex_sheet["sheetId"]

    # ── locate target sheet ──────────────────────────────────────────────────
    tgt_meta = get_spreadsheet_metadata(token, sp_token)
    tgt_sheet = next((s for s in tgt_meta["sheets"] if s["title"] == "Sheet1"), None)
    if not tgt_sheet:
        print(f"  WARN: Sheet1 not found in target {sp_token}, skipping.")
        return
    tgt_id = tgt_sheet["sheetId"]

    # ── skip if Sheet1 already has data ──────────────────────────────────────
    existing_check = get_sheet_values(token, sp_token, f"{tgt_id}!A2:B2")
    if existing_check and any(get_cell_text(c) for c in existing_check[0]):
        print(f"  INFO: Sheet1 already has data, skipping copy.")
        return

    # ── read source with Formula render so we get formula strings ────────────
    url = f"https://open.feishu.cn/open-apis/sheets/v2/spreadsheets/{EXAMPLE_SHEET}/values/{ex_id}!A1:J"
    res = requests.get(url, headers={"Authorization": f"Bearer {token}"},
                       params={"valueRenderOption": "Formula"})
    res.raise_for_status()
    d = res.json()
    if d["code"] != 0:
        raise Exception(f"Failed to read EXAMPLE_SHEET Sheet1: {d['msg']}")
    rows = d["data"]["valueRange"].get("values") or []

    if not rows:
        print(f"  WARN: EXAMPLE_SHEET Sheet1 has no data, skipping.")
        return

    n_rows = len(rows)
    n_cols = 10  # A:J

    # Pad rows to exactly 10 columns
    padded = [row + [None] * (n_cols - len(row)) if len(row) < n_cols else row[:n_cols]
              for row in rows]

    # ── separate plain values from formulas ───────────────────────────────────
    # formula_cells: {(r, c): formula_string}
    formula_cells = {}
    plain = [list(row) for row in padded]
    for r, row in enumerate(padded):
        for c, cell in enumerate(row):
            if isinstance(cell, str) and cell.startswith("="):
                formula_cells[(r, c)] = cell
                plain[r][c] = None  # don't write formula as plain text

    # ── write plain values first (v2) ─────────────────────────────────────────
    BATCH = 500
    for start in range(0, n_rows, BATCH):
        end = min(start + BATCH, n_rows)
        write_range = f"{tgt_id}!A{start + 1}:J{end}"
        write_sheet_values(token, sp_token, write_range, plain[start:end])
    print(f"  OK: Sheet1 plain values written ({n_rows} rows).")

    # ── write formulas (v3 batch_update, 10 at a time) ────────────────────────
    if formula_cells:
        v3_url = f"https://open.feishu.cn/open-apis/sheets/v3/spreadsheets/{sp_token}/sheets/{tgt_id}/values/batch_update"
        v3_headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=utf-8"}

        payloads = []
        for (r, c), formula in sorted(formula_cells.items()):
            col_letter = col_index_to_letter(c)
            sheet_row = r + 1
            cell_range = f"{tgt_id}!{col_letter}{sheet_row}:{col_letter}{sheet_row}"
            payloads.append({
                "range": cell_range,
                "values": [[[{"type": "formula", "formula": {"formula": formula}}]]]
            })

        for i in range(0, len(payloads), 10):
            batch_res = requests.post(v3_url, headers=v3_headers,
                                      json={"value_ranges": payloads[i:i + 10]})
            batch_res.raise_for_status()
            bd = batch_res.json()
            if bd["code"] != 0:
                print(f"  WARN: Formula batch {i//10 + 1} failed: {bd['msg']}")
        print(f"  OK: {len(formula_cells)} formula cell(s) written.")

    # ── copy data validations ─────────────────────────────────────────────────
    validations = get_data_validations(token, EXAMPLE_SHEET, f"{ex_id}!A1:J{n_rows}")
    copied_validations = 0
    for v in validations:
        for src_range in v.get("ranges", []):
            dest_range = src_range.replace(ex_id, tgt_id)
            try:
                set_data_validation(token, sp_token, dest_range, v)
                copied_validations += 1
            except Exception as e:
                print(f"  WARN: Validation copy failed for {dest_range}: {e}")
    if copied_validations:
        print(f"  OK: {copied_validations} data validation range(s) copied.")

    # ── set column widths for all columns to 124 px ──────────────────────────
    tgt_meta = requests.get(
        f"https://open.feishu.cn/open-apis/sheets/v2/spreadsheets/{sp_token}/metainfo",
        headers={"Authorization": f"Bearer {token}"}
    ).json()
    tgt_sheet_info = next((s for s in tgt_meta["data"]["sheets"] if s["sheetId"] == tgt_id), None)
    total_cols = tgt_sheet_info["columnCount"] if tgt_sheet_info else 26
    total_rows = tgt_sheet_info["rowCount"] if tgt_sheet_info else 1000

    cw_res = requests.put(
        f"https://open.feishu.cn/open-apis/sheets/v2/spreadsheets/{sp_token}/dimension_range",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=utf-8"},
        json={
            "dimension": {
                "sheetId": tgt_id,
                "majorDimension": "COLUMNS",
                "startIndex": 1,
                "endIndex": total_cols
            },
            "dimensionProperties": {"fixedSize": 124}
        }
    )
    cw_res.raise_for_status()
    cw_d = cw_res.json()
    if cw_d["code"] != 0:
        print(f"  WARN: Column width failed: {cw_d['msg']}")
    else:
        print(f"  OK: Sheet1 column widths set to 124px.")

    # ── set column B width to 220px ───────────────────────────────────────────
    requests.put(
        f"https://open.feishu.cn/open-apis/sheets/v2/spreadsheets/{sp_token}/dimension_range",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=utf-8"},
        json={
            "dimension": {"sheetId": tgt_id, "majorDimension": "COLUMNS", "startIndex": 2, "endIndex": 2},
            "dimensionProperties": {"fixedSize": 220}
        }
    )

    # ── set row heights to 32 px ──────────────────────────────────────────────
    rh_res = requests.put(
        f"https://open.feishu.cn/open-apis/sheets/v2/spreadsheets/{sp_token}/dimension_range",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=utf-8"},
        json={
            "dimension": {
                "sheetId": tgt_id,
                "majorDimension": "ROWS",
                "startIndex": 1,
                "endIndex": total_rows
            },
            "dimensionProperties": {"fixedSize": 32}
        }
    )
    rh_res.raise_for_status()
    rh_d = rh_res.json()
    if rh_d["code"] != 0:
        print(f"  WARN: Row height failed: {rh_d['msg']}")
    else:
        print(f"  OK: Sheet1 row heights set to 32px.")

    # ── merge A2:A12 (SP section) and A16:A{n_rows} (QA section) ─────────────
    for merge_range in [f"{tgt_id}!A2:A12", f"{tgt_id}!A16:A20", f"{tgt_id}!A13:B13", f"{tgt_id}!A21:B21"]:
        mr = requests.post(
            f"https://open.feishu.cn/open-apis/sheets/v2/spreadsheets/{sp_token}/merge_cells",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=utf-8"},
            json={"range": merge_range, "mergeType": "MERGE_ALL"}
        )
        mr.raise_for_status()
        md = mr.json()
        if md["code"] != 0:
            print(f"  WARN: Merge {merge_range} failed: {md['msg']}")
        else:
            print(f"  OK: Merged {merge_range}.")

    # ── format columns I and J as percentage ─────────────────────────────────
    try:
        set_cell_styles(token, sp_token, [{
            "ranges": [f"{tgt_id}!I2:I{n_rows}", f"{tgt_id}!J2:J{n_rows}"],
            "style": {"formatter": "0.00%"}
        }])
        print(f"  OK: Columns I and J formatted as percentage.")
    except Exception as e:
        print(f"  WARN: Could not format I/J as percentage: {e}")

    # ── style header rows (row 1 and row 15) bold + background ───────────────
    try:
        set_cell_styles(token, sp_token, [
            {
                "ranges": [f"{tgt_id}!A1:J1", f"{tgt_id}!A15:J15"],
                "style": {"font": {"bold": True}, "backColor": "#E8E8E8"}
            },
            {
                "ranges": [f"{tgt_id}!A2:J2", f"{tgt_id}!A16:J16"],
                "style": {"font": {"bold": False}}
            },
            {
                "ranges": [f"{tgt_id}!A13:J13", f"{tgt_id}!A21:J21"],
                "style": {"font": {"bold": True}}
            }
        ])
        print(f"  OK: Sheet1 header styles applied, bold removed from rows 2 and 16.")
    except Exception as e:
        print(f"  WARN: Could not apply styles: {e}")

    # ── center-align all cells ────────────────────────────────────────────────
    try:
        set_cell_styles(token, sp_token, [
            {
                "ranges": [f"{tgt_id}!A1:J{n_rows}"],
                "style": {"hAlign": 1, "vAlign": 1}
            },
            {
                "ranges": [f"{tgt_id}!D2:D12", f"{tgt_id}!D16:D20"],
                "style": {"backColor": "#FBBFBC"}
            },
            {
                "ranges": [f"{tgt_id}!C2:C12", f"{tgt_id}!E2:E12", f"{tgt_id}!H2:H12",
                           f"{tgt_id}!C16:C20", f"{tgt_id}!E16:E20"],
                "style": {"backColor": "#DEE0E3"}
            },
            {
                "ranges": [f"{tgt_id}!H16:H20", f"{tgt_id}!F2:G12", f"{tgt_id}!F16:G20"],
                "style": {"backColor": "#D5F6F2"}
            },
            {
                "ranges": [f"{tgt_id}!A13:J13", f"{tgt_id}!A21:J21"],
                "style": {"backColor": "#D9F5D6"}
            },
            {
                "ranges": [f"{tgt_id}!A2:A2", f"{tgt_id}!A16:A16"],
                "style": {"backColor": "#ECE2FE"}
            },
            {
                "ranges": [f"{tgt_id}!J1:J1", f"{tgt_id}!J15:J15"],
                "style": {"backColor": "#FFF258"}
            }
        ])
        print(f"  OK: All cells center-aligned.")
    except Exception as e:
        print(f"  WARN: Could not center-align cells: {e}")



def duplicate_task_dimension_sheets(token):
    SHEET_ID = "b99216"
    SOURCE_NAME_KEYWORD = "Task Dimension"
    NEW_SHEET_NAME = "Task Data Record"

    # Step 1: get matching rows with appeal doc links
    rows = get_sheet_values(token, KL_PERFOMANCE_TRACKER, f"{SHEET_ID}!A1:R")
    TASK_STATUS_COL = 15
    APPEAL_DOC_COL = 17
    ASSIGNED_SPS_COL = 9

    matching_rows = []
    row_sp_map = {}  # row_num -> assigned SPs string
    for i, row in enumerate(rows[1:], start=2):
        while len(row) <= APPEAL_DOC_COL:
            row.append(None)
        task_status = get_cell_text(row[TASK_STATUS_COL])
        appeal_doc = get_cell_text(row[APPEAL_DOC_COL])
        if task_status == "Appeal Need To Be Released" and appeal_doc.strip():
            matching_rows.append(i)
            row_sp_map[i] = get_cell_text(row[ASSIGNED_SPS_COL])

    if not matching_rows:
        print("No matching rows found.")
        return

    # Step 2: get spreadsheet tokens from hyperlinks
    doc_tokens = get_appeal_doc_tokens(token, SHEET_ID, matching_rows)

    # Step 3: for each spreadsheet, find sheet with "Task Dimension" and duplicate it
    processed_tasks = []
    for row_num, doc in doc_tokens.items():
        sp_token = doc["token"]
        name = doc["text"]
        assigned_sps = row_sp_map.get(row_num, "")
        print(f"\nProcessing: {name} ({sp_token})")

        try:
            meta = get_spreadsheet_metadata(token, sp_token)
        except Exception as e:
            print(f"  ERROR getting metadata: {e}")
            continue

        sheets = meta["sheets"]
        task_dim_sheet = next((s for s in sheets if SOURCE_NAME_KEYWORD in s["title"]), None)

        if not task_dim_sheet:
            print(f"  SKIP: No sheet with '{SOURCE_NAME_KEYWORD}' found.")
            continue

        # Check if "Task Data Record" already exists
        already_exists = any(s["title"] == NEW_SHEET_NAME for s in sheets)
        if already_exists:
            print(f"  SKIP: '{NEW_SHEET_NAME}' already exists.")
            try:
                copy_sheet1_from_example(token, sp_token)
            except Exception as e:
                print(f"  ERROR copy_sheet1_from_example: {e}")
            try:
                s1_meta = get_spreadsheet_metadata(token, sp_token)
                s1_sheet = next((s for s in s1_meta["sheets"] if s["title"] == "Sheet1"), None)
                if s1_sheet:
                    hide_sheet(token, sp_token, s1_sheet["sheetId"])
                    print(f"  OK: Sheet1 hidden.")
            except Exception as e:
                print(f"  ERROR hiding Sheet1: {e}")
            try:
                copy_names_to_individual_tracker(token, sp_token, doc.get("link", ""), doc.get("text", ""))
            except Exception as e:
                print(f"  ERROR copy_names_to_individual_tracker: {e}")
            try:
                update_task_status_released(token, doc.get("text", ""))
            except Exception as e:
                print(f"  ERROR update_task_status_released: {e}")
            try:
                add_bitable_record(token, name, doc.get("link", ""), assigned_sps)
            except Exception as e:
                print(f"  ERROR add_bitable_record: {e}")
            processed_tasks.append((name, doc.get("link", "")))
            continue
        print(f"  Duplicating as '{NEW_SHEET_NAME}'...")

        try:
            copy_sheet(token, sp_token, task_dim_sheet["sheetId"], NEW_SHEET_NAME)
            print(f"  OK: Sheet duplicated successfully.")
        except Exception as e:
            print(f"  ERROR duplicating: {e}")
            continue

        try:
            hide_sheet(token, sp_token, task_dim_sheet["sheetId"])
            print(f"  OK: '{task_dim_sheet['title']}' hidden.")
        except Exception as e:
            print(f"  ERROR hiding sheet: {e}")

        # Step 4: set up new columns in Task Data Record
        try:
            updated_meta = get_spreadsheet_metadata(token, sp_token)
            tdr_sheet = next((s for s in updated_meta["sheets"] if s["title"] == NEW_SHEET_NAME), None)
            if not tdr_sheet:
                print(f"  ERROR: Could not find '{NEW_SHEET_NAME}' after duplication.")
            else:
                example_sheet_id = get_example_sheet_id(token)
                setup_task_data_record_columns(token, sp_token, tdr_sheet["sheetId"], example_sheet_id)
                print(f"  OK: Columns set up in '{NEW_SHEET_NAME}'.")
        except Exception as e:
            print(f"  ERROR setting up columns: {e}")

        try:
            copy_sheet1_from_example(token, sp_token)
        except Exception as e:
            print(f"  ERROR copy_sheet1_from_example: {e}")

        try:
            s1_meta = get_spreadsheet_metadata(token, sp_token)
            s1_sheet = next((s for s in s1_meta["sheets"] if s["title"] == "Sheet1"), None)
            if s1_sheet:
                hide_sheet(token, sp_token, s1_sheet["sheetId"])
                print(f"  OK: Sheet1 hidden.")
        except Exception as e:
            print(f"  ERROR hiding Sheet1: {e}")

        try:
            copy_names_to_individual_tracker(token, sp_token, doc.get("link", ""), doc.get("text", ""))
        except Exception as e:
            print(f"  ERROR copy_names_to_individual_tracker: {e}")

        try:
            update_task_status_released(token, doc.get("text", ""))
        except Exception as e:
            print(f"  ERROR update_task_status_released: {e}")

        try:
            add_bitable_record(token, name, doc.get("link", ""), assigned_sps)
        except Exception as e:
            print(f"  ERROR add_bitable_record: {e}")

        processed_tasks.append((name, doc.get("link", "")))

    return processed_tasks


def update_task_status_released(token, task_name):
    """Find rows in b99216 where col B matches task_name and set col P to 'Appeal Has Been Released'."""
    SHEET_ID = "b99216"
    rows = get_sheet_values(token, KL_PERFOMANCE_TRACKER, f"{SHEET_ID}!A1:P")
    updates = []
    for i, row in enumerate(rows[1:], start=2):
        while len(row) < 2:
            row.append(None)
        col_b = get_cell_text(row[1]).strip()
        if col_b == task_name.strip():
            updates.append(i)
    if not updates:
        print(f"  INFO: No rows found in Task Tracker matching '{task_name}'.")
        return
    for row_i in updates:
        write_sheet_values(token, KL_PERFOMANCE_TRACKER,
                           f"{SHEET_ID}!P{row_i}:P{row_i}",
                           [["Appeal Has Been Released"]])
    print(f"  OK: Updated Task Status to 'Appeal Has Been Released' for {len(updates)} row(s) matching '{task_name}'.")


def copy_names_to_individual_tracker(token, sp_token, wiki_url="", link_text=""):
    """Read Sheet1 col B names where col I or J has a computed numeric value, append to Individual Performance Tracker col G."""
    DEST_SHEET_NAME = "Individual Performance Tracker"

    # ── find Sheet1 in target spreadsheet ────────────────────────────────────
    meta = get_spreadsheet_metadata(token, sp_token)
    sheet1 = next((s for s in meta["sheets"] if s["title"] == "Sheet1"), None)
    if not sheet1:
        print("  WARN: Sheet1 not found in target spreadsheet.")
        return
    sid = sheet1["sheetId"]

    # ── read col B, I, J with FormattedValue so formulas are evaluated ────────
    r = requests.get(
        f"https://open.feishu.cn/open-apis/sheets/v2/spreadsheets/{sp_token}/values/{sid}!A1:J",
        headers={"Authorization": f"Bearer {token}"},
        params={"valueRenderOption": "FormattedValue"}
    )
    r.raise_for_status()
    rd = r.json()
    if rd["code"] != 0:
        raise Exception(f"Failed to read Sheet1: {rd['msg']}")
    rows = rd["data"]["valueRange"]["values"]

    names_to_copy = []
    for row in rows[1:]:  # skip header row
        while len(row) < 10:
            row.append(None)
        name = get_cell_text(row[1])           # col B
        submission = get_cell_text(row[6])     # col G (Submission Cases)
        before_appeal = get_cell_text(row[8])  # col I (computed)
        after_appeal = get_cell_text(row[9])   # col J (computed)
        if name and (before_appeal.strip() or after_appeal.strip()):
            names_to_copy.append((name, submission.strip(), before_appeal.strip(), after_appeal.strip()))

    if not names_to_copy:
        print("  INFO: No names with computed appeal values found in Sheet1.")
        return

    # ── find Individual Performance Tracker in KL tracker ────────────────────
    kl_meta = get_spreadsheet_metadata(token, KL_PERFOMANCE_TRACKER)
    dest_sheet = next((s for s in kl_meta["sheets"] if s["title"] == DEST_SHEET_NAME), None)
    if not dest_sheet:
        print(f"  WARN: Sheet '{DEST_SHEET_NAME}' not found in KL_PERFOMANCE_TRACKER.")
        return
    dest_sid = dest_sheet["sheetId"]

    # ── find next empty row in col G ──────────────────────────────────────────
    try:
        existing = get_sheet_values(token, KL_PERFOMANCE_TRACKER, f"{dest_sid}!G1:G")
        next_row = len(existing) + 1
    except Exception:
        next_row = 1

    def to_num(v):
        if v is None or str(v).strip() == '':
            return v
        s = str(v).strip()
        if s.endswith('%'):
            try:
                return round(float(s[:-1]) / 100, 10)
            except ValueError:
                return v
        try:
            return int(s) if s.lstrip('-').isdigit() else float(s)
        except (ValueError, TypeError):
            return v

    # ── write names to col G, submission to col L, before appeal to col M, after appeal to col N ──
    end_row = next_row + len(names_to_copy) - 1
    write_sheet_values(token, KL_PERFOMANCE_TRACKER,
                       f"{dest_sid}!B{next_row}:B{end_row}",
                       [["Online"] for _ in names_to_copy])
    write_sheet_values(token, KL_PERFOMANCE_TRACKER,
                       f"{dest_sid}!G{next_row}:G{end_row}",
                       [[n] for n, s, b, a in names_to_copy])
    write_sheet_values(token, KL_PERFOMANCE_TRACKER,
                       f"{dest_sid}!L{next_row}:L{end_row}",
                       [[to_num(s)] for n, s, b, a in names_to_copy])
    write_sheet_values(token, KL_PERFOMANCE_TRACKER,
                       f"{dest_sid}!M{next_row}:M{end_row}",
                       [[to_num(b)] for n, s, b, a in names_to_copy])
    write_sheet_values(token, KL_PERFOMANCE_TRACKER,
                       f"{dest_sid}!N{next_row}:N{end_row}",
                       [[to_num(a)] for n, s, b, a in names_to_copy])

    # ── write hyperlinks to the spreadsheet in col C via v3 batch_update ─────
    sp_url = wiki_url or f"https://bytedance.larkoffice.com/sheets/{sp_token}"
    display_text = link_text or sp_token
    link_values = [
        [[{"type": "link", "link": {"text": display_text, "link": sp_url}}]]
        for _ in names_to_copy
    ]
    lr = requests.post(
        f"https://open.feishu.cn/open-apis/sheets/v3/spreadsheets/{KL_PERFOMANCE_TRACKER}/sheets/{dest_sid}/values/batch_update",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=utf-8"},
        json={"value_ranges": [{"range": f"{dest_sid}!C{next_row}:C{end_row}", "values": link_values}]}
    )
    lr.raise_for_status()
    ld = lr.json()
    if ld["code"] != 0:
        print(f"  WARN: Hyperlink write failed: {ld['msg']}")
    else:
        print(f"  OK: Hyperlinks written to col C.")

    print(f"  OK: {len(names_to_copy)} name(s) written to '{DEST_SHEET_NAME}' G/L/M/N/C starting row {next_row}.")


def add_bitable_record(token, task_name, wiki_url, assigned_sps=""):
    """Insert a row into the Base table with task name, link, group, appeal status, appeal result and start date."""

    fields = {
        "Task Name": task_name,
        "Link": {"link": wiki_url, "text": task_name} if wiki_url else {},
        "Appeal Status": "Ongoing",
        "Appeal Results": "To be Released",
        "Start date": today_midnight_ms(),
        "End date (EOD 11:59 PM)": business_days_after_today_ms(3),
    }
    if assigned_sps:
        fields["Group"] = [s.strip() for s in assigned_sps.split(",") if s.strip()]
    r = requests.post(
        f"https://open.feishu.cn/open-apis/bitable/v1/apps/{BITABLE_APP}/tables/{BITABLE_TABLE}/records",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=utf-8"},
        json={"fields": fields}
    )
    r.raise_for_status()
    d = r.json()
    if d["code"] != 0:
        print(f"  WARN: Bitable record insert failed: {d['msg']}")
    else:
        print(f"  OK: Bitable record added for '{task_name}'.")




def send_qa_notification(token, message):
    """Send a completion notification to a Lark group chat as an interactive card."""
    CHAT_ID = QA_CHAT_ID
    card = {
        "config": {"wide_screen_mode": True},
        "elements": [
            {"tag": "div", "text": {"tag": "lark_md", "content": message}}
        ],
    }
    content = json.dumps(card)
    mr = requests.post(
        "https://open.feishu.cn/open-apis/im/v1/messages",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=utf-8"},
        params={"receive_id_type": "chat_id"},
        json={"receive_id": CHAT_ID, "msg_type": "interactive", "content": content}
    )
    mr.raise_for_status()
    md = mr.json()
    if md["code"] != 0:
        print(f"  WARN: Notification failed: {md['msg']}")
    else:
        print(f"  OK: Notification sent to group {CHAT_ID}.")


def send_appeal_announcement(token, tasks, end_date_str):
    """Send appeal-released announcement to Group A&B. tasks is a list of (name, link) tuples."""
    CHAT_ID = APPEAL_CHAT_ID
    task_lines = []
    for name, link in tasks:
        if link:
            task_lines.append(f"- [{name}]({link})")
        else:
            task_lines.append(f"- {name}")

    task_block = "\n".join(task_lines)
    markdown = (
        "**Appeal Released Notification**\n\n"
        "The following appeal task(s) have been released:\n\n"
        f"{task_block}\n\n"
        f"Appeal End Date: **{end_date_str}**\n\n"
        "Please submit your appeals before the end date. Thank you!"
    )
    card = {
        "config": {"wide_screen_mode": True},
        "elements": [
            {"tag": "div", "text": {"tag": "lark_md", "content": markdown}}
        ],
    }
    content = json.dumps(card)
    mr = requests.post(
        "https://open.feishu.cn/open-apis/im/v1/messages",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=utf-8"},
        params={"receive_id_type": "chat_id"},
        json={"receive_id": CHAT_ID, "msg_type": "interactive", "content": content}
    )
    mr.raise_for_status()
    md = mr.json()
    if md["code"] != 0:
        print(f"  WARN: Appeal announcement failed: {md['msg']}")
    else:
        print(f"  OK: Appeal announcement sent to Group A&B.")


if __name__ == "__main__":
    from utils import add_business_days
    from datetime import date
    token = get_tenant_access_token()
    processed = duplicate_task_dimension_sheets(token)
    if processed:
        task_list = "\n".join(f"• {name}" for name, _ in processed)
        msg = (
            f"**Script finished**\n\n"
            f"Appeal sheet processed and Indivual Performance Tracker updated. "
            f"**{len(processed)}** task(s) processed:\n\n"
            f"{task_list}\n\n"
            f"**Please double-check the Individual Performance Tracker sheet and fill in the following columns for each entry:**\n"
            f"D, F, H, I, J, K"
        )
        end_date_str = add_business_days(date.today(), 3).strftime("%d %b %Y (%A)")
        send_appeal_announcement(token, processed, end_date_str)
    else:
        msg = "**Script finished**\n\nNo tasks were processed."
    send_qa_notification(token, msg)
