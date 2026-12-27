import { appendFileSync } from "node:fs";
import React, { useState } from "react";
import { render } from "ink";
import { TextInput } from "@inkjs/ui";

function Host() {
  const [round, setRound] = useState(0);
  const submit = (text) => {
    appendFileSync(process.env.IMETAPE_RESULT_FILE, JSON.stringify(text) + "\n");
    setRound((n) => n + 1); // the component is uncontrolled: a new key empties it
  };
  return React.createElement(TextInput, { key: round, onSubmit: submit, placeholder: "ready" });
}

render(React.createElement(Host));
