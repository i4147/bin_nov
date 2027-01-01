#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a calculator with two front ends sharing one evaluator: a Textual keypad app for interactive use and a CLI expression mode, both built on four basic operations with Unicode operator symbols.

## Goal
With command-line arguments the module evaluates one arithmetic expression (for example 1024*1024, "10 / 3", "5.5 + 2.5") and prints "{num1} {op} {num2} = {result}" using ASCII operator glyphs (+, -, *, /) and rendering integer-valued numbers without a decimal point; exit 0 on success, 1 on usage, parse, or calculation errors with a helpful message. Without arguments it launches a Textual app (quit binding "q") hosting the keypad calculator.

## Interface
- class Display(Static): DEFAULT_CSS gives a one-row bordered, right-aligned, bold panel; starts showing "0"; update_display(text: str) stores .value and refreshes.
- class Calculator(Static): DEFAULT_CSS sizes the app to width 50 with a 4 by 5 button grid (gutter 1) and distinct operator, equals, and clear button styles; state fields left_operand, operator, new_input; compose yields the Display plus a Grid(id="button-grid") containing buttons C, divide, multiply, minus, digits 7-9, plus, 4-6, equals, 1-3, decimal, zero, and one disabled blank filler button; on_button_pressed(event: Button.Pressed) implements the state machine; _calculate(left: float, operator: str, right: float) -> str.
- parse_expression(expr) -> tuple of three strings, or three Nones: strip spaces, then match number operator number where numbers are digits and dots and operators include + - * / and their Unicode minus, multiply, and divide glyphs.
- evaluate_cli(args) -> bool.
- Operators are stored internally as the Unicode glyphs for minus, multiply, and divide; plus stays "+".

## Behavior & Invariants
- _calculate: division by zero or an unknown operator returns "Error"; integer-valued results render as integers, others with 10 significant digits; any exception returns "Error".
- TUI: clear resets the display to "0" and clears pending state; equals requires a stored left operand and operator and uses the current display as the right operand; pressing an operator first chains any pending operation (when a new number was typed since), then stores the left operand and sets the new operator; decimal input is ignored when the display already contains a dot; after an operator the next digit replaces the display (a leading dot becomes "0."); input length caps at 12 characters.
- CLI: the space-joined arguments must match the expression pattern; on failure with fewer than three arguments print a usage block (usage line plus six example lines), otherwise parse three arguments as float, operator, float ("Error: Invalid expression format" plus an example line on failure); a numeric failure in matched form prints "Error: Invalid numbers in expression"; an unsupported operator prints "Error: Unsupported operator '{op}'" plus the supported list; an "Error" result prints "Error: Invalid calculation (division by zero?)"; success prints the equation and returns True.

