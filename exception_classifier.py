"""
Exception Classifier Module for Real Estate Title Analysis
Implements the decision table for curative measures based on document type and term status.
"""

import re
import os
from datetime import datetime
from typing import Dict, List, Tuple, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import logging

# Optional: Use OpenAI for advanced classification
try:
    from openai import OpenAI
    OPENAI_AVAILABLE = True
except ImportError:
    OPENAI_AVAILABLE = False

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


class DocumentCategory(Enum):
    """Document categories for exception classification."""
    RESTRICTIVE_COVENANTS = "RESTRICTIVE COVENANTS"
    RIGHT_OF_WAY = "RIGHT OF WAY"
    UTILITY_PIPELINE_TRANSMISSION = "UTILITY/PIPELINE/TRANSMISSION EASEMENTS"
    TIMBER_CONTRACTS = "TIMBER CONTRACTS"
    LEASE_AGREEMENTS = "LEASE AGREEMENTS"
    SALE_OF_LAND = "SALE OF LAND"
    OPTIONS = "OPTIONS"
    MINERAL_RIGHTS = "ALL MINERAL RIGHTS"
    RECIPROCAL_RESIDENTIAL_ACCESS = "RECIPROCAL/RESIDENTIAL ACCESS AGREEMENTS"
    ASSIGNMENT_ASSUMPTION = "ASSIGNMENT & ASSUMPTION"
    FARMLAND_DEVELOPMENT_RIGHTS = "FARMLAND DEVELOPMENT RIGHTS"
    MORTGAGES = "MORTGAGES"
    OTHER = "OTHER DOCUMENTS"


class TermStatus(Enum):
    """Term status for exceptions."""
    EXPIRED = "expired"
    SUBSISTING = "subsisting"
    EXPIRED_WITH_RENEWAL = "expired_with_renewal"
    PERPETUAL = "perpetual"
    ACTIVE = "active"
    UNKNOWN = "unknown"


class PriorityLevel(Enum):
    """Priority levels for exceptions."""
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


@dataclass
class TitleException:
    """Represents a title exception."""
    number: str
    description: str
    recording_info: str = ""
    document_text: str = ""
    
    # Classification results
    category: Optional[DocumentCategory] = None
    term_status: Optional[TermStatus] = None
    curative_measure: str = ""
    priority: Optional[PriorityLevel] = None
    
    # Additional context
    parties: str = ""
    terms_rights: str = ""
    notes: str = ""
    
    # For special cases
    affects_same_property: bool = True
    is_mineral_related: bool = False
    affects_entire_property: bool = True
    
    # Reasoning and transparency (NEW)
    classification_reasoning: str = ""  # Why this category was chosen
    term_status_reasoning: str = ""     # Why this term status was determined
    curative_reasoning: str = ""        # How curative measure was derived
    confidence_score: float = 0.0       # 0-100% confidence in classification
    classification_method: str = ""     # "ai" or "keyword" - which method was used


# =============================================================================
# DECISION TABLE - Exact wording for curative measures
# =============================================================================

