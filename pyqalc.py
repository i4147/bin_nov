#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a stdlib-only Termux command-line calculator (prog name qalc) that evaluates math expressions with constants and functions, converts units written as value"from to, and offers an interactive REPL plus output formatting options.

## Goal
A quick calculator for shell use on Android/Termux: evaluate an expression given as one or more arguments, print the formatted result; optionally run an interactive loop. Supports arithmetic, comparison-free math with a fixed function/constant namespace, unit conversion inside expressions via the syntax value"from_unit to_unit (a quote character separating the value from the source unit), and alternative output formats (hex, oct, bin, scientific). Decimal arithmetic context precision is set to 28 at import time.

## Interface
- class UnitConverter: class-level conversion tables as part of the contract:
  - LENGTH_TO_METERS: nm/nanometer 1e-9, um/micrometer 1e-6, mm/millimeter 0.001, cm/centimeter 0.01, dm/decimeter 0.1, m/meter 1, km/kilometer 1000, in/inch 0.0254, ft/foot 0.3048, yd/yard 0.9144, mi/mile 1609.34, au/ua 1.496e11, ly/lightyear 9.461e15.
  - MASS_TO_KG: mg/milligram 1e-6, g/gram 0.001, kg/kilogram 1, t/tonne/ton 1000, oz/ounce 0.0283495, lb/pound 0.453592.
  - VOLUME_TO_LITERS: ml/milliliter/cc 0.001, l/liter 1, cl/centiliter 0.01, dl/deciliter 0.1, "fl oz"/floz 0.0295735, pint 0.473176, quart 0.946353, gallon/gal 3.78541.
  - TEMP_UNITS: c, f, k, celsius, fahrenheit, kelvin.
  - convert(value: float, from_unit: str, to_unit: str) -> float (staticmethod): lowercases and strips both units; identical units return the value unchanged; both units in the same dimension table convert through the base unit (meters, kilograms, liters); temperature pairs use _convert_temperature; any other combination raises ValueError "Cannot convert between {from_unit} and {to_unit}".
  - _convert_temperature(value: float, from_unit: str, to_unit: str) -> float (staticmethod): works on the first letter of each unit; to kelvin: Celsius value + 273.15, Fahrenheit (value + 459.67) times 5/9, Kelvin unchanged; from kelvin: Celsius kelvin - 273.15, Fahrenheit kelvin times 9/5 - 459.67, Kelvin unchanged.
- class Calculator:
  - __init__ builds self.constants: pi and the Greek pi character, e, phi and the Greek phi character (golden ratio (1 + sqrt(5)) / 2), tau and the Greek tau character (2 pi), inf, nan; and self.functions: sin, cos, tan, asin/arcsin, acos/arccos, atan/arctan, sinh, cosh, tanh, sqrt, cbrt (cube root via x ** (1/3)), abs, log and log10 (both math.log10), log2, ln (math.log), exp, deg (math.degrees), rad (math.radians), floor, ceil, round, factorial.
  - _tokenize(self, expression: str) -> list: replaces every caret with the double-star power operator, then tokenizes with a verbose regex capturing numbers with optional exponent notation, identifiers, the single-character operators + - * / % and parentheses, the power operator, quote characters, and whitespace; whitespace tokens are dropped; all other tokens kept in order.
  - _parse_unit_conversion(self, tokens: list) -> list: scans for a numeric token followed by a double-quote token (the unit-conversion syntax); parses the number, treats the next token as the from-unit and, if the token after that exists and is not one of the operators + - * / % ( ), the to-unit; on success UnitConverter.convert is called and the converted value appended as a string, consuming all involved tokens; any failure leaves tokens untouched.
  - evaluate(self, expression: str) -> float | str: tokenize; an empty token list returns 0; run the unit-conversion pass; build a namespace of constants plus functions; evaluate the joined tokens with eval using an empty __builtins__ dict and that namespace; errors become strings: ZeroDivisionError "Error: Division by zero", ValueError "Error: {e}", NameError "Error: Unknown variable or function: {e}", SyntaxError "Error: Invalid expression syntax", any other exception "Error: {e}". Evaluation never raises to the caller.
  - format_result(self, result: float | str) -> str: strings pass through; bools as str; NaN as "NaN"; infinities as "inf" or "-inf"; integral floats as plain integers; magnitudes below 1e-10 (nonzero) or above 1e10 in 10-decimal scientific notation; otherwise a 15-decimal fixed rendering with trailing zeros and a trailing dot stripped.