## Constraints
Stdlib re, sys. Third-party textual (App, ComposeResult, Button, Static; Grid imported inside compose).  and from __future__ import annotations required. The TUI branch runs only when no argv arguments exist; CLI mode exits 0 or 1 via sys.exit.
"""

from __future__ import annotations
import re
import sys

from textual.app import App, ComposeResult
from textual.widgets import Button, Static


class Display(Static):
    DEFAULT_CSS = "\n    Display {\n        width: 1fr;\n        height: 3;\n        content-align: right middle;\n        background: $surface;\n        border: solid $primary;\n        text-style: bold;\n    }\n    "

    def __init__(self) -> None:
        super().__init__("0")
        self.value = "0"

    def update_display(self, text: str) -> None:
        self.value = text
        self.update(text)


class Calculator(Static):
    DEFAULT_CSS = "\n    Calculator {\n        width: 50;\n        height: auto;\n        border: solid $accent;\n        background: $panel;\n    }\n\n    #button-grid {\n        width: 1fr;\n        height: auto;\n        grid-size: 4 5;\n        grid-gutter: 1 1;\n        padding: 1;\n    }\n\n    Button {\n        width: 1fr;\n        height: 3;\n    }\n\n    Button.operator {\n        background: $accent 80%;\n    }\n\n    Button.equals {\n        background: $success 80%;\n    }\n\n    Button.clear {\n        background: $error 80%;\n    }\n    "

    def __init__(self) -> None:
        super().__init__()
        self.display_widget = Display()
        self.left_operand = None
        self.operator = None
        self.new_input = True

    def compose(self) -> ComposeResult:
        from textual.containers import Grid

        yield self.display_widget
        with Grid(id="button-grid"):
            yield Button("C", id="clear", classes="clear")
            yield Button("÷", id="divide", classes="operator")
            yield Button("×", id="multiply", classes="operator")
            yield Button("−", id="minus", classes="operator")
            yield Button("7")
            yield Button("8")
            yield Button("9")
            yield Button("+", id="plus", classes="operator")
            yield Button("4")
            yield Button("5")
            yield Button("6")
            yield Button("=", id="equals", classes="equals")
            yield Button("1")
            yield Button("2")
            yield Button("3")
            yield Button(".", id="decimal")
            yield Button("0", id="zero")
            yield Button("", disabled=True)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id
        button_label = str(event.button.label)
        if button_id == "clear":
            self.display_widget.update_display("0")
            self.left_operand = None
            self.operator = None
            self.new_input = True
            return
        if button_id == "equals":
            if self.left_operand is not None and self.operator is not None:
                right_operand = float(self.display_widget.value)
                result = self._calculate(self.left_operand, self.operator, right_operand)
                self.display_widget.update_display(result)
                self.left_operand = None
                self.operator = None
                self.new_input = True
            return
        if button_id in ("plus", "minus", "multiply", "divide"):
            current_value = float(self.display_widget.value)
            if self.left_operand is not None and self.operator is not None and (not self.new_input):
                result = self._calculate(self.left_operand, self.operator, current_value)
                self.display_widget.update_display(result)
                self.left_operand = float(result)
            else:
                self.left_operand = current_value
            operator_map = {"plus": "+", "minus": "−", "multiply": "×", "divide": "÷"}
            self.operator = operator_map[button_id]
            self.new_input = True
            return
        if button_label in "0123456789" or button_id == "decimal":
            if button_id == "decimal":
                if "." in self.display_widget.value:
                    return
                button_label = "."
            if self.new_input:
                if button_label == ".":
                    self.display_widget.update_display("0.")
                else:
                    self.display_widget.update_display(button_label)
                self.new_input = False
            else:
                current = self.display_widget.value
                if len(current) < 12:
                    self.display_widget.update_display(current + button_label)

    def _calculate(self, left: float, operator: str, right: float) -> str:
        try:
            if operator == "+":
                result = left + right
            elif operator == "−":
                result = left - right
            elif operator == "×":
                result = left * right
            elif operator == "÷":
                if right == 0:
                    return "Error"
                result = left / right
            else:
                return "Error"
            if result == int(result):
                return str(int(result))
            else:
                return f"{result:.10g}"
        except Exception:
            return "Error"


def parse_expression(expr):
    expr = expr.replace(" ", "")
    pattern = r"^([\d.]+)\s*([+\-*/×÷])\s*([\d.]+)$"
    match = re.match(pattern, expr)
    if match:
        return (match.group(1), match.group(2), match.group(3))
    return (None, None, None)


def evaluate_cli(args):
    expr = " ".join(args)
    num1_str, operator, num2_str = parse_expression(expr)
    if num1_str is None:
        if len(args) < 3:
            print("Usage: python calc.py <expression>")
            print("Examples:")
            print("  python calc.py 1024 * 1024")
            print("  python calc.py 1024*1024")
            print("  python calc.py 10 / 3")
            print("  python calc.py 10/3")
            print("  python calc.py 5.5 + 2.5")
            print("  python calc.py 5.5+2.5")
            return False
        try:
            num1 = float(args[0])
            operator = args[1]
            num2 = float(args[2])
            num1_str = str(num1)
            num2_str = str(num2)
        except (ValueError, IndexError):
            print("Error: Invalid expression format")
            print("Examples: 1024*1024 or 1024 * 1024")
            return False
    else:
        try:
            num1 = float(num1_str)
            num2 = float(num2_str)
        except ValueError:
            print("Error: Invalid numbers in expression")
            return False
    operator_map = {"+": "+", "-": "−", "*": "×", "/": "÷", "×": "×", "÷": "÷"}
    if operator not in operator_map:
        print(f"Error: Unsupported operator '{operator}'")
        print("Supported operators: +, -, *, /, ×, ÷")
        return False
    mapped_operator = operator_map[operator]
    calc = Calculator()
    result = calc._calculate(num1, mapped_operator, num2)
    if result == "Error":
        print("Error: Invalid calculation (division by zero?)")
        return False
    operator_display = {"+": "+", "−": "-", "×": "*", "÷": "/"}
    num1_str = str(int(num1)) if num1 == int(num1) else str(num1)
    num2_str = str(int(num2)) if num2 == int(num2) else str(num2)
    print(f"{num1_str} {operator_display.get(mapped_operator, operator)} {num2_str} = {result}")
    return True


if __name__ == "__main__":
    if len(sys.argv) > 1:
        success = evaluate_cli(sys.argv[1:])
        sys.exit(0 if success else 1)
    else:

        class CalcApp(App):
            BINDINGS = [("q", "quit", "Quit")]

            def compose(self) -> ComposeResult:
                yield Calculator()

        app = CalcApp()
        app.run()
