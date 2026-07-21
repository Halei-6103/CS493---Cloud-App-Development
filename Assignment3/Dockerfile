FROM python:3.11
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
ENV INSTANCE_CONNECTION_NAME='assignment3-halei:us-west1:assignment3-db'
ENV DB_NAME='review-db'
ENV DB_USER='appuser'
ENV DB_PASS=TripleTrouble3!
ENV GOOGLE_APPLICATION_CREDENTIALS='./key.json'
ENV PORT='8000'
EXPOSE 8000
CMD ["python", "main.py"]
