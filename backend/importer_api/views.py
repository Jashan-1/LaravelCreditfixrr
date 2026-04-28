# # importers/views.py
# import uuid
# import logging
# import json 
# from pathlib import Path

# from django.http import JsonResponse, HttpRequest
# from django.views.decorators.csrf import csrf_exempt
# from django.conf import settings
# from asgiref.sync import async_to_sync 

# from .utils import run_extraction_pipeline
# from .parser import parse_and_save_report 
# from .db import AsyncSessionFactory 

# logger = logging.getLogger(__name__)

# # --- Helper to run our async parser from a sync view ---
# async def _run_parser_with_session(pageindex_tree, pdf_md, user_id, user_type):
#     """
#     Gets an async session and calls the main parser.
#     """
#     async with AsyncSessionFactory() as session:
#         return await parse_and_save_report(session, pageindex_tree, pdf_md, user_id, user_type)

# @csrf_exempt
# def process_pdfs_view(request: HttpRequest):
#     """
#     API endpoint to upload, process, and PARSE PDFs.
#     """
#     if request.method != 'POST':
#         return JsonResponse({'error': 'Only POST requests are allowed'}, status=405)

#     if not request.FILES:
#         return JsonResponse({'error': 'No files were uploaded.'}, status=400)
    
#     # --- This is critical for the parser ---
#     # if not request.user.is_authenticated:
#     #     return JsonResponse({'error': 'User must be authenticated.'}, status=401)
    
#     # user_id = request.user.id


#     # HARDCODED for development. Make sure user 1 exists!
#     user_id = 703
#     user_type = r"App\Models\Client"
#     # ----------------------------------------
    
#     results = []
    
#     job_id = str(uuid.uuid4())
#     job_dir = Path(settings.MEDIA_ROOT) / 'pdf_processing' / job_id
#     job_dir.mkdir(parents=True, exist_ok=True)
    
#     uploaded_files = request.FILES.getlist('files')
#     logger.info(f"Received {len(uploaded_files)} files for processing in job {job_id} for user {user_id}")

#     for upload_file in uploaded_files:
#         if not upload_file.name.lower().endswith('.pdf'):
#             results.append({
#             'filename': upload_file.name,
#             'status': 'success',
#             'report_id': report.id,
#             'slug': report.slug,     
#             'job_id': job_id
#         })
#             continue

#         pdf_path = job_dir / upload_file.name
#         try:
#             with open(pdf_path, 'wb+') as f:
#                 for chunk in upload_file.chunks():
#                     f.write(chunk)
            
#             logger.info(f"Saved file {pdf_path.name}")

#             # --- Step 1: Run extraction (PDF -> MD -> Tree)
#             # Optional bypass for testing: add ?use_existing=1 to reuse existing .md and *_tree.json
#             use_existing = request.GET.get('use_existing') in {"1", "true", "True"}
#             mistral_native_json, pageindex_tree = run_extraction_pipeline(pdf_path, use_existing=use_existing)
            
#             # --- Step 2: Read the files we just created ---
#             md_path = pdf_path.with_suffix('.md')
#             pdf_md = md_path.read_text(encoding='utf-8')

#             # --- Step 3: Run the Parser (Tree + MD -> Database) ---
#             logger.info(f"Starting parser for {upload_file.name}...")
            
#             # Use async_to_sync to call our async parser from this sync view
#             report = async_to_sync(_run_parser_with_session)(
#                 pageindex_tree=pageindex_tree,
#                 pdf_md=pdf_md,
#                 user_id=user_id,
#                 user_type=user_type
#             )
            
#             logger.info(f"Successfully parsed and saved report {report.id}")
            
#             results.append({
#                 'filename': upload_file.name,
#                 'status': 'success',
#                 'report_id': report.id, # Return the new database ID
#                 'job_id': job_id # Return the job_id for finding files
#             })

#         except Exception as e:
#             logger.error(f"Failed to process {upload_file.name}: {e}", exc_info=True)
#             results.append({
#             'filename': upload_file.name,
#             'status': 'success',
#             'report_id': report.id,
#             'slug': report.slug,        # ADD THIS
#             'job_id': job_id
#         })

#     # Return the final JSON response with all results
#     return JsonResponse({
#         'job_id': job_id,
#         'results': results
#     }, status=200)



# importers/views.py
import uuid
import logging
import json
import tempfile
import shutil
from pathlib import Path

from django.http import JsonResponse, HttpRequest
from django.views.decorators.csrf import csrf_exempt
from django.conf import settings
from asgiref.sync import async_to_sync

