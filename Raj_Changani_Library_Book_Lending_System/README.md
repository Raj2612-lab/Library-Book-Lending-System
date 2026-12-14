# Library Book Lending System — Raj Changani

## Run locally
1. Install Python 3.10 or newer.
2. Open a terminal in this folder.
3. Run `python -m venv .venv` and activate it.
4. Run `pip install -r requirements.txt`.
5. Run `python app.py`.
6. Open http://127.0.0.1:5000 in your browser.

The first run creates an SQLite database and seeds 200 sample loan records. The CSV export is saved in `data/library_loans.csv`.

## Test
Run `python -m unittest discover -s tests -v`.

## Notes
The seed data is synthetic sample data created for demonstration. Replace it with genuine records only if you have permission. The Flask secret key is for local coursework use; change it before any real deployment.
