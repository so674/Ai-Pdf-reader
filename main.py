import io
import os
from openai import OpenAI
from datetime import datetime, timezone
from pypdf import PdfReader
from fastapi import FastAPI, HTTPException, UploadFile , File
from pydantic import BaseModel
from database import clint, documents_collection,chats_collection
from bson import ObjectId
from pypdf import PdfReader
from fastapi.responses import  FileResponse
MAX_FILE_SIZE = 10 * 1024 * 1024

app = FastAPI(title="AI PDF Reader API")

ai_client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=os.getenv("NVIDIA_API_KEY")
)


class QuestionRequest(BaseModel):
    document_id: str
    question: str


@app.get("/")
def read_root():
    return {"status": "online",
            "message": "welcome to the AI PDF Reader API!"}


@app.get("/health")
def check_database_health():
    try:
        clint.admin.command("ping")
        return {"status": "healthy", "database": "connected"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database is not found or connected: {str(e)}")


@app.get("/documents")
def get_all_document():
    documents = []
    for document in documents_collection.find():
        documents.append({
            "id": str(document["_id"]),
            "filename": document.get("filename", "unknown"),
            "page_count": document.get("page_count", 0)
        })
    return {"documents": documents}
            
         
@app.post("/upload-pdf")
async def upload_pdf(file:UploadFile = File(...)):
    #validate file extection
    if not file.filename or not file.filename.lower().endswith("pdf"):
        raise HTTPException (status_code= 400 , detail="Only PDF files(.pdf) are allows")
    
    #read file bytes and check size
    
    file_bytes = await file.read()
    if len (file_bytes) == 0:
        raise HTTPException(status_code = 400 , detail="file is empty")
    if len (file_bytes) > MAX_FILE_SIZE:
        raise HTTPException(status_code=400, detail="file graterthan 10 MB")


    # Extract text page by page.
    try:
        pdf_reader = PdfReader(io.BytesIO(file_bytes))
        pages = []
        full_text_parts = []

        for index, page in enumerate(pdf_reader.pages, start=1):
            page_text = page.extract_text() or ""
            pages.append({"page_number": index, "text": page_text})
            if page_text.strip():
                full_text_parts.append(f"[Page {index}]\n{page_text}")

        full_text = "\n\n".join(full_text_parts)
        if not full_text.strip():
            raise HTTPException(
                status_code=400,
                detail="No reliable text found. This PDF may be a scanned image",
            )
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=400, detail="Failed to read the PDF")

    documents_record = {
        "filename": file.filename,
        "page_count": len(pages),
        "pages": pages,
        "full_text": full_text,
        "uploaded_at": datetime.now(timezone.utc).isoformat(),
    }
    result = documents_collection.insert_one(documents_record)

    return {
        "message": "PDF uploaded and processed successfully",
        "document_id": str(result.inserted_id),
        "filename": file.filename,
        "page_count": len(pages),
        "preview": full_text[:200] + "..." if len(full_text) > 200 else full_text,
    }
    
         
#ai generated code starts here...         
@app.post("/ask")
def ask_question(payload: QuestionRequest):
    if not ObjectId.is_valid(payload.document_id):
        raise HTTPException(status_code=400, detail="Invalid document ID format")

    doc = documents_collection.find_one({"_id": ObjectId(payload.document_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    if not payload.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty")

    pdf_text = doc.get("full_text", "")[:24000]

    try:
        completion = ai_client.chat.completions.create(
            model="nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a helpful PDF assistant. Answer the user's question "
                        "using ONLY the provided PDF text. Cite the page number like [Page 1] "
                        "when possible. If the answer is not in the document, say so clearly."
                    )
                },
                {
                    "role": "user",
                    "content": f"PDF Content:\n{pdf_text}\n\nQuestion: {payload.question}"
                }
            ],
            temperature=0.2,
            max_tokens=512
        )
        answer = completion.choices[0].message.content
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"AI service error: {str(e)}")

    chats_collection.insert_one({
        "document_id": payload.document_id,
        "filename": doc.get("filename", "Unknown"),
        "question": payload.question,
        "answer": answer,
        "asked_at": datetime.now(timezone.utc).isoformat()
    })

    return {
        "document_id": payload.document_id,
        "filename": doc.get("filename"),
        "question": payload.question,
        "answer": answer
    }
#to here for asking qus by the help of NVIDIA         
  
  
#make the history for the previous chat (AI generated code)
@app.get("/chats/{document_id}")
def get_chat_history(document_id: str):
    if not ObjectId.is_valid(document_id):
        raise HTTPException(status_code=400, detail="Invalid document ID format")

    history = []
    for chat in chats_collection.find({"document_id": document_id}).sort("asked_at", 1):
        history.append({
            "id": str(chat["_id"]),
            "question": chat.get("question", ""),
            "answer": chat.get("answer", ""),
            "asked_at": chat.get("asked_at", "")
        })

    return {"document_id": document_id, "history": history}


@app.get("/app")
def serve_ui():
    return FileResponse("static/index.html")

#End here             
@app.delete("/documents/{document_id}")
def delete_document(document_id : str):
    if not ObjectId.is_valid(document_id):
        raise HTTPException(status_code = 400  , details="Invalide document ID format")
                
    result = documents_collection.delete_one({"_id":ObjectId(document_id)})
    
    if result.deleted_count == 0:
        raise HTTPException(status_code= 404 , detail="Document not found")
    
    return{"Message":"Document deleted successfully"}    