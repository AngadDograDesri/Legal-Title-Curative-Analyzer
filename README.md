# Real Estate Title Analysis Tool

Automated legal analysis of title commitments and referenced documents, producing:
1. **Markdown/RTF Report** - Executive summary, detailed analysis, and action plan
2. **Excel/CSV Output** - Exception analysis with all required columns

## Features

- 📄 **Link Extraction** - Automatically extracts document links from title commitment PDFs
- 📥 **Document Download** - Downloads all referenced documents (idempotent, skips existing)
- 🔍 **OCR Processing** - Handles scanned PDFs using Tesseract or DPT-2 API
- 🏷️ **Exception Classification** - Categorizes exceptions using decision table logic
- ⚖️ **Curative Measures** - Applies exact wording from the decision table
- 📊 **Report Generation** - Creates comprehensive reports in multiple formats

## Installation

### Prerequisites

1. **Python 3.9+**

2. **Tesseract OCR** (for scanned PDF processing):
   - Windows: Download from https://github.com/UB-Mannheim/tesseract/wiki
   - Mac: `brew install tesseract`
   - Linux: `sudo apt install tesseract-ocr`

3. **Install Python dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

## Configuration

Set environment variables for API keys (do NOT hardcode):

```bash
# Windows PowerShell
$env:OPENAI_API_KEY = "your-openai-api-key"
$env:DPT2_API_KEY = "your-landing-ai-api-key"

# Linux/Mac
export OPENAI_API_KEY="your-openai-api-key"
export DPT2_API_KEY="your-landing-ai-api-key"
```

### API Keys (Optional but Recommended)

- **OPENAI_API_KEY**: Enables AI-assisted exception classification (more accurate)
- **DPT2_API_KEY**: Landing AI DPT-2 for enhanced OCR (fallback to Tesseract if not set)
- **DPT2_ENDPOINT**: Custom DPT-2 endpoint (optional)

## Usage

### Basic Usage

```bash
cd "RE_ Real Estate AI Tool"
python title_analysis.py
```

This will:
1. Process `Lumberton Title Work.PDF`
2. Use documents in `RE_REAL ESTATE AI TOOL/` folder
3. Output reports to `reports/` folder

### Command Line Options

```bash
python title_analysis.py [OPTIONS]

Options:
  --pdf PATH           Path to main title commitment PDF (default: Lumberton Title Work.PDF)
  --docs-folder PATH   Folder for referenced documents (default: RE_REAL ESTATE AI TOOL)
  --output-folder PATH Folder for output reports (default: reports)
  --no-download        Skip downloading linked documents
  --force-ocr          Force OCR even if text layer exists
  --no-ai              Disable AI-assisted classification (use keyword matching only)
  --workers N          Number of parallel OCR workers (default: 4)
```

### Examples

```bash
# Process with all defaults
python title_analysis.py

# Skip downloading (use existing documents)
python title_analysis.py --no-download

# Force OCR on all documents
python title_analysis.py --force-ocr

# Use keyword-only classification (no OpenAI)
python title_analysis.py --no-ai

# Process a different PDF
python title_analysis.py --pdf "Another Title Commitment.pdf"
```

## Output Files

After running, you'll find in the `reports/` folder:

| File | Description |
|------|-------------|
| `exception_analysis.md` | Markdown report with full analysis |
| `exception_analysis.rtf` | RTF version for Word compatibility |
| `exception_analysis.xlsx` | Excel with formatted exception table |
| `exception_analysis.csv` | CSV backup |
| `analysis_results.json` | Processing metadata |

## Excel Output Columns

The Excel/CSV output includes these columns:

1. **Exception Number** - Schedule B exception number
2. **Document Type** - Category of the exception
3. **Recording Info** - Book/Page, Instrument #, etc.
4. **Issue Category** - Classification category
5. **Detailed Description** - Full description with parties/terms/rights
6. **Term Status** - expired, subsisting, perpetual, active, unknown
7. **Curative Measure Required** - Exact wording from decision table
8. **Priority Level** - CRITICAL, HIGH, MEDIUM, LOW
9. **Notes** - Additional analysis notes

## Decision Table Categories

| Category | Expired | Subsisting | Expired w/Renewal |
|----------|---------|------------|-------------------|
| RESTRICTIVE COVENANTS | title to remove | Cure- The deed should be terminated | Cure- deed terminated or landowner estoppel |
| RIGHT OF WAY | title to remove | Survey required for proximity review | Cure- Landowner estoppel |
| UTILITY/PIPELINE/TRANSMISSION | title to remove | Cure- deed terminated (entire) / Survey (partial) | Cure- Landowner estoppel |
| TIMBER CONTRACTS | title to remove | Cure- deed terminated | Cure- deed terminated or landowner estoppel |
| LEASE AGREEMENTS | title to remove | Cure- deed terminated | Cure- deed terminated or landowner estoppel |
| SALE OF LAND | Same property → Escalate to DESRI Legal | Different → Survey required |
| OPTIONS | Same property → Escalate to DESRI Legal | Different → Survey required |
| MINERAL RIGHTS | → This should be recorded in the mineral endorsement |
| RECIPROCAL/RESIDENTIAL ACCESS | → Escalate to DESRI Legal |
| ASSIGNMENT & ASSUMPTION | Mineral → mineral endorsement | Non-mineral → Escalate to DESRI Legal |
| FARMLAND DEVELOPMENT RIGHTS | → Suspend active FDRAs and terminate expired FDRAs |
| MORTGAGES | → SNDA to be obtained from lender |
| OTHER DOCUMENTS | → Escalate to DESRI Legal |

## Term Status Rules

### Leases/Contracts
- Pre-1950: Assumed expired unless proven
- 1950-1980: Check if >30 years
- 1980-2000: May be long-term
- 2000-present: Likely active

### Easements
- Utility/Pipeline: Assume perpetual/active
- Railroad: Check abandonment (>100 yrs)
- Access: Usually perpetual

### Mineral Rights
- All reservations/severances: Perpetual

### Options
- Assume 2-5 year terms
- <5 years old: Active

## Project Structure

```
RE_ Real Estate AI Tool/
├── title_analysis.py      # Main orchestration script
├── ocr_processor.py       # OCR handling (Tesseract + DPT-2)
├── exception_classifier.py # Classification & decision table
├── report_generator.py    # Report generation (MD/RTF/Excel/CSV)
├── hyperlinked_pdf_extractio.py  # Original link extraction script
├── Lumberton Title Work.PDF      # Sample title commitment
├── RE_REAL ESTATE AI TOOL/       # Downloaded reference documents
├── ocr_cache/                    # Cached OCR results
└── reports/                      # Generated reports
```

## Troubleshooting

### Tesseract Not Found
```
Error: pytesseract.pytesseract.TesseractNotFoundError
```
Install Tesseract and add to PATH, or set in code:
```python
pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
```

### No Exceptions Found
If Schedule B parsing fails, the tool will attempt to find exceptions by scanning for common document patterns. For best results, ensure the main PDF has a text layer or enable OCR.

### API Rate Limits
If using OpenAI for classification, you may hit rate limits with many exceptions. Use `--no-ai` flag for keyword-only classification.

## License

Internal use only - DESRI Legal Team

## Support

For issues or enhancements, contact the development team.


