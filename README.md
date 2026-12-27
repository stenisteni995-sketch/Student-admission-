# AI multi-agent student admission system

## Run
    python -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate
    pip install -r requirements.txt
    export SECRET_KEY=... ADMIN_PASSWORD=...          # Windows PowerShell: $env:ADMIN_PASSWORD="..."
    flask --app app run
Open http://127.0.0.1:5000. `.env.example` lists the variables; it is not loaded automatically.

Gemini: create a key in Google AI Studio and set `GEMINI_API_KEY`. Without it, keyword routing and database answers are used.
Image OCR also needs the Tesseract program installed. Scanned PDFs are flagged for manual review.

## Test
    python -m pytest -q

## Architecture
```mermaid
flowchart TD
  S[Student] --> F[Flask] --> O[Orchestrator]
  O --> E[Enquiry] & L[Eligibility] & A[Application] & D[Document] & T[Tracking]
  E & L & A & D & T --> Tools[Allow-listed tools] --> DB[(SQLite)]
  E & O -. optional .-> G[Gemini]
  Admin --> F --> Dec[Approve or reject] --> DB
```
The schema is in `core.init()`. Courses and criteria are sample data: replace them with your college's.
