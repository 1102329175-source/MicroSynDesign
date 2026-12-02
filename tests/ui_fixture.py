"""Browser-test server: real Demo graph with paced tools so the browser observes overlapping work."""
import asyncio
from dataclasses import replace

from backend import workflow
from backend.main import create_app
from backend.tools.registry import TOOLS


def paced_tool(name, delay):
    spec = TOOLS[name]
    async def invoke(state, args):
        await asyncio.sleep(delay)
        output = spec.function(state, args)
        return await output if asyncio.iscoroutine(output) else output
    TOOLS[name] = replace(spec, function=invoke)


paced_tool("search_literature", 2.0)
paced_tool("query_strain", 2.0)
emit = workflow.emit_answer


async def paced_answer(run, paragraphs):
    for i, paragraph in enumerate(paragraphs):
        await emit(run, [("\n\n" if i else "") + paragraph])
        await asyncio.sleep(0.35)


workflow.emit_answer = paced_answer
app = create_app()
