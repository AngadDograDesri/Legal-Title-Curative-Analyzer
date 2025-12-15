"""
OCR Processor Module for Real Estate Title Analysis
Handles text extraction from PDFs using Landing AI DPT-2 API.

ACCURACY MODE: DPT-2 is used for ALL documents by default (not just scanned PDFs).
This provides maximum accuracy for legal document analysis by leveraging AI-powered
document understanding, which handles:
- Complex layouts and tables
- Mixed typed/handwritten content
- Old/faded documents
- Scanned attachments within digital PDFs
"""

import os
import json
import hashlib
import logging
from pathlib import Path
from typing import Optional, Dict, List, Tuple
from concurrent.futures import ThreadPoolExecutor, as_completed

# PDF handling
import fitz  # PyMuPDF

# Landing AI ADE for DPT-2 OCR
try:
    from landingai_ade import LandingAIADE
    LANDINGAI_AVAILABLE = True
except ImportError:
    LANDINGAI_AVAILABLE = False

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


class OCRProcessor:
    """
    Handles text extraction from PDFs using Landing AI DPT-2.
    
    Uses DPT-2 AI OCR for ALL documents by default to ensure maximum accuracy
    for legal document analysis. This is more accurate than simple text extraction
    because DPT-2 understands document structure, tables, and complex layouts.
    """
    
    def __init__(
        self,
        cache_dir: str = "ocr_cache",
        api_key: Optional[str] = None,
        model: str = "dpt-2-latest"
    ):
        """
        Initialize OCR processor.
        
        Args:
            cache_dir: Directory to cache OCR results
            api_key: Landing AI API key (from env: LANDINGAI_API_KEY or VISION_AGENT_API_KEY)
            model: DPT-2 model version to use
        """
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(exist_ok=True)
        
        # API configuration - try multiple env var names
        self.api_key = api_key or os.getenv("LANDINGAI_API_KEY") or os.getenv("VISION_AGENT_API_KEY")
        self.model = model
        
        # Initialize Landing AI client
        if LANDINGAI_AVAILABLE and self.api_key:
            try:
                self.client = LandingAIADE(apikey=self.api_key)
                logger.info(f"Landing AI DPT-2 initialized with model: {model}")
            except Exception as e:
                logger.error(f"Failed to initialize Landing AI client: {e}")
                self.client = None
        else:
            self.client = None
            if not LANDINGAI_AVAILABLE:
                logger.warning("landingai-ade package not installed")
            if not self.api_key:
                logger.warning("No API key provided for Landing AI")
        
        # Load cache index
        self.cache_index_path = self.cache_dir / "cache_index.json"
        self.cache_index = self._load_cache_index()
    
    def _load_cache_index(self) -> Dict:
        """Load or create cache index."""
        if self.cache_index_path.exists():
            with open(self.cache_index_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        return {}
    
    def _save_cache_index(self):
        """Save cache index."""
        with open(self.cache_index_path, 'w', encoding='utf-8') as f:
            json.dump(self.cache_index, f, indent=2)
    
    def _get_file_hash(self, file_path: str) -> str:
        """Generate MD5 hash of file for cache key."""
        hasher = hashlib.md5()
        with open(file_path, 'rb') as f:
            for chunk in iter(lambda: f.read(8192), b''):
                hasher.update(chunk)
        return hasher.hexdigest()
    
    def _get_cached_text(self, file_path: str) -> Optional[str]:
        """Retrieve cached OCR text if available."""
        file_hash = self._get_file_hash(file_path)
        if file_hash in self.cache_index:
            cache_file = self.cache_dir / f"{file_hash}.txt"
            if cache_file.exists():
                logger.info(f"[CACHE HIT] {os.path.basename(file_path)}")
                with open(cache_file, 'r', encoding='utf-8') as f:
                    return f.read()
        return None
    
    def _cache_text(self, file_path: str, text: str):
        """Cache OCR result."""
        file_hash = self._get_file_hash(file_path)
        cache_file = self.cache_dir / f"{file_hash}.txt"
        
        with open(cache_file, 'w', encoding='utf-8') as f:
            f.write(text)
        
        self.cache_index[file_hash] = {
            "file_name": os.path.basename(file_path),
            "file_path": str(file_path),
            "cache_file": str(cache_file)
        }
        self._save_cache_index()
    
    def has_text_layer(self, pdf_path: str) -> bool:
        """
        Check if PDF has extractable text layer.
        Returns True if meaningful text is found.
        """
        try:
            doc = fitz.open(pdf_path)
            total_text = ""
            
            for page_num in range(min(3, len(doc))):  # Check first 3 pages
                page = doc[page_num]
                text = page.get_text().strip()
                total_text += text
            
            doc.close()
            
            # If we have more than 50 chars of text, consider it has a text layer
            # Filter out common OCR artifacts
            clean_text = ''.join(c for c in total_text if c.isalnum())
            return len(clean_text) > 50
            
        except Exception as e:
            logger.error(f"Error checking text layer: {e}")
            return False
    
    def extract_text_pymupdf(self, pdf_path: str) -> str:
        """Extract text using PyMuPDF (for PDFs with text layer)."""
        try:
            doc = fitz.open(pdf_path)
            text_parts = []
            
            for page_num, page in enumerate(doc):
                text = page.get_text()
                if text.strip():
                    text_parts.append(f"--- Page {page_num + 1} ---\n{text}")
            
            doc.close()
            return "\n\n".join(text_parts)
            
        except Exception as e:
            logger.error(f"PyMuPDF extraction failed for {pdf_path}: {e}")
            return ""
    
    def ocr_with_dpt2(self, pdf_path: str) -> str:
        """OCR a PDF using Landing AI DPT-2 API. Handles large PDFs by chunking."""
        if not self.client:
            raise RuntimeError("Landing AI client not initialized. Check API key.")
        
        try:
            # Check page count
            doc = fitz.open(pdf_path)
            page_count = len(doc)
            doc.close()
            
            logger.info(f"[DPT-2] Processing: {os.path.basename(pdf_path)} ({page_count} pages)")
            
            # If PDF is small enough, process directly
            if page_count <= 100:
                return self._process_pdf_with_dpt2(pdf_path)
            
            # For large PDFs, split into chunks and process each
            logger.info(f"[DPT-2] Large PDF detected ({page_count} pages), splitting into chunks...")
            return self._process_large_pdf(pdf_path, page_count)
            
        except Exception as e:
            logger.error(f"DPT-2 OCR failed for {pdf_path}: {e}")
            raise
    
    def _process_pdf_with_dpt2(self, pdf_path: str) -> str:
        """Process a single PDF (<=100 pages) with DPT-2."""
        response = self.client.parse(
            document=Path(pdf_path),
            model=self.model
        )
        
        text_parts = []
        if hasattr(response, 'markdown') and response.markdown:
            text_parts.append(response.markdown)
        
        if hasattr(response, 'chunks') and response.chunks:
            for chunk in response.chunks:
                chunk_type = getattr(chunk, 'type', getattr(chunk, 'chunk_type', 'text'))
                chunk_text = getattr(chunk, 'markdown', getattr(chunk, 'text', ''))
                if chunk_text and chunk_type not in ['image', 'figure']:
                    logger.debug(f"  Chunk [{chunk_type}]: {chunk_text[:50]}...")
        
        full_text = "\n\n".join(text_parts)
        logger.info(f"[DPT-2 OK] Extracted {len(full_text)} characters")
        
        return full_text
    
    def _process_large_pdf(self, pdf_path: str, page_count: int) -> str:
        """Split large PDF into chunks and process each with DPT-2."""
        import tempfile
        
        chunk_size = 95  # Slightly under 100 to be safe
        all_text_parts = []
        
        doc = fitz.open(pdf_path)
        
        for start_page in range(0, page_count, chunk_size):
            end_page = min(start_page + chunk_size, page_count)
            
            logger.info(f"  [DPT-2] Processing pages {start_page + 1}-{end_page} of {page_count}...")
            
            # Create a temporary PDF with just this chunk of pages
            chunk_doc = fitz.open()
            chunk_doc.insert_pdf(doc, from_page=start_page, to_page=end_page - 1)
            
            # Save to temp file
            with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as tmp_file:
                chunk_path = tmp_file.name
                chunk_doc.save(chunk_path)
                chunk_doc.close()
            
            try:
                # Process chunk with DPT-2
                chunk_text = self._process_pdf_with_dpt2(chunk_path)
                all_text_parts.append(f"--- Pages {start_page + 1}-{end_page} ---\n{chunk_text}")
            except Exception as e:
                logger.warning(f"  Failed to process pages {start_page + 1}-{end_page}: {e}")
                all_text_parts.append(f"--- Pages {start_page + 1}-{end_page} ---\n[OCR FAILED: {e}]")
            finally:
                # Clean up temp file (Windows may delay release)
                import time
                for _ in range(3):
                    try:
                        os.unlink(chunk_path)
                        break
                    except:
                        time.sleep(0.5)
        
        doc.close()
        
        full_text = "\n\n".join(all_text_parts)
        logger.info(f"[DPT-2 OK] Extracted {len(full_text)} characters from {page_count} pages (chunked)")
        
        return full_text
    
    def extract_text(self, pdf_path: str, force_ocr: bool = True) -> Tuple[str, str]:
        """
        Extract text from PDF using DPT-2 OCR for maximum accuracy.
        
        Args:
            pdf_path: Path to PDF file
            force_ocr: Use DPT-2 for all documents (default True for accuracy)
                      Set to False to use PyMuPDF for digital PDFs (faster but less accurate)
        
        Returns:
            Tuple of (extracted_text, method_used)
        """
        pdf_path = str(pdf_path)
        
        # Check cache first
        cached = self._get_cached_text(pdf_path)
        if cached is not None:
            return cached, "cache"
        
        logger.info(f"[PROCESSING] {os.path.basename(pdf_path)}")
        
        # Use DPT-2 for all documents by default (better accuracy for legal docs)
        # Only fall back to PyMuPDF if explicitly requested AND text layer exists
        if not force_ocr and self.has_text_layer(pdf_path):
            text = self.extract_text_pymupdf(pdf_path)
            if text.strip():
                self._cache_text(pdf_path, text)
                return text, "pymupdf"
        
        # Use DPT-2 for maximum accuracy
        logger.info(f"[DPT-2 OCR] {os.path.basename(pdf_path)} - Using AI OCR for best accuracy")
        
        if self.client:
            try:
                text = self.ocr_with_dpt2(pdf_path)
                if text.strip():
                    self._cache_text(pdf_path, text)
                    return text, "dpt2"
            except Exception as e:
                logger.error(f"DPT-2 OCR failed: {e}")
        else:
            logger.error("No OCR method available - Landing AI client not initialized")
        
        return "", "failed"
    
    def process_batch(
        self,
        pdf_paths: List[str],
        max_workers: int = 2,  # Lower concurrency for API rate limits
        force_ocr: bool = True  # Use DPT-2 for all documents (better accuracy)
    ) -> Dict[str, Tuple[str, str]]:
        """
        Process multiple PDFs using DPT-2 OCR for maximum accuracy.
        
        Note: Using sequential processing for API to avoid rate limits.
        For cached files, parallel access is fine.
        
        Args:
            pdf_paths: List of PDF file paths
            max_workers: Maximum parallel workers (kept low for API)
            force_ocr: Force OCR even if text layer exists
        
        Returns:
            Dict mapping file path to (text, method) tuple
        """
        results = {}
        
        # Separate cached vs non-cached files
        cached_paths = []
        uncached_paths = []
        
        for path in pdf_paths:
            if self._get_cached_text(str(path)) is not None:
                cached_paths.append(path)
            else:
                uncached_paths.append(path)
        
        logger.info(f"Processing {len(pdf_paths)} PDFs: {len(cached_paths)} cached, {len(uncached_paths)} need OCR")
        
        # Process cached files in parallel (fast)
        if cached_paths:
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                future_to_path = {
                    executor.submit(self.extract_text, path, force_ocr): path
                    for path in cached_paths
                }
                
                for future in as_completed(future_to_path):
                    path = future_to_path[future]
                    try:
                        text, method = future.result()
                        results[path] = (text, method)
                    except Exception as e:
                        logger.error(f"[ERROR] {os.path.basename(path)}: {e}")
                        results[path] = ("", "error")
        
        # Process uncached files sequentially (API rate limits)
        for path in uncached_paths:
            try:
                text, method = self.extract_text(path, force_ocr)
                results[path] = (text, method)
                logger.info(f"[DONE] {os.path.basename(path)} ({method})")
            except Exception as e:
                logger.error(f"[ERROR] {os.path.basename(path)}: {e}")
                results[path] = ("", "error")
        
        return results


def get_all_pdfs(folder: str) -> List[str]:
    """Get all PDF files in a folder."""
    folder_path = Path(folder)
    return [str(f) for f in folder_path.glob("*.pdf")]


if __name__ == "__main__":
    # Test OCR processor
    import sys
    
    # Set API key for testing
    api_key = os.getenv("LANDINGAI_API_KEY") or os.getenv("VISION_AGENT_API_KEY")
    
    if not api_key:
        print("Please set LANDINGAI_API_KEY or VISION_AGENT_API_KEY environment variable")
        print("Example: $env:LANDINGAI_API_KEY = 'your-api-key'")
        sys.exit(1)
    
    folder = sys.argv[1] if len(sys.argv) > 1 else "RE_REAL ESTATE AI TOOL"
    pdfs = get_all_pdfs(folder)
    print(f"Found {len(pdfs)} PDFs in {folder}")
    
    processor = OCRProcessor(cache_dir="ocr_cache", api_key=api_key)
    
    # Test with first PDF
    if pdfs:
        print(f"\nTesting with: {pdfs[0]}")
        text, method = processor.extract_text(pdfs[0])
        print(f"Method: {method}")
        print(f"Text length: {len(text)} characters")
        print(f"Preview: {text[:500]}...")
