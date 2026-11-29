from langchain.agents import create_agent
from langchain.tools import tool
from dotenv import load_dotenv
import langchain_openrouter
from langchain_groq import ChatGroq
from retrieval.hybrid import hybrid_search
import json
from pathlib import Path
from groq import Groq
import time
from retrieval.vector_store import dense_search
from retrieval.bm25_index import bm25_search
from retrieval.hybrid import hybrid_search

from verifier import verify

def timed(label, fn, *args, **kwargs):
    t = time.perf_counter()
    out = fn(*args, **kwargs)
    print(f"{label}: {time.perf_counter() - t:.1f}s")
    return out


load_dotenv()




load_dotenv()
model = ChatGroq(model="openai/gpt-oss-120b", temperature=0.0)

SYSTEM = """You are a legal research assistant for lawyers.
Answer ONLY from the sections provided. Never use outside knowledge.
Cite the section ID in square brackets after each statement, e.g. [ITA2000_S066C].
Quote numbers, periods and penalties exactly as the sections state them.
If the sections do not contain the answer, say "Not found in the provided sections" and explain what is missing. If there are any problems given about the generated text, try to rectify that too"""


# built once, when the module loads
sections = {}
for path in Path("processed").glob("*.json"):
    for r in json.load(open(path, encoding="utf-8")):
        sections[r["id"]] = {
            "act_name": r["act_name"],
            "section_number": r["section_number"],
            "text": r["text"],
        }



@tool
def get_ans(query: str) -> str:
    """Retrieves relevant sections and produces a cited answer from them."""
    ids = hybrid_search(query, "statutes", k=5)
    print("retrieved:", ids)                         # keep this while debugging

    context = "\n\n".join(
        f'[{i}] {sections[i]["act_name"]}, Section {sections[i]["section_number"]}\n'
        f'{sections[i]["text"][:6000]}'
        for i in ids if i in sections

    )
    input=[query,ids]
    problems=""
    response = model.invoke([
                ("system", SYSTEM),
                ("human", f"Question: {query}\n\nSections:\n{context}"),
            ])

    for i in range(5):
        stats=verify(context,response,model)
        if (stats[0]==True):
            break
        else:
            problems=stats[1]
            response = model.invoke([
                ("system", SYSTEM),
                ("human", f"Question: {query}\n\nSections:\n{context}\n Problems: {problems}"),
            ])
        

    if not context:
        return "Not found: no matching sections were retrieved."
    return response.content
    


agent = create_agent(
    model="openrouter:openrouter/free",
    tools=[get_ans],
    system_prompt="You are a helpful assistant"
)
qn="What is IT ACT?"
result = agent.invoke(
    {"messages": [ {"role":"user","content": qn}]}
)

print(result["messages"][-1].content_blocks[1]["text"])