- format_result_with_options(result: float | str, format_type: str = "auto") -> str: strings pass through unchanged; hex, oct, bin apply hex(), oct(), bin() to int(result) and fall back to str(result) when that fails; scientific renders floats as 10-decimal exponent notation; auto returns the input as-is.
- create_parser() -> argparse.ArgumentParser: prog "qalc", description "Quick command-line calculator with unit conversion support". Positional expression nargs="*" ("Mathematical expression to evaluate"). Flags: -f/--format choices auto, hex, oct, bin, scientific, default auto; -p/--precision int default 15; -d/--degrees store_true ("Use degrees instead of radians for trig functions"); -i/--interactive store_true.
- main() -> None. Entry raises SystemExit(main()).

## Behavior and Invariants
- One-shot mode: the positional words are joined with single spaces into one expression; evaluate, format_result, then format_result_with_options with the chosen format, and print the final string. With no expression and no -i, print help.
- Interactive mode: banner of three lines ("qalc - Quick Calculator (type 'quit' to exit)"; "Supports: +, -, *, /, %, **, sin, cos, tan, sqrt, log, etc."; the units hint 'Units: value"from_unit to_unit (e.g., 1024"kb mb)') plus a blank line; then a ">>> " prompt loop. quit, exit, or q (case-insensitive) ends the loop; empty input is ignored; each expression is evaluated and printed through the same formatting pipeline; Ctrl+C prints a blank line and "Exiting..." then ends; EOF ends silently. Interactive errors are the evaluate() error strings printed as results, never tracebacks.
- Evaluation safety: eval runs with an empty __builtins__ mapping, so only the constants/functions namespace is reachable; unknown names surface as the NameError message.
- -p/--precision is validated as int but currently has no observable effect on output (the decimal context is fixed at 28 and formatting uses fixed widths); see Known Issues. -d/--degrees is accepted but trig functions are plain math functions; see Known Issues.
- The unit-conversion syntax requires the quote token; conversions failing at runtime (unknown units, dimension mismatch) surface as the evaluate() ValueError string, and unconvertible token sequences are simply left in place for the evaluator to reject.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python. Include from __future__ import annotations.
- Stdlib only: argparse, decimal (getcontext, precision 28 set at module import), math, re. No third-party dependencies.
- Keep: the eval-based engine with a locked namespace, the tokenizer's caret-to-power replacement, the quote-based inline unit conversion pass, and the formatting rules above.

