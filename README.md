# PDF Scanner

Captures online publications as PDF files using a headless browser.

## Supported formats

- **Adobe InDesign online** (`indd.adobe.com`) — iframe-based viewer, keyboard navigation
- **WordPress/Bricks book sites** (e.g. `wellaeducation.de`) — page-order driven via `oxgData`

## Requirements

```
pip install -r requirements.txt
playwright install chromium
```

## Usage

```bash
python3 scanner.py [URL] [output.pdf]
```

### Examples

```bash
# Adobe InDD publication
python3 scanner.py "https://indd.adobe.com/view/95152e51-7e12-4f29-8e3e-c4bc4ca2168c" output.pdf

# WordPress/Bricks book
python3 scanner.py "https://wellaeducation.de/?country=de" wella.pdf
```

The scanner auto-detects the site type and captures every page into a single PDF.
