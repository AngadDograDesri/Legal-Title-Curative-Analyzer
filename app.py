"""
DESRI Title Analysis Tool - Streamlit Web Application
A polished UI for legal teams to analyze title commitments.
"""

import streamlit as st
import os
import sys
import tempfile
import shutil
from pathlib import Path
from datetime import datetime
import time
import zipfile
import io

# Set page config FIRST (must be before any other Streamlit commands)
st.set_page_config(
    page_title="Title Analysis Tool",
    page_icon="📋",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# Load environment variables
from dotenv import load_dotenv
load_dotenv()

# Import our analysis modules
from title_analysis import TitleAnalyzer
from exception_classifier import PriorityLevel

# Custom CSS for a slick, modern look
st.markdown("""
<style>
    /* Main theme - Dark professional with accent colors */
    .stApp {
        background: linear-gradient(135deg, #1a1a2e 0%, #16213e 50%, #0f3460 100%);
    }
    
    /* Header styling */
    .main-header {
        background: linear-gradient(90deg, #667eea 0%, #764ba2 100%);
        padding: 2rem 3rem;
        border-radius: 16px;
        margin-bottom: 2rem;
        box-shadow: 0 10px 40px rgba(102, 126, 234, 0.3);
    }
    
    .main-header h1 {
        color: white;
        font-size: 2.5rem;
        font-weight: 700;
        margin: 0;
        letter-spacing: -0.5px;
    }
    
    .main-header p {
        color: rgba(255,255,255,0.85);
        font-size: 1.1rem;
        margin: 0.5rem 0 0 0;
    }
    
    /* Card styling */
    .upload-card {
        background: rgba(255,255,255,0.05);
        border: 2px dashed rgba(255,255,255,0.2);
        border-radius: 16px;
        padding: 3rem;
        text-align: center;
        transition: all 0.3s ease;
    }
    
    .upload-card:hover {
        border-color: #667eea;
        background: rgba(102, 126, 234, 0.1);
    }
    
    .result-card {
        background: rgba(255,255,255,0.08);
        border-radius: 16px;
        padding: 1.5rem;
        margin: 1rem 0;
        border-left: 4px solid #667eea;
    }
    
    /* Stats boxes */
    .stat-box {
        background: rgba(255,255,255,0.1);
        border-radius: 12px;
        padding: 1.5rem;
        text-align: center;
    }
    
    .stat-number {
        font-size: 2.5rem;
        font-weight: 700;
        color: #667eea;
    }
    
    .stat-label {
        color: rgba(255,255,255,0.7);
        font-size: 0.9rem;
        text-transform: uppercase;
        letter-spacing: 1px;
    }
    
    /* Priority badges */
    .priority-critical {
        background: linear-gradient(135deg, #ff416c 0%, #ff4b2b 100%);
        color: white;
        padding: 0.3rem 0.8rem;
        border-radius: 20px;
        font-weight: 600;
        font-size: 0.85rem;
    }
    
    .priority-high {
        background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%);
        color: white;
        padding: 0.3rem 0.8rem;
        border-radius: 20px;
        font-weight: 600;
        font-size: 0.85rem;
    }
    
    .priority-medium {
        background: linear-gradient(135deg, #ffecd2 0%, #fcb69f 100%);
        color: #333;
        padding: 0.3rem 0.8rem;
        border-radius: 20px;
        font-weight: 600;
        font-size: 0.85rem;
    }
    
    .priority-low {
        background: linear-gradient(135deg, #a8edea 0%, #fed6e3 100%);
        color: #333;
        padding: 0.3rem 0.8rem;
        border-radius: 20px;
        font-weight: 600;
        font-size: 0.85rem;
    }
    
    /* Button styling */
    .stButton > button {
        background: linear-gradient(90deg, #667eea 0%, #764ba2 100%);
        color: white;
        border: none;
        padding: 0.75rem 2rem;
        font-size: 1.1rem;
        font-weight: 600;
        border-radius: 30px;
        transition: all 0.3s ease;
        box-shadow: 0 4px 15px rgba(102, 126, 234, 0.4);
    }
    
    .stButton > button:hover {
        transform: translateY(-2px);
        box-shadow: 0 6px 20px rgba(102, 126, 234, 0.6);
    }
    
    /* Download button */
    .stDownloadButton > button {
        background: linear-gradient(90deg, #11998e 0%, #38ef7d 100%);
        color: white;
        border: none;
        padding: 0.75rem 2rem;
        font-size: 1rem;
        font-weight: 600;
        border-radius: 30px;
        transition: all 0.3s ease;
    }
    
    /* Progress bar */
    .stProgress > div > div {
        background: linear-gradient(90deg, #667eea 0%, #764ba2 100%);
    }
    
    /* Text inputs */
    .stTextInput > div > div > input {
        background: rgba(255,255,255,0.1);
        border: 1px solid rgba(255,255,255,0.2);
        border-radius: 8px;
        color: white;
    }
    
    /* File uploader */
    .stFileUploader > div {
        background: rgba(255,255,255,0.05);
        border: 2px dashed rgba(255,255,255,0.2);
        border-radius: 16px;
    }
    
    /* Expander */
    .streamlit-expanderHeader {
        background: rgba(255,255,255,0.05);
        border-radius: 8px;
    }
    
    /* Hide Streamlit branding */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    
    /* Animations */
    @keyframes fadeIn {
        from { opacity: 0; transform: translateY(20px); }
        to { opacity: 1; transform: translateY(0); }
    }
    
    .animate-in {
        animation: fadeIn 0.5s ease-out;
    }
</style>
""", unsafe_allow_html=True)


def create_zip_of_reports(output_folder: Path) -> bytes:
    """Create a ZIP file of all reports."""
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
        for file_path in output_folder.rglob('*'):
            if file_path.is_file():
                arcname = file_path.relative_to(output_folder)
                zip_file.write(file_path, arcname)
    zip_buffer.seek(0)
    return zip_buffer.getvalue()


def render_header():
    """Render the main header."""
    st.markdown("""
    <div class="main-header animate-in">
        <h1>📋 Title Analysis Tool</h1>
        <p>AI-Powered Real Estate Title Commitment Analysis</p>
    </div>
    """, unsafe_allow_html=True)


def render_stats(results: dict, exceptions: list):
    """Render statistics cards."""
    col1, col2, col3, col4 = st.columns(4)
    
    critical = sum(1 for e in exceptions if e.priority == PriorityLevel.CRITICAL)
    high = sum(1 for e in exceptions if e.priority == PriorityLevel.HIGH)
    medium = sum(1 for e in exceptions if e.priority == PriorityLevel.MEDIUM)
    low = sum(1 for e in exceptions if e.priority == PriorityLevel.LOW)
    
    with col1:
        st.markdown(f"""
        <div class="stat-box">
            <div class="stat-number">{len(exceptions)}</div>
            <div class="stat-label">Total Exceptions</div>
        </div>
        """, unsafe_allow_html=True)
    
    with col2:
        st.markdown(f"""
        <div class="stat-box">
            <div class="stat-number" style="color: #ff416c;">{critical}</div>
            <div class="stat-label">Critical</div>
        </div>
        """, unsafe_allow_html=True)
    
    with col3:
        st.markdown(f"""
        <div class="stat-box">
            <div class="stat-number" style="color: #f5576c;">{high}</div>
            <div class="stat-label">High Priority</div>
        </div>
        """, unsafe_allow_html=True)
    
    with col4:
        st.markdown(f"""
        <div class="stat-box">
            <div class="stat-number" style="color: #38ef7d;">{results.get('docs_processed', 0)}</div>
            <div class="stat-label">Docs Processed</div>
        </div>
        """, unsafe_allow_html=True)


def main():
    """Main application."""
    render_header()
    
    # Initialize session state
    if 'analysis_complete' not in st.session_state:
        st.session_state.analysis_complete = False
    if 'results' not in st.session_state:
        st.session_state.results = None
    if 'output_folder' not in st.session_state:
        st.session_state.output_folder = None
    
    # Main content area
    col_left, col_right = st.columns([2, 1])
    
    with col_left:
        st.markdown("### 📄 Upload Title Commitment")
        
        uploaded_file = st.file_uploader(
            "Drag and drop your Title Commitment PDF here",
            type=['pdf'],
            help="Upload the main title commitment document with hyperlinks to referenced documents"
        )
        
        st.markdown("### 📝 Property Information (Optional)")
        col_a, col_b = st.columns(2)
        with col_a:
            property_name = st.text_input("Property Name", placeholder="e.g., Tumbleweed Solar Project")
        with col_b:
            property_owner = st.text_input("Property Owner", placeholder="e.g., Smith Family Trust")
    
    with col_right:
        st.markdown("### ℹ️ How It Works")
        st.markdown("""
        <div class="result-card">
            <p><strong>1.</strong> Upload your title commitment PDF</p>
            <p><strong>2.</strong> AI extracts & downloads linked documents</p>
            <p><strong>3.</strong> OCR processes scanned pages</p>
            <p><strong>4.</strong> GPT-4 classifies each exception</p>
            <p><strong>5.</strong> Download your Excel report</p>
        </div>
        """, unsafe_allow_html=True)
        
        st.markdown("### 🔒 Security")
        st.markdown("""
        <div class="result-card">
            <p>✓ Files processed securely</p>
            <p>✓ Deleted after download</p>
            <p>✓ No data retention</p>
        </div>
        """, unsafe_allow_html=True)
    
    # Analyze button
    st.markdown("---")
    
    if uploaded_file is not None:
        col1, col2, col3 = st.columns([1, 2, 1])
        with col2:
            analyze_button = st.button("🔍 Analyze Title Commitment", use_container_width=True)
        
        if analyze_button:
            # Create temporary directories
            with tempfile.TemporaryDirectory() as temp_dir:
                temp_path = Path(temp_dir)
                
                # Save uploaded file
                pdf_path = temp_path / uploaded_file.name
                with open(pdf_path, 'wb') as f:
                    f.write(uploaded_file.getvalue())
                
                # Create output folder
                output_folder = temp_path / "output"
                output_folder.mkdir(exist_ok=True)
                
                # Create docs folder for downloaded PDFs
                docs_folder = temp_path / "docs"
                docs_folder.mkdir(exist_ok=True)
                
                # Progress tracking
                progress_bar = st.progress(0)
                status_text = st.empty()
                
                try:
                    # Initialize analyzer
                    status_text.markdown("**⏳ Initializing analyzer...**")
                    progress_bar.progress(5)
                    
                    analyzer = TitleAnalyzer(
                        main_pdf=str(pdf_path),
                        docs_folder=str(docs_folder),
                        output_folder=str(output_folder)
                    )
                    # Set property info (optional user inputs)
                    analyzer.property_name = property_name or uploaded_file.name.replace('.pdf', '').replace('.PDF', '')
                    analyzer.property_owner = property_owner or ""
                    
                    # Run full analysis with progress updates
                    status_text.markdown("**📎 Extracting document links...**")
                    progress_bar.progress(10)
                    
                    # Step 1: Extract links
                    links = analyzer.extract_links()
                    
                    status_text.markdown(f"**📥 Downloading {len(links)} documents...**")
                    progress_bar.progress(20)
                    
                    # Step 2: Download documents
                    downloaded = analyzer.download_documents(links)
                    
                    status_text.markdown("**🔍 Processing documents with OCR...**")
                    progress_bar.progress(35)
                    
                    # Step 3: Process all documents with OCR
                    analyzer.process_all_documents()
                    
                    status_text.markdown("**📋 Extracting main document text...**")
                    progress_bar.progress(50)
                    
                    # Step 4: Process main PDF and parse exceptions
                    main_text = analyzer.process_main_pdf()
                    
                    status_text.markdown("**📋 Parsing Schedule B exceptions...**")
                    progress_bar.progress(60)
                    
                    exceptions = analyzer.parse_schedule_b(main_text)
                    analyzer.schedule_c_requirements = analyzer.parse_schedule_c(main_text)
                    
                    status_text.markdown("**🤖 AI classifying exceptions (this may take a few minutes)...**")
                    progress_bar.progress(70)
                    
                    # Step 5: Classify exceptions
                    classified = analyzer.classify_exceptions(exceptions)
                    analyzer.exceptions = classified
                    
                    status_text.markdown("**📊 Generating reports...**")
                    progress_bar.progress(90)
                    
                    # Step 6: Generate reports
                    reports = analyzer.generate_reports(classified)
                    
                    progress_bar.progress(100)
                    status_text.markdown("**✅ Analysis complete!**")
                    
                    # Store results in session state
                    st.session_state.analysis_complete = True
                    st.session_state.results = {
                        "exceptions_found": len(classified),
                        "docs_processed": len(downloaded),
                        "links_found": len(links),
                        "schedule_c_requirements": len(analyzer.schedule_c_requirements)
                    }
                    st.session_state.exceptions = classified
                    
                    # Read the Excel file for download
                    excel_path = output_folder / "exception_analysis.xlsx"
                    if excel_path.exists():
                        with open(excel_path, 'rb') as f:
                            st.session_state.excel_data = f.read()
                    
                    # Create ZIP of all reports
                    st.session_state.zip_data = create_zip_of_reports(output_folder)
                    
                    time.sleep(1)  # Brief pause to show completion
                    st.rerun()
                    
                except Exception as e:
                    st.error(f"❌ Analysis failed: {str(e)}")
                    st.exception(e)
    
    # Display results if analysis is complete
    if st.session_state.analysis_complete and st.session_state.results:
        st.markdown("---")
        st.markdown("## 📊 Analysis Results")
        
        render_stats(st.session_state.results, st.session_state.exceptions)
        
        st.markdown("---")
        
        # Download buttons
        col1, col2, col3 = st.columns([1, 1, 1])
        
        with col1:
            if hasattr(st.session_state, 'excel_data'):
                st.download_button(
                    label="📥 Download Excel Report",
                    data=st.session_state.excel_data,
                    file_name=f"title_analysis_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True
                )
        
        with col2:
            if hasattr(st.session_state, 'zip_data'):
                st.download_button(
                    label="📁 Download All Files (ZIP)",
                    data=st.session_state.zip_data,
                    file_name=f"title_analysis_complete_{datetime.now().strftime('%Y%m%d_%H%M')}.zip",
                    mime="application/zip",
                    use_container_width=True
                )
        
        with col3:
            if st.button("🔄 Analyze Another", use_container_width=True):
                st.session_state.analysis_complete = False
                st.session_state.results = None
                st.session_state.exceptions = []
                st.rerun()
        
        # Show exceptions summary
        st.markdown("---")
        st.markdown("### 📋 Exceptions Summary")
        
        with st.expander("View All Exceptions", expanded=False):
            for exc in st.session_state.exceptions:
                priority_class = {
                    PriorityLevel.CRITICAL: "priority-critical",
                    PriorityLevel.HIGH: "priority-high", 
                    PriorityLevel.MEDIUM: "priority-medium",
                    PriorityLevel.LOW: "priority-low"
                }.get(exc.priority, "priority-low")
                
                priority_text = exc.priority.value if exc.priority else "Unknown"
                category_text = exc.category.value if exc.category else "Unknown"
                
                st.markdown(f"""
                <div class="result-card">
                    <div style="display: flex; justify-content: space-between; align-items: center;">
                        <strong>Exception #{exc.number}</strong>
                        <span class="{priority_class}">{priority_text}</span>
                    </div>
                    <p style="color: rgba(255,255,255,0.7); margin: 0.5rem 0;"><em>{category_text}</em></p>
                    <p style="color: rgba(255,255,255,0.9);">{exc.description[:200]}...</p>
                    <p style="color: #667eea;"><strong>Curative:</strong> {exc.curative_measure}</p>
                </div>
                """, unsafe_allow_html=True)
    
    # Footer
    st.markdown("---")
    st.markdown("""
    <div style="text-align: center; color: rgba(255,255,255,0.5); padding: 2rem;">
        <p>Title Analysis Tool v1.0 | Powered by GPT-4 & Landing AI</p>
    </div>
    """, unsafe_allow_html=True)


if __name__ == "__main__":
    main()

