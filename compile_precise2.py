#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a build helper that writes print-style.css, inlining the Inter and JetBrains Mono font files found in the current directory as base64 data URIs inside @font-face rules.

## Interface
- get_font_b64_or_fallback(filename) -> str: when the file does not exist in the cwd, print two warning lines ("Warning: '{filename}' not found in current directory." and "   WeasyPrint will fall back to default system typography for this style.", the first prefixed with a warning emoji) and return the empty string; otherwise return the base64 encoding of the raw bytes as a utf-8 string.
- build_precise_css() -> None: prints "Parsing typography file tree..."; gathers five fonts from the cwd: Inter-Regular.ttf, Inter-Bold.ttf, Inter-Italic.ttf, Inter-BoldItalic.ttf, JetBrainsMono-Regular.ttf; emits one @font-face block per present font (font-family 'Inter' for the first four with font-style normal, normal, italic, italic and font-weight 400, 700, 400, 700; 'JetBrains Mono' normal 400 for the mono file; each with src url(data:font/truetype;charset=utf-8;base64,{payload}) format('truetype')); blocks joined by blank lines; writes the full stylesheet to print-style.css (utf-8) in the cwd and prints a blank line plus "Process Complete! Output saved to: print-style.css" (party emoji prefix).
- Entry point runs build_precise_css() directly: no CLI arguments, no exit-code contract.

## CSS content contract (print-style.css)
- Banner comment "1. PRECISION FONT REGISTRATION (AUTOMATICALLY INLINED)" followed by the font-face blocks.
- Base typography: html and body with zero margin and padding, font-family 'Inter', -apple-system, sans-serif, font-size 10.5pt, weight 400, line-height 1.6, plus -webkit-print-color-adjust: exact; h1-h4 in 'Inter' bold with page-break-after avoid; h1 26pt with letter-spacing -0.02em and 20pt bottom margin; h2 18pt with a 0.75pt bottom rule and 24pt/12pt margins; h3 14pt with 18pt/8pt margins; paragraphs justified with 10pt bottom margin.
- Code: code, pre, kbd, samp in 'JetBrains Mono' 9pt, left-to-right, pre-wrap; pre blocks with background color, 0.5pt border, 4px radius, 10pt 12pt padding and page-break-inside avoid; inline p code with background color, 2pt 4pt padding and 3px radius.
- Emphasis variants: em/i italic, strong/b bold, and combined bold-italic for nested pairs.
- Paged media: @page A4 portrait with margins 25mm 20mm 20mm 20mm; @top-left "Official Document Title" 8.5pt with a bottom rule; @top-right "Confidential" bold 8.5pt; @bottom-left "Generated Document" 8pt; @bottom-right "Page " counter(page) " of " counter(pages); @page :first with margin-top 20mm and normal (empty) top boxes.
- Structure: .page-break forcing a break; tables full width, collapsed, 16pt bottom margin; tr with page-break-inside avoid; thead as table-header-group; th and td with 8pt 10pt padding at 9.5pt and bottom rules (2pt for th, 1px for td).

## Known Issues
- Several declarations in the original template were emitted with empty values ("color:" alone, "background-color:" alone, "border-bottom: ... solid" with no color), producing invalid CSS. The stylesheet must carry concrete color values for: base text, headings, the h2 rule, pre background and border, inline-code background and color, the four margin-box text colors and their border rules, the th background, color and rule, and the td rule.

## Constraints
Stdlib only: base64, pathlib. Shebang + from __future__ import annotations.
"""

from __future__ import annotations
import base64
from pathlib import Path


def get_font_b64_or_fallback(filename):
    path = Path(filename)
    if not path.exists():
        print(f"⚠️  Warning: '{filename}' not found in current directory.")
        print(f"   WeasyPrint will fall back to default system typography for this style.")
        return ""
    binary_data = path.read_bytes()
    b64_encoded = base64.b64encode(binary_data).decode("utf-8")
    return b64_encoded


def build_precise_css():
    print("Parsing typography file tree...")
    reg_b64 = get_font_b64_or_fallback("Inter-Regular.ttf")
    bold_b64 = get_font_b64_or_fallback("Inter-Bold.ttf")
    italic_b64 = get_font_b64_or_fallback("Inter-Italic.ttf")
    bi_b64 = get_font_b64_or_fallback("Inter-BoldItalic.ttf")
    mono_b64 = get_font_b64_or_fallback("JetBrainsMono-Regular.ttf")
    font_face_blocks = []
    if reg_b64:
        font_face_blocks.append(f"""@font-face {{
    font-family: 'Inter';
    font-style: normal;
    font-weight: 400;
    src: url(data:font/truetype;charset=utf-8;base64,{reg_b64}) format('truetype');
}}""")
    if bold_b64:
        font_face_blocks.append(f"""@font-face {{
    font-family: 'Inter';
    font-style: normal;
    font-weight: 700;
    src: url(data:font/truetype;charset=utf-8;base64,{bold_b64}) format('truetype');
}}""")
    if italic_b64:
        font_face_blocks.append(f"""@font-face {{
    font-family: 'Inter';
    font-style: italic;
    font-weight: 400;
    src: url(data:font/truetype;charset=utf-8;base64,{italic_b64}) format('truetype');
}}""")
    if bi_b64:
        font_face_blocks.append(f"""@font-face {{
    font-family: 'Inter';
    font-style: italic;
    font-weight: 700;
    src: url(data:font/truetype;charset=utf-8;base64,{bi_b64}) format('truetype');
}}""")
    if mono_b64:
        font_face_blocks.append(f"""@font-face {{
    font-family: 'JetBrains Mono';
    font-style: normal;
    font-weight: 400;
    src: url(data:font/truetype;charset=utf-8;base64,{mono_b64}) format('truetype');
}}""")
    combined_font_faces = "\n\n".join(font_face_blocks)
    css_template = f"""/* ==========================================================================
   1. PRECISION FONT REGISTRATION (AUTOMATICALLY INLINED)
   ========================================================================== */{combined_font_faces}