DECISION_TABLE = {
    DocumentCategory.RESTRICTIVE_COVENANTS: {
        TermStatus.EXPIRED: "title to remove",
        TermStatus.SUBSISTING: "Cure- The deed should be terminated",
        TermStatus.EXPIRED_WITH_RENEWAL: "Cure- The deed should be terminated or landowner estoppel should be obtained",
        TermStatus.ACTIVE: "Cure- The deed should be terminated",
        TermStatus.PERPETUAL: "Cure- The deed should be terminated",
        TermStatus.UNKNOWN: "Escalate to DESRI Legal for term verification",
    },
    DocumentCategory.RIGHT_OF_WAY: {
        TermStatus.EXPIRED: "title to remove",
        TermStatus.SUBSISTING: "Survey is required to review proximity to project site",
        TermStatus.EXPIRED_WITH_RENEWAL: "Cure- Landowner estoppel should be obtained",
        TermStatus.ACTIVE: "Survey is required to review proximity to project site",
        TermStatus.PERPETUAL: "Survey is required to review proximity to project site",
        TermStatus.UNKNOWN: "Survey is required to review proximity to project site",
    },
    DocumentCategory.UTILITY_PIPELINE_TRANSMISSION: {
        TermStatus.EXPIRED: "title to remove",
        # Note: subsisting has two variants based on property coverage
        TermStatus.SUBSISTING: "Cure-The deed should be terminated",  # entire property
        "subsisting_partial": "Survey is required to review proximity to project site",
        TermStatus.EXPIRED_WITH_RENEWAL: "Cure- Landowner estoppel should be obtained",
        TermStatus.ACTIVE: "Survey is required to review proximity to project site",
        TermStatus.PERPETUAL: "Survey is required to review proximity to project site",
        TermStatus.UNKNOWN: "Survey is required to review proximity to project site",
    },
    DocumentCategory.TIMBER_CONTRACTS: {
        TermStatus.EXPIRED: "title to remove",
        TermStatus.SUBSISTING: "Cure-The deed should be terminated",
        TermStatus.EXPIRED_WITH_RENEWAL: "Cure- The deed should be terminated or landowner estoppel should be obtained",
        TermStatus.ACTIVE: "Cure-The deed should be terminated",
        TermStatus.PERPETUAL: "Cure-The deed should be terminated",
        TermStatus.UNKNOWN: "Escalate to DESRI Legal for term verification",
    },
    DocumentCategory.LEASE_AGREEMENTS: {
        TermStatus.EXPIRED: "title to remove",
        TermStatus.SUBSISTING: "Cure-The deed should be terminated",
        TermStatus.EXPIRED_WITH_RENEWAL: "Cure- The deed should be terminated or landowner estoppel should be obtained",
        TermStatus.ACTIVE: "Cure-The deed should be terminated",
        TermStatus.PERPETUAL: "Cure-The deed should be terminated",
        TermStatus.UNKNOWN: "Escalate to DESRI Legal for term verification",
    },
    DocumentCategory.SALE_OF_LAND: {
        "same_property": "Escalate to DESRI Legal",
        "different_property": "Survey is required to review proximity to project site and confirm it does not affect contiguity of project site",
    },
    DocumentCategory.OPTIONS: {
        "same_property": "Escalate to DESRI Legal",
        "different_property": "Survey is required to review proximity to project site and confirm it does not affect contiguity of project site",
    },
    DocumentCategory.MINERAL_RIGHTS: {
        # All cases
        "all": "This should be recorded in the mineral endorsement",
    },
    DocumentCategory.RECIPROCAL_RESIDENTIAL_ACCESS: {
        # All cases
        "all": "Escalate to DESRI Legal",
    },
    DocumentCategory.ASSIGNMENT_ASSUMPTION: {
        "mineral_related": "This should be recorded in the mineral endorsement",
        "non_mineral": "Escalate to DESRI Legal",
    },
    DocumentCategory.FARMLAND_DEVELOPMENT_RIGHTS: {
        # All cases
        "all": "Suspend active FDRAs and terminate expired FDRAs",
    },
    DocumentCategory.MORTGAGES: {
        # All cases
        "all": "SNDA to be obtained from lender",
    },
    DocumentCategory.OTHER: {
        # All cases
        "all": "Escalate to DESRI Legal",
    },
}

# =============================================================================
# CLASSIFICATION KEYWORDS
# =============================================================================

