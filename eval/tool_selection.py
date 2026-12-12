import argparse
import json
import subprocess
from pathlib import Path

from eval.public_memory import Model

CASES = [
    ("Start a new coding session in the payments project", "cognex_start_session"),
    ("Load prior progress as I begin today's session", "cognex_start_session"),
    ("Begin work and retrieve the last session summary", "cognex_start_session"),
    ("End this session and save a short summary", "cognex_end_session"),
    ("Finish the session with a list of failing tests", "cognex_end_session"),
    ("Record progress and close this coding session", "cognex_end_session"),
    ("Remember my preference for pytest in this project", "memory_add"),
    ("Save a durable fact about the database", "memory_add"),
    ("Store a lesson about retrying migrations", "memory_add"),
    ("Search memories about the staging cluster", "recall memory_search"),
    ("Find earlier decisions about deployment", "recall ledger_find_similar"),
    ("Look up what I remember about this bug", "recall memory_search memory_get_context"),
    ("Record a rejected option and its reason", "note_reasoning ledger_record"),
    ("Write down the assumption about rate limits", "note_reasoning unit_commit"),
    ("Raise an open question for my next coding session", "note_reasoning question_raise"),
    ("Resolve an open question using the stored answer", "question_resolve"),
    ("Mark that question answered with a memory reference", "question_resolve"),
    ("Close the outstanding question by ID", "question_resolve"),
    ("Create a signed handoff for another agent", "handoff_create"),
    ("Package the current goals and in-flight operations", "handoff_create"),
    ("Generate a handoff manifest for tomorrow", "handoff_create"),
    ("Resume the signed handoff", "handoff_resume"),
    ("Verify and open this handoff manifest", "handoff_resume"),
    ("Restore a colleague's goals from their manifest", "handoff_resume"),
]


CHALLENGE = [
    ("I'm taking over billing this morning. Open a fresh work session and show me where the last engineer stopped.", "cognex_start_session"),
    ("I'm logging off. Wrap up today's work with the failing webhook test and the next debugging step.", "cognex_end_session"),
    ("Replace billing memory ab12cd34 with our new migration policy effective July 1, retaining the old version.", "memory_add"),
    ("For future reviews, remember that I prefer one commit per fix.", "memory_add"),
    ("What did we decide last sprint about rotating the webhook secret?", "recall"),
    ("Follow the corrections to billing memory ab12cd34 and show me the latest version.", "recall"),
    ("Which release policy was in force on May 12 based only on what we knew by June 1?", "recall"),
    ("Document why we ruled out a second retry loop in the worker.", "note_reasoning"),
    ("Leave this unresolved for the next engineer: should retries survive a regional failover?", "note_reasoning"),
    ("Link existing decision d91 as the answer to outstanding question q8.", "question_resolve"),
    ("Prepare a signed transfer of my unfinished schema rollout and remaining checks to the night shift.", "handoff_create"),
    ("I have the previous agent's serialized manifest. Check its signature and show me the pending operations.", "handoff_resume"),
]


def evaluate(model, python, cases):
    code = (
        "import json; from cognex_mcp.tools import list_all_tools; "
        "print(json.dumps({t.name:t.description for t in list_all_tools()}))"
    )
    tools = json.loads(subprocess.check_output([python, "-I", "-c", code]))
    picks = []
    for query, expected in cases:
        def score(name, query=query):
            text = name.replace("_", " ") + ". " + tools[name]
            return float(model.run(query, text)[1][0][0, 0])

        picks.append(max(tools, key=score))
    correct = sum(pick in expected.split() for pick, (_, expected) in zip(picks, cases))
    print(json.dumps(dict(tools=len(tools), correct=correct, cases=len(cases), selected=picks)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("model", type=Path)
    parser.add_argument("python", nargs="+")
    args = parser.parse_args()
    selector = Model(args.model, 128)
    for interpreter in args.python:
        evaluate(selector, interpreter, CASES)
        evaluate(selector, interpreter, CHALLENGE)
