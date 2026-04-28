# # importer/utils.py
# import subprocess
# import json
# import os
# import logging
# import shutil
# from pathlib import Path
# from dotenv import load_dotenv
# from docling.document_converter import DocumentConverter

# # --- Configuration & Setup ---

# logger = logging.getLogger(__name__)

# # Load the .env file to get API keys
# load_dotenv()

# # Check if OpenAI API key is set (required for PageIndex)
# if not os.getenv("OPENAI_API_KEY"):
#     logger.warning("OPENAI_API_KEY not found in environment. PageIndex will fail without it.")

# # Define the path to the PageIndex script.
# # Assumes the repo was cloned as 'PageIndex' in the Django project root (with manage.py)
# BASE_DIR = Path(__file__).resolve().parent.parent
# PAGEINDEX_SCRIPT_PATH = BASE_DIR / "PageIndex" / "run_pageindex.py"

# # Initialize Docling Converter once. This loads the models into memory.
# # Configure Docling for better performance with large PDFs
# try:
#     from docling.datamodel.base_models import InputFormat
#     from docling.datamodel.pipeline_options import PdfPipelineOptions
#     from docling.document_converter import DocumentConverter, PdfFormatOption
    
#     # Configure PDF pipeline for better results
#     pipeline_options = PdfPipelineOptions()
#     pipeline_options.do_ocr = True  # Enable OCR for scanned documents
#     pipeline_options.do_table_structure = True  # Extract table structures
    
#     docling_converter = DocumentConverter(
#         format_options={
#             InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)
#         }
#     )
#     logger.info("Docling converter initialized successfully with OCR and table structure extraction enabled")
# except Exception as e:
#     logger.error(f"Failed to initialize Docling models: {e}")
#     # Depending on your setup, you might want to raise this
#     # or handle it gracefully in the view.
#     docling_converter = None

# def run_extraction_pipeline(pdf_path: Path):
#     """
#     Runs the full PDF processing pipeline.
    
#     1. Runs Docling to get its native JSON output.
#     2. Runs Docling to get a Markdown file.
#     3. Runs PageIndex on the Markdown file to get the JSON tree.
#     """
#     if not docling_converter:
#         raise Exception("Docling Converter is not initialized.")
        
#     if not PAGEINDEX_SCRIPT_PATH.exists():
#         raise FileNotFoundError(
#             f"PageIndex script not found at {PAGEINDEX_SCRIPT_PATH}. "
#             "Please clone the repo: git clone https://github.com/VectifyAI/PageIndex.git"
#         )
        
#     # Define output file paths
#     md_path = pdf_path.with_suffix('.md')
#     tree_json_path = pdf_path.parent / f"{pdf_path.stem}_tree.json"

#     # --- Step 1: Docling Extraction (JSON and Markdown) ---
#     logger.info(f"Running Docling on {pdf_path.name}...")
#     try:
#         # We run convert once to get the main result object
#         result = docling_converter.convert(str(pdf_path))
        
#         # Get Docling's native JSON output
#         docling_native_json = result.document.export_to_dict()
        
#         # Get Docling's Markdown output and save it for PageIndex
#         logger.info("Generating clean markdown from Docling's native JSON...")
#         markdown_content = generate_clean_markdown(docling_native_json)
#         # ----------------------------------------
        
#         # Ensure markdown content is not empty
#         if not markdown_content or len(markdown_content.strip()) < 100:
#             logger.warning(f"Markdown content seems too short ({len(markdown_content)} chars). This might indicate a processing issue.")
        
#         # Write markdown with proper encoding
#         with open(md_path, 'w', encoding='utf-8') as f:
#             f.write(markdown_content)
            
#         logger.info(f"Docling successfully created {md_path.name} ({len(markdown_content)} characters, {markdown_content.count(chr(10))} lines)")
        
#     except Exception as e:
#         logger.error(f"Docling failed for {pdf_path.name}: {e}", exc_info=True)
#         raise Exception(f"Docling processing failed: {e}")

#     # --- Step 2: PageIndex Tree Generation ---
#     logger.info(f"Running PageIndex on {md_path.name}...")
    
#     # PageIndex script saves to ./results/ by default, so we need to specify the working directory
#     # The output will be in PageIndex/results/{md_name}_structure.json
#     pageindex_dir = PAGEINDEX_SCRIPT_PATH.parent
#     expected_output = pageindex_dir / "results" / f"{md_path.stem}_structure.json"
    