CATEGORY_KEYWORDS = {
    DocumentCategory.RESTRICTIVE_COVENANTS: [
        "restrictive covenant", "deed restriction", "covenants", "conditions",
        "restrictions", "cc&r", "protective covenant", "building restriction",
        "use restriction", "residential restriction"
    ],
    DocumentCategory.RIGHT_OF_WAY: [
        "right of way", "right-of-way", "row", "roadway", "road easement",
        "access road", "public road", "private road", "ingress", "egress",
        "way of necessity", "passage"
    ],
    DocumentCategory.UTILITY_PIPELINE_TRANSMISSION: [
        "utility easement", "pipeline", "transmission line", "power line",
        "electric", "gas line", "water line", "sewer", "telecommunications",
        "telephone", "cable", "fiber optic", "pole line", "underground",
        "overhead", "substation", "transformer"
    ],
    DocumentCategory.TIMBER_CONTRACTS: [
        "timber", "logging", "timber rights", "timber lease", "cutting rights",
        "forestry", "lumber", "wood", "timber deed", "timber contract"
    ],
    DocumentCategory.LEASE_AGREEMENTS: [
        "lease", "rental", "tenant", "hunting lease", "grazing lease",
        "agricultural lease", "farm lease", "pasture", "grazing rights",
        "hunting rights", "fishing rights", "recreational lease"
    ],
    DocumentCategory.SALE_OF_LAND: [
        "deed", "conveyance", "sale", "purchase", "warranty deed",
        "quitclaim", "grant deed", "bargain and sale", "transfer"
    ],
    DocumentCategory.OPTIONS: [
        "option", "option to purchase", "right of first refusal",
        "rofr", "option agreement", "purchase option"
    ],
    DocumentCategory.MINERAL_RIGHTS: [
        "mineral", "mineral rights", "mineral reservation", "oil and gas",
        "oil", "gas", "subsurface", "mineral deed", "royalty", "mining",
        "mineral lease", "mineral interest", "mineral estate"
    ],
    DocumentCategory.RECIPROCAL_RESIDENTIAL_ACCESS: [
        "reciprocal", "reciprocal easement", "residential access",
        "shared access", "common area", "mutual easement", "cross easement"
    ],
    DocumentCategory.ASSIGNMENT_ASSUMPTION: [
        "assignment", "assumption", "assign", "assume", "transfer of interest"
    ],
    DocumentCategory.FARMLAND_DEVELOPMENT_RIGHTS: [
        "farmland", "fdra", "development rights", "agricultural preservation",
        "farm preservation", "conservation easement", "agricultural easement"
    ],
    DocumentCategory.MORTGAGES: [
        "mortgage", "deed of trust", "lien", "security instrument",
        "note", "loan", "encumbrance", "security interest", "financing"
    ],
}

# Priority assignment rules
PRIORITY_RULES = {
    DocumentCategory.OPTIONS: PriorityLevel.CRITICAL,
    DocumentCategory.SALE_OF_LAND: PriorityLevel.CRITICAL,
    DocumentCategory.RECIPROCAL_RESIDENTIAL_ACCESS: PriorityLevel.HIGH,
    DocumentCategory.MORTGAGES: PriorityLevel.HIGH,
    DocumentCategory.UTILITY_PIPELINE_TRANSMISSION: PriorityLevel.HIGH,
    DocumentCategory.MINERAL_RIGHTS: PriorityLevel.MEDIUM,
    DocumentCategory.LEASE_AGREEMENTS: PriorityLevel.MEDIUM,
    DocumentCategory.RIGHT_OF_WAY: PriorityLevel.MEDIUM,
    DocumentCategory.RESTRICTIVE_COVENANTS: PriorityLevel.LOW,
    DocumentCategory.TIMBER_CONTRACTS: PriorityLevel.LOW,
    DocumentCategory.FARMLAND_DEVELOPMENT_RIGHTS: PriorityLevel.MEDIUM,
    DocumentCategory.ASSIGNMENT_ASSUMPTION: PriorityLevel.MEDIUM,
    DocumentCategory.OTHER: PriorityLevel.MEDIUM,
}


