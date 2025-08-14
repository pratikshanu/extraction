import os
import subprocess
import tempfile
import logging
from pathlib import Path
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import JSONResponse
import mimetypes

# --- Logging Configuration ---
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Multimodal Data Extraction API",
    description="API to trigger a document extraction pipeline using a multimodal LLM.",
    version="1.0.0"
)

# Configuration
MISTRAL_API_URL = os.getenv(
    "MISTRAL_API_URL",
    "http://mistral-llm-api:8000/v1/chat/completions"
)
MODEL_FOR_EXTRACTION = os.getenv(
    "MODEL_FOR_EXTRACTION",
    "mistralai/Mistral-Small-3.2-24B-Instruct-2506"
)

def convert_docx_to_pdf(docx_path: Path, output_dir: Path) -> Path:
    """Converts a .docx file to a .pdf file using unoconv and LibreOffice."""
    output_pdf_path = output_dir / f"{docx_path.stem}.pdf"
    command = [
        "unoconv",
        "--doctype=document",
        "--output=" + str(output_pdf_path),
        str(docx_path)
    ]
    logger.info(f"Converting DOCX to PDF with command: {' '.join(command)}")
    try:
        subprocess.run(command, check=True, capture_output=True, text=True, timeout=120)
        return output_pdf_path
    except subprocess.CalledProcessError as e:
        logger.error(f"DOCX to PDF conversion failed: {e.stderr}")
        raise HTTPException(status_code=500, detail="Failed to convert Word document to PDF.")
    except FileNotFoundError:
        logger.error("unoconv command not found. Is LibreOffice installed?")
        raise HTTPException(status_code=500, detail="Server misconfiguration: unoconv not found.")

# --- Endpoint for file uploads ---
@app.post("/extract", tags=["Extraction"])
async def extract_document(file: UploadFile = File(...)):
    """
    Accepts a PDF, image, or Word document and runs the extraction pipeline.
    """
    file_type = mimetypes.guess_type(file.filename)[0]
    
    if not file_type:
        raise HTTPException(
            status_code=415,
            detail="Could not determine file type. Please upload a PDF, image, or Word document."
        )

    supported_types = {
        'application/pdf': 'pdf',
        'image/jpeg': 'image',
        'image/png': 'image',
        'image/gif': 'image',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document': 'docx'
    }
    
    if file_type not in supported_types:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported file type: {file.content_type}. Supported types are: {', '.join(supported_types.keys())}"
        )
    
    # Use a temporary directory to store the uploaded file and the output
    with tempfile.TemporaryDirectory() as temp_dir:
        temp_dir_path = Path(temp_dir)
        input_file_path = temp_dir_path / file.filename
        output_file_path = temp_dir_path / "extracted_output.md"
        
        # Save the uploaded file
        try:
            with open(input_file_path, "wb") as buffer:
                buffer.write(await file.read())
            logger.info(f"File '{file.filename}' saved to {input_file_path}")
        except Exception as e:
            logger.error(f"Failed to save file: {e}")
            raise HTTPException(status_code=500, detail="Failed to process the uploaded file.")

        # Handle file type-specific logic
        processed_file_path = input_file_path
        extraction_file_type = supported_types[file_type]
        
        if extraction_file_type == 'docx':
            # Convert Word document to PDF first
            processed_file_path = convert_docx_to_pdf(input_file_path, temp_dir_path)
            extraction_file_type = 'pdf'
            
        # Build the command to run the extraction script
        command = [
            "python3",
            "run_extraction.py",
            "--file", str(processed_file_path),
            "--file-type", extraction_file_type,
            "--model", MODEL_FOR_EXTRACTION,
            "--output", str(output_file_path)
        ]
        
        # Pass the Mistral API URL as an environment variable to the subprocess
        env_vars = os.environ.copy()
        env_vars["MISTRAL_API_URL"] = MISTRAL_API_URL
        
        # Execute the script as a subprocess
        logger.info(f"Executing extraction script for file: {file.filename}")
        try:
            process = subprocess.run(command, check=True, capture_output=True, text=True, env=env_vars)
            logger.info(f"Script stdout: {process.stdout}")
            if process.stderr:
                logger.warning(f"Script stderr: {process.stderr}")
        except FileNotFoundError:
            logger.error("Extraction script 'run_extraction.py' not found.")
            raise HTTPException(status_code=500, detail="Internal server error: extraction script not found.")
        except subprocess.CalledProcessError as e:
            logger.error(f"Extraction script failed with exit code {e.returncode}: {e.stderr}")
            raise HTTPException(status_code=500, detail=f"Extraction failed: {e.stderr.strip()}")
        
        # Read the output and return it
        try:
            with open(output_file_path, "r", encoding="utf-8") as f:
                extracted_content = f.read()
            return {"status": "success", "extracted_content": extracted_content}
        except FileNotFoundError:
            logger.error(f"Output file not found at {output_file_path}")
            raise HTTPException(status_code=500, detail="Extraction completed, but the output file was not found.")

if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=5000)
