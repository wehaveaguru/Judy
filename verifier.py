import re
from typing import Optional
from pydantic import BaseModel,Field
from langchain_core.messages import SystemMessage
from langchain_core.prompts import ChatPromptTemplate

class Verdict(BaseModel):
    supported: bool = Field(description= "If the claims made are true or not")
    evidence_id: Optional[str] = Field(default=None, description="ID of the section that supports it")
    issue: str = Field(default="", description="If unsupported: what is wrong or missing")

VERIFIER_SYSTEM = """You check a draft legal answer against the statutory sections it was written from.
Split the answer into individual factual claims. For each claim, decide whether the provided sections directly support it.
A claim is unsupported if it adds a number, period, penalty, condition or authority the sections do not state,
or attributes something to a section that does not say it. Do not use outside knowledge: judge only against the sections."""




def verify(context,ans,model):
    verifier_chain = ChatPromptTemplate.from_messages([
    SystemMessage(content=VERIFIER_SYSTEM),
    ("human", "Answer to check:\n{answer}\n\nSections:\n{context}"),
    ]) | model.with_structured_output(Verdict)

    verdict = verifier_chain.invoke({"answer": ans, "context": context})

    print(verdict.supported, verdict.issue)

    return [verdict.supported, verdict.issue]