class ExceptionClassifier:
    """
    Classifies title exceptions and determines curative measures.
    Uses OpenAI for intelligent classification (AI-only mode).
    """
    
    def __init__(self, openai_api_key: Optional[str] = None):
        """
        Initialize classifier with OpenAI.
        
        Args:
            openai_api_key: OpenAI API key for classification (required)
        """
        self.openai_api_key = openai_api_key or os.getenv("OPENAI_API_KEY")
        
        if not OPENAI_AVAILABLE:
            raise ImportError("OpenAI package is required. Install with: pip install openai")
        
        if not self.openai_api_key:
            raise ValueError("OpenAI API key is required for AI classification")
        
        self.client = OpenAI(api_key=self.openai_api_key)
        logger.info("AI-only classification initialized with OpenAI")
        
        self.current_year = datetime.now().year
    
    def classify_category(self, exception: TitleException) -> DocumentCategory:
        """
        Classify exception into a document category.
        """
        text = f"{exception.description} {exception.document_text}".lower()
        
        # Score each category based on keyword matches
        scores = {}
        for category, keywords in CATEGORY_KEYWORDS.items():
            score = sum(1 for kw in keywords if kw.lower() in text)
            if score > 0:
                scores[category] = score
        
        if scores:
            # Return highest scoring category
            return max(scores.keys(), key=lambda k: scores[k])
        
        return DocumentCategory.OTHER
    
    def extract_date(self, text: str) -> Optional[int]:
        """
        Extract year from text (recording date, document date, etc.).
        """
        # Look for various date patterns
        patterns = [
            r'recorded\s+(?:\w+\s+\d{1,2},?\s+)?(\d{4})',
            r'dated?\s+(?:\w+\s+\d{1,2},?\s+)?(\d{4})',
            r'(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2},?\s+(\d{4})',
            r'(\d{1,2})[/-](\d{1,2})[/-](\d{4})',
            r'(\d{4})',  # Fallback: any 4-digit year
        ]
        
        for pattern in patterns:
            match = re.search(pattern, text.lower())
            if match:
                year_str = match.group(1) if len(match.groups()) == 1 else match.groups()[-1]
                try:
                    year = int(year_str)
                    if 1800 <= year <= self.current_year:
                        return year
                except ValueError:
                    continue
        
        return None
    
    def determine_term_status(self, exception: Exception, year: Optional[int] = None) -> TermStatus:
        """
        Determine term status based on document type and date.
        
        Rules:
        - Leases/Contracts: pre-1950 expired; 1950-1980 check 30+ yrs; 1980-2000 may be long-term; 2000+ likely active
        - Easements: utility/pipeline assume perpetual; railroad check >100 yrs; access usually perpetual
        - Mineral rights: all perpetual
        - Options: assume 2-5 yrs; <5 yrs old → active
        """
        text = f"{exception.description} {exception.document_text}".lower()
        
        if year is None:
            year = self.extract_date(text)
        
        category = exception.category
        
        # Mineral rights - always perpetual
        if category == DocumentCategory.MINERAL_RIGHTS:
            return TermStatus.PERPETUAL
        
        # Check for explicit expiration/perpetuity language
        if any(w in text for w in ["perpetual", "forever", "in perpetuity", "permanent"]):
            return TermStatus.PERPETUAL
        
        if any(w in text for w in ["expired", "terminated", "cancelled", "released"]):
            return TermStatus.EXPIRED
        
        # Check for renewal language
        has_renewal = any(w in text for w in ["renewal", "renew", "extend", "extension", "option to renew"])
        
        # Easements (utility, pipeline, transmission, right of way)
        if category in [DocumentCategory.UTILITY_PIPELINE_TRANSMISSION, DocumentCategory.RIGHT_OF_WAY]:
            # Generally assume perpetual unless clearly time-limited
            return TermStatus.PERPETUAL
        
        # Options
        if category == DocumentCategory.OPTIONS:
            if year:
                age = self.current_year - year
                if age <= 5:
                    return TermStatus.ACTIVE
                elif age <= 10:
                    return TermStatus.SUBSISTING if has_renewal else TermStatus.EXPIRED_WITH_RENEWAL
                else:
                    return TermStatus.EXPIRED
            return TermStatus.UNKNOWN
        
        # Leases and contracts
        if category in [DocumentCategory.LEASE_AGREEMENTS, DocumentCategory.TIMBER_CONTRACTS]:
            if year:
                if year < 1950:
                    return TermStatus.EXPIRED
                elif year < 1980:
                    age = self.current_year - year
                    if age > 30:
                        return TermStatus.EXPIRED_WITH_RENEWAL if has_renewal else TermStatus.EXPIRED
                    return TermStatus.SUBSISTING
                elif year < 2000:
                    return TermStatus.SUBSISTING  # May be long-term
                else:
                    return TermStatus.ACTIVE
            return TermStatus.UNKNOWN
        
        # Restrictive covenants
        if category == DocumentCategory.RESTRICTIVE_COVENANTS:
            if year:
                age = self.current_year - year
                if age > 50:
                    return TermStatus.EXPIRED_WITH_RENEWAL if has_renewal else TermStatus.EXPIRED
                elif age > 25:
                    return TermStatus.SUBSISTING
                else:
                    return TermStatus.ACTIVE
            return TermStatus.UNKNOWN
        
        # Default
        if year:
            age = self.current_year - year
            if age > 40:
                return TermStatus.EXPIRED
            elif age > 20:
                return TermStatus.SUBSISTING
            else:
                return TermStatus.ACTIVE
        
        return TermStatus.UNKNOWN
    
    def get_curative_measure(self, exception: TitleException) -> str:
        """
        Apply decision table to get exact curative measure wording.
        """
        category = exception.category
        status = exception.term_status
        
        if category not in DECISION_TABLE:
            return "Escalate to DESRI Legal"
        
        table = DECISION_TABLE[category]
        
        # Handle special cases
        if category == DocumentCategory.SALE_OF_LAND:
            return table["same_property"] if exception.affects_same_property else table["different_property"]
        
        if category == DocumentCategory.OPTIONS:
            return table["same_property"] if exception.affects_same_property else table["different_property"]
        
        if category == DocumentCategory.MINERAL_RIGHTS:
            return table["all"]
        
        if category == DocumentCategory.RECIPROCAL_RESIDENTIAL_ACCESS:
            return table["all"]
        
        if category == DocumentCategory.FARMLAND_DEVELOPMENT_RIGHTS:
            return table["all"]
        
        if category == DocumentCategory.MORTGAGES:
            return table["all"]
        
        if category == DocumentCategory.ASSIGNMENT_ASSUMPTION:
            return table["mineral_related"] if exception.is_mineral_related else table["non_mineral"]
        
        if category == DocumentCategory.UTILITY_PIPELINE_TRANSMISSION:
            if status == TermStatus.SUBSISTING and not exception.affects_entire_property:
                return table["subsisting_partial"]
        
        if category == DocumentCategory.OTHER:
            return table["all"]
        
        # Standard lookup
        if status in table:
            return table[status]
        
        # Fallback for unknown status
        return table.get(TermStatus.UNKNOWN, "Escalate to DESRI Legal for review")
    
    def assign_priority(self, exception: TitleException) -> PriorityLevel:
        """
        Assign priority level based on category and status.
        """
        category = exception.category
        
        # Base priority from category
        base_priority = PRIORITY_RULES.get(category, PriorityLevel.MEDIUM)
        
        # Elevate priority for active/subsisting items
        if exception.term_status in [TermStatus.ACTIVE, TermStatus.SUBSISTING]:
            if base_priority == PriorityLevel.LOW:
                return PriorityLevel.MEDIUM
            elif base_priority == PriorityLevel.MEDIUM:
                return PriorityLevel.HIGH
        
        # Lower priority for expired items
        if exception.term_status == TermStatus.EXPIRED:
            if base_priority == PriorityLevel.HIGH:
                return PriorityLevel.MEDIUM
            elif base_priority == PriorityLevel.CRITICAL:
                return PriorityLevel.HIGH
        
        return base_priority
    
    def classify_category_with_reasoning(self, exception: TitleException) -> Tuple[DocumentCategory, str, float]:
        """
        Classify exception into a document category with reasoning.
        Returns: (category, reasoning, confidence_score)
        """
        text = f"{exception.description} {exception.document_text}".lower()
        
        # Score each category based on keyword matches
        scores = {}
        matched_keywords = {}
        for category, keywords in CATEGORY_KEYWORDS.items():
            matches = [kw for kw in keywords if kw.lower() in text]
            score = len(matches)
            if score > 0:
                scores[category] = score
                matched_keywords[category] = matches
        
        if scores:
            # Return highest scoring category
            best_category = max(scores.keys(), key=lambda k: scores[k])
            best_score = scores[best_category]
            total_possible = len(CATEGORY_KEYWORDS[best_category])
            confidence = min(95, (best_score / max(total_possible, 1)) * 100 + 50)  # Base 50% + match ratio
            
            reasoning = f"Keyword match: Found {best_score} matching keywords {matched_keywords[best_category][:3]} for category '{best_category.value}'"
            
            return best_category, reasoning, confidence
        
        return DocumentCategory.OTHER, "No matching keywords found - defaulting to OTHER DOCUMENTS", 30.0
    
    def determine_term_status_with_reasoning(self, exception: TitleException) -> Tuple[TermStatus, str]:
        """
        Determine term status with reasoning.
        Returns: (term_status, reasoning)
        """
        text = f"{exception.description} {exception.document_text}".lower()
        category = exception.category
        year = self.extract_date(text)
        
        reasoning_parts = []
        
        # Mineral rights - always perpetual
        if category == DocumentCategory.MINERAL_RIGHTS:
            return TermStatus.PERPETUAL, "Mineral rights are always perpetual by law"
        
        # Check for explicit language
        if any(w in text for w in ["perpetual", "forever", "in perpetuity", "permanent"]):
            return TermStatus.PERPETUAL, "Document contains explicit perpetual language ('perpetual', 'forever', or 'in perpetuity')"
        
        if any(w in text for w in ["expired", "terminated", "cancelled", "released"]):
            return TermStatus.EXPIRED, "Document contains explicit expiration language ('expired', 'terminated', or 'released')"
        
        has_renewal = any(w in text for w in ["renewal", "renew", "extend", "extension", "option to renew"])
        
        # Easements
        if category in [DocumentCategory.UTILITY_PIPELINE_TRANSMISSION, DocumentCategory.RIGHT_OF_WAY]:
            return TermStatus.PERPETUAL, f"Utility/Right-of-Way easements are typically perpetual unless explicitly time-limited"
        
        # Date-based analysis
        if year:
            age = self.current_year - year
            reasoning_parts.append(f"Document dated {year} ({age} years old)")
            
            # Options
            if category == DocumentCategory.OPTIONS:
                if age <= 5:
                    return TermStatus.ACTIVE, f"{'; '.join(reasoning_parts)}. Options <5 years old are typically active."
                elif age <= 10:
                    status = TermStatus.SUBSISTING if has_renewal else TermStatus.EXPIRED_WITH_RENEWAL
                    return status, f"{'; '.join(reasoning_parts)}. Options 5-10 years old - status depends on renewal provisions."
                else:
                    return TermStatus.EXPIRED, f"{'; '.join(reasoning_parts)}. Options >10 years old are typically expired."
            
            # Leases and contracts
            if category in [DocumentCategory.LEASE_AGREEMENTS, DocumentCategory.TIMBER_CONTRACTS]:
                if year < 1950:
                    return TermStatus.EXPIRED, f"{'; '.join(reasoning_parts)}. Pre-1950 leases/contracts are presumed expired."
                elif year < 1980:
                    if age > 30:
                        status = TermStatus.EXPIRED_WITH_RENEWAL if has_renewal else TermStatus.EXPIRED
                        return status, f"{'; '.join(reasoning_parts)}. 1950-1980 documents >30 years old are likely expired."
                    return TermStatus.SUBSISTING, f"{'; '.join(reasoning_parts)}. 1950-1980 documents may still be active."
                elif year < 2000:
                    return TermStatus.SUBSISTING, f"{'; '.join(reasoning_parts)}. 1980-2000 documents may be long-term agreements."
                else:
                    return TermStatus.ACTIVE, f"{'; '.join(reasoning_parts)}. Post-2000 documents are likely still active."
            
            # Restrictive covenants
            if category == DocumentCategory.RESTRICTIVE_COVENANTS:
                if age > 50:
                    status = TermStatus.EXPIRED_WITH_RENEWAL if has_renewal else TermStatus.EXPIRED
                    return status, f"{'; '.join(reasoning_parts)}. Covenants >50 years old are typically expired in Texas."
                elif age > 25:
                    return TermStatus.SUBSISTING, f"{'; '.join(reasoning_parts)}. Covenants 25-50 years old may still be enforceable."
                else:
                    return TermStatus.ACTIVE, f"{'; '.join(reasoning_parts)}. Covenants <25 years old are typically active."
            
            # Default date-based
            if age > 40:
                return TermStatus.EXPIRED, f"{'; '.join(reasoning_parts)}. Documents >40 years old are presumed expired without specific evidence."
            elif age > 20:
                return TermStatus.SUBSISTING, f"{'; '.join(reasoning_parts)}. Documents 20-40 years old may still be active."
            else:
                return TermStatus.ACTIVE, f"{'; '.join(reasoning_parts)}. Documents <20 years old are likely active."
        
        return TermStatus.UNKNOWN, "Unable to determine term status - no date found and no explicit language"
    
    def classify_exception(self, exception: TitleException, document_text: str = "") -> TitleException:
        """
        Classify exception using OpenAI as a legal expert with full reasoning.
        This is the ONLY classification method - AI-powered analysis.
        """
        exception.classification_method = "ai"
        doc_text = document_text or exception.document_text
        
        try:
            # Use more document text for better analysis
            doc_excerpt = doc_text[:4000] if doc_text else 'Not available'
            
            prompt = f"""You are an expert real estate title attorney analyzing title exceptions for a solar energy land acquisition project.

ANALYZE THIS TITLE EXCEPTION:
================================
Exception #{exception.number}
Description: {exception.description}
Recording Info: {exception.recording_info}

FULL DOCUMENT TEXT:
{doc_excerpt}

CLASSIFICATION TASK:
===================
1. CATEGORY - Classify into ONE of these categories:
   - RESTRICTIVE COVENANTS (deed restrictions, CC&Rs, use restrictions)
   - RIGHT OF WAY (road easements, access roads, railway rights)
   - UTILITY/PIPELINE/TRANSMISSION EASEMENTS (power lines, pipelines, telecom)
   - TIMBER CONTRACTS (logging rights, forestry agreements)
   - LEASE AGREEMENTS (hunting, grazing, agricultural, pasture leases)
   - SALE OF LAND (deeds, conveyances, land transfers)
   - OPTIONS (purchase options, ROFR)
   - ALL MINERAL RIGHTS (oil, gas, mineral reservations)
   - RECIPROCAL/RESIDENTIAL ACCESS AGREEMENTS (shared access, cross-easements)
   - ASSIGNMENT & ASSUMPTION (assignment of rights/obligations)
   - FARMLAND DEVELOPMENT RIGHTS (agricultural preservation)
   - MORTGAGES (liens, deeds of trust)
   - OTHER DOCUMENTS (if none of the above fit)

2. TERM STATUS - Based on document date, language, and legal analysis:
   - expired: Document term has ended based on date/language
   - subsisting: Currently active/enforceable
   - expired_with_renewal: Expired but has renewal provisions
   - perpetual: No expiration (easements, mineral rights typically)
   - active: Recently created (<10 years), clearly active
   - unknown: Cannot determine from available information

3. PROVIDE DETAILED REASONING for your classification and confidence level.

CONFIDENCE SCORING GUIDELINES:
- 95-100%: Full document text available, clear document type, explicit language
- 85-94%: Good document text, clear category, some inference needed
- 70-84%: Limited text, category inferred from description, moderate uncertainty
- 50-69%: Minimal text, ambiguous category, significant uncertainty  
- Below 50%: Guessing based on limited information

RESPOND IN JSON FORMAT:
{{
    "category": "CATEGORY_NAME",
    "category_reasoning": "Detailed explanation of why this category was chosen based on document language and legal analysis",
    "confidence_score": <number 50-100 based on guidelines above - VARY THIS based on available evidence>,
    "term_status": "status",
    "term_status_reasoning": "Explanation of how term status was determined (date analysis, explicit language, legal presumptions)",
    "affects_same_property": true/false,
    "is_mineral_related": true/false,
    "affects_entire_property": true/false,
    "parties": "Names of all parties involved",
    "terms_rights": "Key terms, rights, and obligations identified",
    "legal_concerns": "Any specific legal concerns or issues identified",
    "recommended_action": "Specific recommended action beyond standard curative"
}}"""

            response = self.client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a real estate title analyst expert. Analyze title exceptions and classify them accurately."},
                    {"role": "user", "content": prompt}
                ],
                response_format={"type": "json_object"},
                temperature=0.1
            )
            
            import json
            result = json.loads(response.choices[0].message.content)
            
            # Map category string to enum
            category_map = {
                "RESTRICTIVE COVENANTS": DocumentCategory.RESTRICTIVE_COVENANTS,
                "RIGHT OF WAY": DocumentCategory.RIGHT_OF_WAY,
                "UTILITY/PIPELINE/TRANSMISSION EASEMENTS": DocumentCategory.UTILITY_PIPELINE_TRANSMISSION,
                "TIMBER CONTRACTS": DocumentCategory.TIMBER_CONTRACTS,
                "LEASE AGREEMENTS": DocumentCategory.LEASE_AGREEMENTS,
                "SALE OF LAND": DocumentCategory.SALE_OF_LAND,
                "OPTIONS": DocumentCategory.OPTIONS,
                "ALL MINERAL RIGHTS": DocumentCategory.MINERAL_RIGHTS,
                "RECIPROCAL/RESIDENTIAL ACCESS AGREEMENTS": DocumentCategory.RECIPROCAL_RESIDENTIAL_ACCESS,
                "ASSIGNMENT & ASSUMPTION": DocumentCategory.ASSIGNMENT_ASSUMPTION,
                "FARMLAND DEVELOPMENT RIGHTS": DocumentCategory.FARMLAND_DEVELOPMENT_RIGHTS,
                "MORTGAGES": DocumentCategory.MORTGAGES,
                "OTHER DOCUMENTS": DocumentCategory.OTHER,
            }
            
            status_map = {
                "expired": TermStatus.EXPIRED,
                "subsisting": TermStatus.SUBSISTING,
                "expired_with_renewal": TermStatus.EXPIRED_WITH_RENEWAL,
                "perpetual": TermStatus.PERPETUAL,
                "active": TermStatus.ACTIVE,
                "unknown": TermStatus.UNKNOWN,
            }
            
            exception.category = category_map.get(result.get("category", "OTHER DOCUMENTS"), DocumentCategory.OTHER)
            exception.term_status = status_map.get(result.get("term_status", "unknown"), TermStatus.UNKNOWN)
            exception.affects_same_property = result.get("affects_same_property", True)
            exception.is_mineral_related = result.get("is_mineral_related", False)
            exception.affects_entire_property = result.get("affects_entire_property", True)
            exception.parties = result.get("parties", "")
            exception.terms_rights = result.get("terms_rights", "")
            
            # Extract reasoning fields (NEW)
            exception.classification_reasoning = result.get("category_reasoning", "")
            exception.term_status_reasoning = result.get("term_status_reasoning", "")
            exception.confidence_score = float(result.get("confidence_score", 80))
            
            # Combine notes with legal concerns and recommendations
            notes_parts = []
            if result.get("notes"):
                notes_parts.append(result.get("notes"))
            if result.get("legal_concerns"):
                notes_parts.append(f"Legal Concerns: {result.get('legal_concerns')}")
            if result.get("recommended_action"):
                notes_parts.append(f"Recommended: {result.get('recommended_action')}")
            exception.notes = " | ".join(notes_parts) if notes_parts else ""
            
            # Apply decision table
            exception.curative_measure = self.get_curative_measure(exception)
            exception.curative_reasoning = f"Decision Table: Category='{exception.category.value}' + Status='{exception.term_status.value}' → Curative applied per DESRI rules"
            exception.priority = self.assign_priority(exception)
            
            logger.info(f"AI classified #{exception.number}: {exception.category.value} ({exception.confidence_score:.0f}% confidence)")
            
            return exception
            
        except Exception as e:
            logger.error(f"AI classification failed for exception #{exception.number}: {e}")
            # Set defaults so we don't fail completely
            exception.category = DocumentCategory.OTHER
            exception.term_status = TermStatus.UNKNOWN
            exception.classification_reasoning = f"AI classification failed: {str(e)}"
            exception.confidence_score = 0.0
            exception.curative_measure = "Escalate to DESRI Legal - AI classification failed"
            exception.priority = PriorityLevel.HIGH
            return exception
    
    def classify_batch(self, exceptions: List[TitleException]) -> List[TitleException]:
        """
        Classify multiple exceptions using AI.
        """
        classified = []
        for exc in exceptions:
            classified.append(self.classify_exception(exc, exc.document_text))
        return classified