#     # This command calls the PageIndex script on the Markdown file
#     command = [
#         "python3",  # or "python" depending on your environment
#         str(PAGEINDEX_SCRIPT_PATH),
#         "--md_path", str(md_path),
#         "--if-add-node-summary", "yes",
#         "--if-add-node-id", "yes",
#         "--if-add-node-text", "no"
#     ]
    
#     try:
#         # This step uses your CHATGPT_API_KEY to call OpenAI
#         result = subprocess.run(
#             command,
#             capture_output=True,
#             text=True,
#             check=True,  # Raises an error if the script fails
#             encoding='utf-8',
#             cwd=str(pageindex_dir)  # Run from PageIndex directory
#         )
        
#         logger.info(f"PageIndex stdout: {result.stdout}")
#         if result.stderr:
#             logger.warning(f"PageIndex stderr: {result.stderr}")
        
#         # Check if the expected output file was created
#         if not expected_output.exists():
#             raise FileNotFoundError(
#                 f"PageIndex script ran but did not create the expected file at {expected_output}. "
#                 f"Check if the results directory exists and the script has write permissions."
#             )
            
#         # Load the resulting JSON tree
#         with open(expected_output, 'r', encoding='utf-8') as f:
#             pageindex_json_tree = json.load(f)
            
#         logger.info(f"PageIndex successfully created structure with {len(pageindex_json_tree.get('structure', []))} top-level nodes")
        
#         # Copy the result to the job directory for consistency
#         shutil.copy(str(expected_output), str(tree_json_path))
#         logger.info(f"Copied PageIndex result to {tree_json_path.name}")
            
#     except subprocess.CalledProcessError as e:
#         logger.error(f"PageIndex script failed for {md_path.name}: {e.stderr}")
#         raise Exception(f"PageIndex script failed: {e.stderr}")
#     except Exception as e:
#         logger.error(f"PageIndex failed for {md_path.name}: {e}")
#         raise Exception(f"PageIndex processing failed: {e}")

#     # --- Step 3: Return both JSON outputs ---
#     return docling_native_json, pageindex_json_tree

# def generate_clean_markdown(docling_json: dict) -> str:
#     """
#     Builds a clean Markdown string by extracting text ONLY from
#     TextBlock elements in Docling's native JSON output.
    
#     This avoids "" placeholders from FigureBlocks,
#     which was polluting the PageIndex input.
#     """
#     clean_text_lines = []
#     try:
#         # --- THIS IS THE FIX ---
#         # The docling_native_json object *is* the document dictionary,
#         # so the 'blocks' key is at the top level. The previous
#         # check for a nested 'document' key was incorrect.
#         blocks = docling_json.get('blocks', [])
#         # ---------------------

#         if not blocks:
#             logger.warning("Could not find 'blocks' key in Docling JSON to generate clean markdown.")
#             return ""

#         for block in blocks:
#             block_type = block.get('block_type')
            
#             # We only care about TextBlocks
#             if block_type == 'TextBlock':
#                 paragraphs = block.get('paragraphs', [])
#                 for para in paragraphs:
#                     para_text = para.get('text', '')
#                     if para_text:
#                         # Add the text and a newline
#                         clean_text_lines.append(para_text)
            
#             # You could expand this later to also process 'TableBlock'
#             # if you find a good way to format them as markdown.
#             # For now, skipping them is safer than getting "image" tags.

#         # Join all text lines with two newlines to create markdown paragraphs
#         return "\n\n".join(clean_text_lines)
        
#     except Exception as e:
#         logger.error(f"Error while generating clean markdown from JSON: {e}", exc_info=True)
#         return "" # Return empty string on failure



# importer/utils.py
import subprocess
import json
import os
import logging
import shutil
import base64  # Added for PDF encoding
import tempfile  # Added for temporary file handling
from pathlib import Path
from dotenv import load_dotenv
from mistralai import Mistral  # Added Mistral client

# --- Configuration & Setup ---

logger = logging.getLogger(__name__)

# Load the .env file to get API keys
load_dotenv()

# --- Mistral AI Setup ---
# Get the API key you specified
MISTRAL_API_KEY = os.getenv("MISTRAL_API_KEY_1")
if not MISTRAL_API_KEY:
    logger.warning("MISTRAL_API_KEY_1 not found in environment. Mistral OCR will fail without it.")
    mistral_client = None
else:
    try:
        mistral_client = Mistral(api_key=MISTRAL_API_KEY)
        logger.info("Mistral client initialized successfully.")
    except Exception as e:
        logger.error(f"Failed to initialize Mistral client: {e}")
        mistral_client = None