from .utils import run_extraction_pipeline
from .parser import parse_and_save_report
from .db import AsyncSessionFactory

logger = logging.getLogger(__name__)

# --- Helper to run our async parser from a sync view ---
async def _run_parser_with_session(pageindex_tree, pdf_md, user_id, user_type):
    """
    Gets an async session and calls the main parser.
    """
    async with AsyncSessionFactory() as session:
        return await parse_and_save_report(session, pageindex_tree, pdf_md, user_id, user_type)

@csrf_exempt
def process_pdfs_view(request: HttpRequest):
    """
    API endpoint to upload, process, and PARSE PDFs.
    """
    if request.method != 'POST':
        return JsonResponse({'error': 'Only POST requests are allowed'}, status=405)

    if not request.FILES:
        return JsonResponse({'error': 'No files were uploaded.'}, status=400)
    
    # --- This is critical for the parser ---
    # if not request.user.is_authenticated:
    #     return JsonResponse({'error': 'User must be authenticated.'}, status=401)
    
    # user_id = request.user.id
    # user_type = request.user.type

    # HARDCODED for development. Make sure user 1 exists!
    user_id = 703
    user_type = r"App\Models\Client"
    # ----------------------------------------
    
    results = []
    
    job_id = str(uuid.uuid4())
    # COMMENTED OUT: Using permanent job directory (now using temp directory)
    # job_dir = Path(settings.MEDIA_ROOT) / 'pdf_processing' / job_id
    # job_dir.mkdir(parents=True, exist_ok=True)
    
    # Use temporary directory for PDF processing (will be cleaned up after)
    temp_job_dir = Path(tempfile.mkdtemp())
    job_dir = temp_job_dir
    
    uploaded_files = request.FILES.getlist('files')
    logger.info(f"Received {len(uploaded_files)} files for processing in job {job_id} for user {user_id}")

    try:
        for upload_file in uploaded_files:
            if not upload_file.name.lower().endswith('.pdf'):
                results.append({
                    'filename': upload_file.name,
                    'status': 'skipped',
                    'error': 'File is not a PDF.',
                    'job_id': job_id
                })
                continue

            pdf_path = job_dir / upload_file.name
            try:
                with open(pdf_path, 'wb+') as f:
                    for chunk in upload_file.chunks():
                        f.write(chunk)
                
                logger.info(f"Saved file {pdf_path.name}")

                # --- Step 1: Run extraction (PDF -> MD -> Tree)
                # Optional bypass for testing: add ?use_existing=1 to reuse existing .md and *_tree.json
                use_existing = request.GET.get('use_existing') in {"1", "true", "True"}
                mistral_native_json, pageindex_tree, pdf_md = run_extraction_pipeline(pdf_path, use_existing=use_existing)
                
                # --- Step 2: Read the files we just created ---
                # COMMENTED OUT: Reading markdown from file (now using returned value from pipeline)
                # md_path = pdf_path.with_suffix('.md')
                # pdf_md = md_path.read_text(encoding='utf-8')

                # --- Step 3: Run the Parser (Tree + MD -> Database) ---
                logger.info(f"Starting parser for {upload_file.name}...")
                
                # Use async_to_sync to call our async parser from this sync view
                report = async_to_sync(_run_parser_with_session)(
                    pageindex_tree=pageindex_tree,
                    pdf_md=pdf_md,
                    user_id=user_id,
                    user_type=user_type
                )
                
                logger.info(f"Successfully parsed and saved report {report.id}")
                
                results.append({
                    'filename': upload_file.name,
                    'status': 'success',
                    'report_id': report.id,  # Return the new database ID
                    'slug': report.slug,     # Add this to include slug in response
                    'job_id': job_id         # Return the job_id for finding files
                })

            except Exception as e:
                logger.error(f"Failed to process {upload_file.name}: {e}", exc_info=True)
                results.append({
                    'filename': upload_file.name,
                    'status': 'error',
                    'message': str(e),
                    'job_id': job_id
                })
    finally:
        # Clean up temporary job directory and all PDF files after processing
        try:
            if temp_job_dir.exists():
                shutil.rmtree(temp_job_dir)
                logger.info(f"Cleaned up temporary job directory: {job_id}")
        except Exception as e:
            logger.warning(f"Failed to clean up job directory {job_id}: {e}")

    # Return the final JSON response with all results
    return JsonResponse({
        'job_id': job_id,
        'results': results
    }, status=200)