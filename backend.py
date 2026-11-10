from fastapi import FastAPI
from pydantic import BaseModel


class Question(BaseModel):
    qn: str



app=FastAPI()

@app.get("/")
def home():
    print("Backend running")

@app.post("/answer")
def receieve_input(q: Question):
    question= q.qn
    answer= ...
    return {"Answer": answer}