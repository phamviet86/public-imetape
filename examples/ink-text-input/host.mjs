import { appendFileSync } from "node:fs";
import React, { useState } from "react";
import { render } from "ink";
import TextInput from "ink-text-input";

function Host() {
  const [value, setValue] = useState("");
  const submit = (text) => {
    appendFileSync(process.env.IMETAPE_RESULT_FILE, JSON.stringify(text) + "\n");
    setValue("");
  };
  return React.createElement(TextInput, {
    value, onChange: setValue, onSubmit: submit, placeholder: "ready",
  });
}

render(React.createElement(Host));
