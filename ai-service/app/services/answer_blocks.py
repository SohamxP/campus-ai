"""Safe typed display blocks derived from final validated plain text, not executable markup."""
import re
from typing import Literal
from pydantic import BaseModel, Field

class AnswerBlock(BaseModel):
    kind: Literal["paragraph","heading","bullet","step","code","background"]
    text: str = Field(max_length=16000)


def answer_blocks(answer):
    blocks=[]
    code=None
    for raw in answer.splitlines():
        line=raw.strip()
        if line.startswith("```"):
            if code is None:
                code=[]
            else:
                blocks.append(AnswerBlock(kind="code",text="\n".join(code)))
                code=None
            continue
        if code is not None:
            code.append(raw)
            continue
        if not line:
            continue
        if line.lower().startswith("general academic background:"):
            kind="background";line=line.split(":",1)[1].strip()
        elif re.match(r"^#{1,6}\s+",line):
            kind="heading";line=re.sub(r"^#{1,6}\s+","",line)
        elif re.match(r"^[-*]\s+",line):
            kind="bullet";line=line[2:]
        elif re.match(r"^\d+[.)]\s+",line):
            kind="step"
        else:
            kind="paragraph"
        blocks.append(AnswerBlock(kind=kind,text=line))
        if len(blocks)>120:
            # Preserve the entire validated answer rather than silently dropping content.
            return [AnswerBlock(kind="paragraph",text=answer[:16000]).model_dump()]
    if code is not None:
        blocks.append(AnswerBlock(kind="code",text="\n".join(code)))
    return [b.model_dump() for b in blocks]