# --- PageIndex Setup ---
# Check if OpenAI API key is set (still required for PageIndex)
if not os.getenv("OPENAI_API_KEY"):
    logger.warning("OPENAI_API_KEY not found in environment. PageIndex will fail without it.")

# Define the path to the PageIndex script
BASE_DIR = Path(__file__).resolve().parent.parent
PAGEINDEX_SCRIPT_PATH = BASE_DIR / "PageIndex" / "run_pageindex.py"


def run_extraction_pipeline(pdf_path: Path, use_existing: bool = False):
    """
    Runs the full PDF processing pipeline.
    
    1. Runs Mistral OCR to get native JSON output and Markdown.
    2. Runs PageIndex on the Markdown file to get the JSON tree.
    
    Returns: (mistral_native_json, pageindex_json_tree, markdown_content)
    """
    if not PAGEINDEX_SCRIPT_PATH.exists() and not use_existing:
        raise FileNotFoundError(
            f"PageIndex script not found at {PAGEINDEX_SCRIPT_PATH}. "
            "Please clone the repo: git clone https://github.com/VectifyAI/PageIndex.git"
        )
        
    # Define output file paths (commented out - files saved only to DB now)
    # md_path = pdf_path.with_suffix('.md')
    # tree_json_path = pdf_path.parent / f"{pdf_path.stem}_tree.json"
    
    # Use temporary file for PageIndex (it requires a file path)
    temp_dir = tempfile.mkdtemp()
    md_path = Path(temp_dir) / f"{pdf_path.stem}.md"

    # --- Step 1: Mistral OCR (JSON and Markdown) or reuse existing files ---
    if use_existing:
        logger.info(f"use_existing=True: Skipping OCR. Looking for existing markdown and tree for {pdf_path.name}...")
        mistral_native_json = None
        # COMMENTED OUT: File reading for use_existing mode
        # if not md_path.exists():
        #     # Try to locate an existing MD anywhere under media/pdf_processing and copy it
        #     root_dir = pdf_path.parent.parent  # media/pdf_processing
        #     candidates = list(root_dir.rglob(f"{pdf_path.stem}.md"))
        #     if candidates:
        #         shutil.copy(str(candidates[0]), str(md_path))
        #         logger.info(f"Copied existing markdown from {candidates[0]} to {md_path}")
        #     else:
        #         raise FileNotFoundError(f"Expected markdown not found at {md_path} and no existing match found under {root_dir}.")
        # logger.info(f"Found existing markdown: {md_path.name}")
        # markdown_content = md_path.read_text(encoding='utf-8')
        raise NotImplementedError("use_existing mode requires file reading which is currently disabled")
    else:
        if not mistral_client:
            raise Exception("Mistral Client is not initialized. Check MISTRAL_API_KEY_1.")
        logger.info(f"Running Mistral OCR on {pdf_path.name}...")
        try:
            # Read the local PDF file and encode it in Base64
            with open(pdf_path, "rb") as pdf_file:
                base64_pdf = base64.b64encode(pdf_file.read()).decode('utf-8')
            
            # Create a data URI for the Base64-encoded PDF
            data_uri = f"data:application/pdf;base64,{base64_pdf}"
            
            # Call the Mistral OCR API
            ocr_response = mistral_client.ocr.process(
                model="mistral-ocr-latest",
                document={"type": "document_url", "document_url": data_uri}
            )
            
            # Get Mistral's native JSON output (as a dict)
            mistral_native_json = ocr_response.model_dump()
            
            # Combine markdown from all pages
            markdown_content = "\n\n".join([page.markdown for page in ocr_response.pages])
            
            # Ensure markdown content is not empty
            if not markdown_content or len(markdown_content.strip()) < 10:
                logger.warning(f"Mistral OCR markdown content seems short ({len(markdown_content)} chars).")
            
            # COMMENTED OUT: Save markdown to permanent file (now only saved to DB)
            # Write markdown with proper encoding
            # with open(md_path, 'w', encoding='utf-8') as f:
            #     f.write(markdown_content)
            #     
            # logger.info(f"Mistral OCR successfully created {md_path.name}")
            
            # Write to temporary file for PageIndex (required by the script)
            with open(md_path, 'w', encoding='utf-8') as f:
                f.write(markdown_content)
            logger.info(f"Mistral OCR processed {pdf_path.name} (markdown saved to temp file for PageIndex)")
            
        except Exception as e:
            logger.error(f"Mistral OCR failed for {pdf_path.name}: {e}", exc_info=True)
            raise Exception(f"Mistral OCR processing failed: {e}")

    # --- Step 2: PageIndex Tree Generation or reuse existing tree ---
    pageindex_dir = PAGEINDEX_SCRIPT_PATH.parent
    # NOTE: PageIndex script creates a file in pageindex_dir/results/ which is a permanent location
    # This is created by the PageIndex script itself, not our code, so we don't manage it
    expected_output = pageindex_dir / "results" / f"{md_path.stem}_structure.json"
    if use_existing:
        # COMMENTED OUT: File reading for use_existing mode
        # Prefer sidecar tree next to the PDF if present
        # tree_json_path = pdf_path.parent / f"{pdf_path.stem}_tree.json"
        # if tree_json_path.exists():
        #     with open(tree_json_path, 'r', encoding='utf-8') as f:
        #         pageindex_json_tree = json.load(f)
        #     logger.info(f"Loaded existing PageIndex tree from {tree_json_path.name}")
        # elif expected_output.exists():
        #     with open(expected_output, 'r', encoding='utf-8') as f:
        #         pageindex_json_tree = json.load(f)
        #     # Also copy a sidecar for convenience
        #     shutil.copy(str(expected_output), str(tree_json_path))
        #     logger.info(f"Copied existing PageIndex tree to {tree_json_path.name}")
        # else:
        #     # Try to locate an existing *_tree.json under media/pdf_processing and copy it
        #     root_dir = pdf_path.parent.parent  # media/pdf_processing
        #     candidates = list(root_dir.rglob(f"{pdf_path.stem}_tree.json"))
        #     if candidates:
        #         shutil.copy(str(candidates[0]), str(tree_json_path))
        #         with open(tree_json_path, 'r', encoding='utf-8') as f:
        #             pageindex_json_tree = json.load(f)
        #         logger.info(f"Copied existing PageIndex tree from {candidates[0]} to {tree_json_path}")
        #     else:
        #         raise FileNotFoundError(
        #             f"use_existing=True but no PageIndex tree found at {tree_json_path}, {expected_output}, or under {root_dir}"
        #         )
        raise NotImplementedError("use_existing mode requires file reading which is currently disabled")
    else:
        logger.info(f"Running PageIndex on {md_path.name}...")
        command = [
            "python3",  # or "python"
            str(PAGEINDEX_SCRIPT_PATH),
            "--md_path", str(md_path),
            "--if-add-node-summary", "yes",
            "--if-add-node-id", "yes",
            "--if-add-node-text", "yes"
        ]
        try:
            # This step still uses your OPENAI_API_KEY
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=True,
                encoding='utf-8',
                cwd=str(pageindex_dir)
            )
            
            logger.info(f"PageIndex stdout: {result.stdout}")
            if result.stderr:
                logger.warning(f"PageIndex stderr: {result.stderr}")
            
            if not expected_output.exists():
                raise FileNotFoundError(
                    f"PageIndex script ran but did not create the expected file at {expected_output}."
                )
                
            # Load the resulting JSON tree
            with open(expected_output, 'r', encoding='utf-8') as f:
                pageindex_json_tree = json.load(f)
                
            logger.info(f"PageIndex successfully created structure with {len(pageindex_json_tree.get('structure', []))} top-level nodes")
            
            # COMMENTED OUT: Save PageIndex tree to permanent file (now only saved to DB)
            # shutil.copy(str(expected_output), str(tree_json_path))
            # logger.info(f"Copied PageIndex result to {tree_json_path.name}")
            
            # Clean up PageIndex output file after reading (only saved to DB now)
            try:
                if expected_output.exists():
                    expected_output.unlink()
                    logger.info(f"Cleaned up PageIndex output file: {expected_output.name}")
            except Exception as e:
                logger.warning(f"Failed to clean up PageIndex output file: {e}")
                
        except subprocess.CalledProcessError as e:
            logger.error(f"PageIndex script failed for {md_path.name}: {e.stderr}")
            raise Exception(f"PageIndex script failed: {e.stderr}")
        except Exception as e:
            logger.error(f"PageIndex failed for {md_path.name}: {e}")
            raise Exception(f"PageIndex processing failed: {e}")
        finally:
            # Clean up temporary markdown file and directory
            try:
                if md_path.exists():
                    md_path.unlink()
                if Path(temp_dir).exists():
                    # Use rmtree instead of rmdir to handle non-empty directories
                    shutil.rmtree(temp_dir)
                logger.info(f"Cleaned up temporary files and directory")
            except Exception as e:
                logger.warning(f"Failed to clean up temp files: {e}")

    # --- Step 3: Return both JSON outputs and markdown content ---
    return mistral_native_json, pageindex_json_tree, markdown_content