/* Global Reset & Base Typography */
html, body {{
    margin: 0;
    padding: 0;
    font-family: 'Inter', -apple-system, sans-serif;
    font-size: 10.5pt;
    font-weight: 400;
    font-style: normal;
    line-height: 1.6;
    color:
    -webkit-print-color-adjust: exact;
}}
/* Headlines: Bold and Bigger */
h1, h2, h3, h4 {{
    font-family: 'Inter', sans-serif;
    font-weight: 700;
    font-style: normal;
    color:
    margin-top: 0;
    page-break-after: avoid;
    break-after: avoid;
}}
h1 {{
    font-size: 26pt;
    line-height: 1.15;
    margin-bottom: 20pt;
    letter-spacing: -0.02em;
}}
h2 {{
    font-size: 18pt;
    line-height: 1.25;
    margin-top: 24pt;
    margin-bottom: 12pt;
    border-bottom: 0.75pt solid
    padding-bottom: 6pt;
}}
h3 {{
    font-size: 14pt;
    line-height: 1.35;
    margin-top: 18pt;
    margin-bottom: 8pt;
}}
p {{ margin-top: 0; margin-bottom: 10pt; text-align: justify; }}
/* Code Snippets: Monospace */
code, pre, kbd, samp {{
    font-family: 'JetBrains Mono', monospace;
    font-size: 9pt;
    direction: ltr;
    text-align: left;
    white-space: pre-wrap;
    word-break: normal;
}}
pre {{
    background-color:
    border: 0.5pt solid
    border-radius: 4px;
    padding: 10pt 12pt;
    margin: 12pt 0;
    page-break-inside: avoid;
    break-inside: avoid;
}}
p code {{
    background-color:
    padding: 2pt 4pt;
    border-radius: 3px;
    color:
}}
/* Variant Styling Rules */
em, i {{
    font-style: italic;
    font-weight: 400;
}}
strong, b {{
    font-weight: 700;
    font-style: normal;
}}
strong em, em strong, b i, i b {{
    font-weight: 700;
    font-style: italic;
}}
/* ==========================================================================
   2. CSS PAGED MEDIA (WEASYPRINT CORE)
   ========================================================================== */
@page {{
    size: A4 portrait;
    margin: 25mm 20mm 20mm 20mm;
    @top-left {{
        content: "Official Document Title";
        font-family: 'Inter', sans-serif;
        font-size: 8.5pt;
        color:
        border-bottom: 0.5pt solid
        padding-bottom: 4pt;
        vertical-align: bottom;
    }}
    @top-right {{
        content: "Confidential";
        font-family: 'Inter', sans-serif;
        font-weight: 700;
        font-size: 8.5pt;
        color:
        border-bottom: 0.5pt solid
        padding-bottom: 4pt;
        vertical-align: bottom;
    }}
    @bottom-left {{
        content: "Generated Document";
        font-family: 'Inter', sans-serif;
        font-size: 8pt;
        color:
    }}
    @bottom-right {{
        content: "Page " counter(page) " of " counter(pages);
        font-family: 'Inter', sans-serif;
        font-size: 8.5pt;
        color:
    }}
}}
@page :first {{
    margin-top: 20mm;
    @top-left {{ content: normal; border-bottom: none; }}
    @top-right {{ content: normal; border-bottom: none; }}
}}
/* ==========================================================================
   3. STRUCTURAL COMPONENTS
   ========================================================================== */
.page-break {{
    page-break-before: always;
    break-before: always;
}}
table {{
    width: 100%;
    border-collapse: collapse;
    margin-bottom: 16pt;
    page-break-inside: auto;
}}
tr {{
    page-break-inside: avoid;
    break-inside: avoid;
}}
thead {{ display: table-header-group; }}
th {{
    background-color:
    color:
    font-weight: 700;
    text-align: left;
    padding: 8pt 10pt;
    font-size: 9.5pt;
    border-bottom: 2pt solid
}}
td {{
    padding: 8pt 10pt;
    border-bottom: 1px solid
    font-size: 9.5pt;
    vertical-align: top;
}}"""
    output_name = "print-style.css"
    Path(output_name).write_text(css_template, encoding="utf-8")
    print(f"\n🎉 Process Complete! Output saved to: {output_name}")


if __name__ == "__main__":
    build_precise_css()
