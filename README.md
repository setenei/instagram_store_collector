# Instagram Store Collector v4 — Windows

This version updates **one Excel workbook in place** and processes the exact Excel rows selected by the user.

## Important changes in v4

### One Excel file only

The application no longer creates timestamped backup workbooks. It writes back to the selected Excel file and continues building on that same file in later sessions.

A temporary `.tmp.xlsx` file may exist only for a moment while saving safely; it is immediately replaced and is not kept as another workbook.

### Exact row selection

The application now has:

- **Starting Excel row**
- **Batch size**

Example:

- Starting Excel row: `57`
- Batch size: `20`
- Processed physical Excel rows: **57 through 76**, inclusive

This row range applies to:

- **Update Existing Statistics**
- **Collect Joined Years**

Invalid or blank `social` cells inside the range are skipped. The program does not continue beyond the selected end row to compensate.

### Only exact followed accounts

Run **Scan Following List** after installing v4. The application saves one current Following snapshot and then restricts row updates to usernames in that snapshot.

The Following scanner now extracts only rows with an exact **Following** action. It no longer collects every profile link in the dialog, which could include suggested accounts.

Rows whose usernames are not in the latest Following snapshot are skipped and logged.

### Exact joined-date account verification

For each selected row, the program:

1. Reads the exact username from the row's `social` cell.
2. Opens `instagram.com/<exact_username>/` directly.
3. Verifies that Instagram did not redirect to another account.
4. Clicks only the exact username heading on that profile, as shown in the supplied video.
5. Opens **About this account**.
6. Verifies that the username shown inside the dialog exactly matches the row username.
7. Reads **Date joined** and writes only the year.

There is no name search and no Options-menu fallback in this version. If Instagram opens a different profile or dialog, nothing is written to that row.

When the exact profile is confirmed but no joined date is available, the program writes `Girilemedi`.

## Updating an existing installation

1. Close the Collector and Excel.
2. Extract `InstagramStoreCollector_v4_Patch.zip`.
3. Copy all files from the patch into the existing application folder containing `RUN_APP.bat`.
4. Select **Replace the files in the destination**.
5. Start `RUN_APP.bat`.
6. Confirm that the title says **Instagram Store Collector v4**.
7. Run **Scan Following List** once before updating rows.

Your existing workbook, browser login, and state directory remain in place.

## Recommended first test

1. Starting Excel row: `57`
2. Batch size: `20`
3. Run **Scan Following List**.
4. Run **Update Existing Statistics**.
5. Review rows 57–76.
6. Run **Collect Joined Years** for the same range.

## Excel columns

The selected workbook must retain these 16 headers:

`display_name`, `social`, `gönderi sayısı`, `takipçi`, `profil tarihi`, `multi channel`, `web url`, `banners`, `altyapı`, `scale`, `layer`, `trendyol`, `iletişim`, `şehir`, `kazıma`, `açıklama/tür`

The application updates the selected workbook directly and preserves the remaining columns.

## Project structure

```text
instagram_store_collector_v4/
├── app.py                         # Stable launcher used by RUN_APP.bat
├── instagram_store_collector/     # Application source package
│   ├── ui.py
│   ├── config.py
│   ├── instagram_client.py
│   ├── excel_store.py
│   ├── state_store.py
│   └── models.py
├── tests/                          # Core regression tests
├── data/                           # Browser login profile and state database
├── Instagram_Store_Database.xlsx  # Main workbook, updated in place
├── START_HERE.bat                  # First installation and launch
├── RUN_APP.bat                     # Normal launch after installation
└── DIAGNOSE.bat                    # Diagnostic report
```

Generated folders such as `.venv`, `logs`, `__pycache__`, `build`, and `dist` are intentionally not included in the distributable ZIP. They are recreated automatically when needed.
