"""
Report Generator Module for Real Estate Title Analysis
Generates markdown/RTF reports and CSV/Excel outputs.
"""

import os
import csv
from datetime import datetime
from typing import List, Dict, Optional
from pathlib import Path
import logging

from exception_classifier import TitleException, DocumentCategory, TermStatus, PriorityLevel

# Excel support
try:
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    from openpyxl.utils import get_column_letter
    OPENPYXL_AVAILABLE = True
except ImportError:
    OPENPYXL_AVAILABLE = False

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


class ReportGenerator:
    """
    Generates analysis reports in multiple formats.
    """
    
    def __init__(
        self,
        output_dir: str = "reports",
        property_name: str = "",
        property_owner: str = "",
        commitment_date: str = ""
    ):
        """
        Initialize report generator.
        
        Args:
            output_dir: Directory for output files
            property_name: Name/description of the property
            property_owner: Current/proposed owner
            commitment_date: Date of title commitment
        """
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(exist_ok=True)
        
        self.property_name = property_name
        self.property_owner = property_owner
        self.commitment_date = commitment_date or datetime.now().strftime("%Y-%m-%d")
        self.generation_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    def _priority_sort_key(self, exc: TitleException) -> int:
        """Sort key for priority ordering."""
        order = {
            PriorityLevel.CRITICAL: 0,
            PriorityLevel.HIGH: 1,
            PriorityLevel.MEDIUM: 2,
            PriorityLevel.LOW: 3,
        }
        return order.get(exc.priority, 4)
    
    def generate_executive_summary(self, exceptions: List[TitleException]) -> str:
        """Generate executive summary section."""
        total = len(exceptions)
        
        # Count by priority
        critical = sum(1 for e in exceptions if e.priority == PriorityLevel.CRITICAL)
        high = sum(1 for e in exceptions if e.priority == PriorityLevel.HIGH)
        medium = sum(1 for e in exceptions if e.priority == PriorityLevel.MEDIUM)
        low = sum(1 for e in exceptions if e.priority == PriorityLevel.LOW)
        
        # Count by category
        category_counts = {}
        for exc in exceptions:
            cat = exc.category.value if exc.category else "Unknown"
            category_counts[cat] = category_counts.get(cat, 0) + 1
        
        # Count by status
        status_counts = {}
        for exc in exceptions:
            status = exc.term_status.value if exc.term_status else "unknown"
            status_counts[status] = status_counts.get(status, 0) + 1
        
        # Identify critical issues
        critical_issues = [e for e in exceptions if e.priority == PriorityLevel.CRITICAL]
        
        summary = f"""## Executive Summary

### Property Information
- **Property:** {self.property_name or 'Not specified'}
- **Owner:** {self.property_owner or 'Not specified'}
- **Commitment Date:** {self.commitment_date}
- **Analysis Date:** {self.generation_date}

### Exception Overview
- **Total Exceptions:** {total}
- **Critical:** {critical}
- **High:** {high}
- **Medium:** {medium}
- **Low:** {low}

### Distribution by Category
"""
        for cat, count in sorted(category_counts.items(), key=lambda x: -x[1]):
            summary += f"- {cat}: {count}\n"
        
        summary += "\n### Distribution by Term Status\n"
        for status, count in sorted(status_counts.items(), key=lambda x: -x[1]):
            summary += f"- {status}: {count}\n"
        
        if critical_issues:
            summary += "\n### Critical Issues Requiring Immediate Attention\n"
            for issue in critical_issues:
                summary += f"- **Exception #{issue.number}:** {issue.description[:100]}...\n"
                summary += f"  - Curative: {issue.curative_measure}\n"
        
        return summary
    
    def generate_detailed_analysis(self, exceptions: List[TitleException]) -> str:
        """Generate detailed exception analysis section."""
        # Sort by priority
        sorted_exceptions = sorted(exceptions, key=self._priority_sort_key)
        
        analysis = "## Detailed Exception Analysis\n\n"
        
        for exc in sorted_exceptions:
            priority_emoji = {
                PriorityLevel.CRITICAL: "🔴",
                PriorityLevel.HIGH: "🟠",
                PriorityLevel.MEDIUM: "🟡",
                PriorityLevel.LOW: "🟢",
            }.get(exc.priority, "⚪")
            
            analysis += f"### Exception #{exc.number} {priority_emoji}\n\n"
            analysis += f"**Priority:** {exc.priority.value if exc.priority else 'Unknown'}\n\n"
            analysis += f"**Category:** {exc.category.value if exc.category else 'Unknown'}\n\n"
            analysis += f"**Recording Info:** {exc.recording_info or 'Not available'}\n\n"
            analysis += f"**Description:**\n> {exc.description}\n\n"
            analysis += f"**Term Status:** {exc.term_status.value if exc.term_status else 'Unknown'}\n\n"
            analysis += f"**Curative Measure Required:**\n> {exc.curative_measure}\n\n"
            
            if exc.parties:
                analysis += f"**Parties:** {exc.parties}\n\n"
            if exc.terms_rights:
                analysis += f"**Terms/Rights:** {exc.terms_rights}\n\n"
            if exc.notes:
                analysis += f"**Notes:** {exc.notes}\n\n"
            
            analysis += "---\n\n"
        
        return analysis
    
    def generate_action_plan(self, exceptions: List[TitleException]) -> str:
        """Generate priority action plan section."""
        plan = "## Priority Action Plan\n\n"
        
        # Group by curative measure type
        groups = {
            "title_remove": [],
            "escalate_legal": [],
            "survey_required": [],
            "deed_terminate": [],
            "snda": [],
            "mineral": [],
            "fdra": [],
            "estoppel": [],
            "other": [],
        }
        
        for exc in exceptions:
            measure = exc.curative_measure.lower()
            if "title to remove" in measure:
                groups["title_remove"].append(exc)
            elif "escalate to desri legal" in measure:
                groups["escalate_legal"].append(exc)
            elif "survey is required" in measure:
                groups["survey_required"].append(exc)
            elif "deed should be terminated" in measure:
                groups["deed_terminate"].append(exc)
            elif "snda" in measure:
                groups["snda"].append(exc)
            elif "mineral endorsement" in measure:
                groups["mineral"].append(exc)
            elif "fdra" in measure.lower() or "farmland" in measure.lower():
                groups["fdra"].append(exc)
            elif "estoppel" in measure:
                groups["estoppel"].append(exc)
            else:
                groups["other"].append(exc)
        
        # Action items
        action_num = 1
        
        if groups["escalate_legal"]:
            plan += f"### Action {action_num}: Escalate to DESRI Legal\n"
            plan += f"**Exceptions:** {', '.join(['#' + e.number for e in groups['escalate_legal']])}\n"
            plan += "**Action:** Immediately escalate these exceptions to DESRI Legal for review and guidance.\n\n"
            action_num += 1
        
        if groups["snda"]:
            plan += f"### Action {action_num}: Obtain SNDAs from Lenders\n"
            plan += f"**Exceptions:** {', '.join(['#' + e.number for e in groups['snda']])}\n"
            plan += "**Action:** Contact lenders to negotiate and obtain Subordination, Non-Disturbance, and Attornment Agreements.\n\n"
            action_num += 1
        
        if groups["survey_required"]:
            plan += f"### Action {action_num}: Order Survey Review\n"
            plan += f"**Exceptions:** {', '.join(['#' + e.number for e in groups['survey_required']])}\n"
            plan += "**Action:** Order survey to review proximity of these items to the project site.\n\n"
            action_num += 1
        
        if groups["deed_terminate"]:
            plan += f"### Action {action_num}: Terminate/Obtain Releases\n"
            plan += f"**Exceptions:** {', '.join(['#' + e.number for e in groups['deed_terminate']])}\n"
            plan += "**Action:** Work with property owner to terminate these deeds/agreements or obtain releases.\n\n"
            action_num += 1
        
        if groups["estoppel"]:
            plan += f"### Action {action_num}: Obtain Landowner Estoppels\n"
            plan += f"**Exceptions:** {', '.join(['#' + e.number for e in groups['estoppel']])}\n"
            plan += "**Action:** Obtain estoppel certificates from relevant landowners confirming expiration/non-interference.\n\n"
            action_num += 1
        
        if groups["mineral"]:
            plan += f"### Action {action_num}: Update Mineral Endorsement\n"
            plan += f"**Exceptions:** {', '.join(['#' + e.number for e in groups['mineral']])}\n"
            plan += "**Action:** Ensure all mineral reservations are properly recorded in the mineral endorsement.\n\n"
            action_num += 1
        
        if groups["fdra"]:
            plan += f"### Action {action_num}: Address Farmland Development Rights\n"
            plan += f"**Exceptions:** {', '.join(['#' + e.number for e in groups['fdra']])}\n"
            plan += "**Action:** Suspend active FDRAs and terminate expired FDRAs per standard procedure.\n\n"
            action_num += 1
        
        if groups["title_remove"]:
            plan += f"### Action {action_num}: Request Title Company Removal\n"
            plan += f"**Exceptions:** {', '.join(['#' + e.number for e in groups['title_remove']])}\n"
            plan += "**Action:** Request title company remove these expired items from Schedule B.\n\n"
            action_num += 1
        
        return plan
    
    def generate_analysis_summary(self, exceptions: List[TitleException]) -> str:
        """Generate analysis summary section."""
        summary = "## Analysis Summary\n\n"
        
        # Statistics
        total = len(exceptions)
        
        # By outcome
        removable = sum(1 for e in exceptions if "title to remove" in e.curative_measure.lower())
        legal = sum(1 for e in exceptions if "escalate" in e.curative_measure.lower())
        actionable = total - removable - legal
        
        summary += "### Outcome Summary\n"
        summary += f"- **Items for Title Removal:** {removable} ({100*removable/total:.1f}%)\n" if total > 0 else "- **Items for Title Removal:** 0\n"
        summary += f"- **Items Requiring Legal Escalation:** {legal} ({100*legal/total:.1f}%)\n" if total > 0 else "- **Items Requiring Legal Escalation:** 0\n"
        summary += f"- **Items with Standard Curatives:** {actionable} ({100*actionable/total:.1f}%)\n" if total > 0 else "- **Items with Standard Curatives:** 0\n"
        
        summary += "\n### Risk Assessment\n"
        
        critical = sum(1 for e in exceptions if e.priority == PriorityLevel.CRITICAL)
        high = sum(1 for e in exceptions if e.priority == PriorityLevel.HIGH)
        
        if critical > 0:
            summary += f"⚠️ **{critical} CRITICAL items** require immediate attention before closing.\n"
        if high > 0:
            summary += f"⚠️ **{high} HIGH priority items** should be addressed promptly.\n"
        if critical == 0 and high == 0:
            summary += "✅ No critical or high-priority items identified.\n"
        
        summary += "\n### Recommendations\n"
        summary += "1. Address CRITICAL and HIGH priority items first\n"
        summary += "2. Coordinate with survey team for items requiring proximity review\n"
        summary += "3. Engage title company for removal of expired items\n"
        summary += "4. Track all curative actions through to completion\n"
        
        return summary
    
    def generate_markdown_report(self, exceptions: List[TitleException], filename: str = "exception_report.md") -> str:
        """
        Generate complete markdown report.
        """
        report = f"""# Title Exception Analysis Report

**Generated:** {self.generation_date}

---

{self.generate_executive_summary(exceptions)}

---

{self.generate_detailed_analysis(exceptions)}

---

{self.generate_action_plan(exceptions)}

---

{self.generate_analysis_summary(exceptions)}

---

*Report generated by Real Estate Title Analysis Tool*
"""
        
        output_path = self.output_dir / filename
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(report)
        
        logger.info(f"Markdown report saved to: {output_path}")
        return str(output_path)
    
    def generate_rtf_report(self, exceptions: List[TitleException], filename: str = "exception_report.rtf") -> str:
        """
        Generate RTF report (basic RTF format).
        """
        # Convert markdown to basic RTF
        md_content = self.generate_markdown_report(exceptions, "temp.md")
        
        with open(md_content, 'r', encoding='utf-8') as f:
            md_text = f.read()
        
        # Basic RTF conversion
        rtf_content = r"{\rtf1\ansi\deff0"
        rtf_content += r"{\fonttbl{\f0 Arial;}}"
        rtf_content += r"{\colortbl;\red0\green0\blue0;\red255\green0\blue0;\red255\green165\blue0;\red0\green128\blue0;}"
        rtf_content += r"\f0\fs22 "
        
        # Process markdown to RTF
        lines = md_text.split('\n')
        for line in lines:
            # Headers
            if line.startswith('# '):
                rtf_content += r"\par\b\fs32 " + line[2:] + r"\b0\fs22\par "
            elif line.startswith('## '):
                rtf_content += r"\par\b\fs28 " + line[3:] + r"\b0\fs22\par "
            elif line.startswith('### '):
                rtf_content += r"\par\b\fs24 " + line[4:] + r"\b0\fs22\par "
            elif line.startswith('- '):
                rtf_content += r"\par  \bullet  " + line[2:] + r"\par "
            elif line.startswith('> '):
                rtf_content += r"\par\i " + line[2:] + r"\i0\par "
            elif line.strip() == '---':
                rtf_content += r"\par\line "
            elif line.strip():
                # Handle bold markers
                processed = line.replace('**', r'\b ').replace('**', r'\b0 ')
                rtf_content += r"\par " + processed + r"\par "
        
        rtf_content += "}"
        
        output_path = self.output_dir / filename
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(rtf_content)
        
        # Clean up temp file
        temp_path = self.output_dir / "temp.md"
        if temp_path.exists():
            temp_path.unlink()
        
        logger.info(f"RTF report saved to: {output_path}")
        return str(output_path)
    
    def generate_csv(self, exceptions: List[TitleException], filename: str = "exception_analysis.csv") -> str:
        """
        Generate CSV output with required columns including reasoning.
        """
        headers = [
            "Exception Number",
            "Document Type",
            "Recording Info",
            "Issue Category",
            "Detailed Description (Parties/Terms/Rights)",
            "Term Status",
            "Curative Measure Required",
            "Priority Level",
            "Classification Method",
            "Confidence Score",
            "Classification Reasoning",
            "Term Status Reasoning",
            "Curative Reasoning",
            "Notes"
        ]
        
        output_path = self.output_dir / filename
        
        with open(output_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            
            for exc in exceptions:
                # Build detailed description
                detailed = exc.description
                if exc.parties:
                    detailed += f" | Parties: {exc.parties}"
                if exc.terms_rights:
                    detailed += f" | Terms/Rights: {exc.terms_rights}"
                
                row = [
                    exc.number,
                    exc.category.value if exc.category else "Unknown",
                    exc.recording_info,
                    exc.category.value if exc.category else "Unknown",
                    detailed,
                    exc.term_status.value if exc.term_status else "Unknown",
                    exc.curative_measure,
                    exc.priority.value if exc.priority else "Unknown",
                    getattr(exc, 'classification_method', 'keyword'),
                    f"{getattr(exc, 'confidence_score', 0):.0f}%",
                    getattr(exc, 'classification_reasoning', ''),
                    getattr(exc, 'term_status_reasoning', ''),
                    getattr(exc, 'curative_reasoning', ''),
                    exc.notes
                ]
                writer.writerow(row)
        
        logger.info(f"CSV saved to: {output_path}")
        return str(output_path)
    
    def generate_excel(self, exceptions: List[TitleException], filename: str = "exception_analysis.xlsx") -> str:
        """
        Generate Excel output with formatting.
        """
        if not OPENPYXL_AVAILABLE:
            logger.warning("openpyxl not available, generating CSV instead")
            return self.generate_csv(exceptions, filename.replace('.xlsx', '.csv'))
        
        wb = Workbook()
        ws = wb.active
        ws.title = "Exception Analysis"
        
        # Styles
        header_font = Font(bold=True, color="FFFFFF")
        header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
        
        priority_fills = {
            "CRITICAL": PatternFill(start_color="FF0000", end_color="FF0000", fill_type="solid"),
            "HIGH": PatternFill(start_color="FFA500", end_color="FFA500", fill_type="solid"),
            "MEDIUM": PatternFill(start_color="FFFF00", end_color="FFFF00", fill_type="solid"),
            "LOW": PatternFill(start_color="90EE90", end_color="90EE90", fill_type="solid"),
        }
        
        thin_border = Border(
            left=Side(style='thin'),
            right=Side(style='thin'),
            top=Side(style='thin'),
            bottom=Side(style='thin')
        )
        
        # Headers
        headers = [
            "Exception #",
            "Document Type",
            "Recording Info",
            "Description",
            "Term Status",
            "Curative Measure",
            "Priority",
            "Confidence",
            "Classification Reasoning",
            "Term Status Reasoning",
            "Notes"
        ]
        
        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
            cell.border = thin_border
        
        # Data rows
        for row_num, exc in enumerate(exceptions, 2):
            detailed = exc.description[:300]  # Limit for Excel readability
            if exc.parties:
                detailed += f"\nParties: {exc.parties}"
            if exc.terms_rights:
                detailed += f"\nTerms/Rights: {exc.terms_rights}"
            
            data = [
                exc.number,
                exc.category.value if exc.category else "Unknown",
                exc.recording_info,
                detailed,
                exc.term_status.value if exc.term_status else "Unknown",
                exc.curative_measure,
                exc.priority.value if exc.priority else "Unknown",
                f"{getattr(exc, 'confidence_score', 0):.0f}%",
                getattr(exc, 'classification_reasoning', ''),
                getattr(exc, 'term_status_reasoning', ''),
                exc.notes
            ]
            
            for col, value in enumerate(data, 1):
                cell = ws.cell(row=row_num, column=col, value=value)
                cell.alignment = Alignment(vertical='top', wrap_text=True)
                cell.border = thin_border
                
                # Color priority column
                if col == 7:  # Priority column
                    priority = exc.priority.value if exc.priority else "Unknown"
                    if priority in priority_fills:
                        cell.fill = priority_fills[priority]
                        if priority in ["CRITICAL", "HIGH"]:
                            cell.font = Font(color="FFFFFF", bold=True)
                
                # Color confidence column
                if col == 8:  # Confidence column
                    conf = getattr(exc, 'confidence_score', 0)
                    if conf >= 80:
                        cell.fill = PatternFill(start_color="90EE90", end_color="90EE90", fill_type="solid")
                    elif conf >= 60:
                        cell.fill = PatternFill(start_color="FFFF00", end_color="FFFF00", fill_type="solid")
                    else:
                        cell.fill = PatternFill(start_color="FFA500", end_color="FFA500", fill_type="solid")
        
        # Adjust column widths
        column_widths = [12, 30, 20, 40, 12, 35, 10, 10, 45, 45, 30]
        for col, width in enumerate(column_widths, 1):
            ws.column_dimensions[get_column_letter(col)].width = width
        
        # Freeze header row
        ws.freeze_panes = 'A2'
        
        # Add summary sheet
        ws_summary = wb.create_sheet("Summary")
        ws_summary['A1'] = "Title Exception Analysis Summary"
        ws_summary['A1'].font = Font(bold=True, size=14)
        
        ws_summary['A3'] = "Property:"
        ws_summary['B3'] = self.property_name or "Not specified"
        ws_summary['A4'] = "Owner:"
        ws_summary['B4'] = self.property_owner or "Not specified"
        ws_summary['A5'] = "Commitment Date:"
        ws_summary['B5'] = self.commitment_date
        ws_summary['A6'] = "Analysis Date:"
        ws_summary['B6'] = self.generation_date
        
        ws_summary['A8'] = "Total Exceptions:"
        ws_summary['B8'] = len(exceptions)
        ws_summary['A9'] = "Critical:"
        ws_summary['B9'] = sum(1 for e in exceptions if e.priority == PriorityLevel.CRITICAL)
        ws_summary['A10'] = "High:"
        ws_summary['B10'] = sum(1 for e in exceptions if e.priority == PriorityLevel.HIGH)
        ws_summary['A11'] = "Medium:"
        ws_summary['B11'] = sum(1 for e in exceptions if e.priority == PriorityLevel.MEDIUM)
        ws_summary['A12'] = "Low:"
        ws_summary['B12'] = sum(1 for e in exceptions if e.priority == PriorityLevel.LOW)
        
        output_path = self.output_dir / filename
        wb.save(output_path)
        
        logger.info(f"Excel report saved to: {output_path}")
        return str(output_path)
    
    def generate_json(self, exceptions: List[TitleException], filename: str = "analysis_results.json") -> str:
        """
        Generate JSON output with all analysis data.
        """
        import json
        
        data = {
            "metadata": {
                "property_name": self.property_name,
                "property_owner": self.property_owner,
                "commitment_date": self.commitment_date,
                "generation_date": self.generation_date,
                "total_exceptions": len(exceptions)
            },
            "exceptions": []
        }
        
        for exc in exceptions:
            exc_data = {
                "number": exc.number,
                "description": exc.description,
                "recording_info": exc.recording_info,
                "category": exc.category.value if exc.category else "Unknown",
                "term_status": exc.term_status.value if exc.term_status else "Unknown",
                "curative_measure": exc.curative_measure,
                "priority": exc.priority.value if exc.priority else "Unknown",
                "parties": exc.parties,
                "terms_rights": exc.terms_rights,
                "notes": exc.notes,
                "confidence_score": getattr(exc, 'confidence_score', 0),
                "classification_method": getattr(exc, 'classification_method', 'keyword'),
                "classification_reasoning": getattr(exc, 'classification_reasoning', ''),
                "term_status_reasoning": getattr(exc, 'term_status_reasoning', ''),
                "curative_reasoning": getattr(exc, 'curative_reasoning', '')
            }
            data["exceptions"].append(exc_data)
        
        output_path = self.output_dir / filename
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        
        logger.info(f"JSON saved to: {output_path}")
        return str(output_path)
    
    def generate_schedule_c_csv(self, requirements: List[Dict], filename: str = "schedule_c_requirements.csv") -> str:
        """
        Generate CSV for Schedule C requirements.
        """
        if not requirements:
            logger.info("No Schedule C requirements to export")
            return ""
        
        output_path = self.output_dir / filename
        
        with open(output_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(["Requirement #", "Description", "Category", "Notes"])
            
            for req in requirements:
                writer.writerow([
                    req.get('number', ''),
                    req.get('description', ''),
                    req.get('category', ''),
                    req.get('notes', '')
                ])
        
        logger.info(f"Schedule C CSV saved to: {output_path}")
        return str(output_path)

    def generate_all_reports(
        self,
        exceptions: List[TitleException],
        base_name: str = "exception_analysis",
        schedule_c_requirements: List[Dict] = None
    ) -> Dict[str, str]:
        """
        Generate all report formats.
        
        PRIMARY OUTPUT: Excel file in main output directory
        BACKUP FILES: All other formats in "backup results" subfolder
        
        Returns:
            Dict mapping format name to output file path
        """
        outputs = {}
        
        # Create backup results subfolder for secondary outputs
        backup_dir = self.output_dir / "backup results"
        backup_dir.mkdir(exist_ok=True)
        
        # Store original output dir
        original_output_dir = self.output_dir
        
        # ============================================
        # PRIMARY OUTPUT: Excel in main folder
        # ============================================
        if OPENPYXL_AVAILABLE:
            outputs['excel'] = self.generate_excel(exceptions, f"{base_name}.xlsx")
            logger.info(f"[PRIMARY] Excel report: {outputs['excel']}")
        else:
            # Fallback to CSV as primary if no Excel support
            outputs['csv_primary'] = self.generate_csv(exceptions, f"{base_name}.csv")
            logger.info(f"[PRIMARY] CSV report (Excel unavailable): {outputs['csv_primary']}")
        
        # ============================================
        # BACKUP OUTPUTS: All other formats in subfolder
        # ============================================
        self.output_dir = backup_dir
        
        # CSV backup
        outputs['csv'] = self.generate_csv(exceptions, f"{base_name}.csv")
        
        # Markdown
        outputs['markdown'] = self.generate_markdown_report(exceptions, f"{base_name}.md")
        
        # RTF
        outputs['rtf'] = self.generate_rtf_report(exceptions, f"{base_name}.rtf")
        
        # JSON
        outputs['json'] = self.generate_json(exceptions, "analysis_results.json")
        
        # Schedule C requirements (if provided)
        if schedule_c_requirements:
            outputs['schedule_c'] = self.generate_schedule_c_csv(schedule_c_requirements, "schedule_c_requirements.csv")
        
        # Restore original output dir
        self.output_dir = original_output_dir
        
        logger.info(f"\n{'='*50}")
        logger.info(f"REPORTS GENERATED:")
        logger.info(f"  [PRIMARY] {original_output_dir / f'{base_name}.xlsx'}")
        logger.info(f"  [BACKUP]  {backup_dir} (contains CSV, MD, RTF, JSON)")
        logger.info(f"{'='*50}\n")
        
        return outputs


if __name__ == "__main__":
    from exception_classifier import TitleException, DocumentCategory, TermStatus, PriorityLevel
    
    # Test report generation
    test_exceptions = [
        TitleException(
            number="1",
            description="Mineral rights reserved to John Doe in deed recorded January 15, 1985",
            recording_info="Book 123, Page 456",
            category=DocumentCategory.MINERAL_RIGHTS,
            term_status=TermStatus.PERPETUAL,
            curative_measure="This should be recorded in the mineral endorsement",
            priority=PriorityLevel.MEDIUM,
            parties="John Doe (Grantor)",
            terms_rights="All mineral rights"
        ),
        TitleException(
            number="2",
            description="Right of way for power lines granted to Duke Energy, 100 feet wide",
            recording_info="Book 789, Page 012",
            category=DocumentCategory.UTILITY_PIPELINE_TRANSMISSION,
            term_status=TermStatus.PERPETUAL,
            curative_measure="Survey is required to review proximity to project site",
            priority=PriorityLevel.HIGH,
            parties="Duke Energy",
            terms_rights="100 foot easement for transmission lines"
        ),
        TitleException(
            number="3",
            description="Option to purchase granted to ABC Holdings LLC",
            recording_info="Instrument #2023-12345",
            category=DocumentCategory.OPTIONS,
            term_status=TermStatus.ACTIVE,
            curative_measure="Escalate to DESRI Legal",
            priority=PriorityLevel.CRITICAL,
            parties="ABC Holdings LLC",
            terms_rights="Option to purchase entire property"
        ),
    ]
    
    generator = ReportGenerator(
        output_dir="test_reports",
        property_name="Lumberton Solar Project - 500 Acre Tract",
        property_owner="Smith Family Trust",
        commitment_date="2024-01-15"
    )
    
    outputs = generator.generate_all_reports(test_exceptions)
    print("\nGenerated reports:")
    for fmt, path in outputs.items():
        print(f"  {fmt}: {path}")


