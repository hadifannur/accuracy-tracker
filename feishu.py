import requests

APP_ID = "REDACTED_APP_ID"
APP_SECRET = "r3Rmoy8BZGn6Wgdl6FJ2nfN0TYwOVm4N"
KL_PERFOMANCE_TRACKER = "REDACTED_KL_TRACKER"
EXAMPLE_SHEET = "REDACTED_EXAMPLE_SHEET"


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
                    result[idx] = {"token": item["token"], "text": item.get("text", "")}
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
        try:
            return float(text)
        except (ValueError, TypeError):
            return text if text else None

    acc_numeric = [[to_number(t)] for t in acc_texts[:n_rows]]

    # Copy accuracy values → accuracy after appeal (as numbers)
    write_sheet_values(
        token, sp_token,
        f"{sheet_id}!{s_col}2:{s_col}{last_data_row}",
        acc_numeric
    )
    # Format accuracy after appeal as percentage with 2 decimal places
    set_cell_styles(token, sp_token, [{
        "ranges": [f"{sheet_id}!{s_col}2:{s_col}{last_data_row}"],
        "style": {"formatter": "0.00%"}
    }])
    print(f"  OK: Accuracy values copied to '{s_col}' (accuracy after appeal) as percentage.")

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
    print(f"  OK: Accuracy column ({acc_col_letter}) converted to numbers.")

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


def copy_names_to_kl_tracker(token, sp_token):
    """Read names from Sheet1 in sp_token and write to Individual Performance Tracker in KL_PERFOMANCE_TRACKER."""
    # Find Sheet1 in the target spreadsheet
    tgt_meta = get_spreadsheet_metadata(token, sp_token)
    tgt_sheet = next((s for s in tgt_meta["sheets"] if s["title"] == "Sheet1"), None)
    if not tgt_sheet:
        print(f"  WARN: Sheet1 not found in spreadsheet {sp_token}, skipping copy_names_to_kl_tracker.")
        return
    tgt_id = tgt_sheet["sheetId"]

    # Read header row to confirm column positions
    header_range = f"{tgt_id}!A1:T1"
    header_data = get_sheet_values(token, sp_token, header_range)
    if not header_data or not header_data[0]:
        print(f"  WARN: Sheet1 header row empty, skipping.")
        return
    headers = header_data[0]

    # Read all data rows (row 2 onwards) with computed values
    data_range = f"{tgt_id}!A2:T"
    url = f"https://open.feishu.cn/open-apis/sheets/v2/spreadsheets/{sp_token}/values/{data_range}"
    res = requests.get(url, headers={"Authorization": f"Bearer {token}"}, params={"valueRenderOption": "ToString"})
    res.raise_for_status()
    d = res.json()
    if d["code"] != 0:
        raise Exception(f"Failed to read Sheet1 data: {d['msg']}")
    rows = d["data"]["valueRange"].get("values") or []

    # col B=index 1 (Name), col G=index 6 (Submission Cases), col I=index 8 (before appeal), col J=index 9 (after appeal)
    COL_NAME = 1
    COL_SUBMISSION = 6
    COL_BEFORE = 8
    COL_AFTER = 9

    def safe_get(row, idx):
        if idx < len(row):
            v = row[idx]
            return v if v is not None and str(v).strip() != "" else None
        return None

    valid_rows = []
    for row in rows:
        name = safe_get(row, COL_NAME)
        before = safe_get(row, COL_BEFORE)
        after = safe_get(row, COL_AFTER)
        if name and before is not None and after is not None:
            submission = safe_get(row, COL_SUBMISSION)
            valid_rows.append((name, submission, before, after))

    if not valid_rows:
        print(f"  INFO: No rows with name+before+after in Sheet1, nothing to write.")
        return

    # Find Individual Performance Tracker sheet in KL_PERFOMANCE_TRACKER
    tracker_meta = get_spreadsheet_metadata(token, KL_PERFOMANCE_TRACKER)
    ipt_sheet = next((s for s in tracker_meta["sheets"] if s["title"] == "Individual Performance Tracker"), None)
    if not ipt_sheet:
        raise Exception("Individual Performance Tracker sheet not found in KL_PERFOMANCE_TRACKER")
    ipt_id = ipt_sheet["sheetId"]

    # Find next empty row in col G
    col_g_range = f"{ipt_id}!G1:G"
    col_g_data = get_sheet_values(token, KL_PERFOMANCE_TRACKER, col_g_range)
    next_row = len(col_g_data) + 1 if col_g_data else 1

    # Write: G=name, H=None, I=None, J=None, K=None, L=submission, M=before, N=after
    write_rows = []
    for (name, submission, before, after) in valid_rows:
        write_rows.append([name, None, None, None, None, submission, before, after])

    end_row = next_row + len(write_rows) - 1
    write_range = f"{ipt_id}!G{next_row}:N{end_row}"
    write_url = f"https://open.feishu.cn/open-apis/sheets/v2/spreadsheets/{KL_PERFOMANCE_TRACKER}/values"
    write_res = requests.put(
        write_url,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json={"valueRange": {"range": write_range, "values": write_rows}}
    )
    write_res.raise_for_status()
    wd = write_res.json()
    if wd["code"] != 0:
        raise Exception(f"Failed to write to Individual Performance Tracker: {wd['msg']}")
    print(f"  OK: {len(write_rows)} rows written to Individual Performance Tracker at G{next_row}:N{end_row}.")


def duplicate_task_dimension_sheets(token):
    SHEET_ID = "b99216"
    SOURCE_NAME_KEYWORD = "Task Dimension"
    NEW_SHEET_NAME = "Task Data Record"

    # Step 1: get matching rows with appeal doc links
    rows = get_sheet_values(token, KL_PERFOMANCE_TRACKER, f"{SHEET_ID}!A1:R")
    TASK_STATUS_COL = 15
    APPEAL_DOC_COL = 17

    matching_rows = []
    for i, row in enumerate(rows[1:], start=2):
        while len(row) <= APPEAL_DOC_COL:
            row.append(None)
        task_status = get_cell_text(row[TASK_STATUS_COL])
        appeal_doc = get_cell_text(row[APPEAL_DOC_COL])
        if task_status == "Appeal Need To Be Released" and appeal_doc.strip():
            matching_rows.append(i)

    if not matching_rows:
        print("No matching rows found.")
        return

    # Step 2: get spreadsheet tokens from hyperlinks
    doc_tokens = get_appeal_doc_tokens(token, SHEET_ID, matching_rows)

    # Step 3: for each spreadsheet, find sheet with "Task Dimension" and duplicate it
    for row_num, doc in doc_tokens.items():
        sp_token = doc["token"]
        name = doc["text"]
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
                copy_names_to_kl_tracker(token, sp_token)
            except Exception as e:
                print(f"  ERROR copy_names_to_kl_tracker: {e}")
            continue

        print(f"  Found: [{task_dim_sheet['sheetId']}] {task_dim_sheet['title']}")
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
            copy_names_to_kl_tracker(token, sp_token)
        except Exception as e:
            print(f"  ERROR copy_names_to_kl_tracker: {e}")


if __name__ == "__main__":
    token = get_tenant_access_token()
    duplicate_task_dimension_sheets(token)
