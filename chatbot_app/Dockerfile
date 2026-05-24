FROM python:3.11-slim
WORKDIR /app
COPY chatbot_app/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Copy SDK dependency and frontend files
COPY sdk/ ./sdk/
COPY chatbot_app/ ./chatbot_app/
EXPOSE 8501
WORKDIR /app/chatbot_app
CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0"]
