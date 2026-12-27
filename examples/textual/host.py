import json
import os

from textual.app import App
from textual.widgets import Input


class Host(App):
    def compose(self):
        yield Input(placeholder="ready")

    def on_input_submitted(self, event):
        with open(os.environ["IMETAPE_RESULT_FILE"], "a", encoding="utf-8") as out:
            out.write(json.dumps(event.value) + "\n")
        event.input.value = ""


Host().run()
