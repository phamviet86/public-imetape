import json
import os

from prompt_toolkit import PromptSession

session = PromptSession("ready> ")
while True:
    text = session.prompt()
    with open(os.environ["IMETAPE_RESULT_FILE"], "a", encoding="utf-8") as out:
        out.write(json.dumps(text) + "\n")
