import os
import shutil
from typing import TypedDict
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import fitz  # PyMuPDF
import docx  # python-docx
import chromadb
from rank_bm25 import BM25Okapi
from google import genai
from langgraph.graph import StateGraph, END

app = FastAPI(title="Intelligent Document Intelligence Platform API")

# Enable CORS for frontend UI interaction
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize ChromaDB Client
chroma_client = chromadb.HttpClient(host="localhost", port=8000)
collection = chroma_client.get_or_create_collection(
    name="document_intelligence_index",
    metadata={"hnsw:space": "cosine"}
)

EMBEDDING_MODEL = "gemini-embedding-2"
GENERATION_MODEL = "gemini-3.1-flash-lite"

class QueryRequest(BaseModel):
    query: str

def get_gemini_client():
    # ⚠️ RE-PASTE YOUR WORKING API KEY HERE ⚠️
    my_secret_key = "GOOGLE_API_KEY"
    return genai.Client(api_key=my_secret_key)

# ---------------------------------------------------------
# PHASE 1: DATA INGESTION
# ---------------------------------------------------------
def parse_pdf_semantically(file_path: str, filename: str) -> list:
    doc = fitz.open(file_path)
    chunks = []
    for page_num in range(len(doc)):
        page = doc.load_page(page_num)
        blocks = page.get_text("blocks")
        current_section = "Introduction/General"
        block_buffer = []
        for block in blocks:
            text = block[4].strip()
            if not text: continue
            is_heading = len(text) < 80 and (text.isupper() or text.endswith(':') or text.startswith(('Section', 'Chapter', 'Phase')))
            if is_heading:
                if block_buffer:
                    chunks.append({"text": " ".join(block_buffer), "metadata": {"source": filename, "page": page_num + 1, "section": current_section}})
                    block_buffer = []
                current_section = text
            else:
                block_buffer.append(text)
        if block_buffer:
            chunks.append({"text": " ".join(block_buffer), "metadata": {"source": filename, "page": page_num + 1, "section": current_section}})
    return chunks

def parse_docx_semantically(file_path: str, filename: str) -> list:
    doc = docx.Document(file_path)
    chunks = []
    current_section = "Introduction/General"
    text_buffer = []
    char_count = 0
    estimated_page = 1
    for para in doc.paragraphs:
        text = para.text.strip()
        if not text: continue
        is_heading = para.style.name.startswith('Heading') or (para.style.name == 'Normal' and len(text) < 80 and any(run.bold for run in para.runs))
        if is_heading:
            if text_buffer:
                chunks.append({"text": "\n".join(text_buffer), "metadata": {"source": filename, "page": estimated_page, "section": current_section}})
                text_buffer = []
            current_section = text
        else:
            text_buffer.append(text)
            char_count += len(text)
            if char_count > 2000:
                estimated_page += 1
                char_count = 0
    if text_buffer:
        chunks.append({"text": "\n".join(text_buffer), "metadata": {"source": filename, "page": estimated_page, "section": current_section}})
    return chunks

