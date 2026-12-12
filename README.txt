AI Voice Agent - corrected split version

FILES
- main.py: Streamlit dashboard
- api.py: FastAPI routes
- backend.py: shared database and Gemini logic
- requirements.txt: dependencies

IMPORTANT
1. Keep your existing .env file in this folder. Do NOT share it.
2. Your .env must contain:
   GEMINI_API_KEY=your_actual_key
   (Do not include quotes unless your key requires them.)
3. Keep your existing chat_history.db in this folder; backend.py includes safe additive DB migrations.

RUN DASHBOARD (Terminal 1, project folder, venv activated):
python -m streamlit run main.py

Open the Local URL printed by Streamlit, normally http://localhost:8501

RUN API (Terminal 2, same project folder, venv activated):
python -m uvicorn api:api --reload

API health: http://127.0.0.1:8000/api/health
API docs: http://127.0.0.1:8000/docs

Do not open port 8000 as the Streamlit dashboard. Port 8501 is the dashboard.
WhatsApp routes are placeholders until Meta WhatsApp Business credentials and webhook setup are configured.
