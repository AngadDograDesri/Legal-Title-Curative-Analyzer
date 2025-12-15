"""
Title Analysis Orchestration Script
Main entry point for Real Estate Title Commitment Analysis.

Automates:
1. Link extraction from title commitment PDF
2. Download of referenced documents
3. OCR of scanned PDFs
4. Schedule B exception parsing
5. Classification and curative measure assignment
6. Report generation (Markdown/RTF + Excel/CSV)

Usage:
    python title_analysis.py [--pdf PATH] [--docs-folder PATH] [--output-folder PATH]

Environment Variables (set in .env file):
    LANDINGAI_API_KEY: Landing AI DPT-2 API key for OCR
    OPENAI_API_KEY: OpenAI API key for AI-assisted classification
"""

import os
import sys
import re
import json
import argparse
import logging
from pathlib import Path
from typing import List, Dict, Tuple, Optional
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

# Load environment variables from .env file
try:
    from dotenv import load_dotenv
    # Load from .env file in the same directory as this script
    env_path = Path(__file__).parent / '.env'
    load_dotenv(env_path)
    print(f"[OK] Loaded environment from: {env_path}")
except ImportError:
    print("[WARN] python-dotenv not installed. Install with: pip install python-dotenv")
    print("       Falling back to system environment variables...")

# PDF processing
import fitz  # PyMuPDF
import requests
from urllib.parse import urlparse, unquote

# Local modules
from ocr_processor import OCRProcessor, get_all_pdfs

# Validate API keys are present
if not os.getenv("LANDINGAI_API_KEY"):
    print("[ERROR] LANDINGAI_API_KEY not found in .env file or environment")
    print("        Please create a .env file with your API keys (see .env.example)")
if not os.getenv("OPENAI_API_KEY"):
    print("[ERROR] OPENAI_API_KEY not found in .env file or environment")
    print("        Please create a .env file with your API keys (see .env.example)")
from exception_classifier import (
    ExceptionClassifier, TitleException,
    DocumentCategory, TermStatus, PriorityLevel
)
from report_generator import ReportGenerator

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('title_analysis.log', encoding='utf-8')
    ]
)
logger = logging.getLogger(__name__)


