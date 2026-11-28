# Instagram Store Collector

A Python desktop application for browser-based data acquisition, identity validation, and controlled updates to an Excel workbook. The source is a signed-in account's Instagram Following list. SQLite records the latest observed list and local processing state, and the workbook remains the user-facing data store.

## Architecture

```mermaid
flowchart LR
    UI["Tkinter interface and background worker"]
    Client["Playwright profile client"]
    Browser["Chromium persistent context"]
    Source["Instagram web interface"]
    Models["Structured profile records"]
    State["SQLite state store"]
    Excel["openpyxl workbook store"]
    Workbook["Local Excel workbook"]

    UI --> Client
    Client --> Browser
    Browser <--> Source
    Client --> Models
    Models --> UI
    UI <--> State
    UI <--> Excel
    Excel <--> Workbook
```

| Component | Responsibility |
| --- | --- |
| [Desktop interface](instagram_store_collector/ui.py) | Validates settings, starts one background job per interface, reports progress, and checks for cancellation between operations. |
| [Browser client](instagram_store_collector/instagram_client.py) | Opens an interactive login, scans the Following list, verifies destination profile URLs, and reads supported fields from the page. |
| [Identity normalization](instagram_store_collector/usernames.py) | Provides a common parser for handles and Instagram profile URLs. |
| [State store](instagram_store_collector/state_store.py) | Records the latest successful scan, known workbook accounts, run metadata, and write or collection outcomes in SQLite. |
| [Workbook store](instagram_store_collector/excel_store.py) | Resolves first-sheet headers, selects physical row ranges, verifies identity before writes, and stages file replacements. |

## Data acquisition and processing

```mermaid
flowchart TD
    A["Sign in interactively"] --> B["Scan Following dialog"]
    B --> C["Normalize and deduplicate visible handles"]
    C --> D["Commit completed scan to SQLite"]
    D --> E{"Choose an operation"}
    E -->|Add| F["Select pending accounts from the latest scan"]
    E -->|Update or read join year| G["Select physical Excel rows and filter by latest scan"]
    F --> H["Open and verify the exact profile URL"]
    G --> H
    H --> I["Extract supported fields and parse counts"]
    I --> J["Reload workbook and verify target identity"]
    J --> K["Stage workbook and replace original"]
    K --> L["Record local processing outcome"]
```

The browser uses the site's rendered interface and a local session. The app scrolls the Following dialog, collects valid profile links, and deduplicates handles case-insensitively. A completed scan replaces current membership in one SQLite transaction while retaining earlier account records. A cancellation observed by the scan worker keeps the previous snapshot. The scan's stopping rules rely on the visible interface, so the snapshot can be incomplete.

Profile collection navigates directly to a validated handle. The final browser URL and the canonical profile URL, when supplied by the page, must resolve to the requested handle. Inputs accept bare handles, `@handles`, and single-segment profile URLs on recognized Instagram hosts. The parser lowercases ASCII letters and rejects free text, foreign hosts, and common non-profile URL routes. Workbook placeholders are excluded separately. Syntax validation and page identity checks serve different purposes.

The client reads display names, post and follower counts, and, when requested and available, the year shown in the account information dialog. Compact values such as `1.2K` are interpreted as approximate integers. The in-memory record retains exactness flags, while the workbook stores numeric values without those flags.

## Workbook integrity and error handling

- The first sheet must supply the configured [header schema](instagram_store_collector/excel_store.py). Header matching trims surrounding whitespace and ignores case.
- Existing-row operations select the original physical row interval, including gaps, and restrict processing to handles in the latest Following snapshot. The app reloads the file before writing and compares the current row's handle with the expected handle. Statistics writes also compare the collected record's handle.
- Adding a profile updates the first existing row for its normalized handle or appends a new row. Append operations copy presentation styles from the preceding row when available. Missing statistics leave existing values in place.
- The workbook is saved to a unique temporary file in the same directory and then replaced. This protects the original from an interrupted staging write. External edits between load and replacement or concurrent app instances can still cause lost updates. Close the workbook in Excel before running a write operation.
- Browser-supplied display names are written as literal text. A problematic row produces a status message and can be skipped. Instagram challenge signals stop a batch, and an explicit stop is checked between safe points. The workbook and SQLite use independent commits.
- An explicit join-year lookup writes the workbook's missing-value marker when a verified profile supplies no year. This operation can replace an older year with that marker.

## Installation and use

The documented desktop workflow targets Windows with Python 3.12, Tkinter, and a Playwright-managed Chromium browser. In PowerShell, run these commands from a local checkout.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m instagram_store_collector.create_example_workbook
.\.venv\Scripts\python.exe app.py
```

1. In the application, choose the workbook you created or an authorized local working copy. Keep the workbook closed in Excel.
2. Enter the account whose Following list you are authorized to use. Sign in through the browser window opened by the application.
3. Choose **Scan Following List**. Then choose the operation that adds newly observed accounts, refreshes statistics in a specified row range, or checks join years for that range.
4. Use row 2 for the first data row in a new workbook. The legacy UI default starts at row 57. Select the range deliberately before updating an existing workbook.

The installation commands and the offline test suite can be used independently. The test suite uses only fictitious identifiers and temporary data.

## Testing

```powershell
.\.venv\Scripts\python.exe -m tests.test_core
.\.venv\Scripts\python.exe -m unittest tests.test_failures -v
```

The offline suite contains 14 tests and runs on Windows CI. It covers numeric parsing, join-year text and dialog identity, handle normalization, browser URL identity using a stub, workbook updates, row mismatch protection, and SQLite snapshot replacement. Workbook and database tests create their own fixtures. Additional cases cover missing headers and fields, empty rows, invalid archives, a failed atomic replacement, cancellation, and transaction rollback. The suite does not sign in, browse Instagram, or establish present-day compatibility with the live interface.

## Packaging and maintenance

`START_HERE.bat` and `install_and_run.ps1` form the guided Windows installer. `RUN_APP.bat` is a launch shortcut and `DIAGNOSE.bat` is a local diagnostic tool. `setup_windows.bat` and `run_windows.bat` are compatibility wrappers around the current scripts. The guided installer creates an ignored synthetic workbook when absent. The generator refuses to overwrite an existing file. To process an authorized workbook, select a separate local copy in the application. Treat the synthetic handles as fixtures for inspecting the schema and running offline tests.

`build_exe_windows.bat` uses PyInstaller for optional packaging. PyInstaller is in the existing dependency list for that task. The source and offline tests use openpyxl and Playwright; they can run independently of desktop packaging.

## Limitations and data handling

- The browser workflow depends on Instagram's markup, locale, authentication state, visibility rules, and challenge behavior. DOM changes can cause missing fields or interrupt acquisition.
- The workbook format is schema-specific. The latest observed Following list and the local workbook should be kept together when running subsequent operations. Multiple workbook selections share the same local state database.
- The saved Chromium profile can contain active session material. Treat it as private, along with workbook copies, diagnostic logs, and SQLite state. Use a generated workbook and fictitious handles in reproducible examples.
- Desktop behavior and live collection require a graphical session. Browser selectors, interactive login, and the packaged executable are outside the offline test coverage.
