# Intelligent Document Intelligence Platform

An enterprise-grade Hybrid RAG (Retrieval-Augmented Generation) system designed for accurate, citation-backed document Q&A.

## Key Features
- **Semantic Chunking:** Structural layout analysis for PDF/DOCX.
- **Hybrid Search:** Combines BM25 keyword matching with Vector embeddings via Reciprocal Rank Fusion (RRF).
- **Compliance Guardrails:** LangGraph multi-agent architecture to eliminate hallucinations.

## Tech Stack
- **Backend:** FastAPI, LangGraph, ChromaDB, Google Gemini GenAI
- **Frontend:** Next.js
- **Search:** Hybrid BM25 + Vector

## Installation
1. `cd backend && pip install -r requirements.txt`
2. Configure your `GOOGLE_API_KEY` in `main.py`
3. Start the backend: `python main.py`