@app.post("/upload")
async def upload_document(file: UploadFile = File(...)):
    client = get_gemini_client()
    filename = file.filename
    ext = filename.split('.')[-1].lower()
    
    if ext not in ['pdf', 'docx']:
        raise HTTPException(status_code=400, detail="Unsupported format.")

    temp_dir = "temp_storage"
    os.makedirs(temp_dir, exist_ok=True)
    file_path = os.path.join(temp_dir, filename)
    
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    try:
        extracted_chunks = parse_pdf_semantically(file_path, filename) if ext == 'pdf' else parse_docx_semantically(file_path, filename)
        if not extracted_chunks: raise ValueError("No readable text found.")

        for idx, chunk in enumerate(extracted_chunks):
            embedding_response = client.models.embed_content(model=EMBEDDING_MODEL, contents=chunk["text"])
            collection.upsert(
                ids=[f"{filename}_chunk_{idx + 1}"],
                embeddings=[embedding_response.embeddings[0].values],
                metadatas=[chunk["metadata"]],
                documents=[chunk["text"]]
            )
        return {"filename": filename, "status": "Indexed successfully!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if os.path.exists(file_path): os.remove(file_path)

# ---------------------------------------------------------
# PHASE 3: LANGGRAPH MULTI-AGENT STATE DEFINITION
# ---------------------------------------------------------
class GraphState(TypedDict):
    query: str
    context: str
    draft_answer: str
    is_compliant: bool
    iterations: int
    critique: str

def drafter_agent(state: GraphState):
    client = get_gemini_client()
    prompt = f"""
    You are an expert Drafter. Answer the user's question using ONLY the provided context.
    If previous critiques exist, fix the draft to comply.
    
    Context: {state['context']}
    Question: {state['query']}
    Critique (if any): {state.get('critique', 'None')}
    """
    response = client.models.generate_content(model=GENERATION_MODEL, contents=prompt)
    return {"draft_answer": response.text, "iterations": state.get('iterations', 0) + 1}

def compliance_agent(state: GraphState):
    client = get_gemini_client()
    prompt = f"""
    You are a strict Compliance Auditor. Review the Draft Answer against the Source Context.
    Does the Draft Answer contain any information, numbers, or claims not explicitly stated in the Context?
    
    Source Context: {state['context']}
    Draft Answer: {state['draft_answer']}
    
    Respond strictly with "COMPLIANT" if it is perfectly accurate and grounded.
    If it contains hallucinations, respond with "REJECTED: [Explain the hallucination]".
    """
    response = client.models.generate_content(model=GENERATION_MODEL, contents=prompt).text
    
    if "COMPLIANT" in response.upper():
        return {"is_compliant": True, "critique": ""}
    else:
        return {"is_compliant": False, "critique": response}

def route_compliance(state: GraphState):
    if state["is_compliant"] or state["iterations"] >= 3:
        return END
    return "drafter"

# Build the Graph
workflow = StateGraph(GraphState)
workflow.add_node("drafter", drafter_agent)
workflow.add_node("compliance", compliance_agent)
workflow.set_entry_point("drafter")
workflow.add_edge("drafter", "compliance")
workflow.add_conditional_edges("compliance", route_compliance)
app_graph = workflow.compile()

# ---------------------------------------------------------
# PHASE 2 & 3: THE QUERY ENDPOINT
# ---------------------------------------------------------
@app.post("/query")
async def execute_query(payload: QueryRequest):
    client = get_gemini_client()

    try:
        # Phase 2: Hybrid Search (BM25 + RRF)
        all_data = collection.get()
        if not all_data['documents']: return {"answer": "No index found.", "confidence": 0, "citations": []}

        tokenized_corpus = [doc.lower().split() for doc in all_data['documents']]
        bm25_scores = BM25Okapi(tokenized_corpus).get_scores(payload.query.lower().split())
        bm25_top_ids = [all_data['ids'][i] for i in sorted(range(len(bm25_scores)), key=lambda i: bm25_scores[i], reverse=True)[:5]]

        query_vector = client.models.embed_content(model=EMBEDDING_MODEL, contents=payload.query).embeddings[0].values
        vector_top_ids = collection.query(query_embeddings=[query_vector], n_results=5)['ids'][0]

        rrf_scores = {}
        for rank, doc_id in enumerate(vector_top_ids): rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + 1 / (60 + rank + 1)
        for rank, doc_id in enumerate(bm25_top_ids): rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + 1 / (60 + rank + 1)
        top_3_ids = [doc_id for doc_id, score in sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)[:3]]

        context_block = ""
        retrieved_texts = []
        primary_meta = None
        for idx, doc_id in enumerate(top_3_ids):
            orig_idx = all_data['ids'].index(doc_id)
            doc_text = all_data['documents'][orig_idx]
            meta = all_data['metadatas'][orig_idx]
            retrieved_texts.append(doc_text)
            if idx == 0: primary_meta = meta
            context_block += f"\n--- SOURCE [{meta['source']} | {meta['section']} | Pg: {meta['page']}] ---\n{doc_text}\n"

        # Phase 3: Execute LangGraph
        initial_state = {
            "query": payload.query,
            "context": context_block,
            "draft_answer": "",
            "is_compliant": False,
            "iterations": 0,
            "critique": ""
        }
        
        final_state = app_graph.invoke(initial_state)

        return {
            "answer": final_state["draft_answer"],
            "confidence": 0.99 if final_state["is_compliant"] else 0.70,
            "citations": [
                {
                    "page": primary_meta['page'] if primary_meta else 0,
                    "section": primary_meta['section'] if primary_meta else "None",
                    "text": retrieved_texts[0][:120] + "..." if retrieved_texts else "N/A"
                }
            ]
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Query Execution Failure: {str(e)}")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8080, reload=True)