## Known Issues
- -p/--precision is inert: the original forces any truthy precision value to 28 and never uses it for rendering. Intended behavior: the flag should be accepted (default 15) and ideally drive the decimal width in format_result; it must not crash.
- -d/--degrees is documented as switching trig to degrees but the functions map to raw math.sin/cos/tan etc., so radians are always used. Intended behavior: when -d is set, trigonometric input is interpreted as degrees and inverse-trig results returned in degrees; without the flag, radians as now.
- The interactive banner example 1024"kb mb advertises data-size units that do not exist in the conversion tables, so that example fails with a conversion error. Intended behavior: either add a data-size table (kb, mb, gb, ...) to UnitConverter or change the example to supported units such as 1024"mm cm.
"""

from __future__ import annotations
import argparse
from decimal import getcontext
import math
import re


getcontext().prec = 28


class UnitConverter:
    LENGTH_TO_METERS = {
        "nm": 1e-09,
        "nanometer": 1e-09,
        "um": 1e-06,
        "micrometer": 1e-06,
        "mm": 0.001,
        "millimeter": 0.001,
        "cm": 0.01,
        "centimeter": 0.01,
        "dm": 0.1,
        "decimeter": 0.1,
        "m": 1,
        "meter": 1,
        "km": 1000.0,
        "kilometer": 1000.0,
        "in": 0.0254,
        "inch": 0.0254,
        "ft": 0.3048,
        "foot": 0.3048,
        "yd": 0.9144,
        "yard": 0.9144,
        "mi": 1609.34,
        "mile": 1609.34,
        "au": 149600000000.0,
        "ua": 149600000000.0,
        "ly": 9461000000000000.0,
        "lightyear": 9461000000000000.0,
    }
    MASS_TO_KG = {
        "mg": 1e-06,
        "milligram": 1e-06,
        "g": 0.001,
        "gram": 0.001,
        "kg": 1,
        "kilogram": 1,
        "t": 1000,
        "tonne": 1000,
        "ton": 1000,
        "oz": 0.0283495,
        "ounce": 0.0283495,
        "lb": 0.453592,
        "pound": 0.453592,
    }
    VOLUME_TO_LITERS = {
        "ml": 0.001,
        "milliliter": 0.001,
        "cc": 0.001,
        "l": 1,
        "liter": 1,
        "cl": 0.01,
        "centiliter": 0.01,
        "dl": 0.1,
        "deciliter": 0.1,
        "fl oz": 0.0295735,
        "floz": 0.0295735,
        "pint": 0.473176,
        "quart": 0.946353,
        "gallon": 3.78541,
        "gal": 3.78541,
    }
    TEMP_UNITS = {"c", "f", "k", "celsius", "fahrenheit", "kelvin"}

    @staticmethod
    def convert(value: float, from_unit: str, to_unit: str) -> float:
        from_unit = from_unit.lower().strip()
        to_unit = to_unit.lower().strip()
        if from_unit == to_unit:
            return value
        if from_unit in UnitConverter.LENGTH_TO_METERS and to_unit in UnitConverter.LENGTH_TO_METERS:
            meters = value * UnitConverter.LENGTH_TO_METERS[from_unit]
            return meters / UnitConverter.LENGTH_TO_METERS[to_unit]
        if from_unit in UnitConverter.MASS_TO_KG and to_unit in UnitConverter.MASS_TO_KG:
            kg = value * UnitConverter.MASS_TO_KG[from_unit]
            return kg / UnitConverter.MASS_TO_KG[to_unit]
        if from_unit in UnitConverter.VOLUME_TO_LITERS and to_unit in UnitConverter.VOLUME_TO_LITERS:
            liters = value * UnitConverter.VOLUME_TO_LITERS[from_unit]
            return liters / UnitConverter.VOLUME_TO_LITERS[to_unit]
        if from_unit in UnitConverter.TEMP_UNITS and to_unit in UnitConverter.TEMP_UNITS:
            return UnitConverter._convert_temperature(value, from_unit, to_unit)
        raise ValueError(f"Cannot convert between {from_unit} and {to_unit}")

    @staticmethod
    def _convert_temperature(value: float, from_unit: str, to_unit: str) -> float:
        from_unit = from_unit[0].lower()
        to_unit = to_unit[0].lower()
        if from_unit == "c":
            kelvin = value + 273.15
        elif from_unit == "f":
            kelvin = (value + 459.67) * 5 / 9
        else:
            kelvin = value
        if to_unit == "c":
            return kelvin - 273.15
        elif to_unit == "f":
            return kelvin * 9 / 5 - 459.67
        else:
            return kelvin


class Calculator:
    def __init__(self):
        self.constants = {
            "pi": math.pi,
            "π": math.pi,
            "e": math.e,
            "phi": (1 + math.sqrt(5)) / 2,
            "φ": (1 + math.sqrt(5)) / 2,
            "tau": 2 * math.pi,
            "τ": 2 * math.pi,
            "inf": float("inf"),
            "nan": float("nan"),
        }
        self.functions = {
            "sin": math.sin,
            "cos": math.cos,
            "tan": math.tan,
            "asin": math.asin,
            "arcsin": math.asin,
            "acos": math.acos,
            "arccos": math.acos,
            "atan": math.atan,
            "arctan": math.atan,
            "sinh": math.sinh,
            "cosh": math.cosh,
            "tanh": math.tanh,
            "sqrt": math.sqrt,
            "cbrt": lambda x: x ** (1 / 3),
            "abs": abs,
            "log": math.log10,
            "log10": math.log10,
            "log2": math.log2,
            "ln": math.log,
            "exp": math.exp,
            "deg": math.degrees,
            "rad": math.radians,
            "floor": math.floor,
            "ceil": math.ceil,
            "round": round,
            "factorial": math.factorial,
        }

    def _tokenize(self, expression: str) -> list:
        expression = expression.replace("^", "**")
        pattern = r"\n            (\d+\.?\d*(?:[eE][+-]?\d+)?)|  # Numbers (including scientific notation)\n            ([a-zA-Z_]\w*)|                 # Variables/functions/units\n            ([+\-*/%()])|                   # Operators and parentheses\n            (\*\*)|                          # Power operator\n            (\"|\')|                          # Quote characters (for unit conversion)\n            (\s+)                            # Whitespace\n        "
        tokens = []
        for match in re.finditer(pattern, expression, re.VERBOSE):
            token = match.group()
            if token and (not token.isspace()):
                tokens.append(token)
        return tokens

    def _parse_unit_conversion(self, tokens: list) -> list:
        result = []
        i = 0
        while i < len(tokens):
            if i + 2 < len(tokens) and tokens[i + 1] == '"':
                value_str = tokens[i]
                try:
                    value = float(value_str)
                    from_unit = tokens[i + 2]
                    to_unit = tokens[i + 3] if i + 3 < len(tokens) and tokens[i + 3] not in "+-*/%()" else None
                    if to_unit:
                        converted = UnitConverter.convert(value, from_unit, to_unit)
                        result.append(str(converted))
                        i += 4
                        continue
                except (ValueError, IndexError):
                    pass
            result.append(tokens[i])
            i += 1
        return result

    def evaluate(self, expression: str) -> float | str:
        try:
            tokens = self._tokenize(expression)
            if not tokens:
                return 0
            tokens = self._parse_unit_conversion(tokens)
            namespace = self.constants.copy()
            namespace.update(self.functions)
            expr_str = "".join(tokens)
            result = eval(expr_str, {"__builtins__": {}}, namespace)
            return result
        except ZeroDivisionError:
            return "Error: Division by zero"
        except ValueError as e:
            return f"Error: {e!s}"
        except NameError as e:
            return f"Error: Unknown variable or function: {e!s}"
        except SyntaxError:
            return "Error: Invalid expression syntax"
        except Exception as e:
            return f"Error: {e!s}"

    def format_result(self, result: float | str) -> str:
        if isinstance(result, str):
            return result
        if isinstance(result, bool):
            return str(result)
        if math.isnan(result):
            return "NaN"
        if math.isinf(result):
            return "inf" if result > 0 else "-inf"
        if isinstance(result, float) and result.is_integer():
            return str(int(result))
        if (abs(result) < 1e-10 and result != 0) or abs(result) > 10000000000.0:
            return f"{result:.10e}"
        else:
            formatted = f"{result:.15f}".rstrip("0").rstrip(".")
            return formatted


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="qalc", description="Quick command-line calculator with unit conversion support", add_help=True
    )
    parser.add_argument("expression", nargs="*", help="Mathematical expression to evaluate")
    parser.add_argument(
        "-f",
        "--format",
        choices=["auto", "hex", "oct", "bin", "scientific"],
        default="auto",
        help="Output format (default: auto)",
    )
    parser.add_argument("-p", "--precision", type=int, default=15, help="Decimal precision (default: 15)")
    parser.add_argument(
        "-d", "--degrees", action="store_true", help="Use degrees instead of radians for trig functions"
    )
    parser.add_argument("-i", "--interactive", action="store_true", help="Start interactive calculator mode")
    return parser


def format_result_with_options(result: float | str, format_type: str = "auto") -> str:
    if isinstance(result, str):
        return result
    if format_type == "hex":
        try:
            return hex(int(result))
        except (ValueError, TypeError):
            return str(result)
    elif format_type == "oct":
        try:
            return oct(int(result))
        except (ValueError, TypeError):
            return str(result)
    elif format_type == "bin":
        try:
            return bin(int(result))
        except (ValueError, TypeError):
            return str(result)
    elif format_type == "scientific":
        if isinstance(result, float):
            return f"{result:.10e}"
        return str(result)
    return result


def main():
    parser = create_parser()
    args = parser.parse_args()
    calculator = Calculator()
    if args.precision:
        args.precision = 28
    if args.interactive:
        print("qalc - Quick Calculator (type 'quit' to exit)")
        print("Supports: +, -, *, /, %, **, sin, cos, tan, sqrt, log, etc.")
        print('Units: value"from_unit to_unit (e.g., 1024"kb mb)')
        print()
        while True:
            try:
                expr = input(">>> ").strip()
                if expr.lower() in ("quit", "exit", "q"):
                    break
                if not expr:
                    continue
                result = calculator.evaluate(expr)
                formatted = calculator.format_result(result)
                formatted = format_result_with_options(formatted, args.format)
                print(formatted)
            except KeyboardInterrupt:
                print("\nExiting...")
                break
            except EOFError:
                break
    elif args.expression:
        expression = " ".join(args.expression)
        result = calculator.evaluate(expression)
        formatted = calculator.format_result(result)
        formatted = format_result_with_options(formatted, args.format)
        print(formatted)
    else:
        parser.print_help()


if __name__ == "__main__":
    raise SystemExit(main())
