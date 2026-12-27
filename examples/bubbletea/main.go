package main

import (
	"encoding/json"
	"log"
	"os"

	"charm.land/bubbles/v2/textinput"
	tea "charm.land/bubbletea/v2"
)

type host struct{ input textinput.Model }

func (h host) Init() tea.Cmd { return h.input.Focus() }

func (h host) Update(msg tea.Msg) (tea.Model, tea.Cmd) {
	if key, ok := msg.(tea.KeyPressMsg); ok {
		switch key.String() {
		case "ctrl+c":
			return h, tea.Quit
		case "enter":
			record(h.input.Value())
			h.input.Reset()
			return h, nil
		}
	}
	var cmd tea.Cmd
	h.input, cmd = h.input.Update(msg)
	return h, cmd
}

func (h host) View() tea.View { return tea.NewView(h.input.View()) }

func record(text string) {
	line, err := json.Marshal(text)
	if err != nil {
		log.Fatal(err)
	}
	out, err := os.OpenFile(os.Getenv("IMETAPE_RESULT_FILE"), os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o644)
	if err != nil {
		log.Fatal(err)
	}
	defer out.Close()
	if _, err := out.Write(append(line, '\n')); err != nil {
		log.Fatal(err)
	}
}

func main() {
	input := textinput.New()
	input.Placeholder = "ready"
	input.SetVirtualCursor(false)
	input.Focus()
	if _, err := tea.NewProgram(host{input}).Run(); err != nil {
		log.Fatal(err)
	}
}
