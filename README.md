# Accuracy Tracker

This application tracks performance and manages spreadsheet data using the Feishu API and Malaysia business day calculations.

## Features
- Fetches and processes spreadsheet data from Feishu (Lark Suite)
- Calculates business days, skipping weekends and Malaysia public holidays
- Uses environment variables for secure configuration

## Requirements
- Python 3.8+
- See `requirements.txt` for required packages

## Setup
1. Clone this repository.
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Create a `.env` file in the project root with the following variables:
   ```env
   APP_ID=your_app_id
   APP_SECRET=your_app_secret
   KL_PERFOMANCE_TRACKER=your_kl_performance_tracker_id
   EXAMPLE_SHEET=your_example_sheet_id
   BITABLE_APP=your_bitable_app_id
   BITABLE_TABLE=your_bitable_table_id
   QA_CHAT_ID=your_qa_chat_id
   APPEAL_CHAT_ID=your_appeal_chat_id
   ```

## Usage
Run the main script:
```bash
python run.py
```

## Notes
- The script uses Feishu (Lark) Open API for authentication and spreadsheet access.
- Business day calculations use the `holidays` package for Malaysia.
- Make sure your `.env` file is complete and correct.

## Contributing
Feel free to open issues or submit pull requests.

## License
MIT License