class TitleAnalyzer:
    """
    Main orchestrator for title commitment analysis.
    """
    
    def __init__(
        self,
        main_pdf: str,
        docs_folder: str = "RE_REAL ESTATE AI TOOL",
        output_folder: str = "reports",
        ocr_cache_folder: str = "ocr_cache",
        use_ai: bool = True,
        max_workers: int = 4
    ):
        """
        Initialize the title analyzer.
        
        Args:
            main_pdf: Path to main title commitment PDF
            docs_folder: Folder containing referenced documents
            output_folder: Folder for output reports
            ocr_cache_folder: Folder for OCR cache
            use_ai: Whether to use AI for classification
            max_workers: Number of parallel workers for OCR
        """
        self.main_pdf = Path(main_pdf)
        self.docs_folder = Path(docs_folder)
        self.output_folder = Path(output_folder)
        self.ocr_cache_folder = Path(ocr_cache_folder)
        self.use_ai = use_ai
        self.max_workers = max_workers
        
        # Create folders
        self.docs_folder.mkdir(exist_ok=True)
        self.output_folder.mkdir(exist_ok=True)
        self.ocr_cache_folder.mkdir(exist_ok=True)
        
        # Initialize components
        self.ocr_processor = OCRProcessor(
            cache_dir=str(self.ocr_cache_folder),
            api_key=os.getenv("LANDINGAI_API_KEY"),
            model="dpt-2-latest"
        )
        self.classifier = ExceptionClassifier(openai_api_key=os.getenv("OPENAI_API_KEY"))
        
        # Storage for processed data
        self.document_texts: Dict[str, str] = {}
        self.exceptions: List[TitleException] = []
        self.schedule_c_requirements: List[Dict] = []  # NEW: Schedule C requirements
        
        # Property info (extracted from title commitment)
        self.property_name = ""
        self.property_owner = ""
        self.commitment_date = ""
    
    # =========================================================================
    # STEP 1: Extract Links from Main PDF
    # =========================================================================
    
    def extract_links(self) -> List[Dict]:
        """
        Extract all links from the main title commitment PDF.
        
        Returns:
            List of dicts with 'url' and 'text' keys
        """
        logger.info(f"Extracting links from: {self.main_pdf}")
        
        if not self.main_pdf.exists():
            raise FileNotFoundError(f"Main PDF not found: {self.main_pdf}")
        
        doc = fitz.open(str(self.main_pdf))
        links = []
        
        for page_num, page in enumerate(doc):
            annotations = page.get_links()
            
            for ann in annotations:
                link_info = {"page": page_num + 1, "url": None, "text": ""}
                
                # Extract URL
                if "uri" in ann:
                    link_info["url"] = ann["uri"]
                elif "url" in ann:
                    link_info["url"] = ann["url"]
                elif ann.get("kind") == fitz.LINK_LAUNCH and "file" in ann:
                    link_info["url"] = ann["file"]
                elif ann.get("kind") == fitz.LINK_GOTO_REMOTE and "file" in ann:
                    link_info["url"] = ann["file"]
                
                # Try to get link text from rect
                if "from" in ann:
                    rect = fitz.Rect(ann["from"])
                    link_info["text"] = page.get_text("text", clip=rect).strip()
                
                if link_info["url"]:
                    links.append(link_info)
        
        doc.close()
        
        # Deduplicate by URL
        seen_urls = set()
        unique_links = []
        for link in links:
            if link["url"] not in seen_urls:
                seen_urls.add(link["url"])
                unique_links.append(link)
        
        logger.info(f"Found {len(unique_links)} unique links")
        return unique_links
    
    # =========================================================================
    # STEP 2: Download Referenced Documents
    # =========================================================================
    
    def sanitize_filename(self, url: str) -> str:
        """Generate safe filename from URL."""
        parsed = urlparse(url)
        fname = os.path.basename(parsed.path)
        fname = unquote(fname)  # Decode URL encoding
        
        if not fname or fname == "/":
            fname = parsed.netloc.replace(".", "_") + ".pdf"
        
        # Ensure .pdf extension
        if not fname.lower().endswith('.pdf'):
            fname += '.pdf'
        
        # Make filename safe
        fname = re.sub(r'[<>:"/\\|?*]', '_', fname)
        return fname
    
    def download_documents(self, links: List[Dict], skip_existing: bool = True) -> Dict[str, str]:
        """
        Download all linked documents.
        
        Args:
            links: List of link dicts from extract_links()
            skip_existing: Skip files that already exist
        
        Returns:
            Dict mapping URL to local file path
        """
        logger.info(f"Downloading {len(links)} documents to: {self.docs_folder}")
        
        downloaded = {}
        
        for link in links:
            url = link["url"]
            
            # Skip non-HTTP links
            if not url.startswith(('http://', 'https://')):
                logger.debug(f"Skipping non-HTTP link: {url}")
                continue
            
            fname = self.sanitize_filename(url)
            output_path = self.docs_folder / fname
            
            if skip_existing and output_path.exists():
                logger.info(f"[SKIP] Already exists: {fname}")
                downloaded[url] = str(output_path)
                continue
            
            try:
                logger.info(f"[DOWNLOADING] {url}")
                response = requests.get(url, timeout=60)
                
                if response.status_code == 200:
                    with open(output_path, 'wb') as f:
                        f.write(response.content)
                    logger.info(f"[OK] Saved: {fname}")
                    downloaded[url] = str(output_path)
                else:
                    logger.warning(f"[FAIL] {url} - Status {response.status_code}")
            
            except Exception as e:
                logger.error(f"[ERROR] {url} - {e}")
        
        return downloaded
    
    # =========================================================================
    # STEP 3: OCR All Documents
    # =========================================================================
    
    def process_all_documents(self, force_ocr: bool = False) -> Dict[str, str]:
        """
        Process all PDFs in the docs folder with OCR if needed.
        
        Args:
            force_ocr: Force OCR even if text layer exists
        
        Returns:
            Dict mapping filename to extracted text
        """
        pdfs = get_all_pdfs(str(self.docs_folder))
        logger.info(f"Processing {len(pdfs)} PDFs with OCR if needed")
        
        # Process in batches
        results = self.ocr_processor.process_batch(
            pdfs,
            max_workers=self.max_workers,
            force_ocr=force_ocr
        )
        
        # Store results
        for path, (text, method) in results.items():
            filename = os.path.basename(path)
            self.document_texts[filename] = text
        
        # Summary
        success = sum(1 for _, (text, method) in results.items() if method not in ["error", "failed"])
        logger.info(f"Successfully processed {success}/{len(pdfs)} documents")
        
        return self.document_texts
    
    def process_main_pdf(self) -> str:
        """
        Extract text from the main title commitment PDF.
        """
        logger.info(f"Processing main PDF: {self.main_pdf}")
        text, method = self.ocr_processor.extract_text(str(self.main_pdf))
        logger.info(f"Main PDF processed using: {method}")
        return text
    
    # =========================================================================
    # STEP 4: Parse Schedule B Exceptions
    # =========================================================================
    
    def parse_schedule_b(self, main_text: str) -> List[TitleException]:
        """
        Parse Schedule B from title commitment to extract exceptions.
        Handles both numbered exceptions AND lettered sub-items (a, b, c... ba, bb).
        
        Args:
            main_text: Full text of the main title commitment PDF
        
        Returns:
            List of Exception objects
        """
        logger.info("Parsing Schedule B exceptions")
        
        exceptions = []
        
        # Try to extract property info
        self._extract_property_info(main_text)
        
        # Look for Schedule B section - specifically the EXCEPTIONS FROM COVERAGE part
        # First, find where Schedule B starts with "EXCEPTIONS FROM COVERAGE"
        schedule_b_start = re.search(
            r'SCHEDULE\s*B\s*[-–—]?\s*EXCEPTIONS\s*FROM\s*COVERAGE',
            main_text, 
            re.IGNORECASE
        )
        
        if schedule_b_start:
            # Start from Schedule B header
            schedule_b_text = main_text[schedule_b_start.start():]
            logger.info(f"Found Schedule B starting at position {schedule_b_start.start()}")
        else:
            # Fallback patterns
            schedule_b_patterns = [
                r'SCHEDULE\s*B.*?EXCEPTIONS.*?(?=SCHEDULE\s*[C-Z]|\Z)',
                r'EXCEPTIONS\s*FROM\s*COVERAGE.*?(?=\Z)',
            ]
            
            schedule_b_text = ""
            for pattern in schedule_b_patterns:
                match = re.search(pattern, main_text, re.IGNORECASE | re.DOTALL)
                if match:
                    schedule_b_text = match.group(0)
                    break
            
            if not schedule_b_text:
                logger.warning("Could not find Schedule B section, searching entire document")
                schedule_b_text = main_text
        
        # First, extract lettered sub-items (a. through zz.) - these are the REAL exceptions
        # Pattern matches: "a.", "b.", "aa.", "ab.", "ba.", etc.
        letter_pattern = r'(?:^|\n)\s*([a-z]{1,2})\.\s+(.+?)(?=(?:^|\n)\s*[a-z]{1,2}\.\s+|\Z)'
        letter_matches = re.findall(letter_pattern, schedule_b_text, re.DOTALL | re.MULTILINE | re.IGNORECASE)
        
        if letter_matches:
            logger.info(f"Found {len(letter_matches)} lettered sub-items (a, b, c... format)")
            
            skipped_boilerplate = 0
            skipped_no_recording = 0
            
            for letter, description in letter_matches:
                description = description.strip()
                # Clean up description - remove page breaks and normalize whitespace
                description = re.sub(r'---\s*Page\s*\d+\s*---.*?SCHEDULE\s*B.*?TX----SPS[^\n]*\n?', '', description, flags=re.IGNORECASE | re.DOTALL)
                description = re.sub(r'---\s*Page\s*\d+\s*---.*?CHICAGO TITLE[^\n]*\n?', '', description, flags=re.IGNORECASE | re.DOTALL)
                description = re.sub(r'\s+', ' ', description)
                
                if len(description) < 10:
                    continue
                
                # Skip generic boilerplate items
                if self._is_boilerplate(description):
                    skipped_boilerplate += 1
                    continue
                
                # Extract recording info from this specific item
                recording_info = self._extract_recording_info(description)
                
                # For items without recording references, only include if they mention specific documents
                if not recording_info and not self._has_recording_reference(description):
                    # Check if it mentions specific parties/agreements worth analyzing
                    if not re.search(r'(deed|easement|lease|agreement|contract|mortgage|option|reservation)', description, re.IGNORECASE):
                        skipped_no_recording += 1
                        continue
                
                exc = TitleException(
                    number=letter.lower(),
                    description=description[:1000],  # Limit description length
                    recording_info=recording_info
                )
                
                # Find and attach the FULL related document text
                doc_text, doc_filename = self._find_related_document_full(description)
                exc.document_text = doc_text
                if doc_filename:
                    exc.notes = f"Source document: {doc_filename}"
                    logger.debug(f"Matched exception {letter} to document: {doc_filename}")
                
                exceptions.append(exc)
            
            logger.info(f"Skipped {skipped_boilerplate} boilerplate items, {skipped_no_recording} items without recording refs")
        
        # If no lettered items found, fall back to numbered exceptions
        if not exceptions:
            logger.info("No lettered sub-items found, parsing numbered exceptions")
            exception_pattern = r'(?:^|\n)\s*(?:Exception\s*)?(\d+)[.):]\s*(.+?)(?=(?:^|\n)\s*(?:Exception\s*)?\d+[.):]\s|\Z)'
            matches = re.findall(exception_pattern, schedule_b_text, re.DOTALL | re.MULTILINE)
            
            for number, description in matches:
                description = description.strip()
                description = re.sub(r'\s+', ' ', description)
                
                if len(description) < 10:
                    continue
                
                recording_info = self._extract_recording_info(description)
                
                exc = TitleException(
                    number=str(number),
                    description=description[:1000],
                    recording_info=recording_info
                )
                
                doc_text, doc_filename = self._find_related_document_full(description)
                exc.document_text = doc_text
                if doc_filename:
                    exc.notes = f"Source document: {doc_filename}"
                
                exceptions.append(exc)
        
        logger.info(f"Found {len(exceptions)} exceptions in Schedule B")
        return exceptions
    
    def _is_boilerplate(self, description: str) -> bool:
        """Check if description is generic boilerplate text to skip."""
        boilerplate_phrases = [
            # Standard Schedule B exceptions
            "rights of parties in possession",
            "all leases, grants, exceptions or reservations of coal",
            "all leases, grants, exceptions or reservations of the geothermal",
            "all visible and apparent easements",
            "rights of tenants in possession, as tenants only",
            "rights of the public, the state of texas",
            "any and all matters which would be shown on a current, correct survey",
            # Schedule A items that might slip through
            "owner's policy of title insurance",
            "texas residential owner's policy",
            "loan policy of title insurance",
            "loan title policy binder",
            "policy amount: tbd",
            "policy amount: proposed insured",
            "the interest in the land covered by this commitment",
            "record title to the land on the effective date",
            "fee simple",
            # Tideland/water rights boilerplate
            "tidelands, or lands comprising the shores",
            "lands beyond the line of the harbor",
            "filled-in lands, or artificial islands",
            "statutory water rights, including riparian",
            "the area extending from the line of mean low tide",
            # Tax/material liens boilerplate
            "standby fees, taxes and assessments",
            "materials furnished or labor performed",
            "liens and leases that affect the title",
            "the exceptions from coverage and express insurance",
            "the terms and conditions of the documents creating your interest",
            # Policy limits
            "any portion of the proposed loan",
            "pending disbursement of the full proceeds",
            "liability hereunder at the date hereof",
        ]
        desc_lower = description.lower()
        for phrase in boilerplate_phrases:
            if phrase in desc_lower:
                return True
        return False
    
    def _has_recording_reference(self, description: str) -> bool:
        """Check if description contains a recording reference (Volume/Page, Book/Page, etc.)."""
        patterns = [
            r'Volume\s*\d+[,\s]*Page\s*\d+',
            r'Volume\s*[A-Z][,\s]*Page\s*\d+',
            r'Book\s*\d+[,\s]*Page\s*\d+',
            r'recorded\s+in\s+Volume',
            r'\d{4}-\d+',  # Instrument numbers like 2023-133049
        ]
        for pattern in patterns:
            if re.search(pattern, description, re.IGNORECASE):
                return True
        return False
    
    def _extract_property_info(self, text: str):
        """Extract property name, owner, and commitment date from text."""
        # Try to find property description
        property_patterns = [
            r'Property\s*(?:Address|Description)[:\s]+([^\n]+)',
            r'Legal\s*Description[:\s]+([^\n]+)',
            r'Premises[:\s]+([^\n]+)',
        ]
        for pattern in property_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                self.property_name = match.group(1).strip()[:200]
                break
        
        # Try to find owner
        owner_patterns = [
            r'Proposed\s*Insured[:\s]+([^\n]+)',
            r'Owner[:\s]+([^\n]+)',
            r'Vestee[:\s]+([^\n]+)',
        ]
        for pattern in owner_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                self.property_owner = match.group(1).strip()[:200]
                break
        
        # Try to find commitment date
        date_patterns = [
            r'Effective\s*Date[:\s]+(\w+\s+\d{1,2},?\s+\d{4})',
            r'Commitment\s*Date[:\s]+(\w+\s+\d{1,2},?\s+\d{4})',
            r'dated?\s+(\w+\s+\d{1,2},?\s+\d{4})',
        ]
        for pattern in date_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                self.commitment_date = match.group(1).strip()
                break
    
    def _extract_recording_info(self, text: str) -> str:
        """Extract recording information from exception text."""
        patterns = [
            r'(Volume\s*\d+[,\s]*Page\s*\d+)',
            r'(Volume\s*[A-Z][,\s]*Page\s*\d+)',  # Volume L, Page 290
            r'(Book\s*\d+[,\s]*Page\s*\d+)',
            r'(Instrument\s*(?:No\.?\s*)?\d+[-\d]*)',
            r'(recorded\s+in\s+Volume\s*[^,]+,\s*Page\s*\d+)',
            r'(Doc(?:ument)?\s*(?:No\.?\s*)?\d+[-\d]*)',
            r'(\d{4}-\d+)',  # Year-number format like 2023-133049
        ]
        
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                return match.group(1).strip()
        
        return ""
    
    def _find_related_document_full(self, description: str) -> Tuple[str, str]:
        """
        Find and return FULL text from related downloaded document.
        
        Returns:
            Tuple of (document_text, filename) or ("", "") if not found
        """
        # Extract potential identifiers from the description
        identifiers = []
        
        # Look for Volume/Page references (most common in title commitments)
        # Pattern: "Volume 839, Page 96" or "Volume L, Page 290"
        vol_page = re.findall(r'Volume\s*(\d+)[,\s]*Page\s*(\d+)', description, re.IGNORECASE)
        for vol, page in vol_page:
            # Generate multiple possible filename patterns
            identifiers.append((f"v{vol}%20p{page}", f"Volume {vol}, Page {page}"))
            identifiers.append((f"v{vol} p{page}", f"Volume {vol}, Page {page}"))
            identifiers.append((f"Vol%20{vol},%20Page%20{page}", f"Volume {vol}, Page {page}"))
            # Handle padded page numbers
            identifiers.append((f"v{vol}%20p0{page}", f"Volume {vol}, Page {page}"))
            identifiers.append((f"v{vol}%20p{page.zfill(3)}", f"Volume {vol}, Page {page}"))
        
        # Look for Volume L, Page format (letter volumes for old records)
        vol_letter_page = re.findall(r'Volume\s*([A-Z])[,\s]*Page\s*(\d+)', description, re.IGNORECASE)
        for vol, page in vol_letter_page:
            identifiers.append((f"{vol}-{page}", f"Volume {vol}, Page {page}"))
            identifiers.append((f"L-{page}", f"Volume {vol}, Page {page}"))
        
        # Look for book/page references
        book_page = re.findall(r'Book\s*(\d+)[,\s]*Page\s*(\d+)', description, re.IGNORECASE)
        for book, page in book_page:
            identifiers.append((f"{book}-{page}", f"Book {book}, Page {page}"))
        
        # Look for instrument numbers (2023-133049 format)
        instruments = re.findall(r'(\d{4}-\d+)', description)
        for inst in instruments:
            identifiers.append((inst, f"Instrument {inst}"))
        
        # Search for matching document
        for pattern, display_name in identifiers:
            for filename, text in self.document_texts.items():
                # Try various matching approaches
                filename_lower = filename.lower()
                pattern_lower = pattern.lower()
                pattern_decoded = pattern.replace('%20', ' ').lower()
                
                if (pattern_lower in filename_lower or 
                    pattern_decoded in filename_lower or
                    pattern_lower.replace('%20', '') in filename_lower.replace('%20', '')):
                    logger.debug(f"Matched '{pattern}' to document: {filename}")
                    return text, filename  # Return FULL text
        
        return "", ""
    
    def _find_related_document(self, description: str) -> str:
        """Legacy method - returns just the text."""
        text, _ = self._find_related_document_full(description)
        return text
    
    # =========================================================================
    # STEP 4b: Parse Schedule C Requirements
    # =========================================================================
    
    def parse_schedule_c(self, main_text: str) -> List[Dict]:
        """
        Parse Schedule C from title commitment to extract requirements.
        These are conditions that must be met before the policy is issued.
        
        Args:
            main_text: Full text of the main title commitment PDF
        
        Returns:
            List of requirement dicts with number, description, category
        """
        logger.info("Parsing Schedule C requirements")
        
        requirements = []
        
        # Find Schedule C section - look for it after "SCHEDULE C" header
        schedule_c_start = re.search(r'SCHEDULE\s*C\s*\n', main_text, re.IGNORECASE)
        
        if not schedule_c_start:
            logger.warning("Could not find Schedule C section")
            return requirements
        
        # Get text from Schedule C to Schedule D
        schedule_c_text = main_text[schedule_c_start.start():]
        schedule_d_start = re.search(r'SCHEDULE\s*D', schedule_c_text, re.IGNORECASE)
        if schedule_d_start:
            schedule_c_text = schedule_c_text[:schedule_d_start.start()]
        
        logger.info(f"Found Schedule C section ({len(schedule_c_text)} chars)")
        
        # Parse numbered requirements - handle various formats
        # Pattern: "1." or "1.\n" followed by content
        req_pattern = r'\n\s*(\d+)\.\s*\n(.+?)(?=\n\s*\d+\.\s*\n|---\s*Page|\Z)'
        matches = re.findall(req_pattern, schedule_c_text, re.DOTALL)
        
        for number, description in matches:
            description = description.strip()
            # Clean up description
            description = re.sub(r'---\s*Page\s*\d+\s*---.*?SCHEDULE\s*C.*?TX----SPS[^\n]*\n?', '', description, flags=re.IGNORECASE | re.DOTALL)
            description = re.sub(r'\s+', ' ', description)
            
            if len(description) < 10:
                continue
            
            # Categorize the requirement
            category = self._categorize_schedule_c_requirement(description)
            
            req = {
                "number": str(number),
                "description": description[:500],  # Limit length
                "category": category,
                "status": "pending"  # Default status
            }
            requirements.append(req)
        
        logger.info(f"Found {len(requirements)} Schedule C requirements")
        return requirements
    
    def _categorize_schedule_c_requirement(self, description: str) -> str:
        """Categorize a Schedule C requirement."""
        desc_lower = description.lower()
        
        if any(w in desc_lower for w in ["survey", "surveyor"]):
            return "SURVEY_REQUIRED"
        elif any(w in desc_lower for w in ["document", "signed", "notarized", "filed"]):
            return "DOCUMENT_REQUIREMENT"
        elif any(w in desc_lower for w in ["tax", "taxes", "assessment"]):
            return "TAX_REQUIREMENT"
        elif any(w in desc_lower for w in ["llc", "limited liability", "corporation", "entity"]):
            return "ENTITY_DOCUMENTATION"
        elif any(w in desc_lower for w in ["deed of trust", "mortgage", "lien"]):
            return "LIEN_REQUIREMENT"
        elif any(w in desc_lower for w in ["evidence", "satisfactory"]):
            return "EVIDENCE_REQUIRED"
        elif any(w in desc_lower for w in ["pay", "payment"]):
            return "PAYMENT_REQUIREMENT"
        else:
            return "OTHER_REQUIREMENT"
    
    # =========================================================================
    # STEP 5: Classify Exceptions
    # =========================================================================
    
    def classify_exceptions(self, exceptions: List[TitleException]) -> List[TitleException]:
        """
        Classify all exceptions and determine curative measures.
        
        Args:
            exceptions: List of parsed exceptions
        
        Returns:
            List of classified exceptions
        """
        logger.info(f"Classifying {len(exceptions)} exceptions")
        
        classified = []
        for exc in exceptions:
            # AI-only classification - no keyword fallback
            classified_exc = self.classifier.classify_exception(exc, exc.document_text)
            classified.append(classified_exc)
            logger.info(f"Exception #{exc.number}: {exc.category.value if exc.category else 'Unknown'} ({exc.confidence_score:.0f}%) -> {exc.curative_measure[:50]}...")
        
        # Summary
        categories = {}
        for exc in classified:
            cat = exc.category.value if exc.category else "Unknown"
            categories[cat] = categories.get(cat, 0) + 1
        
        logger.info("Classification summary:")
        for cat, count in sorted(categories.items(), key=lambda x: -x[1]):
            logger.info(f"  {cat}: {count}")
        
        return classified
    
    # =========================================================================
    # STEP 6: Generate Reports
    # =========================================================================
    
    def generate_reports(self, exceptions: List[TitleException], base_name: str = "exception_analysis") -> Dict[str, str]:
        """
        Generate all output reports.
        
        Args:
            exceptions: List of classified exceptions
            base_name: Base filename for outputs
        
        Returns:
            Dict mapping format to output path
        """
        logger.info("Generating reports")
        
        generator = ReportGenerator(
            output_dir=str(self.output_folder),
            property_name=self.property_name,
            property_owner=self.property_owner,
            commitment_date=self.commitment_date
        )
        
        outputs = generator.generate_all_reports(
            exceptions, 
            base_name,
            schedule_c_requirements=self.schedule_c_requirements
        )
        
        logger.info("Reports generated:")
        for fmt, path in outputs.items():
            logger.info(f"  {fmt}: {path}")
        
        return outputs
    
    def _save_schedule_c_csv(self, output_path: Path):
        """Save Schedule C requirements to CSV."""
        import csv
        
        with open(output_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow([
                "Requirement #",
                "Category",
                "Description",
                "Status"
            ])
            
            for req in self.schedule_c_requirements:
                writer.writerow([
                    req.get("number", ""),
                    req.get("category", ""),
                    req.get("description", ""),
                    req.get("status", "pending")
                ])
        
        logger.info(f"Schedule C requirements saved to: {output_path}")
    
    # =========================================================================
    # MAIN PIPELINE
    # =========================================================================
    
    def run_full_analysis(
        self,
        download_docs: bool = True,
        force_ocr: bool = False,
        skip_existing: bool = True
    ) -> Dict:
        """
        Run the complete analysis pipeline.
        
        Args:
            download_docs: Whether to download linked documents
            force_ocr: Force OCR even if text layer exists
            skip_existing: Skip already downloaded files
        
        Returns:
            Dict with analysis results and output paths
        """
        start_time = datetime.now()
        logger.info("=" * 60)
        logger.info("Starting Title Commitment Analysis")
        logger.info("=" * 60)
        
        results = {
            "main_pdf": str(self.main_pdf),
            "docs_folder": str(self.docs_folder),
            "output_folder": str(self.output_folder),
            "links_found": 0,
            "docs_downloaded": 0,
            "docs_processed": 0,
            "exceptions_found": 0,
            "reports": {},
            "errors": []
        }
        
        try:
            # Step 1: Extract links
            logger.info("\n--- Step 1: Extracting Links ---")
            links = self.extract_links()
            results["links_found"] = len(links)
            
            # Step 2: Download documents
            if download_docs and links:
                logger.info("\n--- Step 2: Downloading Documents ---")
                downloaded = self.download_documents(links, skip_existing)
                results["docs_downloaded"] = len(downloaded)
            
            # Step 3: OCR all documents
            logger.info("\n--- Step 3: Processing Documents with OCR ---")
            self.process_all_documents(force_ocr)
            results["docs_processed"] = len(self.document_texts)
            
            # Process main PDF
            main_text = self.process_main_pdf()
            
            # Step 4a: Parse Schedule B Exceptions
            logger.info("\n--- Step 4a: Parsing Schedule B Exceptions ---")
            exceptions = self.parse_schedule_b(main_text)
            results["exceptions_found"] = len(exceptions)
            
            if not exceptions:
                logger.warning("No exceptions found in Schedule B")
                # Create a sample exception for demo if none found
                logger.info("Creating sample analysis based on main PDF content")
                exceptions = self._create_sample_exceptions(main_text)
            
            # Step 4b: Parse Schedule C Requirements
            logger.info("\n--- Step 4b: Parsing Schedule C Requirements ---")
            self.schedule_c_requirements = self.parse_schedule_c(main_text)
            results["schedule_c_requirements"] = len(self.schedule_c_requirements)
            
            # Step 5: Classify exceptions
            logger.info("\n--- Step 5: Classifying Exceptions ---")
            classified = self.classify_exceptions(exceptions)
            self.exceptions = classified
            
            # Step 6: Generate reports (Excel in main folder, others in backup results)
            logger.info("\n--- Step 6: Generating Reports ---")
            reports = self.generate_reports(classified)
            results["reports"] = reports
            
        except Exception as e:
            logger.error(f"Analysis error: {e}", exc_info=True)
            results["errors"].append(str(e))
        
        # Summary
        elapsed = datetime.now() - start_time
        logger.info("\n" + "=" * 60)
        logger.info("Analysis Complete")
        logger.info("=" * 60)
        logger.info(f"Time elapsed: {elapsed}")
        logger.info(f"Links found: {results['links_found']}")
        logger.info(f"Documents processed: {results['docs_processed']}")
        logger.info(f"Schedule B Exceptions: {results['exceptions_found']}")
        logger.info(f"Schedule C Requirements: {results.get('schedule_c_requirements', 0)}")
        
        if results["reports"]:
            logger.info("\nOutput files:")
            for fmt, path in results["reports"].items():
                logger.info(f"  {fmt}: {path}")
        
        return results
    
    def _create_sample_exceptions(self, text: str) -> List[TitleException]:
        """
        Create sample exceptions from main PDF text when parsing fails.
        This helps demonstrate the pipeline with any PDF.
        """
        exceptions = []
        
        # Look for common document patterns in the text
        patterns = [
            (r'mineral\s+(?:rights?|reservation)', DocumentCategory.MINERAL_RIGHTS),
            (r'easement', DocumentCategory.UTILITY_PIPELINE_TRANSMISSION),
            (r'right\s+of\s+way', DocumentCategory.RIGHT_OF_WAY),
            (r'mortgage', DocumentCategory.MORTGAGES),
            (r'lease', DocumentCategory.LEASE_AGREEMENTS),
            (r'covenant', DocumentCategory.RESTRICTIVE_COVENANTS),
            (r'option', DocumentCategory.OPTIONS),
        ]
        
        exc_num = 1
        for pattern, category in patterns:
            matches = re.finditer(pattern, text, re.IGNORECASE)
            for match in list(matches)[:2]:  # Max 2 per category
                # Get context around match
                start = max(0, match.start() - 100)
                end = min(len(text), match.end() + 200)
                context = text[start:end].strip()
                context = re.sub(r'\s+', ' ', context)
                
                exc = TitleException(
                    number=str(exc_num),
                    description=context,
                    recording_info=self._extract_recording_info(context)
                )
                exceptions.append(exc)
                exc_num += 1
        
        return exceptions


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Real Estate Title Commitment Analysis Tool"
    )
    parser.add_argument(
        "--pdf", 
        default="Lumberton Title Work.PDF",
        help="Path to main title commitment PDF"
    )
    parser.add_argument(
        "--docs-folder",
        default="RE_REAL ESTATE AI TOOL",
        help="Folder containing/to store referenced documents"
    )
    parser.add_argument(
        "--output-folder",
        default="reports",
        help="Folder for output reports"
    )
    parser.add_argument(
        "--no-download",
        action="store_true",
        help="Skip downloading linked documents"
    )
    parser.add_argument(
        "--force-ocr",
        action="store_true",
        help="Force OCR even if text layer exists"
    )
    parser.add_argument(
        "--no-ai",
        action="store_true",
        help="Disable AI-assisted classification"
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Number of parallel OCR workers"
    )
    
    args = parser.parse_args()
    
    # Check for API keys
    if not args.no_ai:
        if not os.getenv("OPENAI_API_KEY"):
            logger.warning("OPENAI_API_KEY not set - AI classification disabled")
            logger.info("Set OPENAI_API_KEY for enhanced classification")
    
    # Initialize analyzer
    analyzer = TitleAnalyzer(
        main_pdf=args.pdf,
        docs_folder=args.docs_folder,
        output_folder=args.output_folder,
        use_ai=not args.no_ai,
        max_workers=args.workers
    )
    
    # Run analysis
    results = analyzer.run_full_analysis(
        download_docs=not args.no_download,
        force_ocr=args.force_ocr
    )
    
    # Save results metadata
    results_path = Path(args.output_folder) / "analysis_results.json"
    with open(results_path, 'w', encoding='utf-8') as f:
        # Convert paths to strings for JSON
        json_results = {k: str(v) if isinstance(v, Path) else v for k, v in results.items()}
        json.dump(json_results, f, indent=2, default=str)
    
    logger.info(f"\nResults saved to: {results_path}")
    
    return 0 if not results.get("errors") else 1


if __name__ == "__main__":
    sys.exit(main())