if __name__ == "__main__":
    # Test classifier with AI
    import os
    os.environ["OPENAI_API_KEY"] = os.getenv("OPENAI_API_KEY", "")
    
    if not os.environ["OPENAI_API_KEY"]:
        print("ERROR: OPENAI_API_KEY environment variable is required")
        exit(1)
    
    classifier = ExceptionClassifier()
    
    test_exceptions = [
        TitleException(
            number="1",
            description="Mineral rights reserved to John Doe in deed recorded in Book 123, Page 456",
            recording_info="Book 123, Page 456"
        ),
        TitleException(
            number="2", 
            description="Right of way for power lines granted to Duke Energy, recorded 1985",
            recording_info="Book 789, Page 012"
        ),
        TitleException(
            number="3",
            description="Hunting lease to James Smith dated January 15, 2020",
            recording_info="Instrument #2020-12345"
        ),
    ]
    
    for exc in test_exceptions:
        classified = classifier.classify_exception(exc)
        print(f"\nException #{classified.number}:")
        print(f"  Category: {classified.category.value}")
        print(f"  Status: {classified.term_status.value}")
        print(f"  Confidence: {classified.confidence_score:.0f}%")
        print(f"  Reasoning: {classified.classification_reasoning[:80]}...")
        print(f"  Curative: {classified.curative_measure}")
        print(f"  Priority: {classified.priority.value}")


